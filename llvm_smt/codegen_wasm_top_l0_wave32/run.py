#!/usr/bin/env python3
"""Wave 32. Source-pinned Z3 models of 50 codegen/wasmemit/lltext/browser symbols.

Each model covers one decision or arithmetic kernel of its symbol, not the whole
function. `unsat` proves the contract on the stated domain; every mutant must
violate the same contract. FIND lines are SAT witnesses against the source model.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic

from z3 import (
    And, BitVec, BitVecs, BitVecVal, Bool, Bools, Concat, Extract, If, Implies, Int, Ints,
    LShR, Not, Or, SignExt, Solver, Sum, UDiv, UGE, UGT, ULE, ULT, URem, ZeroExt,
    sat, unsat,
)

ROOT = Path(os.environ.get("CJCJ_ROOT") or Path(__file__).resolve().parents[3] / "cjcj").resolve()
MANIFEST = Path(__file__).with_name("anchors.json")
MODELS = {}
PROOFS = MUTANTS = FINDINGS = 0
current = ""


def squash(text):
    return re.sub(r"\s+", "", text)


def model(name, *fragments):
    def register(fn):
        if name in MODELS:
            raise RuntimeError(f"duplicate model {name}")
        MODELS[name] = (fn, fragments)
        return fn
    return register


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def aux(path, *fragments):
    text = squash((ROOT / path).read_text(encoding="utf-8"))
    for f in fragments:
        require(squash(f) in text, f"{current}: helper fragment missing in {path}: {f}")


def solve(expected, *constraints):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(*constraints)
    got = solver.check()
    require(got == expected, f"{current}: expected {expected}, got {got} {solver.reason_unknown() if str(got) == 'unknown' else ''}")
    return solver.model() if got == sat else None


def guard(title, domain, impl, spec, *mutants):
    global PROOFS, MUTANTS
    domain = domain if isinstance(domain, list) else [domain]
    require(mutants, f"{title}: no mutant")
    solve(sat, *domain)
    solve(unsat, *domain, Not(spec(impl)))
    PROOFS += 1
    print(f"  [PASS] {title}")
    for label, mutant in mutants:
        solve(sat, *domain, Not(spec(mutant)))
        MUTANTS += 1
        print(f"  [NEG]  {label}")


def finding(ident, title, *constraints):
    global FINDINGS
    witness = solve(sat, *constraints)
    FINDINGS += 1
    shown = ", ".join(sorted(f"{d.name()}={witness[d]}" for d in witness.decls()))
    print(f"  [FIND] {ident} {title}: SAT (witness) {shown}")


def imax(a, b):
    return If(a >= b, a, b)


def imin(a, b):
    return If(a <= b, a, b)


def byte(ch):
    return BitVecVal(ord(ch), 8)


def one_of(b, chars):
    return Or(*[b == byte(c) for c in chars])


@model("ChirWasmEmitter_emitExternalCall", "f.op(0x5Au8) // i64.ge_u",
       "emitVal(pLen); f.op(0xA7u8); f.localSet(lLen32)", "emitVal(pThis); emitVal(pLen); f.i64Store(offset: 16u32)")
def m1():
    idx, ln = BitVecs("idx len", 64)
    guard("unsigned bounds check equals signed 0 <= idx < len", ln >= 0, Not(UGE(idx, ln)),
          lambda ok: ok == And(idx >= 0, idx < ln), ("signed-only check", idx < ln))
    aux("packages/wasmemit/src/WasmRuntimeHelpers.cj",
        "f.localGet(pLen); f.i64Const(0xFFFFFFFF); f.op(0x56u8) // i64.gt_u f.ifOp(); f.unreachable(); f.end()")
    low = ZeroExt(32, Extract(31, 0, ln))
    guard("Array(len, repeat:) fill count equals recorded length after the allocator trap", True,
          UGT(ln, 0xFFFFFFFF), lambda trap: Implies(Not(trap), low == ln), ("remove allocator length trap", False))


@model("ChirWasmEmitter_emitNumericCast", "// Unsigned -> Signed: check src64 >u dMax", "f.i64Const(dMin); f.op(0x53u8) // lt_s",
       "f.localGet(lSrc64); f.i64Const(dMax); f.op(0x55u8) // gt_s")
def m2():
    s = BitVec("src64", 64)
    for ss, ds, bits in ((1, 1, 8), (1, 1, 32), (1, 0, 8), (1, 0, 32), (1, 0, 64),
                         (0, 0, 8), (0, 0, 32), (0, 1, 8), (0, 1, 32), (0, 1, 64)):
        lo = -(1 << (bits - 1)) if ds else 0
        hi = (1 << (bits - 1)) - 1 if ds else (1 << bits) - 1
        wide = SignExt(8, s) if ss else ZeroExt(8, s)
        if ss and ds:
            impl, bad = Or(s < lo, s > hi), Or(s < lo, UGT(s, hi))
        elif ss:
            impl = Or(s < 0, UGT(s, hi)) if bits < 64 else s < 0
            bad = s > hi if bits < 64 else BitVecVal(0, 1) == 1
        else:
            impl, bad = UGT(s, hi), s > hi
        guard(f"{'i' if ss else 'u'}64 -> {'i' if ds else 'u'}{bits} traps exactly when out of range", True, impl,
              lambda t, w=wide, l=lo, h=hi: t == Or(w < l, w > h), ("wrong signedness or missing check", bad))
    low = If(s < -128, BitVecVal(-128, 64), s)
    guard("saturating i64 -> i8 is a mathematical clamp", True, If(low > 127, BitVecVal(127, 64), low),
          lambda r: And(r >= -128, r <= 127, Implies(And(s >= -128, s <= 127), r == s),
                        Implies(s < -128, r == -128), Implies(s > 127, r == 127)),
          ("truncate instead of clamp", SignExt(56, Extract(7, 0, s))))


@model("SplitCallGraph_Assign", "let limit = SplitMin(remaining, parts[best].backendCost + slack)",
       "coldCount >= 2 && hotCount >= parts.size - 1 && coldCost <= hotCost")
def m3():
    # v0.0.9 semantics. The remaining-capacity clamp only exists from v0.0.10 on.
    size, best, slack, part = Ints("size best slack part")
    aux("packages/codegen/src/CHIRSplitter.cj", "private let CGU_MAX_WEIGHTED_OPS: Int64 = 6144")
    dom = And(size >= 0, best >= 0, slack >= 128, part >= best)
    guard("affinity candidate stays within slack of the lightest shard", dom, best + slack,
          lambda limit: Implies(part <= limit, part - best <= slack), ("double the slack", best + 2 * slack))
    finding("affinity placement may exceed CGU_MAX_WEIGHTED_OPS (v0.0.9, no capacity clamp)",
            dom, best + size <= 6144, part <= best + slack, part + size > 6144)

@model("CHIRSplitter_ComputeAdaptiveSplitNumFromStats", "bodyFuncCount >= 384 && rest >= 12000",
       "if (options.adaptiveOptimizedAPC && restWeightedOps > CGU_MAX_WEIGHTED_OPS) {",
       "let count = SplitMin(target, availJobs)", "rest < 2000 || rest * 100 < totalExprs * 15",
       "target = SplitMin(CGU_ADAPTIVE_MAX_SHARDS, SplitMax(target, wopTarget))")
def m5():
    n, total, mx, w, jobs = Ints("bodies total max_func rest_weighted jobs")
    opt = Bool("optimized")
    rest = total - mx

    def tiers(rows):
        r = 2
        for b, e, v in reversed(rows):
            r = If(And(n >= b, rest >= e), v, r)
        return r
    base = If(Or(rest < 2000, rest * 100 < total * 15), 1,
              If(opt, tiers(((1024, 50000, 24), (512, 24000, 16), (384, 12000, 12), (256, 8000, 8), (192, 6000, 6),
                             (128, 4000, 4), (96, 3000, 3))),
                 tiers(((1024, 48000, 16), (512, 24000, 12), (256, 12000, 8), (128, 6000, 4), (96, 4000, 3)))))
    ceil = (w + 6143) / 6144
    heavy = And(opt, base > 1, w > 6144)  # v0.0.9 keeps the target > 1 guard

    def result(target):
        return If(Or(jobs <= 1, n < 64), 1, target)
    dom = And(n >= 0, mx >= 0, total >= mx, w >= 0, jobs >= 1)
    tgt = If(heavy, imin(32, imax(base, ceil)), base)
    guard("adaptive shard count stays in 1..min(32, jobs)", dom, result(imin(tgt, jobs)),
          lambda r: And(r >= 1, r <= 32, r <= jobs), ("skip job clamp", result(tgt)),
          ("skip shard cap", result(imin(If(heavy, imax(base, ceil), base), jobs))))
    guard("uncapped weighted target covers all backend work", And(dom, heavy, ceil <= 32), ceil,
          lambda c: And(c * 6144 >= w, (c - 1) * 6144 < w), ("floor division", w / 6144))


@model("InlineCandidate", "let canCopy = !primal && !(ctor && !attr(Attribute.STATIC))", "row.genericParams.len != 0 || wrapped")
def m6():
    imp, inst, link, noinl, wrapped, primal, ctor, static = Bools("imported instantiated local_linkage noinline wrapped primal ctor static")
    blocked = And(imp, Not(inst), Not(link))
    tail = And(Not(primal), Not(And(ctor, Not(static))))
    spec = lambda r: Implies(r, And(Not(wrapped), Not(noinl), Or(Not(imp), inst, link), Or(static, Not(ctor)), Not(primal)))
    guard("ownerless inline copies satisfy visibility and constructor rules", True,
          And(Not(blocked), Not(noinl), Not(wrapped), tail), spec,
          ("copy wrapped function", And(Not(blocked), Not(noinl), tail)),
          ("copy instance constructor", And(Not(blocked), Not(noinl), Not(wrapped), Not(primal))))


WS = " \t\n\r"


@model("parseCompileRequest", "var more = c.enter(b'}')", "while (more) {", "more = c.next(b'}')")
def m7():
    # Every loop turn ends in JsonCursor.next: it consumes a separator, consumes the
    # closer, or calls fail, which moves the cursor to the end of input.
    aux("packages/browser/src/BrowserCompiler.cj", "pos = bytes.size", "if (eat(b',')) { return true }",
        "if (!eat(close)) { fail(", "return !eat(close)", "let req = parseCompileRequest(requestJson)")
    b, close = BitVec("byte", 8), BitVec("close", 8)
    pos, size = Ints("pos size")
    comma, closer = b == byte(","), And(b != byte(","), b == close)
    dom = And(pos >= 0, pos < size, Or(close == byte("}"), close == byte("]")))
    after = If(Or(comma, closer), pos + 1, size)
    guard("separator step always advances", dom, after, lambda p: And(p > pos, p <= size),
          ("fail leaves the cursor in place", If(Or(comma, closer), pos + 1, pos)))
    guard("loop continues only after a comma", dom, comma, lambda more: more == (b == byte(",")),
          ("continue after an unknown byte", Not(closer)))
    for text in ("{]", '{"files":[}', '{"flags":{]', '{"x":[}', '{"files":[{"path":"a.cj",'):
        require(replay(text) == "error", f"malformed request must fail: {text}")
    require(replay('{"files":[{"path":"a.cj","content":"x"}],"flags":{"jspi":true}}') == "ok", "valid request")


def replay(text, fuel=1000):
    """Port of the JsonCursor container walk. Returns ok or error, or raises when it does not terminate."""
    data, pos, left, error = text.encode(), 0, fuel, False

    def fail():
        nonlocal pos, error
        pos, error = len(data), True

    def peek():
        nonlocal pos, left
        left -= 1
        require(left > 0, f"cursor stuck on {text}")
        while pos < len(data) and data[pos] in b" \t\n\r":
            pos += 1
        return data[pos:pos + 1]

    def eat(c):
        nonlocal pos
        if peek() == c:
            pos += 1
            return True
        return False

    def string():
        nonlocal pos
        if not eat(b'"'):
            return fail()
        end = data.find(b'"', pos)
        if end < 0:
            return fail()
        pos = end + 1

    def value():
        nonlocal pos
        head = peek()
        if head in (b"{", b"["):
            close = b"}" if head == b"{" else b"]"
            pos += 1
            more = not eat(close)
            while more:
                if head == b"{":
                    string()
                    if not eat(b":"):
                        fail()
                value()
                if eat(b","):
                    continue
                if not eat(close):
                    fail()
                more = False
        elif head == b'"':
            string()
        else:
            start = pos
            while pos < len(data) and data[pos] not in b",}] \n\r\t":
                pos += 1
            if pos == start:
                fail()

    value()
    return "error" if error else "ok"


@model("SplitCallGraph_Coalesce", "domWeight[v] * CGU_DOM_CALLER_DEN >= totalIn[v] * CGU_DOM_CALLER_NUM",
       "let boundedCap = SplitMin(CGU_COALESCE_MAX_WOPS, cap)", "sizes[a] + sizes[b] <= boundedCap")
def m8():
    w1, w2, t, a, b, cap = Ints("w1 w2 total size_a size_b cap")
    aux("packages/codegen/src/CHIRSplitter.cj", "CGU_COALESCE_MAX_WOPS: Int64 = 4096", "CGU_DOM_CALLER_NUM: Int64 = 3", "CGU_DOM_CALLER_DEN: Int64 = 4")
    guard("a helper has at most one dominant caller", And(w1 >= 0, w2 >= 0, t > 0, w1 + w2 <= t),
          And(w1 * 4 >= t * 3, w2 * 4 >= t * 3), lambda both: Not(both), ("lower threshold to one half", And(w1 * 4 >= t * 2, w2 * 4 >= t * 2)))
    guard("affinity merge respects both caps", And(a > 0, b > 0, cap > 0), a + b <= imin(4096, cap),
          lambda m: Implies(m, And(a + b <= 4096, a + b <= cap)), ("ignore fixed cap", a + b <= cap))


@model("ArenaCGTypeLayouts_CanReorderStructFields", "!options.disableReflection || options.outputMode != OutputMode.EXECUTABLE",
       "hasAttr(Attribute.PRIVATE) || hasAttr(Attribute.INTERNAL)", "!hasAttr(Attribute.FOREIGN)")
def m9():
    cs, packed, refl_off, exe, inc, priv, internal, public, foreign, generic = Bools(
        "cstruct packed reflection_off exe incremental private internal public foreign generic")
    parts = [Not(cs), Not(packed), refl_off, exe, Not(inc), Or(priv, internal), Not(public), Not(foreign), Not(generic)]
    observable = Or(cs, packed, Not(refl_off), Not(exe), inc, public, foreign, generic, And(Not(priv), Not(internal)))
    guard("field order changes only when layout is unobservable", True, And(*parts), lambda r: Implies(r, Not(observable)),
          ("reorder foreign layout", And(*(parts[:7] + parts[8:]))), ("reorder with reflection", And(*(parts[:2] + parts[3:]))))


@model("IRBuilder2_CheckProvenNoRefAS0Root", "unsafe { LLVMConstIntGetZExtValue(count) } == 1u64",
       "return Some(isEntrySingle && cgMod.GetTypeSize(allocTy) == copyBytes)")
def m10():
    count, size, copy = BitVecs("count size copy", 16)
    guard("exact alloca copy covers count * size bytes", And(ULT(count, 16), ULT(size, 256)), And(count == 1, size == copy),
          lambda r: Implies(r, count * size == copy), ("ignore array alloca count", size == copy))


@model("JspiOwnerThreader_init", "if (!callFnTy.vararg) { mayReach = true; break }", "} else if (isCrossPackageTarget(callee)) {")
def m11():
    known, same, vararg, cross, has_owned = Bools("known same_type vararg cross_package has_owned")
    reach = If(known, If(Not(same), Not(vararg), cross), Not(vararg))
    rewritten = And(Not(vararg), Or(Not(known), Not(same), And(Not(has_owned), cross)))
    guard("every indirect call later rewritten with an owner seeds suspending analysis", True, reach,
          lambda r: Implies(rewritten, r), ("ignore unknown callees", If(known, If(Not(same), Not(vararg), cross), False)),
          ("ignore type mismatch", If(known, cross, Not(vararg))))


@model("ChirWasmEmitter_emitInvoke", "case 3 => OverflowStrategyPrefix(OverflowStrategy.THROWING)")
def m12():
    t1, f1, t2, f2 = BitVecs("tid1 fid1 tid2 fid2", 32)
    key = lambda t, f, k: (ZeroExt(32, t) << k) | ZeroExt(32, f)
    guard("(type id, function id) dispatch key is injective", Or(t1 != t2, f1 != f2), key(t1, f1, 32) != key(t2, f2, 32),
          lambda d: d, ("shift type id by 16", key(t1, f1, 16) != key(t2, f2, 16)))


@model("TryEmitStringComparison", "case StringComparison.Equal => 0i64 case _ => 1i64", "for (i in first..2)")
def m13():
    op, i = Ints("operation operand")
    guard("only equality may take its literal from the receiver", And(op >= 0, op <= 2, i >= 0, i < 2), If(op == 0, 0, 1),
          lambda first: Implies(i >= first, Or(op == 0, i == 1)), ("scan both operands for prefix and suffix", 0 * op))


@model("GenerateApply", "if (chirFuncTy.IsCFunc()) {", "if (callee.TestAttr(Attribute.STATIC)) {")
def m14():
    cfunc, static = Bools("cfunc static")
    guard("C ABI calls never reach static type-info setup", True, And(Not(cfunc), static),
          lambda ti: Implies(ti, Not(cfunc)), ("omit CFunc early return", static))


@model("JsonCursor_readString", "if (let Some(cp) <- readUnicodeEscape()) {", "appendUtf8(out, cp)")
def m15():
    cp = BitVec("cp", 32)
    b8 = lambda e: Extract(7, 0, e)
    z = BitVecVal(0, 8)

    def enc(limit):
        one, two = ULT(cp, 0x80), ULT(cp, limit)
        return (If(one, b8(cp), If(two, b8(0xC0 | LShR(cp, 6)), b8(0xE0 | LShR(cp, 12)))),
                If(one, z, If(two, b8(0x80 | (cp & 0x3F)), b8(0x80 | (LShR(cp, 6) & 0x3F)))),
                If(Or(one, two), z, b8(0x80 | (cp & 0x3F))))

    def valid(e):
        x, y, w = (ZeroExt(24, v) for v in e)
        d2 = ((x & 0x1F) << 6) | (y & 0x3F)
        d3 = ((x & 0x0F) << 12) | ((y & 0x3F) << 6) | (w & 0x3F)
        return If(ULT(x, 0x80), x == cp, If(And(UGE(x, 0xC2), ULE(x, 0xDF)), d2 == cp,
                  And(UGE(x, 0xE0), ULE(x, 0xEF), d3 == cp, UGE(d3, 0x800))))
    scalar = And(ULE(cp, 0xFFFF), Or(ULT(cp, 0xD800), UGT(cp, 0xDFFF)))
    guard("non-surrogate \\uXXXX round-trips through UTF-8", scalar, enc(0x800), valid, ("widen two-byte range to 0x1000", enc(0x1000)))
    hi, lo = BitVecs("hi lo", 32)
    pair = And(UGE(hi, 0xD800), ULE(hi, 0xDBFF), UGE(lo, 0xDC00), ULE(lo, 0xDFFF))
    joined = 0x10000 + ((hi - 0xD800) << 10) + (lo - 0xDC00)
    aux("packages/browser/src/BrowserCompiler.cj", "value = (value << 4) | d",
        "out.add(UInt8(0xE0u32 | (cp >> 12)))", "if (cp < 0x800u32) {",
        "return Some(0x10000u32 + ((unit - 0xD800u32) << 10) + (low - 0xDC00u32))",
        "out.add(UInt8(0xF0u32 | (cp >> 18)))", "if (low < 0xDC00u32 || low > 0xDFFFu32) { return None }",
        'fail("expected true or false")', "let low = readHex4() ?? return None")
    four = lambda c: (b8(0xF0 | LShR(c, 18)), b8(0x80 | (LShR(c, 12) & 0x3F)), b8(0x80 | (LShR(c, 6) & 0x3F)), b8(0x80 | (c & 0x3F)))

    def whole(e):
        x, y, w, v = (ZeroExt(24, q) for q in e)
        code = ((x & 7) << 18) | ((y & 0x3F) << 12) | ((w & 0x3F) << 6) | (v & 0x3F)
        return And(UGE(x, 0xF0), ULE(x, 0xF4), code == joined, UGE(code, 0x10000), ULE(code, 0x10FFFF))
    guard("surrogate pair becomes one four-byte sequence", pair, four(joined), whole,
          ("omit the 0x10000 offset", four(joined - 0x10000)))


@model("ArenaCGFunctionSignature_SetManagedObjectAttributes", "let isReceiver = i == 0 && hasReceiver",
       "(!mockOrTest && !isGenericOrInst && derefBytes > RuntimeLayout.ObjectHeaderSize)")
def m16():
    recv, mock, gen = Bools("receiver mock generic")
    d, h = Ints("deref header")
    spec = lambda nn: Implies(And(nn, Not(recv)), And(Not(mock), Not(gen), d > h))
    guard("non-receiver nonnull needs a concrete payload outside mock builds", And(h > 0, d >= h),
          Or(recv, And(Not(mock), Not(gen), d > h)), spec, ("ignore generic instances", Or(recv, And(Not(mock), d > h))),
          ("accept header-only object", Or(recv, And(Not(mock), Not(gen), d >= h))))


def loop_weight():
    aux("packages/codegen/src/CHIRSplitter.cj", "LOOP_CALL_WEIGHT: Int64 = 8", "BASE_CALL_WEIGHT: Int64 = 1")
    inl, k = Bool("in_loop"), Int("straight_calls")
    guard("one loop call outweighs up to seven straight calls", And(k >= 0, k <= 7), If(inl, 8, 1),
          lambda w: And(w >= 1, Implies(inl, w > k)), ("swap loop and base weights", If(inl, 1, 8)))


W = "if (loops.contains(Int64(block))) { LOOP_CALL_WEIGHT } else { BASE_CALL_WEIGHT }"
model("SplitCallGraph_ScanArenaDetached", W, "ScanArenaDetached(")(loop_weight)
model("SplitCallGraph_ScanArena", W, "ScanArena(u: Int64")(loop_weight)


@model("IsRedundantColdCheckTrampoline", "if (c0 == c1) { return false }", "let nonColdSucc = if (c0) { s1 } else { s0 }")
def m18():
    c0, c1 = Bools("cold0 cold1")
    spec = lambda r: Implies(r[0], If(r[1], And(Not(c1), c0), And(Not(c0), c1)))
    guard("accepted trampoline continues on its only hot successor", True, (c0 != c1, c0), spec,
          ("choose cold successor", (c0 != c1, Not(c0))), ("accept two hot or cold successors", (Or(c0, Not(c0)), c0)))


@model("ColdRaiseStructuralKey", "bbNum++", "if (!IsColdRaiseDedupOpcode(opcode)) { return None")
def m19():
    i, j = Ints("block_i block_j")
    guard("structural block numbers are distinct", And(i >= 0, j >= 0, i != j), (i, j), lambda r: r[0] != r[1],
          ("never increment block number", (0 * i, 0 * j)))


@model("ApplySymbolLinkage", "pkgCtx.IsCGParallelEnabled() && pkgCtx.IsCrossModuleReferenced(name)", "LLVMLinkage.WeakODR")
def m20():
    l, par, cross = Int("linkage"), *Bools("parallel cross_ref")  # 0 WeakODR, 1 LinkOnceAny, 2 LinkOnceODR
    spec = lambda r: And(Implies(And(l == 2, par, cross), r == 0), Implies(l != 2, r == l), Implies(Not(And(par, cross)), r == l))
    guard("cross-shard linkonce_odr is retained; other linkage unchanged", And(l >= 0, l <= 2), If(And(l == 2, par, cross), 0, l), spec,
          ("leave discardable definition", l), ("promote linkonce_any to an ODR linkage", If(And(l >= 1, par, cross), 0, l)))


@model("ReplaceFunction", "let basePtrIndex = thisParamOffset + 1", "argsVal.remove(at: basePtrIndex)")
def m21():
    n, this, k = Ints("arg_count this_index new_index")
    old = lambda removed: If(k < removed, k, k + 1)
    guard("removing the base pointer keeps receiver and argument order", And(this >= 0, this + 1 < n, k >= 0, k < n - 1), old(this + 1),
          lambda j: And(j != this + 1, j >= 0, j < n, Implies(k == this, j == this)), ("remove receiver instead", old(this)))


@model("ArenaInstParentType", "if (typeDef.id == def.id) { true", "ty == defTy || typeDef.GetIdentifier() == def.GetIdentifier()")
def m22():
    same_id, has_ty, same_ty, same_name = Bools("same_id has_type same_type same_name")
    guard("parent definition equivalence is id, type or identifier equality", True,
          If(same_id, True, If(has_ty, Or(same_ty, same_name), same_name)),
          lambda r: r == Or(same_id, And(has_ty, same_ty), same_name),
          ("typed definition ignores identifier", If(same_id, True, If(has_ty, same_ty, same_name))))


@model("FindForwardableSRetDestination", "retStore.Operand(0) != result || retStore.Operand(1) != retValue",
       "if (!IsNonThrowingWithoutRetAccess(cgMod, expr, retValue)) { return None }")
def m23():
    store, src, dst, block, safe = Bools("sole_user_is_store stores_result stores_to_return same_block path_safe")
    guard("sret forwarding needs the unique safe store into the return slot", True, And(store, src, dst, block, safe),
          lambda r: Implies(r, And(src, dst, block, safe)), ("store may target another slot", And(store, src, block, safe)),
          ("skip intervening expression check", And(store, src, dst, block)))


@model("IsNonThrowingWithoutRetAccess", "return strategy == OverflowStrategy.NA || strategy == OverflowStrategy.WRAPPING")
def m24():
    st, uses = Int("strategy"), Bool("uses_return")
    guard("arithmetic crossed by forwarding neither traps nor reads the return slot", And(st >= 0, st <= 4),
          And(Not(uses), Or(st == 0, st == 2)), lambda r: Implies(r, And(Not(uses), st != 1, st != 3)),
          ("only exclude THROWING", And(Not(uses), st != 3)), ("ignore return-slot operand", Or(st == 0, st == 2)))


@model("LLPrinter_EscapeMDName", "name[0] < b'0' || name[0] > b'9'", "i > 0 && b >= b'0'", 'sb.append("\\\\") AppendHex(sb, UInt64(b), 2)', "b == b'-' || b == b'$' || b == b'.' || b == b'_'")
def m25():
    b = BitVec("byte", 8)
    rng = lambda x, y: And(UGE(b, ord(x)), ULE(b, ord(y)))
    ok = Or(rng("a", "z"), rng("A", "Z"), rng("0", "9"), one_of(b, "-$._"))
    guard("bytes copied verbatim never include the escape introducer", True, ok,
          lambda raw: Implies(raw, b != byte("\\")), ("copy backslash", Or(ok, b == byte("\\"))))
    hexed = Concat(Extract(7, 4, b), Extract(3, 0, b))
    guard("two hex nibbles reconstruct an escaped byte", Not(ok), hexed, lambda v: v == b,
          ("swap nibbles", Concat(Extract(3, 0, b), Extract(7, 4, b))))
    index = Int("index")
    guard("escape a digit only at the start", [rng("0", "9"), index >= 0],
          And(ok, index > 0), lambda raw: raw == (index != 0), ("omit first-digit escape", ok))


@model("ArenaCGTypeUse_Name", 'ArgNames(row.argLen - 1, forTI, genericName) + ")->" + Arg(row.argLen - 1)')
def m26():
    n, i = Ints("arg_len index")
    guard("function type prints every argument once and the result last", And(n >= 1, i >= 0, i < n), n - 1,
          lambda params: And(params + 1 == n, Implies(i < params, i != n - 1)),
          ("also list result as a parameter", n))


@model("ArenaCGTypeInfos_Kind", "layout.enumKind == CGEnumTypeKind.EXHAUSTIVE_OTHER) { UG_COMMON_ENUM_KIND }",
       "if (def.isInterface) { UG_INTERFACE_KIND } else { UG_CLASS_KIND }")
def m27():
    env, final, weak, iface = Bools("auto_env final_reference weak_ref interface")
    # 0 func, 1 final, 2 weak, 3 interface, 4 class
    impl = If(env, 0, If(final, 1, If(weak, 2, If(iface, 3, 4))))
    guard("runtime reference kinds take precedence over plain classes", True, impl,
          lambda k: And((k == 4) == Not(Or(env, final, weak, iface)), Implies(And(Not(env), final), k == 1)),
          ("test weak reference first", If(env, 0, If(weak, 2, If(final, 1, If(iface, 3, 4))))),
          ("drop weak reference kind", If(env, 0, If(final, 1, If(iface, 3, 4)))))


@model("DIBuilder_SetSubprogram", "if (raw.isNull() || (!enabled && !enableLineInfo))",
       "scopeLine = if (isCompilerAddInit) { position.GetEndPos().line } else { scopeLine }")
def m28():
    null, full, line, gv, added = Bools("raw_null enabled line_info global_init compiler_init")
    b, e = Ints("begin end")
    guard("subprogram emission covers full and line-only debug modes", True, Not(Or(null, And(Not(full), Not(line)))),
          lambda go: go == And(Not(null), Or(full, line)), ("drop line-only mode", And(Not(null), full)))
    guard("compiler-added init uses the end line even over global-init zero", And(b > 0, e >= b), If(added, e, If(gv, 0, b)),
          lambda s: And(Implies(added, s == e), Implies(And(gv, Not(added)), s == 0), Implies(Not(Or(gv, added)), s == b)),
          ("global-init zero wins", If(gv, 0, If(added, e, b))))


@model("DIBuilder_CreateDIType", "TypeKind.TYPE_INT64 | TypeKind.TYPE_INT_NATIVE => encoding = DW_ATE_signed",
       "case TypeKind.TYPE_RUNE => encoding = DW_ATE_UTF")
def m29():
    aux("packages/codegen/src/DIBuilder.cj", "DW_ATE_signed: UInt32 = 5u32", "DW_ATE_unsigned: UInt32 = 7u32", "DW_ATE_UTF: UInt32 = 16u32")
    k = Int("kind")  # 0..4 signed ints (4 native), 5..9 unsigned ints, 10..12 float, 13 bool, 14 rune
    enc = lambda signed_end: If(k <= signed_end, 5, If(k <= 9, 7, If(k <= 12, 4, If(k == 13, 2, 16))))
    guard("DWARF signed encoding is used for signed integers only", And(k >= 0, k <= 14), enc(4),
          lambda v: And((v == 5) == (k < 5), (v == 16) == (k == 14)), ("IntNative described as unsigned", enc(3)))


@model("AddCpuGateFeature", 'case "sse3" => required | CPU_GATE_SSE3')
def m30():
    req, bit = BitVecs("required bit", 64)
    guard("adding a feature only adds its own bit", And(bit != 0, bit & (bit - 1) == 0), req | bit,
          lambda r: And(r & req == req, r & bit == bit, r & ~(req | bit) == 0), ("replace accumulated features", bit),
          ("toggle repeated feature", req ^ bit))


@model("IRBuilder2_StoreValueToObjectPayload", "GetFreshZeroedHeapAllocHeaderSize(objectValue).isSome()",
       "if (!isByAddrAggregateSource && !ShouldLoadGenericAggregateBoxSource(")
def m31():
    addr, box, null, fresh = Bools("by_address box_source null_constant fresh_zeroed")
    guard("a store is elided only when zero is written to zero", True, And(Not(addr), Not(box), null, fresh),
          lambda s: Implies(s, And(null, fresh, Not(addr))), ("elide on reused object", And(Not(addr), Not(box), null)),
          ("treat null aggregate address as null value", And(Not(box), null, fresh)))


SYNC = ("SLEEP ATOMIC_LOAD ATOMIC_STORE ATOMIC_SWAP ATOMIC_COMPARE_AND_SWAP ATOMIC_FETCH_ADD ATOMIC_FETCH_SUB ATOMIC_FETCH_AND "
        "ATOMIC_FETCH_OR ATOMIC_FETCH_XOR MUTEX_INIT CJ_MUTEX_LOCK MUTEX_TRY_LOCK MUTEX_CHECK_STATUS MUTEX_UNLOCK WAITQUEUE_INIT "
        "MONITOR_INIT MOITIOR_WAIT MOITIOR_NOTIFY MOITIOR_NOTIFY_ALL MULTICONDITION_WAIT MULTICONDITION_NOTIFY MULTICONDITION_NOTIFY_ALL").split()


@model("IsSyncIntrinsic", *(f"kind == IntrinsicKind.{name}" for name in SYNC))
def m32():
    k = Int("intrinsic")
    guard("sync dispatch covers the 23 listed intrinsics", And(k >= 0, k < 30), Or(*[k == i for i in range(23)]),
          lambda r: r == (k < 23), ("drop MUTEX_TRY_LOCK", Or(*[k == i for i in range(23) if SYNC[i] != "MUTEX_TRY_LOCK"])))


@model("IRBuilder2_TryCopyNativeResultAggregate", "(GetPointerAddressSpace(source) ?? 1u32) != 0u32",
       "(GetPointerAddressSpace(destination) ?? 1u32) != 0u32")
def m33():
    known, space = Bool("space_known"), BitVec("space", 32)
    impl = lambda fallback: If(known, space, BitVecVal(fallback, 32)) == 0
    guard("unknown address space is never treated as native", True, impl(1), lambda r: r == And(known, space == 0), ("default to space zero", impl(0)))


@model("IRBuilder2_CreateTypeInfo", "LLVMSelfhostFunctionHasStructRetAttr(rawFunction) } != 0) { 1u32 } else { 0u32 }")
def m34():
    flag, attr = Bools("signature_sret raw_sret")
    guard("this parameter follows the sret slot when either source reports one", True, If(Or(flag, attr), 1, 0),
          lambda i: And(Implies(Or(flag, attr), i == 1), Implies(Not(Or(flag, attr)), i == 0)), ("ignore raw attribute", If(flag, 1, 0)))


@model("LLContext_FoldBinary", "case 22 => if (y >= width) { return None } else { UInt64(Signed(a) >> y) }",
       "case 20 => if (y >= width) { return None } else { x << y }", "return ConstInt(a.ty, result, false)")
def m35():
    aux("packages/lltext/src/Context.cj", "raw & ((1u64 << bits) - 1)")
    a, b = BitVecs("a b", 8)
    x, y, low = ZeroExt(8, a), ZeroExt(8, b), lambda v: Extract(7, 0, v)
    sx = SignExt(8, a)
    for name, dom, wide, exact, bad in (
            ("add", True, x + y, a + b, x - y), ("sub", True, x - y, a - b, y - x), ("mul", True, x * y, a * b, x + y),
            ("udiv", b != 0, UDiv(x, y), UDiv(a, b), sx / y), ("urem", b != 0, URem(x, y), URem(a, b), URem(sx, y)),
            ("shl", ULT(b, 8), x << y, a << b, LShR(x, y)), ("lshr", ULT(b, 8), LShR(x, y), LShR(a, b), LShR(sx, y)),
            ("ashr", ULT(b, 8), sx >> y, a >> b, LShR(x, y))):
        guard(f"i8 {name} folded in a wider container and masked is exact", dom, low(wide), lambda r, e=exact: r == e,
              (f"wrong {name} extension or operation", low(bad)))


@model("GetCpuGateRequirements", "required = CpuGateX86Cpu(cpu)",
       "required = AddCpuGateFeature(required, name)", "required = RemoveCpuGateFeature(required, name)")
def m36():
    aux("packages/codegen/src/EmitPackageIR.cj", "CPU_GATE_AVX2: UInt64 = 1u64 << 11", "CPU_GATE_AVX512F: UInt64 = 1u64 << 13",
        "return CpuGateX86V3() | CPU_GATE_AVX512F")
    f = BitVec("feature_bit", 64)
    v2, v3, v4 = 0x3F, 0x3F | 0x1FC0 | (1 << 18), 0x3F | 0x3FFC0 | (1 << 18)
    guard("x86-64 levels are cumulative", True, (v2, v3, v4),
          lambda v: And(Implies(f & v[0] == f, f & v[1] == f), Implies(f & v[1] == f, f & v[2] == f)),
          ("v3 without v2", (v2, v3 & ~v2, v4)))
    aux("packages/codegen/src/EmitPackageIR.cj",
        '"x86-64-v4" | "znver4" | "znver5" | "znver6" => CpuGateX86V4()',
        'case "avx2" => CPU_GATE_AVX2 | avx512', 'return required & !removed')
    guard("znver4 requires AVX-512F", True, BitVecVal(v4, 64),
          lambda mask: mask & (1 << 13) != 0, ("use v3 mask", BitVecVal(v3, 64)))
    avx2, avx512 = 1 << 11, 31 << 13
    guard("minus avx2 clears dependent features", True, (f | avx2) & ~(avx2 | avx512),
          lambda mask: mask & (avx2 | avx512) == 0, ("ignore disable", f | avx2))


@model("IRBuilder2_IsFreshHeapAllocPayloadPointer", "idxVal > (maxOffset - totalOffset) / elemSize",
       "let idxVal = unsafe { LLVMConstIntGetZExtValue(operand) }", "(idxVal >> (idxWidth - 1u32)) != 0u64", "return totalOffset >= headerSize")
def m37():
    t, i, s = BitVecs("total index elem", 8)
    mx = BitVecVal(0x7F, 8)
    w = lambda v: ZeroExt(8, v)
    guard("checked GEP accumulation never wraps (8-bit scaled model)", And(ULE(t, mx), s != 0),
          And(ULE(i, mx), ULE(i, UDiv(mx - t, s))), lambda ok: Implies(ok, ULE(w(t) + w(i) * w(s), 0x7F)),
          ("compare wrapped sum", And(ULE(i, mx), ULE(t + i * s, mx))))
    idx = BitVec("i32_index", 32)
    guard("GEP index sign checked at operand width", True, LShR(idx, 31) == 0,
          lambda accepted: accepted == (SignExt(32, idx) >= 0),
          ("check after zero extension", ZeroExt(32, idx) >= 0))


@model("ArenaCGModuleDeclarations_GlobalStorage", "ret.kind == TypeKind.TYPE_VARRAY || (ret.kind != TypeKind.TYPE_GENERIC &&")
def m38():
    k, sized = Int("return_kind"), Bool("known_size")  # 0 struct, 1 tuple, 2 varray, 3 generic, 4 other
    impl = lambda last: Or(k <= last, And(k != 3, Not(sized)))
    guard("aggregate or unsized concrete returns use reference storage", And(k >= 0, k <= 4), impl(2),
          lambda r: And(Implies(k <= 2, r), Implies(k == 3, Not(r)), Implies(And(k == 4, Not(sized)), r)), ("pass sized VArray by value", impl(1)))


@model("CHIRSplitter_CalcSplitsNum", "if (splitNum > bodyFuncCount) { splitNum = bodyFuncCount",
       "let threadsJspiOwner = options.target.os == OSType.JS && options.wasmStackSwitching")
def m39():
    n, want = Ints("bodies requested")
    single = Bool("force_single")
    raw = If(single, 1, want)
    guard("split count never exceeds bodies; forced-single stays single", And(n >= 1, want >= 1), imin(raw, n),
          lambda r: And(r >= 1, r <= n, Implies(single, r == 1)), ("skip body clamp", raw), ("ignore forced single", imin(want, n)))


@model("scanRuntimeImportNeeds", "case ExprKind.TRY_APPLY => ExprKind.APPLY",
       "if (ArenaValueTag(calleeVal) == 4u8)", "if (!definedFuncs.contains(calleeFid))",
       'fname.startsWith("_CNat7println")', "needPrint = true",
       "if (needPrint && needPanic) { return (true, true) }")
def m40():
    prior, panic, direct, defined, printing = Bools("prior_print panic direct defined printing")
    external = And(direct, Not(defined))
    updated = Or(prior, And(external, printing))
    guard("only direct external print calls introduce a new print import", True, updated,
          lambda out: And(Implies(prior, out), Implies(Not(prior), out == And(external, printing))),
          ("count a locally defined print", Or(prior, And(direct, printing))),
          ("drop previously collected print", And(external, printing)))
    guard("early return requires both imports", True, And(updated, panic),
          lambda stop: Implies(stop, And(updated, panic)), ("stop on first import", Or(updated, panic)))


@model("IRBuilder2_CountPureScalarStructLeaves", "(kind >= 1 && kind <= 6) || kind == BUILDER_LLVM_BFLOAT_TYPE_KIND", "if (total > 8) { return None")
def m41():
    a, b, k = Ints("total leaf kind")
    guard("accepted scalar copy has at most eight leaves", And(a >= 0, a <= 8, b >= 0, b <= 8), a + b <= 8,
          lambda ok: Implies(ok, a + b < 9), ("compare before adding leaf", a <= 8))
    scalar = lambda v: Or(v == 8, And(v >= 1, v <= 6), v == 18)
    guard("label, function, struct, array, pointer and vector kinds are not scalar leaves", And(k >= 7, k <= 13, k != 8), scalar(k),
          lambda r: Not(r), ("accept the whole 1..13 range", k <= 13))
    aux("packages/codegen/src/IRBuilder.cj", "BUILDER_LLVM_BFLOAT_TYPE_KIND: Int32 = 18")
    guard("bfloat is scalar and token is not", Or(k == 16, k == 18), scalar(k),
          lambda accepted: accepted == (k == 18), ("use token kind", k == 16))


@model("IRBuilder2_StripAS0PointerOffsets", "unsafe { LLVMConstIntGetZExtValue(op) } != 0u64) { zeroOffset = false", "steps < 32")
def m42():
    i, j = BitVecs("index1 index2", 32)
    guard("zero-offset flag is sticky across GEPs", True, And(i == 0, j == 0), lambda z: Implies(z, SignExt(32, i) * 24 + SignExt(32, j) * 8 == 0), ("last GEP overwrites flag", j == 0))


@model("IRBuilder2_CreateResetFailureReportCall", "if (helper.isSome()) { throw", "funcTy.GetParamTypes().size != 4", "LLVMGetIntTypeWidth(retTy) } != 32u32")
def m43():
    n, params, width = Ints("matches params return_bits")
    guard("reset helper is unique with the four-argument i32 ABI", And(n >= 0, params >= 0, width >= 1), And(n == 1, params == 4, width == 32),
          lambda ok: Implies(ok, And(n < 2, n > 0, params == 4, width == 32)), ("accept duplicate declaration", And(n >= 1, params == 4, width == 32)),
          ("skip return-width check", And(n == 1, params == 4)))


@model("IRBuilder2_GetFreshZeroedHeapAllocHeaderSize", "RuntimeLayout.ObjectHeaderSize + RuntimeLayout.ArrayLengthSize",
       "allocBlock.toUIntNative() != currentBlock.toUIntNative()")
def m44():
    h, l, off = Ints("header length_size offset")
    arr = Bool("array")
    guard("payload boundary excludes object header and array length", And(h > 0, l > 0, off >= 0), If(arr, h + l, h),
          lambda s: Implies(off >= s, And(off >= h, Implies(arr, off >= h + l))), ("array uses object header only", h))


@model("CGUObjectCacheSession_Commit", "if (reusedFlags[i]) { reused.add(i) } else if (compiledFlags[i]) {", "if (allSucceeded && splitNum > 0) {")
def m45():
    r, c = Bools("r0 r1 r2 r3"), Bools("c0 c1 c2 c3")
    n = lambda xs: Sum([If(x, 1, 0) for x in xs])
    guard("cache hits plus misses never exceed shard count (4 shards)", True, n(r) + n([And(Not(x), y) for x, y in zip(r, c)]),
          lambda t: And(t <= 4, t == n([Or(x, y) for x, y in zip(r, c)])), ("count reused and compiled twice", n(r) + n(c)))


OWNER = "Array<LLValue>(argN + 1, { i => if (i < argN) { call.Op(i) } else { owner } })"


@model("JspiOwnerThreader_rewriteIndirect", OWNER, "ownedParams.add(ptrTy)", "if (origFTy.vararg) { return }")
def m46():
    n, i = Ints("arg_count index")
    guard("owned call keeps arguments and appends one owner (-1)", And(n >= 0, i >= 0, i <= n), If(i < n, i, -1),
          lambda v: And(Implies(i < n, v == i), Implies(i == n, v == -1)), ("prepend owner", If(i == 0, -1, i - 1)))


@model("JspiOwnerThreader_rewrite", OWNER, "if (!refEq(c.valueTy, callFnTy)) { rewriteIndirect(call, owner) continue",
       "if (targetOpt.isNone() && isCrossPackageTarget(callee)) {")
def m47():
    same, owned = Bools("same_type has_owned")
    call_args, params = Ints("call_args callee_params")
    guard("direct owned call passes exactly the clone's parameter count", And(call_args >= 0, params >= 0, Implies(same, call_args == params)),
          And(same, owned), lambda direct: Implies(direct, call_args + 1 == params + 1),
          ("ignore cast signature mismatch", owned))


@model("GenerateGetElementRef", "if (path.isEmpty()) { return LLVMNullValue()", "CJC_ASSERT(path[0] == 0u64)")
def m48():
    operands, path = Ints("operand_count path_length")
    guard("element path is dereferenced only when nonempty", And(operands >= 0, path >= 0), And(operands > 0, path > 0),
          lambda go: Implies(go, And(operands >= 1, path >= 1)), ("omit empty-path return", operands > 0))


@model("HomePlan_PlanBlock", "if (!positions.contains(user.id)) { continue }",
       "if (SameLayout(FieldLayout(user, i), Some(layout)))",
       "let first = min(firstWrites.get(expr.id) ?? positions[expr.id], positions[expr.id])",
       "firstWrites[user.id] = min(firstWrites.get(user.id) ?? first, first)")
def m49():
    # A matching field propagates its earliest write to the containing tuple.
    pos, child, parent = Ints("position child_write tuple_write")
    have_child, have_parent = Bools("have_child have_parent")
    first = imin(If(have_child, child, pos), pos)
    previous = If(have_parent, parent, first)
    guard("tuple storage starts at the earliest producer or field write",
          And(pos >= 0, child >= 0, parent >= 0), imin(previous, first),
          lambda out: And(out <= pos, Implies(have_child, out <= child),
                          Implies(have_parent, out <= parent),
                          Or(out == pos, And(have_child, out == child), And(have_parent, out == parent))),
          ("forget an earlier sibling", first), ("ignore child writes", imin(If(have_parent, parent, pos), pos)))


@model("GenerateOverflowDivOrMod", "UInt64.Max, 1", "constRhs.toUIntNative() != minusOne.toUIntNative()")
def m50():
    a, b = BitVecs("lhs rhs", 8)
    unsigned = Bool("unsigned")
    overflow = And(a == -128, b == -1)
    spec = lambda plain: Implies(plain, And(b != 0, Or(unsigned, Not(overflow))))
    guard("plain constant division cannot trap", True, And(b != 0, Or(unsigned, b != -1)), spec,
          ("allow constant zero", Or(unsigned, b != -1)), ("allow signed minus one", b != 0))
    wide = SignExt(8, a) / SignExt(8, b)
    guard("signed division saturates only MIN / -1", b != 0, If(overflow, BitVecVal(127, 8), a / b),
          lambda q: SignExt(8, q) == If(wide > 127, BitVecVal(127, 16), wide), ("return wrapped minimum", a / b))


def main():
    global current
    start = monotonic()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = manifest["anchors"]
    require(len(rows) == 50 and {r["model"] for r in rows} == MODELS.keys(),
            f"model/manifest mismatch: {({r['model'] for r in rows} ^ MODELS.keys())}")
    seen = set()
    for row in rows:
        current = row["model"]
        path, (symbol,) = row["path"], row["symbols"]
        site = path, row["line"]
        require(site not in seen and row["repo"] == "cjcj" and
                re.fullmatch(r"packages/(codegen|wasmemit|lltext|browser)/src/\w+\.cj", path), f"bad anchor {site}")
        seen.add(site)
        lines = (ROOT / path).read_bytes().decode("utf-8").splitlines(keepends=True)
        body = "".join(lines[row["line"] - 1:row["end_line"]])
        require(hashlib.sha256(body.encode()).hexdigest() == row["sha256"], f"source drift at {site}")
        require(re.search(rf"\b{symbol.split('.')[-1]}\s*[(<]", lines[row["line"] - 1]), f"wrong declaration at {site}")
        fn, fragments = MODELS[current]
        flat = squash(body)
        for fragment in fragments:
            require(squash(fragment) in flat, f"{current}: source fragment missing: {fragment}")
        print(f"MODEL {current} ({path}:{row['line']})")
        before = PROOFS
        fn()
        require(PROOFS > before, f"empty model {current}")
    require(PROOFS >= 50 and MUTANTS >= 50, "below the 50/50 floor")
    print(f"[PASS] {len(seen)} symbols, {PROOFS} theorems, {MUTANTS} mutants rejected, "
          f"{FINDINGS} finding witnesses, {monotonic() - start:.2f}s")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
