#!/usr/bin/env python3
"""Runs the shipped legacy-EH trampolines under V8 JSPI. Exit 0 iff the stale hostSP defect reproduces."""
import json
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
rt = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/root/cj_build/wt_009_rt")
source = (rt / "packages/rt_wasm/asm/wasm_eh_jspi.cj").read_text()
blocks = re.findall(r'globalAsm\(#"\n(.*?)"#', source, re.S)
legacy = next(b for b in blocks if "catch_all\n" in b and "try_table" not in b)
decls = [".globaltype __stack_pointer, i32"]
for name, sig in (("create", "(i32) -> (i32)"), ("suspend", "(i32, i32) -> (i32)"), ("resume", "(i32, i32) -> ()"),
                  ("resume_unwind", "(i32, i32) -> ()"), ("destroy", "(i32, i32) -> ()"),
                  ("destroy_unwind", "(i32, i32) -> ()")):
    decls.append(f".functype cjw_fiber_{name} {sig}")
with tempfile.TemporaryDirectory(dir=HERE) as tmp:
    out = pathlib.Path(tmp)
    (out / "eh.s").write_text("\n".join(decls) + "\n" + legacy)

    def sh(*cmd):
        return subprocess.run([str(c) for c in cmd], check=True, capture_output=True, text=True, timeout=60).stdout
    try:
        sh("llvm-mc", "-triple=wasm32-unknown-unknown", "-mattr=+exception-handling,+reference-types", "-filetype=obj",
           out / "eh.s", "-o", out / "eh.o")
        sh("clang", "--target=wasm32-unknown-unknown", "-O2", "-ffreestanding", "-c", HERE / "runtime.c", "-o", out / "rt.o")
        sh("wasm-ld", "--no-entry", "--export=__stack_pointer", out / "eh.o", out / "rt.o", "-o", out / "m.wasm")
        result = json.loads(sh("node", "--experimental-wasm-jspi", "--no-warnings", HERE / "drive.mjs", out / "m.wasm"))
    except subprocess.CalledProcessError as e:
        sys.exit(f"{e.cmd[0]} failed: {e.stderr[-1500:]}")
print(json.dumps(result))
good = result["resolved"]["restored"] and not result["resolved"]["inFreedSlab"]
sys.exit(0 if good and not result["rejected"]["restored"] and result["rejected"]["inFreedSlab"] else 1)
