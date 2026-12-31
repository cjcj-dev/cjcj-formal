#!/usr/bin/env python3
"""Wave 31. Source-pinned, quantifier-free models of selected compiler decisions."""
import hashlib
import json
from pathlib import Path
import re
from time import monotonic

from z3 import (
    And, Array, BitVec, BitVecs, BitVecVal, Bool, Bools, Extract, If, Implies,
    Int, Ints, IntSort, IntToStr, LShR, Not, Or, PrefixOf, RotateLeft, SignExt,
    Solver, Store, StringVal, Sum, ZeroExt, sat, unsat,
)

import os

ROOT = Path(os.environ.get("CJCJ_ROOT") or os.environ.get("CJCJ") or "/root/cj_build/wt_010_cjcj").resolve()
MANIFEST = Path(__file__).with_name("anchors.json")
MODELS = {}
PROOFS = MUTANTS = FINDINGS = 0


def model(fn):
    MODELS[fn.__name__] = fn
    return fn


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def solve(expected, *constraints):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(*constraints)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == sat else solver.reason_unknown()
        raise RuntimeError(f"expected {expected}, got {result} ({detail})")
    if result == sat:
        m = solver.model()
        return ", ".join(f"{v}={m[v]}" for v in sorted(m, key=str))


def guard(title, domain, implementation, contract, *mutations):
    """Every mutant must violate the unchanged contract on the same domain."""
    global PROOFS, MUTANTS
    require(mutations, f"missing control for {title}")
    solve(sat, domain)
    solve(unsat, domain, Not(contract(implementation)))
    PROOFS += 1
    print(f"[PASS] {current} {title} UNSAT")
    for label, broken in mutations:
        witness = solve(sat, domain, Not(contract(broken)))
        MUTANTS += 1
        print(f"[NEG] {current} {label} rejected SAT ({witness})")


def finding(label, *constraints):
    global FINDINGS
    witness = solve(sat, *constraints)
    FINDINGS += 1
    print(f"[FIND] {current} {label} SAT ({witness})")


def count(*conditions):
    return Sum([If(c, 1, 0) for c in conditions])


def select(index, rows, default=-1):
    out = default
    for key, value in reversed(list(rows)):
        out = If(index == key, value, out)
    return out


def minimum(x, y):
    return If(x < y, x, y)


def maximum(x, y):
    return If(x > y, x, y)


def constant(name):
    return int(re.search(rf"\b{name}: Int64 = (\d+)", source)[1])


def table(name):
    text = source.split("let " + name + ":", 1)[1].split("= [", 1)[1].split("\n]", 1)[0]
    return re.findall(r'\("([^"]+)",', text)


@model
def TryEmitMathBitIntrinsic():
    # Signed Int8 counts, llvm.fshl(x,x,k). Low log2(width) bits implement modulo.
    for width in (8, 16, 32, 64):
        x, k = BitVec("x", width), BitVec("k", 8)
        shift = SignExt(width - 8, k)
        mod = shift & (width - 1)
        expected = (x << mod) | LShR(x, width - mod)
        guard(f"rotate i{width}", True, RotateLeft(x, shift), lambda v: v == expected,
              ("omit wraparound", x << mod))


@model
def GenerateIntrinsic():
    # IS_NULL is the internal spelling of isNotNull (IntrinsicKind.cj:575).
    n, p = Ints("argc pointer")
    pred = re.search(r'LLVMIntPredicate\.(\w+), rawArg, nullValue', body)[1]
    require(pred in ("EQ", "NE"), "unknown pointer comparison")
    out = If(n > 0, If(p != 0 if pred == "NE" else p == 0, 1, 0), -1)
    guard("isNotNull and missing operand", And(n >= 0, p >= 0), out,
          lambda v: And((v == -1) == (n == 0), (v == 1) == And(n > 0, p > 0),
                        (v == 0) == And(n > 0, p == 0)),
          ("invert predicate", If(n > 0, If(p == 0, 1, 0), -1)),
          ("read absent operand", If(p != 0, 1, 0)))


@model
def IRBuilder2_CreateGEP():
    # Two dynamically sized steps. A wrapper receiver already addresses its payload.
    skipped, receiver, second_receiver = Bools("skipped receiver second_receiver")
    header, a, b = Ints("header offset1 offset2")
    def step(offset, wrapper, past):
        add = And(Not(wrapper), Not(past))
        return If(add, offset + header, offset), Or(past, add, wrapper)
    first, past = step(a, receiver, skipped)
    second, _ = step(b, second_receiver, past)
    guard("dynamic header charged once", And(header > 0, a >= 0, b >= 0), first + second,
          lambda v: v - a - b == If(Or(skipped, receiver), 0, header),
          ("charge nested header again", first + b + header),
          ("ignore receiver", If(skipped, a, a + header) + b))


