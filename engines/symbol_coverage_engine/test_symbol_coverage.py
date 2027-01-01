"""Run with python3 -B -m unittest -v from the engine directory."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from build_evidence import paired, paired_z3_suite
from replay import jobs
import symbol_coverage as sc


class Lexing(unittest.TestCase):
    def test_templates_raw_multiline_and_interpolation(self):
        src = r'''
        // func bad() { if }
        /* } if /* func f(){} */ || */
        func good() {
           let a = ##" inside "# for && func fake(){} "##
           let b = """ else if
           } func bogus() {} """
           let c = 'while // match'
           let d = "a\\" 
           let e = "str ${if(x) { "if" } else { "for" }} }"
           let f = r'}'
           quote(func builder(){ if (x) {} })
           if (x && y || z) { q ?? r } else if(y) { 
             match(a) {case Some(_) => 1; case _ => 0}
           }
           while (x) { for(i in xs) {} }
        }
        '''
        result = sc.extract_symbols(src)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "good")
        self.assertEqual(
            result[0]["decisions"],
            {"if": 3, "&&": 1, "||": 1, "??": 1, "match": 1, "case": 2, "for": 1, "while": 1},
        )

    def test_scope_and_annotations(self):
        source = """
        @Test @Tag[This] public class Fixture { func run(){ if (x) {} } }
        @TestCase[12] func ignore(){for(x in y) {} }
        public class A<T> {
            @When[os == "Win" || os == "Linux"] public init() {}
            A(let x: T) { if (y) {} }
            public operator const func [](k: Int64): T { x }
            public mut prop value: T { get() { x } set(y) { if (y != x) {} } }
            func f<R>(k: R): R where R <: I {
                func helper() { while (x) {} }
                if (a) { helper() }
                return k
            }
            @Test func bad() { if (false) {} }
            ~init() {}
        }
        extend<T> A<T> { func f(k: Bool) {} }
        macro package smoke
        public macro m(args: Tokens): Tokens { quote(if (a) { func gen() {} }) }
        interface TestAPI { func g(): Unit
           prop bar: Bool }
        foreign func ext(): Unit
        main() {}
        """
        syms = sc.extract_symbols(source)
        self.assertEqual(
            [s["qualified"] for s in syms],
            [
                "A.init",
                "A.init",
                "A.[]",
                "A.value",
                "A.f",
                "A.f.helper",
                "A.~init",
                "A.f",
                "m",
                "TestAPI.g",
                "TestAPI.bar",
                "ext",
                "main",
            ],
        )
        self.assertEqual([s["branches"] for s in syms], [0, 1, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0])
        self.assertEqual(sum(not s["has_body"] for s in syms), 3)
        self.assertEqual(sc.resolve(syms, "f", set())[1], "ambiguous")
        self.assertEqual(sc.resolve(syms, "A.f", {syms[4]["line"]})[0], [syms[4]])
        self.assertEqual(sc.resolve(syms, "func f(k: Bool) {", set())[0], [syms[7]])
        self.assertFalse(sc.resolve(syms, "helper()", set())[0])

    def test_native_and_files(self):
        src = """#define X if(x)
        void prototype(void);
        int f(int x) { /* switch */ if(x && x) return 1; return x ? 2 : 3; }
        """
        syms = sc.extract_symbols(src, True)
        self.assertEqual([(s["name"], s["branches"]) for s in syms], [("f", 3)])
        for path in [
            "packages/mod/tests/x.cj",
            "x/foo_test.cj",
            "a/testdata/case.cj",
            "compiler_unittest/src/a.cj",
        ]:
            self.assertFalse(sc.production(Path(path)))
        self.assertTrue(sc.production(Path("stdlib/libs/std/unittest/api.cj")))

    def test_evidence_gate(self):
        with tempfile.TemporaryDirectory(dir=sc.HERE) as tmp:
            root = Path(tmp)
            folder = root / "tla" / "example"
            folder.mkdir(parents=True)
            path = "packages/example/src/mod.cj"
            anchors = {"repo": "rt", "models": {"machine": {path: ["f", "otherType", "foo()"]}}}
            (folder / "anchors.json").write_text(json.dumps(anchors))
            (folder / "run.py").write_text("# UNSAT proof PASS negative control caught")
            a = SimpleNamespace(
                formal=root, extra_suites=None, evidence=root / "evidence.json"
            )

            def score(sha="same"):
                symbols = sc.extract_symbols("func f() { if (x) {} } func foo() {}")
                for s in symbols:
                    s["level"] = "L0"
                sc.score({("rt", path): dict(symbols=symbols, sha256=sha)}, a)
                return [s["level"] for s in symbols]

            self.assertEqual(score(), ["L1", "L0"])
            run = dict(
                suite_hash=sc.fingerprint(folder), exit_code=0, models={"machine": dict(positive="ok")}
            )

            def save():
                a.evidence.write_text(
                    json.dumps(dict(runs={"tla/example": run}, sources={"rt/" + path: "same"}))
                )

            save()
            self.assertEqual(score(), ["L1", "L0"])
            run["models"]["machine"]["negative"] = "rejected"
            save()
            self.assertEqual(score(), ["L2", "L0"])
            self.assertEqual(score("changed"), ["L1", "L0"])
            run["exit_code"] = 1
            save()
            self.assertEqual(score(), ["L1", "L0"])
            run["exit_code"] = 0
            save()
            (folder / "run.py").write_text("pass")
            self.assertEqual(score(), ["L1", "L0"])


class PairedVerification(unittest.TestCase):
    def test_coherence_summary_is_not_a_pair(self):
        log = "BFS PASS: 12 states\n[PASS] neg_dup_overlap_possible: sat (negative control)"
        self.assertEqual(paired("tla/compiler_sema_generics_coherence", {"SemaGenericsCoherence"}, log), {})

    def test_primary_constructor_anchor(self):
        from check_source_anchors import primary_init_present

        text = "class Item {\n    Item(let value: Int64) {}\n}"
        self.assertTrue(primary_init_present(text, "Item.init", 2))
        self.assertFalse(primary_init_present(text, "Item.init", 1))
        self.assertFalse(primary_init_present(text, "Other.init", 2))
        self.assertFalse(primary_init_present(text, "Item.init", None))
        self.assertFalse(primary_init_present(text.replace("Item(", "func Item("), "Item.init", 2))

    def test_unknown_retry_preserves_results(self):
        import runpy
        from unittest.mock import Mock, call
        import z3

        check = runpy.run_path(str(sc.FORMAL / "llvm_smt/paired_smt.py"))["check_z3"]
        for answer in (z3.sat, z3.unsat):
            solver = Mock()
            solver.check.side_effect = [answer]
            self.assertEqual(check(solver), answer)
            solver.set.assert_not_called()
            solver.check.side_effect = [z3.unknown, answer]
            self.assertEqual(check(solver), answer)
            self.assertEqual(solver.set.call_args_list, [call(timeout=15000), call(timeout=5000)])
        solver = Mock()
        solver.check.side_effect = [z3.unknown, z3.unknown]
        with self.assertRaisesRegex(RuntimeError, "unknown"):
            check(solver, initial_timeout=8000)
        self.assertEqual(solver.check.call_count, 2)
        solver.set.assert_called_with(timeout=8000)

    def test_tlc_trace_is_not_a_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            spec = folder / "Queue.tla"
            spec.write_text("original")
            before = sc.fingerprint(folder)
            trace = folder / "Queue_TTrace_1798740039.tla"
            trace.write_text("generated")
            self.assertEqual(sc.fingerprint(folder), before)
            spec.write_text("changed")
            self.assertNotEqual(sc.fingerprint(folder), before)
            spec.write_text("original")
            trace.with_suffix(".cfg").write_text("SPECIFICATION Spec")
            self.assertNotEqual(sc.fingerprint(folder), before)

    def test_paired_suite_data_affects_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "paired_smt.py").touch()
            for name in ("models.txt", "policies.txt", "sources.sha256"):
                data = folder / name
                data.write_text("original")
                before = sc.fingerprint(folder)
                data.write_text("changed")
                self.assertNotEqual(sc.fingerprint(folder), before, name)

    def test_exact_pairs_only(self):
        log = """[PASS] a/fixed: z3 UNSAT (ok)
