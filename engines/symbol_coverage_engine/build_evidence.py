"""Bind successful local replay transcripts to source files and named models.
Run after replay.py and native_profiles.py, on the same source snapshot.
"""

import json
import re
import sys
from pathlib import Path

from symbol_coverage import (
    FORMAL,
    HERE,
    digest,
    entries,
    fingerprint,
    manifests,
    sources,
)

sys.path.insert(0, str(FORMAL / "scripts"))
from check_source_anchors import PAIRED_SUITES  # noqa: E402

POS = re.compile(
    r"\b(?:[1-9][\d,]* (?:distinct |reachable )?(?:states|nodes|edges|transitions)|unsat|proved|proofs?|invariants? hold|holds distinct|fixed protocol|BFS[^\n]*(?:PASS|states)|soundness[^\n]*pass)\b|\bdistinct=[1-9]|\bstates=[1-9]",
    re.I,
)
NEG = re.compile(
    r"^\s*(?:PASS CONTROL |REJECT |\[NEG\] |\[kill\]|\[CAUGHT\]|\[MUTANT-CAUGHT\]|\[SAT mutant\]|\[trace mutant\]|SAT (?:violated )?(?:mutant|control)\b|rejected mutation )"
    r"|=(?:TRUE|FALSE):.*violated"
    r"|^\[SAT\] negative control |\b\w+_neg\w*: expected=(\w+) got=\1\b"
    r"|(?:\bcontrols?\b|mutant|neg(?:ative)?\b|neg[_-]|fault=|\[CTRL\]).*(?:caught|rejected|detected|refuted|expected violation|trips |violat|breaks |counterexample|\bsat\b|\bvia\b|fails|killed|got=\w+)"
    r"|(?:PASS|\[OK\]).*(?:\bnegative control |\bCONTROL \w+=FALSE|/neg:|negative/|\bcontrol: )"
    r"|(?:[1-9]\d* (?:SAT |rejected )?(?:negative controls?|mutants?) (?:detected|rejected|caught)|negative_controls=[1-9]|neg=[1-9]|[1-9]\d* SAT negative controls)",
    re.I,
)


def proof_lines(lines):
    pos = neg = None
    for line in lines:
        if re.search(r"^\s*\[(?:SKIP|FIND|FAIL|NOTE|WARN)", line, re.I):
            continue
        if "anchors" in line.lower() or "source structural" in line.lower():
            continue
        if re.search(
            r"\b(?:[1-9]\d* states|distinct states|[1-9]\d* distinct,|[1-9]\d* UNSAT)\b", line, re.I
        ) and re.search(r"\[NEG\]|negative controls|(?:TLC|BFS).+PASS", line, re.I):
            pos = pos or line.strip()
        if NEG.search(line):
            neg = neg or line.strip()
        elif POS.search(line) and not re.search(
            r"\b(?:anchors?|symbols?|declarations?|witness|discrepancy|negatives?)\b", line, re.I
        ):
            pos = pos or line.strip()
    return pos, neg


# A model key is stored once. The two result tokens are the compact receipt.
# Never use the aggregate summary or a neighbouring proof as a negative control.
Z3_RESULT = re.compile(r"^\[PASS\] (\S+)/(fixed|neg): (z3 (?:UNSAT|SAT))(?:\s|$)")


def paired_z3_suite(suite):
    return suite.startswith("vcgen/") or suite.endswith("_wave34") or suite.split("/")[-1] in PAIRED_SUITES