@model
def IsPureBitcodeOrArchive():
    # Induction step after the 60-byte member header and size checks.
    pos, size, end, seen = Ints("pos size end seen")
    special, magic = Bools("metadata magic")
    payload_end = pos + 60 + size
    valid = And(pos >= 8, pos % 2 == 0, seen >= 0, size >= 0, payload_end <= end)
    nxt = payload_end + payload_end % 2
    step = (Or(special, magic), seen + If(special, 0, 1), nxt)
    def spec(t):
        ok, total, cursor = t
        return And(ok == Not(And(Not(special), Not(magic))),
                   Implies(ok, And(total - seen == If(special, 0, 1),
                                   cursor > pos, cursor % 2 == 0,
                                   cursor >= payload_end, cursor <= payload_end + 1)))
    guard("member classification and alignment", valid, step, spec,
          ("skip native member", (True, step[1], nxt)),
          ("count metadata", (step[0], seen + 1, nxt)),
          ("forget padding", (step[0], step[1], payload_end)))
    # Source checks payload_end <= end before rounding, then exits on pos >= end.
    # A payload that ends the file leaves no room for the pad byte: the reader must stop there.
    guard("next member stays inside the file", valid, If(nxt < end, nxt, end),
          lambda p: And(p <= end, p > pos), ("round without a bound", nxt))
    require("!IsArchiveMetadata(data[pos..nameEnd])" in body, "archive metadata dispatch")
    helper = (ROOT / "packages/driver/src/DriverLLVM.cj").read_text().split("func IsArchiveMetadata(")[1].split("\n}")[0]
    indexes = re.findall(r'bare == "([^"]+)".toArray', helper)
    require(indexes == ["__.SYMDEF", "__.SYMDEF SORTED", "__.SYMDEF_64"], "BSD indexes")
    name = StringVal("__.SYMDEFfoo.o")
    guard("ordinary member sharing index prefix", valid, Or(*[name == k for k in indexes]),
          lambda metadata: Not(metadata), ("prefix only", PrefixOf(indexes[0], name)))


@model
def readWasmImportedMemoryLimits():
    flags = BitVec("flags", 8)
    lo, hi = Ints("minimum maximum")
    explicit = flags & 1 != 0
    limit = If(explicit, hi, If(lo > 512, lo, 512))
    def parse(m, mask):
        return If(And(flags & mask == 0, lo >= 0, lo <= m, m <= 65536), m, -1)
    def spec(v):
        valid = And(Or(*[flags == i for i in range(4)]), lo <= 65536,
                    Implies(explicit, And(hi >= lo, hi <= 65536)))
        return And((v != -1) == valid, Implies(valid, And(v >= lo, v <= 65536,
                   If(explicit, v == hi, And(v >= 512, Or(v == lo, v == 512))))))
    guard("decoded memory limits", And(lo >= 0, hi >= 0), parse(limit, 0xfc), spec,
          ("force default 512", parse(If(explicit, hi, 512), 0xfc)),
          ("admit unknown flag", parse(limit, 0xf8)))


@model
def SplitCallGraph_Assign():
    # Hot cluster, one reserved cold bucket and two eligible parts in index order.
    # Extra parts have costs above the slack limit. Weights include import affinity.
    a, b, wa, wb, slack = Ints("costA costB weightA weightB slack")
    limit = minimum(a, b) + slack
    def scan(bound, tie):
        best = If(b < a, 1, 0)
        best = If(And(a <= bound, best == 1, wa > wb), 0, best)
        return If(And(b <= bound, best == 0, Or(wb > wa, And(wb == wa, tie))), 1, best)
    def spec(v):
        return And(If(v == 0, a, b) <= limit,
                   (v == 1) == Or(a > limit, And(b <= limit, Or(wb > wa, And(wa == wb, b < a)))))
    guard("affinity within load slack", And(a >= 0, b >= 0, wa >= 0, wb >= 0, slack >= 128),
          scan(limit, b < a), spec, ("ignore slack", scan(a + b, b < a)),
          ("prefer later tie", scan(limit, b <= a)))


@model
def IRBuilder2_TransformFuncArgs():
    i, fixed = Ints("argIndex fixedCount")
    needs, allocated, tracked, glob, arm = Bools("needsBP allocated tracked global arm")
    bp = And(i < fixed, needs)
    # 0 absent, 1 fresh allocation, 2 tracked, 3 fallback.
    owner = If(bp, If(allocated, 1, If(tracked, 2, 3)), 0)
    tag = And(bp, Not(allocated), Not(tracked), glob, arm)
    def spec(t):
        o, tagged = t
        return And((o == 0) == Or(i >= fixed, Not(needs)),
                   (o == 1) == And(bp, allocated), (o == 2) == And(bp, Not(allocated), tracked),
                   (o == 3) == And(bp, Not(allocated), Not(tracked)), tagged == And(o == 3, glob, arm))
    guard("owner precedence and AArch64 tagging", And(i >= 0, fixed >= 0), (owner, tag), spec,
          ("prefer stale owner", (If(And(bp, tracked), 2, owner), tag)),
          ("tag tracked global", (owner, And(bp, glob, arm))))


@model
def CjdSemanticType():
    # Inductive invariant for the option loop. Constructor adds one layer.
    n, depth, base, result = Ints("questNum depth baseDepth resultDepth")
    inv = And(n > 0, depth >= 0, depth < n, base >= 0, result == base + depth)
    def spec(t):
        d, r = t
        return And(r == base + d, n - d >= 0, n - d < n - depth,
                   Implies(d >= n, r == base + n))
    guard("option depth induction", inv, (depth + 1, result + 1), spec,
          ("flatten option", (depth + 1, base + 1)), ("skip prefix", (depth + 2, result + 1)))


