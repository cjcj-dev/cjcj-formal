#!/usr/bin/env python3
"""Z3 proofs, negative controls and defect probes for the cjcj-llvm Cangjie backend passes.

The proofs cover hand-written models of the C++ (cases.py), not the C++ itself. The anchor check
shows only that the modelled statements are still in the source. Probes marked [FIND] run the real
llc when one is available.

exit: 0 when every proof holds, every broken variant is refuted and every anchor is found.
A [FIND] does not change the exit code. Missing Z3 is a failure.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cases  # noqa: E402
import smt  # noqa: E402

LLVM = [os.environ.get("CJ_LLVM_SRC"), HERE.parents[2] / "wt_cjcj_llvm_009", HERE.parents[2] / "cjcj-llvm"]
LLC = [os.environ.get("CJ_LLC"), HERE.parents[2] / "build_wt_cjcj_llvm_009/bin/llc"]
SRC = "llvm/lib/CodeGen/"

NAMES_LL = """\
define void @plain() gc "cangjie" !dbg !4 {
  ret void
}
define void @"\\01xplain"() gc "cangjie" {
  ret void
}
define void @"\\01_verbatim"() gc "cangjie" !dbg !6 {
  ret void
}
!llvm.dbg.cu = !{!0}
!llvm.module.flags = !{!2, !3}
!0 = distinct !DICompileUnit(language: DW_LANG_C, file: !1, producer: "x", emissionKind: FullDebug)
!1 = !DIFile(filename: "a.cj", directory: "/d")
!2 = !{i32 2, !"Debug Info Version", i32 3}
!3 = !{i32 2, !"Cangjie_PACKAGE_ID", !"test"}
!4 = distinct !DISubprogram(name: "plain", file: !1, line: 1, type: !8, unit: !0, spFlags: DISPFlagDefinition)
!6 = distinct !DISubprogram(name: "verbatim", file: !1, line: 3, type: !8, unit: !0, spFlags: DISPFlagDefinition)
!8 = !DISubroutineType(types: !9)
!9 = !{null}
"""


def first(paths):
    return next((Path(p) for p in paths if p and Path(p).exists()), None)


class Run:
    def __init__(self, verbose):
        self.solver, self.verbose = smt.Solver(), verbose
        self.proofs = self.controls = self.failed = self.finds = 0

    def fail(self, name, why):
        self.failed += 1
        print("  [FAIL] %s: %s" % (name, why))

    def prove(self, name, claim, assume=()):
        verdict, model = self.solver.check(list(assume) + [smt.Not(claim)])
        if verdict != "unsat":
            return self.fail(name, "expected unsat, got %s %s" % (verdict, model))
        if assume:
            sane, _ = self.solver.check(list(assume))
            if sane != "sat":
                return self.fail(name, "assumptions are not satisfiable (%s)" % sane)
        self.proofs += 1
        print("  [PASS] " + name)

    def broken(self, name, claim, assume=()):
        verdict, model = self.solver.check(list(assume) + [smt.Not(claim)])
        if verdict != "sat":
            return self.fail(name, "control not caught, got %s" % verdict)
        self.controls += 1
        shown = ", ".join("%s=%s" % (k, v if isinstance(v, bool) else hex(v)) for k, v in sorted(model.items())[:6])
        print("  [PASS] control caught: %s%s" % (name, "  {%s}" % shown if self.verbose else ""))

    def find(self, text):
        self.finds += 1
        print("  [FIND] " + text)


def descriptors(asm):
    """Method descriptor fields by symbol: the .long values that follow each descriptor label."""
    out = {}
    for m in re.finditer(r"^(?:\.Lmethod_desc\.|___cj_method_desc\.)(\w+):\n((?:(?!^\S+desc\S*:).*\n){1,16})", asm, re.M):
        out[m[1]] = re.findall(r"^\s+\.long\s+(\S+)", m[2], re.M)[:7]
    return out


def probes(run, llc):
    if not llc:
        print("  [SKIP] no llc (set CJ_LLC); the findings in AUDIT.md were reproduced with one")
        return

    def asm(triple):
        r = subprocess.run([str(llc), "-mtriple=" + triple, "-", "-o", "-"], input=NAMES_LL, text=True,
                           capture_output=True, timeout=15)
        return r.stdout if r.returncode == 0 else ""
    elf, mach = asm("x86_64-unknown-linux-gnu"), asm("arm64-apple-darwin")
    e, m = descriptors(elf), descriptors(mach)
    if len(e.get("plain", [])) < 7 or len(e.get("_verbatim", [])) < 7 or len(m.get("_plain", [])) < 6:
        return run.fail("llc probe", "unexpected llc output")
    # Fields: stackmap, size, method, dir, file, dict, [EH on ELF is the seventh]; flags follow .org.
    flag = lambda name: int(re.search(r"\.org \.Lmethod_desc\.%s\+28, 0\n\s+\.long\s+(\d+)" % name, elf)[1])
    polls = lambda name: bool(re.search(r"^%s:.*?cj_return_pc\d+:.*?^\.Lfunc_end" % name, elf, re.M | re.S))
    if not (polls("plain") and flag("plain") & 1):
        return run.fail("llc probe", "baseline function lost its return poll or flag")
    if polls("_verbatim") and not flag("_verbatim") & 1:
        run.find("%sCJMetadata.cpp:621,742 ELF function named \"\\01...\" emits a return poll but its descriptor "
                 "flags are %d (plain: %d); CJFuncFlagReturnPoll is missing" % (SRC, flag("_verbatim"), flag("plain")))
    else:
        print("  [PASS] ELF verbatim-name return-poll flag no longer reproduces")
    if m["_verbatim"][2:5] == ["0", "0", "0"]:
        run.find("%sCJMetadata.cpp:497 Mach-O verbatim name loses its stack-trace strings (all zero)" % SRC)
    # xplain has no !dbg of its own. Directory strings can only come from the unrelated function @plain.
    own = subprocess.run([str(llc), "-mtriple=arm64-apple-darwin", "-", "-o", "-"], text=True, capture_output=True,
                         timeout=15, input=NAMES_LL.replace("@plain()", "@other()")).stdout
    if m["xplain"][2] != "0" and descriptors(own).get("xplain", ["0"] * 3)[2] == "0":
        run.find("%sCJMetadata.cpp:497 Mach-O \"\\01xplain\" is looked up as @plain and takes that function's "
                 "debug info and cj_stack_trace_omit" % SRC)


def anchors(run, root):
    if not root:
        print("  [SKIP] cjcj-llvm source not found (use --llvm)")
        return
    n = 0
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        path = root / a["file"]
        text = path.read_text(errors="replace") if path.exists() else ""
        for s in a["symbols"]:
            n += 1
            if s not in text:
                run.fail("anchor " + a["file"], repr(s))
    print("  %d anchors checked against %s" % (n, root))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--llvm", type=Path, help="cjcj-llvm checkout")
    ap.add_argument("--llc", type=Path, help="llc built from that checkout")
    ap.add_argument("-v", "--verbose", action="store_true", help="print counterexamples")
    o = ap.parse_args()
    start = time.time()
    try:
        run = Run(o.verbose)
    except RuntimeError as e:
        print("[FAIL] %s" % e)
        return 1
    print("backend: %s, %d ms per query" % (run.solver.name, smt.TIMEOUT_MS))
    for title, fn in cases.GROUPS:
        print(title)
        fn(run.prove, run.broken)
    print("Defect probes (real llc)")
    probes(run, o.llc or first(LLC))
    print("Source anchors")
    anchors(run, o.llvm or first(LLVM))
    print("%s: %d proofs, %d controls caught, %d findings, %d failures, %.1f s" % (
        "FAIL" if run.failed else "PASS", run.proofs, run.controls, run.finds, run.failed, time.time() - start))
    return 1 if run.failed else 0


if __name__ == "__main__":
    sys.exit(main())
