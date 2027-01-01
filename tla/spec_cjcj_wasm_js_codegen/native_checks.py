"""Optional native checkout probes. Source inputs stay read-only."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run_native(root, files, mode):
    sdk = Path(os.environ.get("CJCJ_PROBE_SDK", os.getenv("CANGJIE_HOME", "sdk"))).resolve()
    target = root / "target/release"
    packages = "mangle chir basic lex utils option ast flatbuffers incremental_compilation".split()
    libs = [target / f"{p}@cjcj/lib{p}@cjcj.a" for p in packages]
    cjc = sdk / "bin/cjc"
    if mode == "off" or (mode == "auto" and not all(f.is_file() for f in [cjc, *libs])):
        print("[NATIVE] skipped (off or missing SDK/release archives), using source replay")
        return None
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".native-") as tmp:
        cwd = Path(tmp)
        env = dict(os.environ)
        env.update(
            HOME=tmp,
            TMPDIR=tmp,
            TMP=tmp,
            TEMP=tmp,
            XDG_CACHE_HOME=tmp,
            CANGJIE_HOME=str(sdk),
            PATH=str(sdk / "bin") + ":" + env["PATH"],
            LD_LIBRARY_PATH=f"{sdk}/runtime/lib/linux_x86_64_cjnative:{sdk}/lib/linux_x86_64_cjnative",
        )

        def execute(*cmd, seconds=4):
            result = subprocess.run(
                cmd, check=False, cwd=cwd, env=env, timeout=seconds, capture_output=True, text=True
            )
            if result.returncode:
                raise RuntimeError(f"{cmd[0]} failed\n" + (result.stdout + result.stderr)[:2000])
            return result.stdout

        # Preserve source bodies. Only remove package/import headers and
        # unrelated functions with dependencies on the rest of the driver.
        def excerpt(key, start, end):
            code = files[key]
            begin = code.index(start)
            return code[begin : code.index(end, begin + len(start))]

        harness = (HERE / "native_probe.cj").read_text()
        imports, tests = harness.split("func emitFixture(", 1)
        emit = [
            "\n".join(
                line for line in files[k].splitlines() if not line.startswith(("package ", "import "))
            )
            for k in ["WasmBinary", "WasmRuntimeHelpers", "ChirToWasm"]
        ]
        source = "\n".join(
            [
                imports,
                *emit,
                excerpt("WasmP3Component", "let P3_ASYNC_MODULE:", "// Tries a component"),
                excerpt(
                    "BrowserCompiler",
                    "private func nextExportToken(",
                    "private func buildWasmJsExportRecord(",
                ),
                excerpt("WasmPluginHost", "private const MAX_JSON", "func ReadPluginFrame("),
                "func emitFixture(" + tests,
            ]
        )
        (cwd / "fixture.cj").write_text(source)
        for file in ("cjc_runtime_config", "cjselfhost_support"):
            execute("cc", "-c", root / f"runtime_shim/{file}.c", "-o", file + ".o")
        execute(
            cjc,
            "-Woff",
            "unused",
            "fixture.cj",
            "cjc_runtime_config.o",
            "cjselfhost_support.o",
            "--import-path",
            target,
            "-o",
            "fixture",
            *libs,
            seconds=12,
        )
        observed = execute(cwd / "fixture")
        if "match=match" not in observed or "hidden=-" not in observed:
            raise RuntimeError("scanner positive/negative controls failed: " + observed)
        result = json.loads(execute("node", HERE / "native_checks.cjs"))
        result.update(
            alias="readValue=readValue" in observed,
            ignore="helper=helper" in observed,
            fabs="fabs unsupported CHIR intrinsic" in observed,
            exp="exp unsupported CHIR expression" in observed,
            command="type accepted" in observed,
        )
        print(
            "[NATIVE] direct CHIR emission, lexer, standalone glue, WASI lengths, WIT signatures and P3 checker executed"
        )
        print("[NATIVE] reproduced " + ", ".join(k for k, v in result.items() if v))
        return result