@model
def ArenaCGTypeInfos_DefineConcrete():
    # After the ownership/primitive early exits, sourceGeneric is a tagged union.
    n = Int("typeArgs")
    finalizer, raw, windows, linux = Bools("finalizer raw windows linux")
    field = If(n != 0, 1, If(finalizer, 2, 0))
    # Linkage tags 1 LinkOnceODR, 2 internal, 0 delegate to nominal/default code.
    linkage = If(raw, 1, If(n != 0, If(windows, 2, 1), 0))
    hidden = If(raw, linux, And(n != 0, Not(windows)))
    def spec(t):
        f, link, hide = t
        return And((f == 1) == (n > 0), (f == 2) == And(n == 0, finalizer),
                   (link == 2) == And(Not(raw), windows, n > 0),
                   (link == 1) == Or(raw, And(n > 0, Not(windows))),
                   hide == Or(And(raw, linux), And(Not(raw), link == 1)))
    guard("template priority and raw array linkage", And(n >= 0, Not(And(windows, linux))),
          (field, linkage, hidden), spec,
          ("overwrite template", (If(finalizer, 2, field), linkage, hidden)),
          ("internal Windows array", (field, If(And(windows, raw), 2, linkage), hidden)))


@model
def P3ComponentEncoder_SocketsBuiltin():
    names = table("P3_SOCKETS_FUNCS")
    cases = re.findall(r'case "([^"]+)" =>', body)
    require(len(names) == len(cases) == 46 and set(names) == set(cases), "socket slots")
    calls = re.findall(r'case "([^"]+)" => SocketLower\("([^"]+)"(, isAsync: true)?\)', body)
    lower = [n for n in names if n.startswith(("tcp-", "udp-")) and not n.endswith("-drop")]
    require(len(calls) == len(lower), "socket lowering count")
    targets = []
    for name in lower:
        proto, op = name.split("-", 1)
        targets.append(("[static]" if op == "create" else "[method]") + proto + "-socket." + op)
    slot = Int("socketSlot")
    # Encode a binding as twice its target index plus the async bit.
    rows = [(names.index(n), 2 * targets.index(t) + int(bool(flag))) for n, t, flag in calls]
    async_slots = [names.index(n) for n in ("tcp-connect", "udp-send", "udp-receive")]
    expected = 2 * select(slot, [(names.index(n), i) for i, n in enumerate(lower)])
    async_bit = Or(*[slot == i for i in async_slots])
    actual = select(slot, rows)
    guard("socket methods and async ABI", Or(*[slot == names.index(n) for n in lower]),
          actual, lambda v: And(v / 2 == expected / 2, (v % 2 == 1) == async_bit),
          ("lower synchronously", actual - actual % 2),
          ("bind create to bind", If(slot == 0, 2, actual)))


@model
def ArenaCGModuleDeclarations_DeclareFunction():
    free, defined, cfunc, wrapper, reg = Bools("free defined cfunc cffiWrapper registerABI")
    name, ref = Ints("name referenceName")
    direct = And(reg, Or(ref == -1, ref == name))
    gc = And(Not(free), Or(Not(cfunc), And(defined, Not(wrapper))))
    def spec(t):
        d, managed = t
        return And(d == And(reg, If(ref < 0, name, ref) == name),
                   Not(managed) == Or(free, And(cfunc, Or(Not(defined), wrapper))))
    guard("ABI and GC for built functions", And(name >= 0, ref >= -1), (direct, gc), spec,
          ("allow renamed reference", (reg, gc)),
          ("mark external C declaration", (direct, And(Not(free), Not(wrapper)))))


@model
def CHIRSplitter_ComputeAdaptiveSplitNumFromStats():
    n, total, largest, jobs, w = Ints("bodies total largest jobs weighted")
    opt, unopt = Bools("optimized unoptimized")
    rest = total - largest
    cap, max_parts = constant("CGU_MAX_WEIGHTED_OPS"), constant("CGU_ADAPTIVE_MAX_SHARDS")
    tiers = re.findall(r'bodyFuncCount >= (\d+) && rest >= (\d+)\) \{\s*(\d+)', body)
    require(len(tiers) == 12, "split tiers changed")
    def ladder(rows):
        t = 2
        for a, b, k in reversed(rows):
            t = If(And(n >= int(a), rest >= int(b)), int(k), t)
        return t
    active = And(Or(opt, unopt), jobs > 1, n >= constant("SMALL_PACKAGE_BODY_LIMIT"),
                 rest >= 2000, rest * 100 >= total * 15)
    target = If(active, If(opt, ladder(tiers[:7]), ladder(tiers[7:])), 1)
    def split(rounding, limit):
        bumped = If(And(opt, target > 1, w > cap),
                    minimum(max_parts, maximum(target, (w + rounding) / cap)), target)
        return minimum(bumped, limit)
    def spec(v):
        return And(v >= 1, v <= jobs, v <= 32, (v > 1) == active,
                   Implies(And(active, opt, v < jobs, v < 32), v * 6144 >= w),
                   Implies(Not(opt), v <= 16))
    guard("adaptive shard and job bounds", And(n >= 1, total >= largest, largest >= 0,
          jobs >= 1, w >= 0, Not(And(opt, unopt))), split(cap - 1, jobs), spec,
          ("round down weighted budget", split(0, jobs)), ("ignore jobs", split(cap - 1, 32)))