def paired(suite, names, text):
    if paired_z3_suite(suite):
        results = {}
        for line in text.splitlines():
            match = Z3_RESULT.match(line)
            if match and match[1] in names:
                model, side, result = match.groups()
                pair = results.setdefault(model, {})
                if side in pair:
                    raise ValueError(f"Duplicate result for {suite}/{model}/{side}")
                pair[side] = result
        return {
            name: dict(positive=pair["fixed"], negative=pair["neg"])
            for name, pair in results.items()
            if pair == {"fixed": "z3 UNSAT", "neg": "z3 SAT"}
        }

    lines = text.splitlines()
    receipts = {}

    def add(name, pos, neg):
        if pos and neg and name in names:
            receipts.setdefault(name, dict(positive=pos[:280], negative=neg[:280]))

    base_name = suite.split("/", 1)[-1]
    WAVE_SUITES = {
        "rt_remaining_100pct", "chir_lowering_closure_vtable", "codegen_abi_rtti_dwarf",
        "frontend_parse_macro_driver", "llvm_passes_cj_pipeline", "sema_flow_patterns_generics",
        "spec_ch13_to_ch17_conformance", "stdlib_io_regex_reflect_math", "stdx_protocols_codecs_actors",
        "tools_cjpm_lint_fmt_cov_prof", "chir_remaining_100pct", "cjcj_final_100pct",
        "codegen_driver_remaining_100pct", "llvm_cangjie_upstream_passes", "sema_remaining_100pct",
        "spec_ch01_to_ch12_deep_gaps", "stdlib_remaining_100pct", "stdlib_final_100pct",
        "stdx_remaining_100pct", "stdx_final_100pct", "tools_final_100pct",
        "rt_top50_l0_symbols", "chir_top_l0_symbols", "sema_wasm_top_l0_symbols",
        "stdlib_stdx_tools_top_l0_symbols",
        "rt_top_l0_wave31", "stdlib_stdx_tools_top_l0_wave31",
        "cjcj_codegen_driver_top_l0", "cjcj_parse_macro_meta_top_l0",
        "rt_top_l0_wave32", "stdlib_top_l0_wave32", "stdx_tools_top_l0_wave32",
        "chir_sema_top_l0_wave32", "codegen_wasm_top_l0_wave32",
        "rt_top_l0_wave33", "cjcj_top_l0_wave33", "llvm_passes_32bit_align_invariant",
        "wasm_host_import_abi_contract", "browser_reentrancy_and_index_refinement",
    }

    if suite.startswith("wave") or base_name in WAVE_SUITES:
        # Wave 24-30 runners emit a header per model and an overall proof summary.
        summary = next(
            (
                l
                for l in reversed(lines)
                if re.search(
                    r"\b[1-9]\d* (?:nonvacuous |SMT |Z3 )*(?:proofs|obligations|proved|UNSAT)", l
                )
            ),
            None,
        )
        headings = []
        for i, l in enumerate(lines):
            match = re.fullmatch(r"(?:MODEL |CHECK |== |\[)?([A-Za-z][\w]*)(?: ==|\])?", l)
            if match:
                headings.append((i, match[1]))
        for (i, name), (j, _) in zip(headings, headings[1:] + [(len(lines), None)]):
            pos, neg = proof_lines(lines[i + 1 : j])
            if neg:
                add(name, pos or (lines[i] + " / " + summary if summary else None), neg)
        for name in names:
            rx = re.compile(r"(?<![\w.])" + re.escape(name) + r"(?![\w.])")
            part = [l for l in lines if rx.search(l)]
            pos, neg = proof_lines(part)
            if pos and neg:
                add(name, pos, neg)
            elif pos and summary and NEG.search(summary):
                add(name, pos, summary)
        if base_name == "tools_final_100pct":
            for l in lines:
                if m := re.match(r"\s*rejected mutation (\w+)\b", l):
                    add(m[1], summary, l)
        if base_name in ("stdlib_final_100pct", "rt_remaining_100pct"):
            block = []
            for line in lines:
                m = re.match(r"^(?:PASS (\w+) \([1-9]\d* proofs\)|  SMT (\w+) [1-9]\d* UNSAT)", line)
                if m:
                    add(m[1] or m[2], line, proof_lines(block)[1])
                    block = []
                else:
                    block.append(line)
        if base_name == "spec_ch13_to_ch17_conformance" and len(names) == 1:
            add(next(iter(names)), *proof_lines(lines))
        if base_name == "stdlib_stdx_tools_top_l0_wave31":
            for l in lines:
                if m := re.match(r"^PASS \d+ (\w+) .* UNSAT \| KILLED .* SAT\b", l):
                    add(m[1], l, l)
        if base_name in ("rt_top_l0_wave32", "rt_top_l0_wave33"):
            for name in names:
                mark = "[PASS] " + name
                pos = next((l for l in lines if l.startswith(mark + "/fixed: z3 UNSAT")), None)
                add(name, pos, next((l for l in lines if l.startswith(mark + "/neg:") and "z3 SAT" in l), None))
        if base_name == "stdlib_top_l0_wave32":
            for head, l in zip(lines, lines[1:]):
                m = re.match(r"PASS \d+ (\w+) \(", head)
                if m and re.match(r"\s+theorem UNSAT\. Mutant SAT: ", l):
                    add(m[1], head + " / " + l.strip(), l.strip())
        if base_name == "codegen_wasm_top_l0_wave32":
            name, pos = None, None
            for l in lines:
                if m := re.match(r"MODEL (\S+) \(", l):
                    name, pos = m[1], None
                elif l.startswith("  [PASS] "):
                    pos = pos or l.strip()
                elif l.startswith("  [NEG] ") and name:
                    add(name, pos, l.strip())
    elif suite.startswith("tla/"):
        if len(names) == 1:
            add(next(iter(names)), *proof_lines(lines))
        else:
            # For multi-model runs require named output or a model's own block.
            markers = []
            for name in names:
                label = name.removesuffix(".tla")
                if len(label) < 4:
                    continue
                rx = re.compile(r"(?<!\w)" + re.escape(label) + r"(?!\w)")
                block = [line for line in lines if rx.search(line)]
                add(name, *proof_lines(block))
                for i, l in enumerate(lines):
                    if rx.search(l) and (
                        l.lstrip("= ").rstrip("= :") == label
                        or (
                            POS.search(l)
                            and not NEG.search(l)
                            and re.search(r"fixed|states|invariants hold", l, re.I)
                        )
                    ):
                        markers.append((i, name))
            markers.sort()
            for (start, name), (end, _) in zip(markers, markers[1:] + [(len(lines), None)]):
                add(name, *proof_lines(lines[start:end]))
    elif suite.startswith("llvm_smt") and "mc_binary_lowering" not in suite:
        for name in names:
            rx = re.compile(r"(?<![\w.])" + re.escape(name) + r"(?![\w.])")
            part = [l for l in lines if rx.search(l)]
            pos, neg = proof_lines(part)
            if not pos:
                pos = next(
                    (l for l in part if "[PASS]" in l and not NEG.search(l) and "/fixed" in l), None
                )
            add(name, pos, neg)
        if suite == "llvm_smt/compiler_chir_closure_devirt":
            title = None
            for line in lines:
                if line.startswith("[PASS] "):
                    title = line.split()[1]
                    pos = line
                elif title and "[kill]" in line:
                    add(title, pos, line)
        if suite == "llvm_smt/compiler_chir_opt":
            for num, block in re.findall(r"(?ms)^== Proof (\d+):(.+?)(?=^==|\Z)", text):
                for name in names:
                    if name.startswith("Proof " + num + ":"):
                        add(
                            name,
                            next(
                                (
                                    l
                                    for l in block.splitlines()
                                    if l.startswith("[PASS]") and not NEG.search(l)
                                ),
                                None,
                            ),
                            proof_lines(block.splitlines())[1],
                        )
    elif False and suite.startswith("wave"):
        # These runners emit a header per model and an overall proof summary.
        summary = next(
            (
                l
                for l in reversed(lines)
                if re.search(
                    r"\b[1-9]\d* (?:nonvacuous |SMT |Z3 )*(?:proofs|obligations|proved|UNSAT)", l
                )
            ),
            None,
        )
        headings = []
        for i, l in enumerate(lines):
            match = re.fullmatch(r"(?:MODEL |CHECK |== |\[)?([a-z][\w]*)(?: ==|\])?", l)
            if match:
                headings.append((i, match[1]))
        for (i, name), (j, _) in zip(headings, headings[1:] + [(len(lines), None)]):
            pos, neg = proof_lines(lines[i + 1 : j])
            if neg:
                add(name, pos or (lines[i] + " / " + summary if summary else None), neg)
        if suite == "wave25/tools_final_100pct":
            for l in lines:
                if m := re.match(r"\s*rejected mutation (\w+)\b", l):
                    add(m[1], summary, l)
        if suite in ("wave25/stdlib_final_100pct", "wave24/rt_remaining_100pct"):
            block = []
            for line in lines:
                m = re.match(r"^(?:PASS (\w+) \([1-9]\d* proofs\)|  SMT (\w+) [1-9]\d* UNSAT)", line)
                if m:
                    add(m[1] or m[2], line, proof_lines(block)[1])
                    block = []
                else:
                    block.append(line)
        if suite == "wave24/spec_ch13_to_ch17_conformance" and len(names) == 1:
            add(next(iter(names)), *proof_lines(lines))

    def named(name, good, bad):
        pos = next((l for l in lines if good in l), None)
        neg = next((l for l in lines if bad in l), None)
        if pos and neg:
            receipts.pop(name, None)
        add(name, pos, neg)

    if suite == "tla/eh_signal":
        receipts.clear()
        named("SignalStackGuard", "SignalStackGuard fixed", "PreemptNotLost violated")
        named("ExceptionUnwindRoot", "ExceptionUnwindRoot fixed", "RootVisible violated")
    if suite == "tla/spec_stdx_url_tar_zlib_ser":
        named("SpecStdxFormats", "TLC Soundness + Completeness", "TLC Fault=1 violates")
        named("check_spec_stdx_formats_smt", "20 relation pairs", "7 SAT negative controls")
    if suite == "tla/spec_stdlib_math_convert_regex":
        named("SpecStdlibMathConvRegex", "TLC + BFS Soundness", "TLC + BFS detected")
        named("check_spec_stdlib_math_conv_regex_smt", "Soundness 251 UNSAT", "25 SAT negative controls")
    if base_name == "spec_ch01_to_ch12_deep_gaps":
        topics = ["numeric", "options", "members", "resources", "locks", "values"]
        keywords = [
            "04 wrap",
            "04 optional",
            "06/07/10/11 partial",
            "12 nested",
            "04/15 reentry",
            "02 VArray",
        ]
        for topic, needle in zip(topics, keywords):
            for i, l in enumerate(lines[:-1]):
                if l.startswith("UNSAT " + needle) and lines[i + 1].strip().startswith("SAT control"):
                    add(topic, l, lines[i + 1])
    # Named output formats used by drivers whose proof labels differ from
    # their anchors. Both substrings must exist in the successful transcript.
    aliases = {
        "llvm_smt/wasm_host_import_abi_contract": [
            ("wasm_host_import_abi_contract", "wasi_snapshot_preview1, negation UNSAT",
             "PASS 123 negative controls (61 reparsed source edits"),
        ],
        "llvm_smt/llvm_passes_32bit_align_invariant": [
            ("Wave 32D llvm_passes_32bit_align_invariant", "wasm32 T1 op <= commonAlignment",
             "[PASS] negative controls: 39/39 killed"),
        ],
        "llvm_smt/browser_reentrancy_and_index_refinement": [
            ("OptRemarks_GlobalState", "T04a_BrowserCleanup (UNSAT)", "mut_keep_remarks rejected"),
            ("BrowserCompiler_Reentrancy", "T04a_BrowserCleanup (UNSAT)", "mut_skip_error_cache_clear rejected"),
        ],
        "tla/cjpm_resolver": [
            ("CjpmBuildGraph.tla", "distinct, 10927 generated", "CONTROL early-monitor detected")
        ],
        "tla/compiler_chir_bchir_eval": [("ChirBchirEval", "BFS explored", "BFS caught fuel_reset")],
        "tla/rt_zgc_mem_page_alloc": [
            (
                "ZgcPageAllocator.tla",
                "TLC base: No error",
                "TLC leakrange: Invariant VirtualConserved is violated",
            )
        ],
        "tla/stdlib_net_process_time": [
            ("NetSocketLifecycle", "net production safety", "net control {"),
            ("ProcessLifecycle", "process production safety", "process control {"),
        ],
        "tla/stdlib_math_numeric_bigint": [
            ("BigIntDecimalOps", "Safety holds in", "[NEG] TLC detected"),
            ("bfs_stdlib_math_numeric_bigint", "[BFS] 8912", "[NEG] omitRow detected"),
        ],
        "tla/stdx_actors_crypto_tls_x509": [
            ("StdxActorsTlsX509", "[PASS] BFS 6466", "[NEG] BFS double_complete violates")
        ],
        "tla/stdx_actors_tls_state": [
            ("TlsSessionAlpn", "[PASS] BFS ALPN", "BFS rejected mutant framing")
        ],
        "tla/stdx_compress_hex_base64": [
            ("TarZlibStream", "TLC invariants and fair termination", "TLC TarSafety caught"),
            ("check_encoding_tar_smt", "Z3 unsat  tar", "[CONTROL] Z3 sat  tar"),
        ],
        "tla/stdx_crypto_digest_mac": [
            ("DigestStreamState", "[PASS] Python BFS 8288", "[NEG] BFS drop violates"),
            ("check_digest_json_smt", "Z3 64B append", "[NEG] Z3 drop partial block"),
        ],
        "tla/stdx_http2_hpack_deep": [
            ("Http2StreamFlowModel", "BFS: 4423 states", "7 mutants detected"),
            ("check_http2_hpack_smt", "38 non-vacuous UNSAT proofs", "4 SAT controls"),
        ],
        "tla/stdx_http_cookie_header": [
            ("CookieJarHeaders", "[PASS] BFS 1519", "[NEG] BFS age violates"),
            (
                "check_cookie_header_smt",
                "SMT domain dotted suffix forward unsat",
                "[NEG] SMT missing domain delimiter",
            ),
        ],
        "tla/stdx_json_url_ser": [
            ("JsonStreamState", "JSON BFS", "[NEG] JSON unnamed rejected"),
            ("UrlNormalizeModel", "URL BFS", "[NEG] URL no pop rejected"),
        ],
        "tla/stdx_syntax_intern_crypto": [
            ("CryptoStreamState", "[PASS] digest:", "negative/reuse-update caught")
        ],
        "llvm_smt/codegen_abi_rtti_dwarf": [
            (name, "UNSAT  " + name + "/", "SAT    mutant/" + mutant)
            for name, mutant in [
                ("layout", "identity GEP"),
                ("abi", "SysV debit"),
                ("rtti", "interleaved method"),
                ("debug", "add byte header"),
                ("eh", "invoke unwinds"),
            ]
        ],
    }
    for query in aliases.get(suite, []):
        named(*query)
    if base_name == "stdlib_io_regex_reflect_math":
        for name in names:
            for pkg, proof, mutant in [
                ("io", "IO-1a", "01"),
                ("regex", "REGEX-1", "03"),
                ("reflect", "REFLECT-1a", "05"),
                ("unicode", "UNICODE-1", "07"),
                ("sort", "SORT-1 (sort5Asc)", "08"),
                ("convert", "CONVERT-1c", "09"),
                ("database.sql", "SQL-1", "10"),
            ]:
                if name.startswith("std." + pkg + " "):
                    named(name, "[PASS] Z3-" + proof, "[MUTANT-CAUGHT] MUT-" + mutant)
    if suite == "llvm_smt/compiler_cjo_macro_meta":
        for name in names:
            if re.match(r"^P\d+\.\d+_", name):
                proof = name.split("_")[0] + " "
                named(name, "[PASS] " + proof, "control detected: " + proof)
    if suite == "llvm_smt/compiler_chir_bce_inline":
        for name in names:
            named(name, "[PASS] proof   " + name + ":", "[PASS] control " + name + ":")
    return receipts