[PASS] ab/neg: z3 SAT
[PASS] wrong/neg: z3 UNSAT
[PASS] wrong/fixed: z3 SAT
[PASS] partial/fixed: z3 UNSAT
[PASS] partial/neg: z3 SATURDAY
[PASS] a/neg: z3 SAT (mutant)
PASS example: 5 proofs UNSAT, 5 negative controls caught"""
        for suite in ("vcgen/test", "llvm_smt/chir_llvm_tv", "llvm_smt/deep_tools_llvm", "tla/deep_zgc_sched_bmc"):
            self.assertEqual(
                paired(suite, {"a", "ab", "wrong", "partial"}, log),
                {"a": {"positive": "z3 UNSAT", "negative": "z3 SAT"}},
            )
            with self.assertRaises(ValueError):
                paired(suite, {"a"}, log + "\n[PASS] a/neg: z3 SAT")

    def test_registered_receipts(self):
        book = json.loads((sc.HERE / "verification_evidence.json").read_text())
        manifests = {k: v for k, v in sc.manifests(sc.FORMAL) if paired_z3_suite(k)}
        registered = {k for k, _, _ in jobs() if paired_z3_suite(k)}
        self.assertEqual(registered, set(manifests))
        for suite, path in manifests.items():
            with self.subTest(suite=suite):
                run = book["runs"][suite]
                self.assertEqual(run["exit_code"], 0)
                self.assertEqual(run["suite_hash"], sc.fingerprint(path.parent))
                anchors = json.loads(path.read_text())["anchors"]
                expected = {a["model"] for a in anchors}
                # A cross-repo model may cite several declarations, but never the same anchor twice.
                self.assertEqual(len({json.dumps(a, sort_keys=True) for a in anchors}), len(anchors))
                self.assertEqual(run["models"].keys(), expected)
                for receipt in run["models"].values():
                    self.assertEqual(receipt, {"positive": "z3 UNSAT", "negative": "z3 SAT"})

    def test_qualified_operator(self):
        rows = sc.extract_symbols("class A { operator func !=(x: A): Bool { true } }")
        self.assertEqual(sc.resolve(rows, "A.!=", {1})[0], rows)
        self.assertFalse(sc.resolve(rows, "A.!=", set())[0])
        self.assertFalse(sc.resolve(rows, "A.!=", {2})[0])
        self.assertFalse(sc.resolve(rows, "B.!=", {1})[0])


class Report(unittest.TestCase):
    def test_standalone_witness_view(self):
        from stdlib_layout import witness_root

        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            source = checkout / "libs/std/core/a.cj"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"package std.core\n")
            with witness_root(checkout) as root:
                view = root / "stdlib/libs/std/core/a.cj"
                self.assertTrue(view.resolve().is_relative_to(root))
                self.assertEqual(view.read_bytes(), source.read_bytes())
                self.assertTrue((root / "runtime/src/Heap/z/zBarrier.cpp").is_file())
                self.assertFalse((checkout / "stdlib").exists())
            self.assertFalse(root.exists())

    def test_standalone_paths_keep_witness_keys(self):
        for name, old, rel in (("cjcj-std", "cangjie-runtime", "libs/std/core/a.cj"),
                               ("cjcj-stdx", "cangjie-stdx", "src/stdx/net/a.cj")):
            key = sc.ALIASES[name]
            self.assertEqual(sc.ALIASES[old], key)
            receipt = "stdlib/" + rel if key == "stdlib" else rel
            self.assertEqual(next(sc.entries(dict(repo=name, file=rel)))[:2], (key, receipt))
            self.assertEqual(next(sc.entries(dict(repo=old, file=receipt)))[:2], (key, receipt))
            self.assertEqual(sc.checkout_path(key, receipt), rel)

    def test_every_repo_reaches_98_percent(self):
        report = json.loads((sc.HERE / "coverage_summary.json").read_text())
        for name, repo in report["repos"].items():
            with self.subTest(repo=name):
                self.assertGreater(repo["total_symbols"], 0)
                self.assertGreaterEqual(100 * (repo["L2"] + repo["L3"]), 98 * repo["total_symbols"])

    def test_rollups_and_evidence(self):
        data = json.loads((sc.HERE / "coverage_summary.json").read_text())
        self.assertEqual(set(data["repos"]), {repo[0] for repo in sc.REPOS.values()})
        self.assertEqual(data["audit"]["manifest_count"], len(list(sc.manifests(sc.FORMAL))))
        lines = (sc.HERE / "SYMBOL_COVERAGE_REPORT.md").read_text().splitlines()
        for probe in data["audit"]["live_probes"]:
            self.assertEqual(probe["matched"], probe.get("executed", probe.get("bindings")))
        combined = Counter()
        for repo in data["repos"].values():
            totals = Counter()
            pkgs = {}
            for path, row in repo["by_file"].items():
                counts = Counter()
                seen = set()
                for s in row["symbols"]:
                    where = (s["line"], s["column"])
                    self.assertNotIn(where, seen)
                    seen.add(where)
                    counts[s["level"]] += 1
                    counts["total_symbols"] += 1
                    counts["branches"] += sum(s["decisions"].values())
                    self.assertEqual(s["branches"], sum(s["decisions"].values()))
                    self.assertEqual(
                        max((e["level"] for e in s.get("evidence", [])), default="L0"), s["level"]
                    )
                    for e in s.get("evidence", []):
                        if e["level"] == "L2":
                            run = data["audit"]["suites"][e["suite"]]
                            self.assertEqual(run["exit_code"], 0)
                            self.assertTrue(
                                run["models"][
                                    e["scope"].removesuffix(".tla")
                                    if e["suite"] == "tla/existing"
                                    else e["scope"]
                                ]["negative"]
                            )
                counts["files"] = 1
                totals.update(counts)
                pkgs.setdefault(row["package"], Counter()).update(counts)
                for k in (*sc.LEVELS, "branches", "total_symbols"):
                    self.assertEqual(counts[k], row[k])
            for pkg, counts in pkgs.items():
                for k in counts:
                    self.assertEqual(counts[k], repo["packages"][pkg][k])
            for k in totals:
                self.assertEqual(totals[k], repo[k])
            combined.update(totals)
            top = sc.top(repo)
            self.assertEqual(len(top), min(50, repo["L0"]))
            for rank, (branches, path, line, col, _) in enumerate(top, 1):
                self.assertTrue(
                    any(
                        x.startswith(f"| {rank} | {branches} |") and f"`{path}:{line}:{col}`" in x
                        for x in lines
                    )
                )
        for k in combined:
            self.assertEqual(combined[k], data["totals"][k])


if __name__ == "__main__":
    unittest.main()