@model
def GenerateTypeCast():
    # Rune -> unsigned 32 is the identity; other integer widths use ZExtOrTrunc.
    rune = BitVec("rune", 32)
    for width in (8, 16, 32, 64):
        out = (Extract(width - 1, 0, rune) if width < 32 else
               rune if width == 32 else ZeroExt(width - 32, rune))
        expected = ZeroExt(32, rune) & ((1 << width) - 1)
        domain = And(LShR(rune, 16) <= 16, Or(rune < 0xd800, rune > 0xdfff))
        guard(f"Rune to i{width}", domain, out,
              lambda v: ZeroExt(64 - width, v) == expected,
              ("narrow payload prematurely", out & ((1 << min(16, width - 1)) - 1)))


@model
def RunArenaOptimization():
    loads, enabled, opt, dump = Bools("loads explicitGet optimize dump")
    get = Or(enabled, opt)
    split = And(loads, get, dump)
    first = Or(loads, get)
    def schedule(second, skip_first):
        return (count(And(first, loads)), count(And(first, get, Not(skip_first)), second),
                count(And(first, opt, Not(skip_first)), And(second, opt)), count(first, second))
    def spec(t):
        l, g, facts, passes = t
        return And(l == If(loads, 1, 0), g == If(get, 1, 0), facts == If(opt, 1, 0),
                   passes == If(dump, count(loads, get), If(first, 1, 0)))
    guard("dump splitting preserves pass counts", True, schedule(split, split), spec,
          ("drop split pass", schedule(False, split)), ("repeat getOrThrow", schedule(split, False)))


@model
def IsSameType():
    # Direct, non-alias option type with a primitive component. Source consumes one layer.
    q, rhs = Ints("questNum rhsDepth")
    same = Bool("samePrimitive")
    direct = And(rhs > 0, rhs - 1 == 0, same)
    semantic = And(q == rhs, same)
    guard("single option layer", And(q == 1, rhs >= 0), direct, lambda v: v == semantic,
          ("discard nested mismatch", And(rhs > 0, same)),
          ("ignore component", rhs == 1))
    for depth in (1, 2):
        finding("direct option comparison", q == 2, rhs == depth, same, direct != semantic)
    # The token stays in literal.stringValue even after InitIntLiteral.
    size, length = Ints("size literalValue")
    # Single-digit decimal renderings ("0".."9") encoded as their exact ASCII byte (48..57);
    # multi-character base-prefixed spellings ("0x2", "0b10") occupy distinct token codes.
    decimal_code = lambda v: select(v, [(i, ord("0") + i) for i in range(10)], -1)
    guard("direct decimal VArray length", And(size >= 0, size < 10, length >= 0, length < 10),
          And(same, decimal_code(length) == decimal_code(size)), lambda v: v == And(same, length == size),
          ("ignore array length", same))
    for idx, spelling in enumerate(("0x2", "0b10"), start=100):
        finding("VArray " + spelling, size == 2, size == int(spelling, 0),
                idx != decimal_code(size))


@model
def TryOutlineColdRaiseBlock():
    # Attribute transfer at live-in index i after the operand and alloca checks.
    arg, ptr, layout, permitted, parent = Bools("argument pointer layout forward parentNoAlias")
    space, i, j = Ints("addressSpace helperIndex parentIndex")
    eligible = And(arg, ptr, space == 0)
    def transfer(index, allow):
        return (If(And(eligible, layout), index, -1),
                If(And(eligible, allow, parent), index, -1))
    def spec(t):
        l, a = t
        return And(l == If(Or(Not(eligible), Not(layout)), -1, i),
                   a == If(Or(Not(eligible), Not(parent), Not(permitted)), -1, i))
    guard("remap parent ABI attributes", And(i >= 0, j >= 0, space >= 0),
          transfer(i, permitted), spec, ("retain parent slot", transfer(j, permitted)),
          ("bypass noalias policy", transfer(i, True)))


@model
def ArenaCGTypeLayouts_Build():
    # Resolved, statically sized VArray element with known alignment.
    size, abi, elem = Ints("allocSize abiAlign elementAlign")
    def spec(v):
        return And((v == -1) == (size >= 2**32),
                   Implies(v != -1, And(v >= abi, v >= elem, Or(v == abi, v == elem))))
    align = maximum(abi, elem)
    guard("VArray size and alignment", And(size >= 0, abi > 0, elem > 0),
          If(size > 0xffffffff, -1, align), spec,
          ("lose element alignment", If(size > 0xffffffff, -1, abi)),
          ("permit 4 GiB", If(size > 2**32, -1, align)))