# Audited direct calls, grouped by the positive probe and its success message.
# Only whole production bodies used by a successful fixture are named here.
DIRECT = {
    "tla/spec_ch01_bnf_lexical_grammar": (
        "Probe.cj",
        "[PROBE] 5338 inputs",
        "cjcj",
        "packages/",
        {
            "parse/src/Parser.cj": ["Parser.Peek", "Parser.Next"],
            "parse/src/ParseDecl.cj": ["Parser.ParseTopLevel"],
            "parse/src/ParsePattern.cj": ["func ParsePattern()"],
            "parse/src/ParseExpr.cj": ["func ParseExpr()"],
            "lex/src/Tokens.cj": ["TokenKindValue", "IsContextualKeyword"],
        },
    ),
    "tla/spec_cjcj_plugin_driver_options": (
        "source_probe.py",
        "[SOURCE] compiled SDK dispatch",
        "cjcj",
        "packages/",
        {
            "frontend/src/CompileStages.cj": ["RunCompileStages"],
            "option/src/OptionTable.cj": ["CreateOptionTable", "ParseOptionArg", "ParseArgs"],
            "option/src/OptionAction.cj": ["parseOutputType", "ParseTargetTriple"],
            "option/src/OptionEnums.cj": ["OutputModeIndex"],
            "option/src/Triple.cj": ["ToFullTripleString", "GetEffectiveTripleString"],
            "driver/src/GCCPathScanner.cj": ["IsPossibleMatchingTripleName"],
            "driver/src/DriverOptions.cj": ["SetupSysroot"],
            "plugin/src/plugin/Wire.cj": ["objectJson"],
            "plugin/src/plugin/PluginJson.cj": ["PluginQuote"],
            "plugin/src/plugin/Runtime.cj": ["dispatch"],
            "modules/src/CjoDeclWriter.cj": ["SavePluginMeta"],
        },
    ),
    "tla/spec_stdx_url_tar_zlib_ser": (
        "Probe.cj",
        "[PASS] Cangjie 4-package replay",
        "stdx",
        "src/stdx/",
        {
            "encoding/url/url.cj": [
                "URL." + s for s in ["parse", "toString", "path", "encodeComponent", "decodeComponent"]
            ],
            "compress/tar/tar_header.cj": ["TarHeader.tryReadHeader"],
            "compress/tar/tar_reader.cj": ["TarReader.tryGetNextEntry"],
            "compress/tar/tar_header_buffer.cj": [
                "TarHeaderBuffer.writeTo",
                "init()",
                "init(buffer: Array<UInt8>)",
            ],
            "compress/tar/encode.cj": ["Int64.encodeOcatalTo", "String.encodeTo"],
            "compress/zlib/zlib_stream.cj": [
                a + "OutputStream." + b
                for a in ("Compress", "Decompress")
                for b in ("write", "close", "flush")
            ],
            "serialization/serialization/data_model.cj": [
                "DataModelStruct." + s for s in ["add", "get", "getFields"]
            ],
        },
    ),
    "tla/spec_stdlib_math_convert_regex": (
        "native_checks.py",
        "[PASS] native PCRE2 span/batch/count",
        "stdlib",
        "stdlib/libs/std/",
        {
            "convert/native/floatparse.c": ["CJ_STRTOD_LEN", "CJ_STRTOF_LEN"],
            "convert/native/string.c": ["CJ_FORMAT_Float64ToBuf"],
            "regex/native/regex_match.c": [
                "CJ_REGEX_" + s
                for s in (
                    "Compile",
                    "TryCompileCached",
                    "GetCaptureCount",
                    "FreeCode",
                    "MatchSpan",
                    "MatchBatch",
                    "Count",
                )
            ],
        },
    ),
}


