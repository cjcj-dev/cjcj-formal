#!/usr/bin/env python3
"""AArch64 (AAPCS64/Darwin), Win64 and stack-grow checks for cjcj codegen.

Exit 0: every proof and check holds, every negative control is caught and every anchor exists.
A [FIND] describes the audited source and does not fail the run. Z3 comes from the system or from
./.deps (python3 -m pip install --target .deps z3-solver); without it the SMT part is SKIPPED and
only the exhaustive Python and Clang checks run.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".deps")]
LLVM_SHA = "f9cdabdf87147eb786b62c9c3b05a5f84d4fef0e"
RUNTIME_SHA = "4c46e5a72a0feeb2ba78f8acf5508f31752116ce"


class Report:
    def __init__(self):
        self.fails, self.finds, self.facts = [], [], {}
        self.checks = self.controls = self.skips = 0

    def check(self, name, ok, detail=""):
        self.checks += 1
        print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name, " -- " + detail if detail else ""))
        if not ok:
            self.fails.append(name)

    def control(self, name, caught, detail=""):
        self.controls += 1
        print("  [%s] control %s: %s %s" % ("PASS" if caught else "FAIL", "caught" if caught else "NOT caught", name, detail[:110]))
        if not caught:
            self.fails.append("control " + name)

    def fact(self, name, value):
        self.facts[name] = value

    def skip(self, why):
        self.skips += 1
        print("  [SKIP] " + why)

    def find(self, status, where, text):
        self.finds.append(where)
        print("  [FIND] (%s) %s\n         %s" % (status, where, text))


def classify(target, size, align, hfa, param, hfa_max=4, direct_max=16, win=(1, 2, 4, 8)):
    """Python transcription of ArenaCGCFunctionType.Classify -> register use of one aggregate."""
    if target == "win64":
        return ("gpr", 1) if size in win else ("mem",)
    if 1 <= hfa <= hfa_max:
        return ("simd", hfa)
    if target == "apple" and not param and size < 8:
        return ("gpr", 1)
    if size > direct_max:
        return ("mem",)
    return ("gpr", 2) if size > 8 else ("gpr", 1)


# ------------------------------------------------------------------ live Clang as an independent oracle
def clang(cc, triple, source, *flags, lang="c"):
    return subprocess.run([cc, "--target=" + triple, "-O2", "-w", "-x", lang, "-S", "-o", "-", *flags, "-"],
                          input=source, capture_output=True, text=True, timeout=60, check=True).stdout


def shapes():
    out = [("char", 1, k, k, 1, 0) for k in range(1, 25)] + [("int", 4, k, 4 * k, 4, 0) for k in range(1, 7)]
    out += [("float", 4, k, 4 * k, 4, k) for k in range(1, 7)] + [("double", 8, k, 8 * k, 8, k) for k in range(1, 7)]
    return out


def from_ir(ty):
    ty = ty.strip()
    if not ty or ty.startswith("ptr") or ty == "void":
        return ("mem",)
    m = re.match(r"\[(\d+) x (\w+)\]", ty)
    if m:
        return ("simd" if m[2] in ("float", "double") else "gpr", int(m[1]))
    if ty.startswith("%struct"):
        return ("struct",)
    if ty.split()[0] in ("float", "double"):
        return ("simd", 1)
    return ("gpr", (int(re.match(r"i(\d+)", ty)[1]) + 63) // 64)


def oracle(rep, cc):
    src, cases = "", shapes()
    for i, (ty, _, k, *_r) in enumerate(cases):
        src += "struct T%d{%s a[%d];};void p%d(struct T%d x){}struct T%d r%d(struct T%d*q){return *q;}\n" % (i, ty, k, i, i, i, i, i)
    for target, triple in (("aapcs", "aarch64-linux-gnu"), ("aapcs", "aarch64-linux-android24"), ("aapcs", "aarch64-linux-ohos"),
                           ("apple", "arm64-apple-macosx12"), ("apple", "arm64-apple-ios17.5-simulator"),
                           ("win64", "x86_64-w64-mingw32")):
        ir, bad, mutant = clang(cc, triple, src, "-emit-llvm"), [], 0
        for i, (_, _, _, size, align, hfa) in enumerate(cases):
            arg = from_ir(re.search(r"@p%d\(([^)]*)" % i, ir)[1])
            ret = from_ir(re.search(r"^define (?:dso_local |noundef )*(.*?) @r%d\(" % i, ir, re.M)[1])
            want_p, want_r = classify(target, size, align, hfa, True), classify(target, size, align, hfa, False)
            if arg != want_p or (ret != want_r and not (ret[0] == "struct" and want_r[0] == "simd")):
                bad.append((cases[i], arg, want_p, ret, want_r))
            mutant += classify(target, size, align, hfa, True, 5, 32, (1, 2, 3, 4, 8, 12)) != arg
        rep.check("Clang agrees on %d aggregates x param/return, %s" % (len(cases), triple), not bad, str(bad[:1]) if bad else "")
        rep.control("Clang rejects the mutated classifier, " + triple, mutant > 0, "%d mismatches" % mutant)
    win, arm, mac = "x86_64-w64-mingw32", "aarch64-linux-gnu", "arm64-apple-macosx12"
    asm = clang(cc, win, 'void x(void){__asm__ volatile("":::"xmm5","xmm6","xmm15");}')
    rep.check("Win64 callee saves XMM6 and XMM15 but not XMM5", "%xmm6" in asm and "%xmm15" in asm and "%xmm5" not in asm)
    asm = clang(cc, win, "int q(int,int,int,int,int);int c(void){return q(1,2,3,4,5)+1;}")
    rep.check("Win64 fifth argument is stored above the 32-byte home area", "$5, 32(%rsp)" in asm)
    big = "struct B{int a[5];};struct B r(void){struct B b={{0}};return b;}"
    rep.check("AArch64 >16B return is written through x8", all("[x8" in clang(cc, t, big) for t in (arm, mac)))
    var = 'int pf(const char*,...);int v(int x){return pf("",x)+1;}'
    rep.check("Darwin variadic argument goes to the stack, AAPCS64 to w1/x1",
              "[sp]" in clang(cc, mac, var) and re.search(r"mov\s+w1, w0", clang(cc, arm, var)) is not None)
    pack = "void t(int,int,int,int,int,int,int,int,char,char);int u(void){t(0,0,0,0,0,0,0,0,1,2);return 1;}"
    rep.check("Darwin packs sub-word stack arguments, AAPCS64 uses 8-byte slots",
              re.search(r"\[sp, #1\]|strh", clang(cc, mac, pack)) is not None and "[sp, #8]" in clang(cc, arm, pack))
    narrow = "int cs(short x){return x;}"
    for t in ("x86_64-apple-macosx12", "x86_64-linux-gnu"):
        relies = re.search(r"movl\s+%edi, %eax", clang(cc, t, narrow)) and "movsw" not in clang(cc, t, narrow)
        call = "declare i32 @cs(i16 %s)\ndefine i32 @g(i64 %%x) {\n%%t = trunc i64 %%x to i16\n%%r = call i32 @cs(i16 %s %%t)\nret i32 %%r\n}\n"
        plain, marked = (clang(cc, t, call % (a, a), lang="ir") for a in ("", "signext"))
        rep.check("a call without signext leaves the upper bits unextended, " + t, "movsw" not in plain and "movsw" in marked)
        rep.fact("clang_relies_" + t, bool(relies))
    rep.check("Win64 callee extends a narrow argument itself", "movsw" in clang(cc, win, narrow))
    s12 = clang(cc, "aarch64-w64-mingw32", "struct S{int a[3];};void f(struct S s){}", "-emit-llvm")
    rep.fact("winarm_is_aapcs", "[2 x i64]" in s12)
    zero = clang(cc, arm, "struct Z{float a;float z[0];};float f(struct Z s){return s.a;}", "-emit-llvm")
    rep.fact("clang_zero_member_not_hfa", "@f(i64" in zero)


# ------------------------------------------------------------------ platforms and emitted metadata
PLATFORMS = [("linux-x64", "LINUX", "GNU", 1), ("linux-arm64", "LINUX", "GNU", 1), ("windows-x64", "WINDOWS", "GNU", 1),
             ("darwin-x64", "DARWIN", "NONE", 0), ("darwin-arm64", "DARWIN", "NONE", 0), ("ios-arm64", "IOS", "NONE", 0),
             ("ios-simulator-arm64", "IOS", "SIM", 0), ("android-arm64", "LINUX", "ANDROID", 0),
             ("android-x64", "LINUX", "ANDROID", 0), ("ohos-arm64", "LINUX", "OHOS", 0), ("ohos-x64", "LINUX", "OHOS", 0)]


def platforms(rep):
    def emit(os_, env, off_env=("OHOS", "ANDROID")):
        return 0 if os_ in ("DARWIN", "IOS") or env in off_env else 1

    bad = []
    for name, os_, env, want in PLATFORMS:
        emitted = emit(os_, env)
        runtime = 1 if os_ not in ("DARWIN", "IOS") and env not in ("OHOS", "ANDROID") else 0
        if not emitted == runtime == want:
            bad.append((name, emitted, runtime, want))
    rep.check("stackGrowConfig on 11 platforms: Linux/Windows 1, Darwin/iOS/Android/OHOS 0", not bad, str(bad) if bad else "")
    rep.control("Android and OHOS treated as plain Linux", any(emit(o, e, ()) != w for _, o, e, w in PLATFORMS))


def git_show(repo, sha, path):
    p = subprocess.run(["git", "-C", repo, "show", sha + ":" + path], capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


def read_repo_file(repo, sha, path):
    disk = os.path.join(repo, path)
    if os.path.isfile(disk):
        return open(disk, encoding="utf-8", errors="replace").read()
    return git_show(repo, sha, path)


def sources(rep, llvm, runtime):
    mn = read_repo_file(runtime, RUNTIME_SHA, "packages/rt_api/src/rt_mn.cj")
    if mn is None:
        rep.skip("runtime source %s not available in %s" % (RUNTIME_SHA[:8], runtime))
    else:
        want = ('@When[os == "macOS" || os == "iOS" || env == "ohos" || env == "android"]\nconst RT_DEFAULT_STACK_GROW: Bool = false',
                '@When[os != "macOS" && os != "iOS" && env != "ohos" && env != "android"]\nconst RT_DEFAULT_STACK_GROW: Bool = true')
        rep.check("runtime RT_DEFAULT_STACK_GROW gates at " + RUNTIME_SHA[:8], all(w in mn for w in want))
    meta = read_repo_file(llvm, LLVM_SHA, "llvm/lib/CodeGen/CJMetadata.cpp")
    mofi = read_repo_file(llvm, LLVM_SHA, "llvm/lib/MC/MCObjectFileInfo.cpp")
    if meta is None or mofi is None:
        rep.skip("cjcj-llvm source %s not available in %s" % (LLVM_SHA[:8], llvm))
        return
    body = meta[meta.index("::emitGCFlags()"):meta.index("::emitReflectInfo()")]
    rep.check("LLVM emits stackGrowConfig as byte 3 and defaults it to on",
              '"cj-stack-grow", cl::init(true)' in meta and "OS.emitIntValue(EnableStackGrow ? 1 : 0, 1);\n  OS.emitIntValue(0x53424A43, 4);" in body)
    rep.check("gcflags section: Mach-O no-dead-strip, ELF retain, COFF read-only non-COMDAT",
              '"__DATA_CONST", "__cjgcflags", MachO::S_ATTR_NO_DEAD_STRIP' in mofi and
              '"cjmeta_gcflags", ELF::SHT_PROGBITS, ELF::SHF_ALLOC | ELF::SHF_GNU_RETAIN' in mofi and
              'CJCOFF(".cjgcflg$m", false,' in mofi)
    names = [s.split("$")[0] for s in re.findall(r'CJCOFF\("([^"]+)"', mofi)]
    long = lambda ns: [s for s in ns if len(s) > 8]
    rep.check("%d COFF metadata names fit the 8-byte PE section field and stay distinct" % len(names),
              bool(names) and not long(names) and len(set(names)) == len(names), str(long(names)) if long(names) else "")
    rep.control("COFF name longer than 8 bytes", bool(long([".cjgcflags"])))


def anchors(rep, root):
    data, missing, seen = json.load(open(os.path.join(HERE, "anchors.json"))), [], 0
    for a in data["anchors"]:
        path = os.path.join(root, a["file"])
        text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        for s in a["symbols"]:
            seen += 1
            if a["repo"] != "cjcj" or s not in text:
                missing.append((a["file"], s))
    rep.check("%d anchor symbols exist in %s" % (seen, root), not missing, str(missing[:2]) if missing else "")


def findings(rep, root):
    path = "packages/codegen/src/ArenaCGCFunctionType.cj"
    lines = open(os.path.join(root, path), encoding="utf-8").read().split("\n")
    def at(text):
        hit = next((i for i, l in enumerate(lines) if text in l), None)
        return "%s:%d" % (path, 1 + hit) if hit is not None else None
    f = rep.facts
    if f.get("clang_relies_x86_64-apple-macosx12") and f.get("clang_relies_x86_64-linux-gnu") and f.get("sysv_narrow_ext", True):
        loc = at("if (sysV || windows) {")
        if loc:
            rep.find("confirmed rule mismatch", loc,
                     "x86-64 SysV (Darwin, Linux, Android, OHOS) marks only Bool; Clang marks Int8/16 and UInt8/16 signext/zeroext and its\n"
                     "         callees read %edi unextended, so a C callee can see garbage upper bits. Win64 needs no such marking.")
    if f.get("winarm_is_aapcs"):
        loc = at("sysV = !windows")
        if loc:
            rep.find("latent, target not in the 11 platforms", loc,
                     "aarch64 + WINDOWS falls through to sysV (byval, i64/i32 split); Clang uses the AAPCS64 shape. ParseTargetTriple accepts it.")
    if f.get("clang_zero_member_not_hfa") and f.get("zero_member_hfa", True):
        loc = at("if (size == 0) { continue }")
        if loc:
            rep.find("unconfirmed, needs a zero-length VArray in a @C struct", loc,
                     "a zero-size member is skipped, so {Float32, [0 x Float32]} is an HFA (s0); Clang passes it in x0.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated")
    ap.add_argument("--llvm", default="/root/cj_build/wt_cjcj_llvm_009")
    ap.add_argument("--rt", "--runtime", dest="runtime", default="/root/cj_build/cjcj-runtime")
    opt, rep, start = ap.parse_args(), Report(), time.time()
    print("== Z3 proofs")
    try:
        import z3
        print("  z3 " + z3.get_version_string())
    except ImportError:
        z3 = None
        rep.skip("z3 not installed: NO SMT PROOF RAN")
    if z3:
        import smt_abi_proofs
        smt_abi_proofs.run(rep)
    print("== Clang oracle")
    cc = shutil.which("clang-18") or shutil.which("clang")
    if cc:
        oracle(rep, cc)
    else:
        rep.skip("clang not found")
    print("== Platforms and metadata")
    platforms(rep)
    sources(rep, opt.llvm, opt.runtime)
    print("== Anchors")
    anchors(rep, opt.cjcj)
    print("== Findings")
    findings(rep, opt.cjcj)
    print("== %d checks, %d controls, %d skipped, %d findings, %d failures, %.1fs" %
          (rep.checks, rep.controls, rep.skips, len(rep.finds), len(rep.fails), time.time() - start))
    return 1 if rep.fails else 0


if __name__ == "__main__":
    sys.exit(main())