@model
def IRBuilder2_CreateBinaryTyped():
    x, k = BitVecs("operand shift", 8)
    unsigned = Bool("unsigned")
    out = If(unsigned, LShR(x, k), x >> k)
    # Independent 16-bit reference: extend first, shift logically, retain low byte.
    wide = If(unsigned, ZeroExt(8, x), SignExt(8, x))
    expected = Extract(7, 0, LShR(wide, ZeroExt(8, k)))
    guard("signed and unsigned i8 right shift", And(k >= 0, k < 8), out,
          lambda v: v == expected, ("always logical", LShR(x, k)),
          ("always arithmetic", x >> k))


@model
def GetOverflowIntrinsicInfo():
    ops = "ADD SUB MUL DIV MOD POW NEG INC DEC".split()
    expr = "ADD SUB MUL DIV MOD EXP NEG".split()
    modes = "THROWING SATURATING WRAPPING CHECKED".split()
    rows = re.findall(r'IntrinsicKind.OVERFLOW_(\w+)_(\w+)\).*?ExprKind\.(\w+), OverflowStrategy\.(\w+)', body)
    require(len(rows) == 36, "overflow dispatch size")
    mapping = [(4 * ops.index(op) + modes.index(mode), 4 * expr.index(kind) + modes.index(strategy))
               for mode, op, kind, strategy in rows]
    tag = Int("overflowTag")
    op = tag / 4
    actual = select(tag, mapping)
    expected = 4 * If(op >= 7, op - 7, op) + tag % 4
    guard("36 overflow op/strategy pairs", And(tag >= 0, tag < 36), actual,
          lambda v: v == expected, ("decrement as add", If(op == 8, tag % 4, actual)),
          ("checked as wrapping", If(tag % 4 == 3, actual - 1, actual)))


@model
def InlineCandidate():
    # After common exclusions. safeLink means internal, linkonce_odr or weak_odr.
    imp, inst, safe, owner, dynamic, generic, concrete = Bools(
        "imported instantiated safeLink owner dynamicStruct genericOwner concrete")
    primal, ctor, static = Bools("primal constructor static")
    copy = And(Not(primal), Not(And(ctor, Not(static))))
    def decision(link_ok, resolved):
        return If(And(imp, Not(inst), Not(link_ok)), False,
                  If(Not(owner), copy, If(dynamic, False, If(Not(generic), True,
                     And(copy, inst, resolved)))))
    allowed = And(Or(Not(imp), inst, safe),
                  Or(And(Not(owner), copy), And(owner, Not(dynamic), Not(generic)),
                     And(owner, Not(dynamic), generic, copy, inst, concrete)))
    guard("import and generic owner gates", And(Not(And(ctor, primal)), Implies(generic, owner),
          Implies(dynamic, owner)), decision(safe, concrete), lambda v: v == allowed,
          ("import any linkage", decision(True, concrete)),
          ("allow open generics", decision(safe, True)))


@model
def Linux_CJNATIVE_HasClosedWPDInputs():
    # One arbitrary object and one library. The other options and inputs passed.
    bc, local, foreign, pure, resolved, so, lib, disabled = Bools(
        "bc frontend foreign pure resolved shared pureLib reflectionDisabled")
    def close(inspect, check_lib):
        return If(Not(bc), False, If(And(inspect, Not(pure)), False,
                  If(resolved, If(Or(so, Not(check_lib)), False, disabled), False)))
    ok = And(bc, Or(And(local, Not(foreign)), pure), resolved, Not(so), lib, disabled)
    inspect = Or(Not(local), foreign)
    guard("object trust and static library closure", True, close(inspect, lib),
          lambda v: v == ok, ("trust foreign frontend input", close(Not(local), lib)),
          ("skip purity on libraries", close(inspect, True)))


@model
def Wasm_CJNATIVE_GenerateLinking():
    debug, strip, threads, js, shared = Bools("debug strip threads JS shared")
    no_entry = Or(js, shared)
    compression = And(Not(debug), Not(threads))
    args = (no_entry, Not(no_entry), And(no_entry, Not(js)), And(no_entry, shared),
            Or(Not(debug), strip), compression)
    def spec(t):
        no, crt, dynamic, init, stripped, compressed = t
        return And(count(no, crt) == 1, crt == And(Not(js), Not(shared)),
                   dynamic == And(shared, Not(js)), init == shared,
                   Not(stripped) == And(debug, Not(strip)),
                   Not(compressed) == Or(debug, threads), Implies(compressed, stripped))
    guard("JS/WASI startup and relocations", True, args, spec,
          ("compress threaded output", (*args[:-1], Not(debug))),
          ("add command CRT to JS", (no_entry, Not(shared), *args[2:])))


