#!/usr/bin/env python3
"""Wave 32D: alignment and pointer-width invariant for llvm_passes/ and codegen.

  A. Z3 proofs of the alignment rule on wasm32 and x86_64 DataLayouts, plus
     concrete counterexamples for hardcoded Align(8).
  B. Static audit of every hard 8-byte alignment in llvm_passes/lib/, with
     justifications whose premises are re-checked in the source on every run.
  C. Negative controls: each mutant must be killed by the checker it targets.

usage: run.py [--strict] [--inventory]
  default   exit 1 on a failed proof, surviving mutant, drift or NEW finding;
            findings listed in KNOWN_OPEN are printed but tolerated
  --strict  additionally exit 1 while any finding, known or not, is open
env: CJCJ_ROOT (default /root/cj_build/wt_010_int_cjcj). Read-only on the repo.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
import z3

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_int_cjcj"))
LIB = ROOT / "llvm_passes" / "lib"
CODEGEN = ROOT / "packages" / "codegen" / "src"
TIMEOUT_MS = 5000
failures = []


def report(ok, name, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    if not ok:
        failures.append(name)
    return ok


# --------------------------------------------------------------- DataLayouts
class Layout:
    """The part of an LLVM DataLayout that matters here (i64:64 on both)."""

    def __init__(self, name, ptr, bits):
        self.name, self.ptr, self.bits = name, ptr, bits
        # {ptr, i32, i32}: 12B align 4 on wasm32, 16B align 8 on x86_64.
        self.string = self.struct([("raw", ptr, ptr), ("start", 4, 4), ("len", 4, 4)])
        # packages/chir/src/ArenaMethodIndex.cj: owner, name, isStatic, arity, params
        self.key = self.struct([("owner", 4, 4),
                                ("name", self.string["size"], self.string["align"]),
                                ("isStatic", 1, 1), ("arity", 8, 8), ("params", 8, 8)])

    @staticmethod
    def struct(fields):
        off, align, offs = 0, 1, {}
        for name, size, al in fields:
            off = (off + al - 1) // al * al
            offs[name] = off
            off += size
            align = max(align, al)
        return {"size": (off + align - 1) // align * align, "align": align, "off": offs}


W32, X64 = Layout("wasm32", 4, 32), Layout("x86_64", 8, 64)
LAYOUTS = (W32, X64)


# ------------------------------------------------------------------ Z3 core
def common(a, off):
    """llvm::commonAlignment / MinAlign: lowest set bit of (A | Offset)."""
    x = a | off
    return x & -x


def pow2(a):
    return z3.And(a != 0, a & (a - 1) == 0)


def aligned(x, a):
    return x & (a - 1) == 0


def solve(*cs):
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    s.add(*cs)
    r = s.check()
    return str(r), (s.model() if r == z3.sat else None)


def prove(name, *negated):
    r, m = solve(*negated)
    return report(r == "unsat", name, "UNSAT (proved)" if r == "unsat" else f"{r} {m}")


HEADER = 8          # RuntimeLayout.ObjectHeaderSize on every target
OBJ_ALIGN = 8       # heap objects start 8-aligned
ARR_HEAD = HEADER + 8


def vars_for(L):
    return z3.BitVecs("base off n", L.bits)


# Emission rules. Each returns (base alignment, constraints on off, claimed align).
def r_field_copy(L, off, n):
    """memcpy/memmove of a ref-containing aggregate at a DataLayout offset."""
    return OBJ_ALIGN, [aligned(off, z3.BitVecVal(L.ptr, L.bits))], common(z3.BitVecVal(OBJ_ALIGN, L.bits), off)


def r_barrier_split(L, off, n):
    return L.ptr, [], common(z3.BitVecVal(L.ptr, L.bits), off)


def r_ref_slot(L, off, n):
    """load/store of one reference slot: ABI pointer alignment."""
    return OBJ_ALIGN, [off == HEADER + n * L.ptr], z3.BitVecVal(L.ptr, L.bits)


def r_payload(L, off, n):
    """memset/memcpy at the payload: commonAlignment(Align(8), HeaderSize)."""
    return OBJ_ALIGN, [off == HEADER], common(z3.BitVecVal(8, L.bits), z3.BitVecVal(HEADER, L.bits))


def r_pea_memset(L, off, n):
    return OBJ_ALIGN, [off == HEADER + n], common(z3.BitVecVal(OBJ_ALIGN, L.bits), off)


def r_stack_memset(L, off, n):
    """memset of a whole struct alloca using AI->getAlign()."""
    return L.string["align"], [off == 0], z3.BitVecVal(L.string["align"], L.bits)


def r_string_elem(L, off, n):
    """memmove starting at element n of Array<String>."""
    return OBJ_ALIGN, [off == ARR_HEAD + n * L.string["size"]], common(z3.BitVecVal(OBJ_ALIGN, L.bits), off)


def r_key_name(L, off, n):
    """ArenaMethodKey.name inside an ABI-aligned ArenaMethodKey."""
    a = z3.BitVecVal(L.key["align"], L.bits)
    return L.key["align"], [off == L.key["off"]["name"]], common(a, off)


RULES = {
    "memcpy  aggregate field": r_field_copy, "memmove Array<String> range": r_string_elem,
    "memcpy  ArenaMethodKey.name": r_key_name, "memcpy  CJBarrierSplit chunk": r_barrier_split,
    "memset  generic payload": r_payload, "memset  PEA pending run": r_pea_memset,
    "memset  stack struct": r_stack_memset, "load/store reference slot": r_ref_slot,
}


def violation(L, rule):
    """Constraints describing a run in which the claimed alignment is false."""
    base, off, n = vars_for(L)
    ba, cs, claim = rule(L, off, n)
    ba = z3.BitVecVal(ba, L.bits)
    lim = [z3.ULT(base, 1 << 20), z3.UGE(base, 1024), z3.ULT(off, 1 << 16), z3.ULT(n, 1 << 10)]
    bad = z3.Or(z3.UGT(claim, common(ba, off)), z3.Not(aligned(base + off, claim)))
    return [*lim, aligned(base, ba), *cs, bad], (base, off, n, claim)


def counterexample(L, rule):
    """SAT model re-validated with plain integer arithmetic, or None."""
    cs, (base, off, n, claim) = violation(L, rule)
    # Ask for a really misaligned address, not merely an over-claimed bound.
    # Align(0) does not exist: without pow2, Z3 may answer off=0, claim=0, which the replay rejects.
    r, m = solve(*cs, pow2(claim), z3.Not(aligned(base + off, claim)))
    if r != "sat":
        return None
    b, o, a = (m.eval(v, model_completion=True).as_long() for v in (base, off, claim))
    if a == 0 or (b + o) % a == 0:
        return None
    return f"base={b:#x} off=+{o} addr={b + o:#x} claims Align({a}), addr%{a}={(b + o) % a}"


def hard8(rule):
    def f(L, off, n):
        ba, cs, _ = rule(L, off, n)
        return ba, cs, z3.BitVecVal(8, L.bits)
    return f


def run_proofs():
    print("== A. Z3 dual-DataLayout proofs ==")
    report((W32.string["size"], W32.string["align"], W32.key["size"], W32.key["off"]["name"]) == (12, 4, 40, 4),
           "wasm32 layout", f"String={W32.string['size']}B a{W32.string['align']}, "
           f"ArenaMethodKey={W32.key['size']}B a{W32.key['align']} {W32.key['off']}")
    report((X64.string["size"], X64.string["align"], X64.key["off"]["name"]) == (16, 8, 8),
           "x86_64 layout", f"String={X64.string['size']}B a{X64.string['align']}, "
           f"ArenaMethodKey={X64.key['size']}B a{X64.key['align']} {X64.key['off']}")
    for L in LAYOUTS:
        base, off, ba, op = z3.BitVecs("base off ba op", L.bits)
        prove(f"{L.name} T1 op <= commonAlignment(BA,off) is sufficient (all BA, off, base)",
              pow2(ba), pow2(op), aligned(base, ba), z3.ULE(op, common(ba, off)),
              z3.Not(aligned(base + off, op)))
        # Two legal bases, 0 and BA, cannot both satisfy a larger claim.
        prove(f"{L.name} T2 op <= commonAlignment(BA,off) is necessary",
              pow2(ba), pow2(op), z3.UGT(op, common(ba, off)), aligned(off, op), aligned(ba + off, op))
        for name, rule in RULES.items():
            prove(f"{L.name} T3 {name}", *violation(L, rule)[0])
        # Reference slots: DataLayout stride keeps slot n inside an n+1 slot object.
        n, cnt = z3.BitVecs("n cnt", L.bits)
        prove(f"{L.name} T4 pointer slot n*ptrSize stays in bounds",
              z3.ULT(cnt, 1 << 16), z3.ULT(n, cnt), z3.UGT(n * L.ptr + L.ptr, cnt * L.ptr))
    print("-- hardcoded Align(8) --")
    for name in ("memcpy  ArenaMethodKey.name", "memcpy  aggregate field", "memmove Array<String> range"):
        cex = counterexample(W32, hard8(RULES[name]))
        report(cex is not None, f"wasm32 SAT counterexample, {name}", cex or "none found")
        prove(f"x86_64 same Align(8) is sound, {name}", *violation(X64, hard8(RULES[name]))[0])


# --------------------------------------------------------------- C++ scanner
LEX = re.compile(r'R"(\w*)\(.*?\)\1"|//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])\'', re.S)
CONTROL = {"if", "for", "while", "switch", "catch", "return", "sizeof", "do", "else"}
CALLS = re.compile(r"\b(CreateMemCpy|CreateMemMove|CreateMemSet|setAlignment|CreateAlignedLoad|CreateAlignedStore)\s*\(")


def strip(text):
    return LEX.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), text)


def close(text, i):
    """Index just past the bracket group opening at text[i]."""
    depth = 0
    for m in re.compile(r"[()\[\]{}]").finditer(text, i):
        depth += 1 if m.group() in "([{" else -1
        if depth == 0:
            return m.end()
    return len(text)


class Source:
    def __init__(self, rel, raw):
        self.rel, self.raw, self.text = rel, raw, strip(raw)
        self.funcs, self._flat, self._hits = [], {}, {}
        stack, last = [], 0
        for m in re.finditer(r"[{};]", self.text):
            if m.group() == "{":
                stack.append((self.func_name(self.text[last:m.start()]), last, m.start()))
            elif m.group() == "}" and stack:
                name, start, _ = stack.pop()
                if name:
                    self.funcs.append((name, start, m.end()))
            last = m.end()

    @staticmethod
    def func_name(head):
        if head.count("(") != head.count(")") or re.search(r"\[[^\]]*\]\s*\(", head):
            return None
        m = re.search(r"([\w:~]+)\s*\(", head)
        if not m or "=" in head[:m.start()]:
            return None
        name = m.group(1).split("::")[-1]
        return None if name in CONTROL else name

    def func_at(self, pos):
        c = [(e - s, n, s, e) for n, s, e in self.funcs if s <= pos < e]
        return min(c)[1:] if c else ("<unknown>", 0, 0)

    def body(self, name):
        return "\n".join(self.text[s:e] for n, s, e in self.funcs if n == name)

    def flat(self, name):
        if name not in self._flat:
            self._flat[name] = squash(self.body(name))
        return self._flat[name]

    def hits(self, pattern):
        """Matches of a pattern, cached: mutants re-audit mostly unchanged files."""
        if pattern not in self._hits:
            self._hits[pattern] = list(re.finditer(pattern, self.text))
        return self._hits[pattern]

    def line(self, pos):
        return self.text.count("\n", 0, pos) + 1


def load_sources():
    if not LIB.is_dir():
        sys.exit(f"[FAIL] {LIB} is missing; set CJCJ_ROOT")
    return {p.relative_to(LIB).as_posix(): Source(p.relative_to(LIB).as_posix(), p.read_text(errors="replace"))
            for p in sorted(LIB.rglob("*.cpp"))}


def eight_names():
    names = {"8"}
    files = [*LIB.rglob("*.cpp"), *(ROOT / "llvm_passes" / "include").rglob("*.h")]
    for p in files:
        names |= set(re.findall(r"\bconst(?:expr)?\s+[\w:]+\s+(\w+)\s*=\s*8U?L{0,2}\s*;", p.read_text(errors="replace")))
    return names


# ------------------------------------------------- justifications (no line numbers)
def squash(s):
    return re.sub(r"\s+", "", s)


def has(srcs, rel, func, *needles):
    body = srcs[rel].flat(func) if rel in srcs else ""
    return bool(body) and all(squash(n) in body for n in needles)


RT, PEA = "CJRuntimeLowering.cpp", "Transforms/IPO/CJPartialEscapeAnalysis.cpp"
SPEC, LIVE = "Transforms/Scalar/CJSpecificOpt.cpp", "CJGCLiveAnalysis.cpp"
SUPPORT = "CJSupport.cpp"
GEN, BOPT = "Transforms/Scalar/CJGenericIntrinsicOpt.cpp", "CJBarrierOpt.cpp"
SPLIT, ROOTS, SCAL = "CJBarrierSplit.cpp", "CJWasmRoots.cpp", "CJScalarizeGCPtrVectors.cpp"


def only_caller(srcs, rel, callee, allowed):
    s = srcs[rel]
    users = {s.func_at(m.start())[0] for m in s.hits(rf"\b{callee}\s*\(")} - {callee}
    return bool(users) and users <= set(allowed)


def leaf_guard(srcs):
    """The runtime leaf expansions only run for 64-bit x86_64/AArch64."""
    root = "inlineCangjieRuntimeLeaves"
    if not has(srcs, RT, root, "getPointerSizeInBits(0) != 64", "return false"):
        return False
    # Every caller chain of the helpers must end at the guarded function.
    s, seen, todo = srcs[RT], {root}, ["typeInfoPtrLoad", "storeSyncField", "replaceCangjieLeafCall"]
    while todo:
        callee = todo.pop()
        if callee in seen:
            continue
        seen.add(callee)
        users = {s.func_at(m.start())[0] for m in s.hits(rf"\b{callee}\s*\(")} - {callee}
        if not users or "<unknown>" in users:
            return False
        todo += users
    return True


def tigot_self_aligned(srcs):
    return has(srcs, SPEC, "getOrCreateTIGOTCell", "new GlobalVariable", "Cell->setAlignment(Align(8))")


# (file, function) -> (verdict, reason, premise)
JUSTIFIED = {
    (RT, "typeInfoPtrLoad"): ("GUARDED64", "leaf expansion, 64-bit x86_64/AArch64 only", leaf_guard),
    (RT, "replaceCangjieLeafCall"): ("GUARDED64", "leaf expansion, 64-bit x86_64/AArch64 only", leaf_guard),
    (SUPPORT, "getBarrierCopyAlign"): ("GUARDED64", "8-byte reference targets only; others use what the pointer proves",
        lambda s: has(s, SUPPORT, "getBarrierCopyAlign", "if (!Triple(M.getTargetTriple()).isWasm() && DL.getPointerSize(1) >= 8)", "getKnownAlignment(Ptr, DL, CxtI)")),
    (RT, "replaceWithAlloca"): ("OWN", "raises the alignment of an alloca created here",
        lambda s: has(s, RT, "replaceWithAlloca", "AI = IRB.CreateAlloca(AllocaTy);", "AI->setAlignment(std::max(AI->getAlign(), Align(ObjectHeadSize)));",
                      "commonAlignment(AI->getAlign(), HeaderSize)")),
}
def tigot_guard(srcs):
    """The TIGOT cache, sole user of the 8-byte slot helpers, needs 64-bit pointers."""
    return (has(srcs, SPEC, "cacheConstantTypeInfoCalls", "DL.getPointerSize() != 8 ||", "TT.isWasm()) return false;")
            and only_caller(srcs, SPEC, "extractConstArgPtrAtOffset", ["cacheConstantTypeInfoCalls"]))


WIDTH_JUSTIFIED = {(SPEC, f): tigot_guard for f in ("extractConstArgPtrAtOffset", "cacheConstantTypeInfoCalls")}
# Defects present in the audited tree when the suite was written.
# createStoreOrMems was open here until v0.0.10 routed it through getBarrierCopyAlign.
KNOWN_OPEN = {}


def audit(src, srcs, eights):
    """Classify every hard 8-byte alignment token in one file."""
    alt = "|".join(sorted(map(re.escape, eights)))
    pat = rf"\b(?:Maybe)?Align\s*(?:\w+\s*)?[({{]\s*(?:{alt})\s*[)}}]"
    ternary = r"\bAlign\s*\([^;]*?:\s*8\s*\)"
    out = []
    toks = {m.start(): m for p in (pat, ternary) for m in src.hits(p)}
    for pos, m in sorted(toks.items()):
        func, fs, fe = src.func_at(pos)
        body = src.text[fs:fe]
        before = src.text[max(0, pos - 200):pos]
        verdict, why = "FINDING", "hardcoded 8 with no recognised justification"
        recv = re.search(r"(\w+)\s*->\s*setAlignment\s*\(\s*$", before)
        rule = JUSTIFIED.get((src.rel, func))
        if re.search(r"commonAlignment\s*\(\s*$", before):
            verdict, why = "REDUCED", "commonAlignment(8, offset) from an 8-aligned object start"
        elif re.search(r"Align\s+(\w+)\s*=\s*std::max\s*\(\s*$", before) and "AllocaInst(" in body:
            verdict, why = "OWN", "raises the alignment of an alloca created here"
        elif recv and re.search(rf"\b{recv[1]}\s*=\s*[^;{{}}]*?(CreateAlloca|new\s+GlobalVariable|dyn_cast<AllocaInst>)", body):
            verdict, why = "OWN", "sets the alignment of storage it owns"
        elif recv and re.search(rf"\b{recv[1]}\s*=\s*\w+\.Create(Load\(PtrTy,\s*Cell\b|Store\(CI,\s*Cell\b)", body):
            if tigot_self_aligned(srcs) and "getOrCreateTIGOTCell(" in body:
                verdict, why = "OWN", "accesses the TIGOT cell global, itself aligned to 8"
        elif "?" in m.group():
            widths = {"getInt8Ty": 1, "getInt32Ty": 4, "getInt64Ty": 8}
            calls = re.findall(rf"\b{func}\(B, Base, (\d+), B\.(\w+)\(\)", src.text)
            if calls and all(int(o) % widths[t] == 0 for o, t in calls) and leaf_guard(srcs):
                verdict, why = "GUARDED64", f"{len(calls)} fixed offsets, each a multiple of the access width"
        elif rule and rule[2](srcs):
            verdict, why = rule[0], rule[1]
        out.append((verdict, src.rel, func, src.line(pos), why))
    return out


WIDTH = r"\b(?:\w*(?:Ptr|Pointer)(?:Size|Bytes|Align))\s*=\s*8U?L*\s*;"
DERIVED = re.compile(r"commonAlignment|getAlign\b|getParamAlign|TypeAlign|ABIAlign|getPointerSize|KnownAlignment|"
                     r"getBarrierCopyAlign|getRefSlotAlign|getFieldAlign|getPayloadAlign|MaybeAlign\(0\)")


def inventory(src):
    """Every transfer/alignment call, with how its alignment is obtained."""
    for m in CALLS.finditer(src.text):
        args = src.text[m.end():close(src.text, m.end() - 1) - 1]
        func, fs, fe = src.func_at(m.start())
        ids = [i for i in re.findall(r"\b[A-Z]\w*", args) if "Align" in i or i == "Required"]
        defs = " ".join(re.findall(rf"\b(?:{'|'.join(ids)})\s*[=(][^;]*;", src.text[fs:fe])) if ids else ""
        lit = re.findall(r"\bAlign\(\s*(\d+)\s*\)", args)
        how = f"literal {'/'.join(lit)}" if lit else "derived" if DERIVED.search(args) or DERIVED.search(defs) else "unresolved"
        yield m.group(1), src.rel, func, src.line(m.start()), how


CG_BAD = re.compile(r"\b(?:LLVMSetAlignment|LLVMBuildMem\w+|CreateMemSet|CreateMemCpy|CreateMemMove)\s*\([^\n]*\b8u32\b")


def audit_codegen(name, text):
    text = strip(text)
    return [(name, text.count("\n", 0, m.start()) + 1) for m in CG_BAD.finditer(text)]


# Source expression each Z3 rule models: if it changes, the model is stale.
BINDINGS = [
    ("memcpy  CJBarrierSplit chunk", SPLIT, "createMemoryByOffset", "commonAlignment(DL.getPointerABIAlignment(1), BeginPos)"),
    ("memset  generic payload", RT, None, "Align PayloadAlign = commonAlignment(AI->getAlign(), HeaderSize);"),
    ("memset  generic payload", GEN, None, "Align PayloadAlign = commonAlignment(Align(8), HeadSize);"),
    ("memset  PEA pending run", PEA, None, "commonAlignment(BaseAlign, PayloadStart + First)"),
    ("memset  PEA pending run", PEA, None, "commonAlignment(ObjAlign, PayloadStart + First)"),
    ("memset  stack struct", ROOTS, None, "B.CreateMemSet(Start, B.getInt8(0), Bytes, AI->getAlign())"),
    ("load/store reference slot", BOPT, "createStoreOrMems", "ABIAlign(Val->getType())"),
    ("memcpy  aggregate field", SUPPORT, "getBarrierCopyAlign", "return commonAlignment(AI->getAlign(),"),
    ("memcpy  aggregate field", SCAL, None, "commonAlignment(From.getAlign(), Offset)"),
]


# ---------------------------------------------------------- negative controls
def _bv(L, v):
    return z3.BitVecVal(v, L.bits)


def _claim(rule, f):
    def g(L, off, n):
        ba, cs, _ = rule(L, off, n)
        return ba, cs, f(L, ba, off, n)
    return g


def m_header4(L, off, n):
    return OBJ_ALIGN, [off == L.ptr], _bv(L, 8)


Z3_MUTANTS = [
    ("Align(8) on memcpy ArenaMethodKey.name", hard8(r_key_name)),
    ("Align(8) on memcpy of aggregate field", hard8(r_field_copy)),
    ("Align(8) on memmove Array<String> range", hard8(r_string_elem)),
    ("Align(8) on memcpy barrier-split chunk", hard8(r_barrier_split)),
    ("Align(8) on memset of stack struct", hard8(r_stack_memset)),
    ("Align(8) on memset of PEA pending run", hard8(r_pea_memset)),
    ("Align(8) on load/store reference slot (ptrAlign=8)", hard8(r_ref_slot)),
    ("offset reduction dropped, aggregate memcpy", _claim(r_field_copy, lambda L, ba, off, n: _bv(L, ba))),
    ("offset reduction dropped, PEA memset", _claim(r_pea_memset, lambda L, ba, off, n: _bv(L, ba))),
    ("offset reduction dropped, barrier split", _claim(r_barrier_split, lambda L, ba, off, n: _bv(L, ba))),
    ("base ignored, claim = lowbit(offset)", _claim(r_barrier_split, lambda L, ba, off, n: off & -off)),
    ("base over-assumed as 16", _claim(r_field_copy, lambda L, ba, off, n: common(_bv(L, 16), off))),
    ("chunk end used instead of begin", _claim(r_barrier_split, lambda L, ba, off, n: common(_bv(L, ba), off + n))),
    ("header is one pointer (+4) but claim stays 8", m_header4),
    ("String stride assumed 16 (x86_64) for memmove", _claim(r_string_elem, lambda L, ba, off, n: common(_bv(L, ba), ARR_HEAD + n * 16))),
    ("ArenaMethodKey.name offset taken from x86_64 (+8)", _claim(r_key_name, lambda L, ba, off, n: common(_bv(L, ba), _bv(L, X64.key["off"]["name"])))),
]


def width_mutants():
    """ptrSize=8 on wasm32: sizes and strides that leave the object."""
    n, cnt = z3.BitVecs("n cnt", 32)
    lim = [z3.ULT(cnt, 1 << 10), z3.ULT(n, cnt)]
    yield "ptrSize=8 stride for reference slots", [*lim, z3.UGT(n * 8 + 8, cnt * W32.ptr)]
    yield "String copied as 16 bytes", [*lim, z3.UGT(n * W32.string["size"] + X64.string["size"], cnt * W32.string["size"])]
    yield "ArenaMethodKey zeroed as 48 bytes", [*lim, z3.UGT(n * W32.key["size"] + X64.key["size"], cnt * W32.key["size"])]


CG_MEM = "IRBuilderMemory.cj"
SRC_MUTANTS = [
    ("split memcpy -> Align(8)", SPLIT, "commonAlignment(DL.getPointerABIAlignment(1), BeginPos)", "Align(8)"),
    ("split memcpy -> Align{8}", SPLIT, "commonAlignment(DL.getPointerABIAlignment(1), BeginPos)", "Align{8}"),
    ("split memcpy -> MaybeAlign(8)", SPLIT, "commonAlignment(DL.getPointerABIAlignment(1), BeginPos)", "*MaybeAlign(8)"),
    ("payload memset loses reduction", RT, "commonAlignment(AI->getAlign(), HeaderSize)", "Align(8)"),
    ("generic memcpy loses reduction", GEN, "commonAlignment(Align(8), HeadSize)", "Align(8)"),
    ("root memset -> Align(8)", ROOTS, "Bytes, AI->getAlign()", "Bytes, Align(8)"),
    ("scalarized load/store -> Align(8)", SCAL, "commonAlignment(From.getAlign(), Offset)", "Align(8)"),
    ("PEA memset -> Align(8)", PEA, "commonAlignment(BaseAlign, Cur)", "Align(8)"),
    ("PEA memset -> named constant 8", PEA, "commonAlignment(ObjAlign, PayloadStart + First)", "Align(alignEight)"),
    ("barrier copy 64-bit guard removed", SUPPORT, "!Triple(M.getTargetTriple()).isWasm() && DL.getPointerSize(1) >= 8", "true"),
    ("barrier copy call site hardcoded", BOPT, "getBarrierCopyAlign(Dst, CI)", "Align(8)"),
    ("64-bit leaf guard removed", RT, "getPointerSizeInBits(0) != 64", "getPointerSizeInBits(0) == 0"),
    ("leaf helper called outside the guarded chain", RT, "static bool inlineCangjieRuntimeLeaves(Module &M) {", "static void stray(IRBuilder<> &B, Value *T) { typeInfoPtrLoad(B, T, 4); }\nstatic bool inlineCangjieRuntimeLeaves(Module &M) {"),
    ("sync i64 field moved to +44", RT, "storeSyncField(B, Base, 48,", "storeSyncField(B, Base, 44,"),
    ("TIGOT cell no longer 8-aligned", SPEC, "Cell->setAlignment(Align(8))", "Cell->setAlignment(Align(4))"),
    ("stack root memset -> Align(8)", LIVE, "IRB.CreateMemSet(Int8Ptr, IRB.getInt8(0), Size, AI->getAlign())", "IRB.CreateMemSet(Int8Ptr, IRB.getInt8(0), Size, Align(8))"),
    ("TIGOT 64-bit guard removed", SPEC, "if (DL.getPointerSize() != 8 || DL.getAllocaAddrSpace() != 0 ||", "if (DL.getAllocaAddrSpace() != 0 ||"),
    ("PtrSize hardcoded to 8", PEA, "const uint64_t PtrSize = DL.getPointerSize(1);", "const uint64_t PtrSize = 8;"),
    ("codegen memcpy -> 8u32", CG_MEM, "dest, GetAddressAlignment(dest)", "dest, 8u32"),
    ("codegen load/store -> 8u32", CG_MEM, "LLVMSetAlignment(instruction, GetAddressAlignment(address))", "LLVMSetAlignment(instruction, 8u32)"),
]


def scan(srcs, eights, only=None):
    bad = [r for rel, s in srcs.items() if only is None or rel in only for r in audit(s, srcs, eights)]
    for rel, s in srcs.items():
        if only is None or rel in only:
            for m in s.hits(WIDTH):
                func = s.func_at(m.start())[0]
                guard = WIDTH_JUSTIFIED.get((rel, func))
                ok = guard is not None and guard(srcs)
                bad.append(("GUARDED64" if ok else "FINDING", rel, func, s.line(m.start()),
                            "pointer width 8, " + ("64-bit-only pass" if ok else "no 64-bit guard")))
    return bad


def n_findings(rows):
    return sum(r[0] == "FINDING" for r in rows)


def run_mutants(srcs, eights, rows, cg):
    print("== C. Negative controls ==")
    killed = 0
    for name, rule in Z3_MUTANTS:
        cex = counterexample(W32, rule)
        killed += report(cex is not None, f"mutant killed (Z3): {name}", cex or "SURVIVED")
    for name, cs in width_mutants():
        r, m = solve(*cs)
        killed += report(r == "sat", f"mutant killed (Z3): {name}", f"{m}" if m else "SURVIVED")
    hot = {r[1] for r in rows}
    base = n_findings(rows)
    assert base == n_findings(scan(srcs, eights, hot))
    for name, rel, old, new in SRC_MUTANTS:
        text = cg.get(rel) if rel in cg else srcs[rel].raw if rel in srcs else None
        if text is None or old not in text:
            report(False, f"mutant (source): {name}", "pattern not found, mutant is stale")
            continue
        text = text.replace(old, new, 1)
        if rel in cg:
            delta = len(audit_codegen(rel, text)) - len(audit_codegen(rel, cg[rel]))
        else:
            delta = n_findings(scan({**srcs, rel: Source(rel, text)}, eights, hot | {rel})) - base
        killed += report(delta > 0, f"mutant killed (audit): {name}", f"+{delta} finding(s)")
    total = len(Z3_MUTANTS) + 3 + len(SRC_MUTANTS)
    report(killed == total and total >= 20, "negative controls", f"{killed}/{total} killed")


def check_anchors():
    n, bad = 0, []
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        p = ROOT / a["file"]
        text = p.read_text(errors="replace") if p.is_file() else ""
        for s in a["symbols"]:
            n += 1
            if not re.search(rf"\b{re.escape(s)}\b", text):
                bad.append(f"{a['file']}:{s}")
    report(not bad, "source anchors", f"{n - len(bad)}/{n} present {bad or ''}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--strict", action="store_true", help="fail while any finding is open")
    ap.add_argument("--inventory", action="store_true", help="list every scanned call site")
    args = ap.parse_args()
    t0 = time.time()
    print(f"CJCJ_ROOT={ROOT}")
    run_proofs()

    print("== B. Static audit ==")
    srcs, eights = load_sources(), eight_names()
    rows = scan(srcs, eights)
    calls = [c for s in srcs.values() for c in inventory(s)]
    report(bool(calls) and bool(rows), "scan is not empty", f"{len(srcs)} files, {len(calls)} call sites, {len(rows)} hard-8 tokens")
    for kind in sorted({c[0] for c in calls}):
        hows = [c[4] for c in calls if c[0] == kind]
        print(f"  {kind:<20} {len(hows):>3}  " + ", ".join(f"{h}={hows.count(h)}" for h in sorted(set(hows))))
    for c in calls:
        if args.inventory or c[4] == "unresolved":
            print(f"  [{c[4]}] {c[0]} {c[1]}:{c[3]} {c[2]}")
    for v, rel, func, line, why in sorted(rows):
        print(f"  {v:<11} {rel}:{line} {func}: {why}")
    for model, rel, func, expr in BINDINGS:
        text = srcs[rel].body(func) if rel in srcs and func else srcs[rel].text if rel in srcs else ""
        report(squash(expr) in squash(text), f"model binding, {model}", f"{rel}: {expr}")
    cg = {p.name: p.read_text(errors="replace") for p in sorted(CODEGEN.glob("*.cj")) if not p.name.endswith("_test.cj")}
    cgbad = [f for n, t in cg.items() for f in audit_codegen(n, t)]
    report(bool(cg) and not cgbad, "codegen passes no literal 8u32 to LLVMSetAlignment/LLVMBuildMem*/CreateMem*", f"{len(cg)} files {cgbad or ''}")
    check_anchors()

    run_mutants(srcs, eights, rows, cg)

    found = {}
    for r in rows:
        if r[0] == "FINDING":
            found.setdefault((r[1], r[2]), []).append((r[3], r[4]))
    new = {k: v for k, v in found.items() if len(v) > KNOWN_OPEN.get(k, 0)}
    print("== Summary ==")
    for (rel, func), lines in found.items():
        tag = "NEW" if (rel, func) in new else "KNOWN OPEN"
        print(f"[{tag}] {rel}:{','.join(str(n) for n, _ in lines)} {func}: {lines[0][1]}")
    for k in KNOWN_OPEN.keys() - found.keys():
        print(f"[FIXED] {k[0]} {k[1]}: remove it from KNOWN_OPEN")
    report(not new, "no new unjustified hard 8", f"{len(new)} new site(s)")
    if args.strict:
        report(not found, "strict: no unjustified hard 8", f"{sum(map(len, found.values()))} open")
    cond = sum(r[0] == "CONDITIONAL" for r in rows)
    print(f"open findings: {sum(map(len, found.values()))}, conditional: {cond}, failures: {len(failures)}, {time.time() - t0:.2f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