def main():
    book = {
        "sources": {k + "/" + rel: digest(p) for k, rel, p in sources()},
        "runs": {},
        "profiles": json.loads((HERE / "profiles.json").read_text()),
    }
    if book["sources"] != json.loads((HERE / "runs" / "sources.json").read_text()):
        raise ValueError("Source snapshot changed, rerun verification before exporting receipts")
    todo = dict(manifests(FORMAL))
    todo["tla/existing"] = FORMAL / "tla/existing/verify_formal.py"
    for suite, path in todo.items():
        receipt = HERE / "runs" / suite.replace("/", "__")
        if not receipt.exists():
            continue
        run = json.loads(receipt.read_text())
        if run["suite_hash"] != fingerprint(path.parent):
            raise ValueError("Suite drift: " + suite)
        names = (
            {p.stem for p in path.parent.glob("*.tla")}
            if suite == "tla/existing"
            else {scope for _, _, scope, _ in entries(json.loads(path.read_text()))}
        )
        models = paired(suite, names, run["stdout"]) if run["exit_code"] == 0 else {}
        if paired_z3_suite(suite) and run["exit_code"] == 0 and models.keys() != names:
            raise ValueError(f"{suite}: missing proof pairs for {sorted(names - models.keys())[:5]}")
        rec = {k: run[k] for k in ("exit_code", "suite_hash", "args", "script")}
        if suite in DIRECT and run["exit_code"] == 0:
            filename, needle, key, prefix, binding = DIRECT[suite]
            result = next((l for l in run["stdout"].splitlines() if needle in l), None)
            if result and (path.parent / filename).is_file():
                rec["direct"] = [
                    dict(
                        file=filename,
                        result=result,
                        calls=[(key, prefix + p, ref) for p, refs in binding.items() for ref in refs],
                    )
                ]
        rec.update(models=models)
        book["runs"][suite] = rec
        print(
            suite,
            run["exit_code"],
            len(models),
            "/",
            len(names),
            ", ".join(sorted(names - models.keys()))[:86],
        )
    (HERE / "verification_evidence.json").write_text(
        json.dumps(book, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()