@model
def GetLinkageTypeOfGlobalObject():
    # Pair the metadata and raw fallback tables using the spelling of each linkage.
    md = re.findall(r'case "(\w+)Linkage" => LLVMLinkage\.(\w+)', body)
    raw = re.findall(r'case (\d+) => LLVMLinkage\.(\w+)', body)
    labels = "External AvailableExternally LinkOnceAny LinkOnceODR WeakAny WeakODR Appending Internal Private ExternalWeak Common".split()
    codes = [0, 1, 2, 3, 5, 6, 7, 8, 9, 12, 14]
    require(len(md) == len(raw) == len(labels), "linkage table size")
    meta, code = Ints("metadata raw")
    # -1 absent, -2 malformed/throw; unrecognized raw codes fall back to External.
    parsed = select(meta, [(labels.index(k), labels.index(v)) for k, v in md], -2)
    fallback = select(code, [(int(k), labels.index(v)) for k, v in raw], 0)
    expected = If(meta < 0, select(code, zip(codes, range(11)), 0), If(meta < 11, meta, -2))
    guard("metadata precedence and raw fallback", And(meta >= -1, code >= 0),
          If(meta != -1, parsed, fallback), lambda v: v == expected,
          ("prefer raw linkage", fallback), ("swallow malformed metadata", If(parsed == -2, fallback, parsed)))


@model
def CGFunction_AddZeroInitForStructWithRefField():
    # Eligible entry alloca followed by a store to it, lines 352-361.
    debug, cleared, plain = Bools("debug memsetEmitted plainZero")
    opt = Int("optimization")
    value = BitVec("stored", 32)
    can_fold = And(Not(debug), Or(opt == 2, opt == 3))
    def spec(erase):
        final = If(erase, 0, value)
        return And(final == value, Implies(erase, And(cleared, plain, Not(debug), opt >= 2)),
                   Implies(And(cleared, plain, Not(debug), opt >= 2), erase))
    guard("zero-store elision", And(opt >= 0, opt <= 3, Implies(plain, value == 0)),
          And(can_fold, cleared, plain), spec,
          ("erase nonzero store", And(can_fold, cleared)),
          ("erase without replacement", And(can_fold, plain)))


@model
def CGPkgContext_IsRegisterABICandidate():
    # Remaining shape, attribute and owner exclusions are assumed to have passed.
    exe, public, private, internal, off, hidden, inst, generic, member, dyn = Bools(
        "exe public private internal reflectionOff noReflect instantiated genericDecl member dynamic")
    closed = And(exe, public)
    deny = And(Not(closed), Or(public, And(Not(private), Not(internal))))
    def eligible(bad_visibility, require_static):
        return Not(Or(bad_visibility, And(Not(off), Not(hidden)), inst != generic,
                      And(require_static, dyn)))
    spec = And(If(public, exe, Or(private, internal)), Or(off, hidden), inst == generic,
               Implies(dyn, And(Not(member), Not(inst))))
    guard("visibility, reflection and dynamic signatures", count(public, private, internal) <= 1,
          eligible(deny, Or(inst, member)), lambda v: v == spec,
          ("allow exported library ABI", eligible(And(Not(public), Not(private), Not(internal)), Or(inst, member))),
          ("permit dynamic member", eligible(deny, inst)))


@model
def WaitForAnyToolFuture_Linux():
    # Mixed process/thread path after successful pidfd and pipe creation.
    n, idx = Ints("processes eventIndex")
    has_pipe = Bool("threadPipe")
    nfds = n + If(has_pipe, 1, 0)
    domain = And(n >= 1, Or(n > 1, has_pipe), idx >= 0, idx < nfds)
    def spec(entry):
        return And((entry == -1) == And(has_pipe, idx == n),
                   Implies(idx < n, entry == idx), entry < n)
    guard("single poll event maps to process or wakeup", domain, If(idx < n, idx, -1), spec,
          ("index pipe as process", idx), ("fallback on wakeup", If(idx < n, idx, 0)))
    opened = Int("opened")
    error, gone = Bools("openError ESRCH")
    ready = If(And(error, gone), opened, -1)
    fallback = And(error, Not(gone))
    guard("pidfd open result", And(n >= 2, opened >= 0, opened <= n, error == (opened < n)),
          If(ready >= 0, ready, If(fallback, 0, -1)),
          lambda v: v == If(opened == n, -1, If(gone, opened, 0)),
          ("fallback on ESRCH", If(error, 0, -1)))


@model
def ArenaCGFunctionSignature_Build():
    # Non-C ABI result. A small register aggregate must be sized and aggregate.
    reg, wrapped, entry, header, method, static, inst, dyn = Bools(
        "reg wrapped wrapperEntry header method static instantiated dynamic")
    flags = BitVec("flags", 8)
    small, aggregate, sized, generic = Bools("small aggregate sized generic")
    direct = And(reg, Not(wrapped), Not(entry), Not(header), Not(method), Not(static),
                 Not(inst), flags & 3 == 0, Not(dyn))
    def lower(use_reg, unsized):
        # 0 ordinary, 1 direct aggregate, 2 sret AS0, 3 sret AS1.
        return If(And(use_reg, small), 1, If(Or(aggregate, Not(sized)), If(unsized, 3, 2), 0))
    def spec(v):
        blocked = Or(Not(reg), wrapped, entry, header, method, static, inst, dyn, flags & 3 != 0)
        return And((v == 1) == And(small, Not(blocked)), (v == 0) == And(sized, Not(aggregate)),
                   (v == 3) == And(Not(sized), Not(generic)), v >= 0, v <= 3)
    unsized = And(Not(sized), Not(generic))
    guard("direct aggregate and sret address space", Implies(small, And(aggregate, sized)),
          lower(direct, unsized), spec, ("bypass wrappers", lower(reg, unsized)),
          ("treat generic as dynamic sret", lower(direct, Not(sized))))


