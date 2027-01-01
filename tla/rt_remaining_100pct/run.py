#!/usr/bin/env python3
"""Run from any working directory. All transient model-checker files stay under TMPDIR."""
import os
import sys
sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from checks import HERE, ROOT, require, sources, proofs, machines, mutants, findings
import arithmetic
import protocols


def coverage():
    formal = Path(os.getenv("FORMAL_ROOT", str(HERE.parents[1])))
    sys.path.insert(0, str(formal / "scripts"))
    import coverage_report as cr
    prod = {str(f.relative_to(ROOT)) for f in (ROOT / "packages").rglob("*")
            if f.is_file() and (cr.is_prod_source(f) or f.suffix == ".ll")}
    src = {f: (ROOT / f).read_text() for f in prod}
    base = {e["file"] for e in cr.collect_anchors()
            if e["repo"] == "rt" and e["file"] in prod and e["symbols"]
            and all(cr.csa.symbol_present(src[e["file"]], s) for s in e["symbols"])}
    manifest = json.loads((HERE / "anchors.json").read_text())
    target = set((HERE / "scope.txt").read_text().splitlines())
    entries = manifest["anchors"]
    require(manifest["repo"] == "cjcj-runtime" and len(target) == len(entries) == 24
            and {e["file"] for e in entries} == target, "wrong repo or scope")
    require(not prod - (target | base), f"uncovered files: {sorted(prod - (target | base))}")
    for e in entries:
        f = e["file"]
        require(e["repo"] == manifest["repo"] and f in prod, "invalid anchor " + f)
        require(hashlib.sha256((ROOT / f).read_bytes()).hexdigest() == e["sha256"],
                "review model after source drift in " + f)
        require(e["symbols"] and all(cr.csa.symbol_present(src[f], s) for s in e["symbols"]),
                "symbol drift " + f)
        sources[Path(f).stem] = src[f]
    print(f"Coverage {len(prod)}/{len(prod)} files (100%) across {len(cr.RUNTIME_CORE_PACKAGES)} packages"
          f" | prior {len(base)} | this suite {len(target)} | overlap {len(base & target)}")
    return entries


def tlc(spec, flag, prop, count):
    java = os.getenv("JAVA") or shutil.which("java") or str(HERE / ".jdk/bin/java")
    jar_cand = next(
        (p for p in (
            os.getenv("TLA2TOOLS_JAR"),
            str(HERE / ".tlc.jar"),
            "/usr/local/lib/tla2tools.jar",
            "/usr/share/java/tla2tools.jar",
            (os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"),
        ) if p and Path(p).is_file()),
        None,
    )
    require(bool(jar_cand), "tla2tools.jar not found")
    jar = Path(jar_cand).resolve()
    for mode in ("repaired", "source-safety", "source-witness"):
        with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as d:
            shutil.copy(HERE / (spec + ".tla"), d)
            cfg = (HERE / (spec + ".cfg")).read_text()
            if mode != "repaired":
                cfg = cfg.replace(flag + " = TRUE", flag + " = FALSE")
            if mode == "source-safety":
                cfg = cfg.replace(" " + prop, "")
            Path(d, spec + ".cfg").write_text(cfg)
            p = subprocess.run([java, "-XX:-UsePerfData", "-XX:+UseSerialGC", "-Xmx256m",
                                "-Djava.io.tmpdir=" + d, "-cp", str(jar), "tlc2.TLC",
                                "-workers", "1", "-fp", "0", spec], cwd=d, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
            if mode == "source-witness":
                require(p.returncode == 12 and f"Invariant {prop} is violated" in p.stdout, p.stdout)
                findings.append(prop)
                actions = re.findall(r"State \d+: <(\w+)", p.stdout)
                print("  FIND", spec, prop, " -> ".join(actions))
            else:
                m = re.search(r"(\d+) distinct states found, 0 states left", p.stdout)
                require(p.returncode == 0 and "No error has been found" in p.stdout
                        and m and int(m[1]) == count, p.stdout)
                print(f"  TLC {spec} {mode}  {count} states")


def main():
    Path(os.environ["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    entries = coverage()
    for e in entries:
        fn = getattr(arithmetic, e["model"])
        before = len(proofs)
        fn()
        require(len(proofs) > before, "no proof for " + e["file"])
        print("  SMT", e["model"], len(proofs) - before, "UNSAT")
    protocols.run()
    for e in entries:
        require(set(e["machines"]) <= machines.keys(), "missing state model for " + e["file"])
    tlc("Coordinator", "Reclaim", "NoOrphan", 39)
    tlc("Pending", "Retry", "NoFalseEmpty", 18)
    require(len(set(mutants)) >= 6, "insufficient distinct negative controls")
    print(f"PASS | {len(proofs)} Z3 proofs | {len(machines)} Python graphs, {sum(machines.values())} states"
          f" | 6 TLC runs | {len(mutants)} mutants rejected | {len(findings)} known witnesses")


if __name__ == "__main__":
    main()