@model
def MarkColdExitAccessorInlineHint():
    hot, calls, cold = Ints("hot calls cold")
    loop = Bool("cycle")
    # Prefix counts are monotone, so the final upper bounds imply all prefix checks.
    base = And(hot <= constant("COLD_EXIT_HINT_MAX_HOT_INSTS"),
               calls <= constant("COLD_EXIT_DISPATCHER_MAX_CALLS"), cold != 0)
    dispatch = hot <= constant("COLD_EXIT_DISPATCHER_MAX_HOT_INSTS")
    def decide(budget, cyclic):
        return And(base, Not(And(calls > 0, Or(Not(budget), cyclic))))
    expected = And(cold > 0, Or(And(calls == 0, hot <= 256),
                                And(calls > 0, calls <= 4, hot <= 96, Not(loop))))
    guard("cold exit dispatcher budget", And(hot >= calls, calls >= 0, cold >= 0),
          decide(dispatch, loop), lambda v: v == expected,
          ("allow cyclic dispatcher", decide(dispatch, False)),
          ("use leaf budget", decide(True, loop)))


@model
def IRBuilder2_TryCopySmallScalarSubaggregate():
    # Struct with three scalar leaves. Source and destination may be subobjects
    # of the same AS0 allocation. Read every leaf before performing any store.
    mem = Array("memory", IntSort(), IntSort())
    src, dst, i = Ints("src dst observed")
    def copy(interleave):
        result = mem
        for k in range(3):
            snapshot = result if interleave else mem
            result = Store(result, dst + k, snapshot[src + k])
        return result[i]
    spec = If(And(i >= dst, i < dst + 3), mem[src + i - dst], mem[i])
    guard("overlap-safe leaf transfer", And(src >= 0, dst >= 0, i >= 0),
          copy(False), lambda v: v == spec, ("store before next load", copy(True)))


@model
def WaitForAnyToolFuture_macOS():
    # Two distinct PIDs, first two returned kevents. User events can share a PID's number.
    a, b, x, y = Ints("pid0 pid1 ident0 ident1")
    proc0, proc1 = Bools("procEvent0 procEvent1")
    def match(p, is_proc):
        return If(is_proc, If(p == a, 0, If(p == b, 1, -1)), -1)
    first, second = match(x, proc0), match(y, proc1)
    valid0 = And(proc0, Or(x == a, x == b))
    valid1 = And(proc1, Or(y == a, y == b))
    def spec(v):
        return And((v == -1) == Not(Or(valid0, valid1)),
                   Implies(valid0, v == If(x == a, 0, 1)),
                   Implies(And(Not(valid0), valid1), v == If(y == a, 0, 1)))
    events = And(a > 1, b > 1, a != b, If(proc0, Or(x == a, x == b), x == 1),
                 If(proc1, Or(y == a, y == b), y == 1), x != y)
    guard("first matching EVFILT_PROC", events,
          If(first >= 0, first, second), spec,
          ("stop at user wakeup", first),
          ("last ready PID wins", If(second >= 0, second, first)))


@model
def P3ComponentEncoder_AsyncBuiltin():
    names = table("P3_ASYNC_FUNCS")
    cases = re.findall(r'case "([^"]+)" =>', body)
    require(len(names) == len(cases) == 24 and set(cases) == set(names), "async slots")
    actions = "new read write cancel-read cancel-write drop-readable drop-writable".split()
    rows, types, expected = [], [], []
    for name, expr in re.findall(r'case "((?:stream|future)-[^"]+)" => (.+)', body):
        slot = names.index(name)
        code = int(re.search(r"0x[0-9a-f]+", expr)[0], 16)
        rows.append((slot, code))
        types.append((slot, int(re.search(r'\b(stream|future)\b', expr)[1] == 'future')))
        kind, _, action = name.split("-", 2)
        expected.append((slot, (0x15 if kind == "future" else 0x0e) + actions.index(action)))
    require(len(rows) == 14, "expected seven operations per resource")
    i = Int("asyncSlot")
    opcode, ty = select(i, rows), select(i, types)
    def spec(t):
        op, resource = t
        return And(op == select(i, expected), (resource == 1) == (op >= 0x15))
    guard("stream/future opcodes and resource types", Or(*[i == j for j, _ in rows]),
          (opcode, ty), spec, ("cancel write as read", (If(opcode == 0x12, 0x11, opcode), ty)),
          ("reuse stream type", (opcode, 0)))


@model
def SplitCallGraph_Coalesce():
    # One union step shared by dominant and affinity edges, distinct current roots.
    a, b, x, y, cap = Ints("rootA rootB sizeA sizeB cap")
    def merge(bound, root):
        join = x + y <= bound
        return (If(join, root, a), If(join, root, b), If(join, x + y, x), If(join, 0, y))
    def spec(t):
        ra, rb, live_a, live_b = t
        return And((ra == rb) == And(x + y <= cap, x + y <= 4096),
                   ra <= a, rb <= b, live_a + live_b == x + y,
                   Implies(ra == rb, And(live_b == 0, live_a <= cap, live_a <= 4096)))
    # live_a is the surviving cluster charge on union, irrespective of root order.
    bounded = minimum(cap, constant("CGU_COALESCE_MAX_WOPS"))
    guard("bounded deterministic union", And(a >= 0, b >= 0, a != b, x > 0, y > 0, cap > 0),
          merge(bounded, minimum(a, b)), spec,
          ("drop absolute cap", merge(cap, minimum(a, b))),
          ("choose larger root", merge(bounded, maximum(a, b))))


@model
def DIBuilder_CreateParameter():
    env, obj, this, trivial, sized, ptr, option, wrapper = Bools(
        "env object this trivialEnum sizedGeneric pointer refOption pointerWrapper")
    skip = And(env, obj)
    indirect = And(Not(trivial), Not(sized), ptr)
    def emit(wrap, opt):
        deref = If(this, Or(And(Not(trivial), Not(sized)), wrap),
                   If(indirect, And(Not(env), Not(opt)), wrap))
        return (If(skip, 0, 1), And(Not(skip), deref))
    def spec(t):
        delta, deref = t
        return And(delta == If(skip, 0, 1),
                   Implies(skip, Not(deref)),
                   Implies(this, deref == Or(wrapper, Not(Or(trivial, sized)))),
                   Implies(And(Not(this), indirect), deref == Not(Or(env, option))),
                   Implies(And(Not(skip), Not(this), Not(indirect)), deref == wrapper))
    guard("parameter numbering and DW_OP_deref", And(Not(And(env, this)), Implies(option, indirect),
          Implies(sized, ptr), Not(And(sized, trivial))), emit(wrapper, option), spec,
          ("dereference reference option", emit(wrapper, False)),
          ("forget pointer wrapper", emit(False, option)))


@model
def TryResolveConstantInt():
    # Cast of a recursively resolved integer. LLVMConstInt truncates to dstW.
    src, dst = Ints("sourceWidth targetWidth")
    signed = Bool("signed")
    bits = BitVec("bits", 64)
    widths = (8, 16, 32, 64)
    def mask(w):
        return select(w, [(k, BitVecVal((1 << k) - 1, 64)) for k in widths], BitVecVal(0, 64))
    valid = And(Or(*[src == k for k in widths]), Or(*[dst == k for k in widths]),
                bits & mask(src) == bits)
    fold = If(dst <= src, True, Not(signed))
    value = If(dst <= src, bits & mask(dst), bits & mask(src))
    def spec(t):
        resolved, v = t
        return And(Not(resolved) == And(signed, dst > src),
                   Implies(resolved, v == bits & mask(dst)))
    guard("integer cast folding", valid, (fold, value), spec,
          ("zero extend signed widening", (True, value)),
          ("omit truncation", (fold, bits)))


@model
def CastValueToType():
    # After identity/generic/enum cases, value -> object reference.
    nothing = Bool("nothing")
    payload = BitVec("payload", 32)
    def box(allocate, store):
        return (If(allocate, 1, 0), If(store, 1, 0), If(store, payload, 0))
    def spec(t):
        allocations, writes, result = t
        return And(allocations == writes, (allocations == 0) == nothing,
                   Implies(Not(nothing), result == payload))
    guard("boxing and Nothing", True, box(Not(nothing), Not(nothing)), spec,
          ("allocate for Nothing", box(True, True)), ("lose payload write", box(Not(nothing), False)))


def main():
    global current, source, body
    start = monotonic()
    rows = json.loads(MANIFEST.read_text(encoding="utf-8"))["anchors"]
    require(len(rows) == len(MODELS) == 35 and {a["model"] for a in rows} == MODELS.keys(),
            "model/manifest mismatch")
    seen = set()
    for row in rows:
        current = row["model"]
        symbol, = row["symbols"]
        path = row["path"]
        site = path, row["line"]
        require(site not in seen and row["repo"] == "cjcj" and
                re.fullmatch(r"packages/(codegen|driver|frontend)/src/\w+\.cj", path), site)
        seen.add(site)
        source = (ROOT / path).read_bytes().decode("utf-8")
        lines = source.splitlines(keepends=True)
        begin = row["line"] - 1
        body = "".join(lines[begin:row["end_line"]])
        require(hashlib.sha256(body.encode()).hexdigest() == row["sha256"], f"source drift at {site}")
        platform = {543: "_Linux", 688: "_macOS"} if symbol == "WaitForAnyToolFuture" else {}
        require(current == symbol.replace(".", "_") + platform.get(row["line"], "") and
                "func " + symbol.split(".")[-1] + "(" in lines[begin], f"wrong declaration at {site}")
        print(f"MODEL {current}")
        prior = PROOFS
        MODELS[current]()
        require(PROOFS > prior, f"empty model {current}")
    require(MUTANTS >= 25 and MUTANTS >= PROOFS, "missing negative controls")
    print(f"[PASS] {len(seen)} declarations, {PROOFS} nonvacuous SMT proofs, "
          f"{MUTANTS} mutants rejected, {FINDINGS} finding witnesses, {monotonic()-start:.3f}s")


if __name__ == "__main__":
    main()
