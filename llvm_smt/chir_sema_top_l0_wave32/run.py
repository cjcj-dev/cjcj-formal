#!/usr/bin/env python3
"""Wave 32: guard-level Z3 models for the next 50 uncovered chir/sema L0 symbols.

CJCJ_ROOT selects the cjcj checkout (read-only). Every model names source fragments
that must occur inside the anchored symbol, so a source change fails the run instead
of leaving a stale proof. The models cover the named guard, not the whole function.
Kinds of check: theorem (negation unsat), mutant (same property, mutated code, must
be sat), finding (the current code violates its contract, must be sat).
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from z3 import *

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT") or HERE.parents[2] / "cjcj").resolve()
TIMEOUT_MS = 5000
START = time.monotonic()
ANCHORS = {a["rank"]: a for a in json.loads((HERE / "anchors.json").read_text())["anchors"]}
counts = dict(theorem=0, mutant=0, finding=0)
ranks = dict(theorem=set(), mutant=set())
errors = []
witnesses = {}
texts = {}


def squash(s):
    return re.sub(r"\s+", "", s)


def lines(rel):
    if rel not in texts:
        texts[rel] = (ROOT / rel).read_text(encoding="utf-8").split("\n")
    return texts[rel]


def body(rank):
    a = ANCHORS[rank]
    return "\n".join(re.sub(r"//.*", "", x) for x in lines(a["file"])[a["line"] - 1:a["end"]])


def need(rank, *frags):
    text = squash(body(rank))
    for f in frags:
        if squash(f) not in text:
            errors.append(f"#{rank} {ANCHORS[rank]['symbols'][0]}: source fragment missing: {f}")


def need_at(rel, line, frag):
    if squash(frag) not in squash(lines(rel)[line - 1]):
        errors.append(f"{rel}:{line}: expected {frag}")


def solve(expr):
    s = Solver()
    s.set("timeout", TIMEOUT_MS)
    s.add(expr)
    return s.check(), s


def check(rank, name, prop, code, *mutants, pre=True):
    """prop(code) must be valid under pre, prop(mutant) must not be."""
    r, s = solve(And(pre, Not(prop(code))))
    counts["theorem"] += 1
    ranks["theorem"].add(rank)
    if r != unsat:
        errors.append(f"#{rank} theorem {name}: {r} {s.model() if r == sat else ''}")
    else:
        print(f"[PASS] s{rank:02d} {name} UNSAT")
    # The premise itself has to be satisfiable, otherwise the proof is vacuous.
    if solve(pre)[0] != sat:
        errors.append(f"#{rank} theorem {name}: vacuous premise")
    for i, m in enumerate(mutants):
        r, _ = solve(And(pre, Not(prop(m))))
        counts["mutant"] += 1
        ranks["mutant"].add(rank)
        if r != sat:
            errors.append(f"#{rank} mutant {name}/{i}: {r}, not killed")
        else:
            print(f"[NEG] s{rank:02d} {name}/{i} rejected (SAT)")


def finding(fid, expr, show):
    r, s = solve(expr)
    counts["finding"] += 1
    if r != sat:
        errors.append(f"{fid}: expected a SAT witness, got {r}")
        return
    m = s.model()
    witnesses[fid] = ", ".join(f"{k}={m.eval(v, model_completion=True)}" for k, v in show.items())


def arms(rank, rel=None):
    text = body(rank) if rel is None else "\n".join(re.sub(r"//.*", "", x) for x in lines(rel))
    out = []
    for keys, val in re.findall(r"case\s+(.*?)\s*=>\s*([^\n]*)", text):
        out += [(k.strip(), val.strip()) for k in keys.split("|")]
    return out


def table(rank, name, rows, injective=True, bound=None):
    """First-match semantics: each arm is reachable, and values identify keys."""
    rows = [r for r in rows if r[0] != "_"]
    if len(rows) < 30:
        errors.append(f"#{rank}: only {len(rows)} table arms parsed")
        return
    keys = {k: i for i, k in enumerate(dict.fromkeys(k for k, _ in rows))}
    vals = {v: i for i, v in enumerate(dict.fromkeys(v for _, v in rows))}
    if bound:
        vals = {v: int(v) for v in vals}
    pairs = [(keys[k], vals[v]) for k, v in rows]
    x, y = Ints("x y")

    def look(ps, q):
        e = IntVal(-1)
        for k, v in reversed(ps):
            e = If(q == k, IntVal(v), e)
        return e
    shadow = pairs[:5] + [(pairs[0][0], pairs[5][1])] + pairs[6:]
    check(rank, name + ".every_arm_reachable",
          lambda ps: And([look(ps, IntVal(k)) == v for k, v in ps]), pairs, shadow)
    if injective:
        dup = pairs[:5] + [(pairs[5][0], pairs[0][1])] + pairs[6:]
        check(rank, name + ".injective",
              lambda ps: Implies(And(look(ps, x) >= 0, look(ps, x) == look(ps, y)), x == y), pairs, dup)
    if bound:
        bad = pairs[:-1] + [(pairs[-1][0], bound)]
        check(rank, name + ".fits_two_words",
              lambda ps: Implies(look(ps, x) >= 0, look(ps, x) < bound), pairs, bad)


a, b, c, d = Bools("a b c d")
i, j, n, m = Ints("i j n m")

# ---- 1, 5, 13, 14, 40, 49: tables parsed from the checkout
table(1, "core_intrinsics", arms(1), injective=False)
table(5, "std_mangle", arms(5))
table(13, "attribute_index", arms(13), bound=128)
table(14, "attribute_name", arms(14))
table(40, "annotation_name", arms(40))
table(49, "overflow_intrinsics", arms(49))

# ---- 2 ArenaConstAnalysis.Evaluate
need(2, "let decisive = if (kind == ExprKind.OR) { 1u64 } else { 0u64 }",
     "(kind == ExprKind.MOD && rhs.IsConstant() && rhs.value == 1)",
     "operandTag != ArenaConstCell.Top && operandTag != ArenaConstCell.Float")
isor = Bool("isor")
check(2, "short_circuit", lambda dec: And(Implies(a == dec, dec == If(isor, Or(a, b), And(a, b))),
                                          Implies(b == dec, dec == If(isor, Or(a, b), And(a, b)))),
      If(isor, True, False), If(isor, False, True))
x8, y8 = BitVecs("x8 y8", 8)
check(2, "mod_one_is_zero", lambda k: Implies(y8 == k, SRem(x8, y8) == 0), BitVecVal(1, 8), BitVecVal(2, 8))
fx, isfloat = FP("fx", FPSort(5, 11)), Bool("isfloat")
check(2, "same_operand_equal", lambda fold: Implies(fold, If(isfloat, fpEQ(fx, fx), True)), Not(isfloat), BoolVal(True))

# ---- 3, 4 Collector
need(3, "expr.astKind != ASTKind.FOR_IN_EXPR && expr.astKind != ASTKind.SYNCHRONIZED_EXPR")
check(3, "special_exprs_keep_their_children", lambda descend: Implies(Or(i == 1, i == 2), Not(descend)),
      And(i != 1, i != 2), Or(i != 1, i != 2))
need(4, "let whileExpr = (node as WhileExpr) ?? return false")
check(4, "failed_cast_is_unhandled", lambda handled: Implies(handled, a), If(a, True, False), BoolVal(True))

# ---- 6 CheckInitialization
need(6, "node.TestAttr(Attribute.INITIALIZATION_CHECKED) && node.astKind != ASTKind.PACKAGE &&",
     "node.astKind != ASTKind.FILE && node.astKind != ASTKind.BLOCK")
check(6, "containers_are_revisited", lambda skip: Implies(skip, And(a, i != 0, i != 1, i != 2)),
      And(a, i != 0, i != 1, i != 2), And(a, i != 0, i != 1))

# ---- 7 TryInlineLambda
need(7, "if (UInt32(helperParams.size) + 1 != body.FirstSuccessor(call)) { return false }",
     "let formal = helperParams[Int64(index - 1)]", "calls.size > 1 && Expressions(body, lambdaGroup).size > 32")
check(7, "formal_index_in_bounds", lambda k: And(k >= 0, k < n), i - 1, i, pre=And(n >= 0, i >= 1, i < n + 1))
check(7, "duplicated_body_is_small", lambda rej: Implies(Not(rej), Or(i <= 1, n <= 32)),
      And(i > 1, n > 32), And(i > 2, n > 32))

# ---- 8 ArenaBytecodeBody.Instruction
need(8, "code.PushCell(max(0, count - 1))", "src >= 1 && src <= 17 && dst >= 1 && dst <= 17")
check(8, "literal_count_nonnegative", lambda v: v >= 0, If(n - 1 > 0, n - 1, 0), n - 1, pre=n >= 0)
check(8, "typecast_codes_in_table", lambda ok: Implies(ok, And(i >= 1, i <= 17, j >= 1, j <= 17)),
      And(i >= 1, i <= 17, j >= 1, j <= 17), And(i >= 1, i <= 17, j >= 1, j <= 18))

# ---- 9 ReconcileABIAll: operands are callee, [receiver type], data...
need(9, "let argStart = if (isDisp) { 2u32 } else { 1u32 }", "for (i in argStart..firstSucc)")
check(9, "scan_covers_exactly_data_operands", lambda st: (And(i >= st, i < n)) == And(i < n, i > 0, Implies(a, i != 1)),
      If(a, 2, 1), IntVal(1), IntVal(2), pre=And(i >= 0, n >= 0))

# ---- 10 LowerArkTSClasses
need(10, "{ classes.add(c) } else if (let Some(id) <- (d as InterfaceDecl) && IsArkTSPreparedInterface(id)) { interfaces.add(id) }")
check(10, "work_lists_disjoint", lambda p: Not(And(p[0], p[1])), (a, And(Not(a), b)), (a, b))

# ---- 11 BuildArenaPackageWithStats: position comparator
need(11, "return a.begin.fileID.compare(b.begin.fileID)",
     "if (a.begin != b.begin) { return if (a.begin < b.begin) { Ordering.LT } else { Ordering.GT } }")
f1, f2, p1, p2 = Ints("f1 f2 p1 p2")


def cmp(gt):
    def one(fa, pa, fb, pb):
        return If(fa != fb, If(fa < fb, -1, 1), If(pa != pb, If(pa < pb, -1, 1) if gt else IntVal(1), 0))
    return one


check(11, "location_order_antisymmetric", lambda f: f(f1, p1, f2, p2) == -f(f2, p2, f1, p1), cmp(True), cmp(False))

# ---- 12 ArenaEscapeGraph.Visit
need(12, "if (start < intrinsic && intrinsic < end) { ArenaEscapeReason.Reflection }")
check(12, "reflection_excludes_sentinels", lambda r: Implies(r, And(i != n, i != m)),
      And(n < i, i < m), And(n <= i, i < m), And(n < i, i <= m))

# ---- 15, 17, 18 closure conversion
INV = 0xFFFFFFFF
arr = Function("arr", IntSort(), IntSort())
need(15, "idx < preSpec.size && preSpec[idx] != ARENA_INVALID_ID", "idx < preConv.size && preConv[idx] != ARENA_INVALID_ID")
check(15, "cache_hit_is_in_bounds_and_valid", lambda hit: Implies(hit, And(i < n, arr(i) != INV)),
      And(i < n, arr(i) != INV), And(i <= n, arr(i) != INV), i < n, pre=And(i >= 0, n >= 0))
need(17, "if (target && !source) { Some(ExprKind.BOX) }")
check(17, "box_only_entering_closure_world", lambda box: Implies(box, And(a, Not(b))), And(a, Not(b)), a)
need(18, "idx >= cjFuncFlags.size || (cjFuncFlags[idx] & ccTypeArgsHaveCJFunc) == 0")
check(18, "converted_index_in_bounds", lambda ret: Implies(Not(ret), And(i < n, arr(i) != 0)),
      Or(i >= n, arr(i) == 0), Or(i > n, arr(i) == 0), pre=And(i >= 0, n >= 0))

# ---- 16 PerformDesugarAfterTypeCheck
need(16, "litConstExpr.siExpr.isSome() && Ty.IsTyCorrect(litConstExpr.GetTy())")
check(16, "interpolation_needs_correct_type", lambda go: Implies(go, And(a, b)), And(a, b), a)

# ---- 19 ArenaConstAnalysis.Visit
need(19, "selected == ARENA_INVALID_ID || selected == i",
     "if (i == body.FirstSuccessor(expr)) { initializedValue } else { unknown }")
sel = Int("sel")
check(19, "known_edge_joins_once", lambda f: Implies(And(sel != INV, f(i), f(j)), i == j),
      lambda k: Or(sel == INV, sel == k), lambda k: Or(sel == INV, sel <= k))
check(19, "init_fact_only_on_normal_edge", lambda keeps: Implies(keeps, i == n), i == n, i >= n)

# ---- 20 TryInlineInternal
need(20, "group.paramLen + 1 != body.FirstSuccessor(expr)", "count >= (if (optimizeSize) { 20 } else { 64 })")
check(20, "arity_matches", lambda miss: Implies(Not(miss), n == m - 1), n + 1 != m, n != m, pre=And(n >= 0, m >= 1))
check(20, "limited_budget", lambda stop: Implies(And(Not(a), Not(stop)), i < If(b, 20, 64)),
      And(Not(a), i >= If(b, 20, 64)), And(Not(a), i > If(b, 20, 64)))

# ---- 21 CheckExpression: ranges hold sign-biased ranks
need(21, "y.lo < rightNum.sign || rightNum.Bits(y.lo) >= num.width")
v8, w8 = BitVecs("v8 w8", 8)
rank_ = v8 ^ 0x80
check(21, "shift_finding_exact", lambda f: f == Or(v8 < 0, v8 >= w8),
      Or(ULT(rank_, 0x80), UGE(rank_ ^ 0x80, w8)), Or(ULT(rank_, 0x80), UGT(rank_ ^ 0x80, w8)), UGE(rank_, w8),
      pre=And(w8 >= 8, w8 <= 64))

# ---- 22 ArenaRangeAnalysis.Walk
need(22, "if (num.sign == 0) { rhsRange.lo > 0 } else { lhsRange.lo >= num.sign && rhsRange.lo > num.sign }")
lr, rr = x8 ^ 0x80, y8 ^ 0x80
check(22, "signed_mod_below_divisor", lambda g: Implies(g, And(SRem(x8, y8) < y8, SRem(x8, y8) >= 0)),
      And(UGE(lr, 0x80), UGT(rr, 0x80)), And(UGE(lr, 0x80), UGE(rr, 0x80)), UGT(rr, 0x80))
check(22, "unsigned_mod_below_divisor", lambda g: Implies(g, ULT(URem(x8, y8), y8)), UGT(y8, 0), UGE(y8, 0))

# ---- 23 WasmJsExportRecord.init
need(23, "initialPages >= 0 && initialPages <= maximumPages && maximumPages <= 65536")
check(23, "memory_fits_wasm32", lambda ok: Implies(ok, And(i >= 0, i * 65536 <= 2**32, i <= m)),
      And(i >= 0, i <= m, m <= 65536), And(i >= 0, i <= m, m <= 65537), And(i <= m, m <= 65536))

# ---- 24 PrepareTyArgsSynthesis
need(24, "stat.argTys.size != ce.args.size")
check(24, "argument_index_in_bounds", lambda stop: Implies(And(Not(stop), i >= 0, i < n), i < m), n != m, n < m)

# ---- 25 CollectExactTypes
need(25, "if (out.size >= 4) { return false }", "body.FirstSuccessor(def) == 2 && fuel > 2")
check(25, "at_most_four_types", lambda full: Implies(Not(full), n + 1 <= 4), n >= 4, n > 4, pre=And(n >= 0, n <= 4))
check(25, "nested_fuel_positive", lambda g: Implies(g, i - 2 > 0), i > 2, i >= 2)

# ---- 26 TranslateMemberAccessAsLeftValue
need(26, "readOnly = readOnly || !(maTarget as AstVarDecl).getOrThrow().isVar")
check(26, "readonly_is_sticky", lambda r: r == Or(a, Not(b)), Or(a, Not(b)), Not(b), And(a, Not(b)))

# ---- 27 ResolveX86RegSpec
need(27, "ParseRegisterNumber(numStr) && n >= 8 && n <= 15", "ParseRegisterNumber(spec[3..spec.size]) && n >= 0 && n <= 15")
check(27, "extended_gpr_number_exists", lambda ok: Implies(ok, And(n >= 8, n < 16)),
      And(n >= 8, n <= 15), And(n >= 8, n <= 16), And(n >= 0, n <= 15))

# ---- 28 RebindArenaPipelineMetadata
need(28, "if (!after.wireMetadata.hasModuleAsm && after.moduleInlineAsms.isEmpty())")
check(28, "existing_asm_not_overwritten", lambda copy: Implies(copy, And(Not(a), n == 0)),
      And(Not(a), n == 0), Or(Not(a), n == 0), pre=n >= 0)

# ---- 29 ArenaArrayNames.ArrayMethod
need(29, "offset < UInt64(members.len)", "UInt32(offset)")
off, ln = BitVec("off", 64), BitVec("ln", 32)
check(29, "member_offset_narrowing_exact",
      lambda g: Implies(g, And(ZeroExt(32, Extract(31, 0, off)) == off, ULT(Extract(31, 0, off), ln))),
      ULT(off, ZeroExt(32, ln)), ULE(off, ZeroExt(32, ln)), ULT(Extract(31, 0, off), ln))

# ---- 30 ExternDesugaring.ConvertOperands: a = funcDecl present, b = is constructor
need(30, "!(fb.funcDecl?.TestAnyAttr(Attribute.CONSTRUCTOR, Attribute.PRIMARY_CONSTRUCTOR) ?? false)")
check(30, "only_constructors_are_exempt", lambda conv: conv == Not(And(a, b)),
      Not(If(a, b, False)), Not(If(a, b, True)), If(a, b, False))

# ---- 31 EvaluateAsmConstExprImpl
need(31, "case TokenKind.SUB => Some(AsmConstVal(0u64 - v.bits, w, s))", "case TokenKind.NOT | TokenKind.BITNOT => Some(AsmConstVal(!v.bits, w, s))",
     "if (v.isSigned) { UInt64(SignExtendAsmBits(v.bits, v.width)) } else { MaskAsmBits(v.bits, v.width) }")
bits = BitVec("bits", 64)
low = Extract(7, 0, bits)
check(31, "wrapped_negation", lambda r: Extract(7, 0, r) == -low, 0 - bits, ~bits)


def sext(sign, w):
    masked = bits & ((1 << w) - 1)
    return If(masked & sign != 0, masked | BitVecVal(~((1 << w) - 1), 64), masked)


check(31, "sign_extension_i8", lambda r: r == SignExt(56, low), sext(1 << 7, 8), sext(1 << 8, 8))
check(31, "bitnot_i8", lambda r: Extract(7, 0, r) == ~low, ~bits, 0 - bits)

# ---- 32 IsFieldOperator
ops = re.findall(r'field == "([^"]+)"', body(32))
if len(ops) != 45:
    print(f"note: IsFieldOperator lists {len(ops)} spellings")
ids = {o: k for k, o in enumerate(dict.fromkeys(ops))}
check(32, "spellings_distinct", lambda p: And([Implies(i == k, Sum([If(i == ids[o], 1, 0) for o in p]) == 1)
                                              for k in ids.values()]), ops, ops[:-1] + [ops[0]])

# ---- 33 EstimateLayoutLowerBound
LIM = 2147483647
need(33, "total = SaturatingAdd(total, elemBound)", "if (varrayTy.size < 0)", "payloadOk && payload > maxPayload")
need_at("packages/sema/src/Utils.cj", 10, "ARRAY_ELEMENT_SIZE_LIMIT: Int64 = 2147483647")


def satadd(second):
    return If(Or(n > LIM, m > LIM), LIM + 1, If(n > LIM + 1 - m, LIM + 1, n + m) if second else n + m)


check(33, "saturating_add_is_min", lambda r: r == If(n + m > LIM, LIM + 1, n + m), satadd(True), satadd(False),
      pre=And(n >= 0, m >= 0))
check(33, "max_payload", lambda r: And(r >= n, Implies(a, r >= m)), If(And(a, m > n), m, n), If(And(a, m > n), n, m))

# ---- 34 LowerMethod
need(34, "p.assignment.isSome() && (iface || index)")
check(34, "optional_params_refused", lambda refuse: Implies(And(a, Or(b, c)), refuse), And(a, Or(b, c)), And(a, b, c))

# ---- 35, 41, 42 JS bridges
need(35, "if (types.isEmpty() && proxies.isEmpty()) { return }")
check(35, "early_return_loses_no_work", lambda ret: Implies(ret, n + m == 0), And(n == 0, m == 0), Or(n == 0, m == 0),
      pre=And(n >= 0, m >= 0))
need(41, 'let disposeName = if (hasDispose) { "__cj_wasm_dispose" } else { "dispose" }')
check(41, "dispose_name_fresh", lambda nm: Implies(a, nm != 0), If(a, 1, 0), If(a, 0, 1))
need(42, "if (d is StructDecl && !needsStructReceiver(d)) { records.add(n) }")
check(42, "records_have_no_receiver", lambda add: Implies(add, And(a, Not(b))), And(a, Not(b)), a)

# ---- 36 TranslateASTNode: a = node was remapped, b = UNSAFE block
need(36, "nodePtr != node || nodePtr.TestAttr(AstAttribute.UNSAFE)")
check(36, "remapped_or_unsafe_blocks", lambda g: Implies(Or(a, b), g), Or(a, b), And(a, b))

# ---- 37 CheckInlineBody
need(37, "IsInDeclWithAttribute(fd, Attribute.GENERIC) && !isPrivate", "let budget = if (!automatic)")
check(37, "budget_choice", lambda r: And((r == 0) == Not(a), (r == 1) == And(a, b, Not(c))),
      If(Not(a), 0, If(And(b, Not(c)), 1, 2)), If(Not(a), 0, If(b, 1, 2)))

# ---- 38 GenerateExtendGenericTypeMapping
need(38, "if (base.astKind != ASTKind.MEMBER_ACCESS)")
check(38, "only_member_access_continues", lambda stop: Implies(Not(stop), i == 7), i != 7, i == 7)

# ---- 39 ValidateAndLowerTemplate
need(39, "var closeIdx: Int64 = i + 1", "i = closeIdx + 1", "resolvedOpIdx < 0 || resolvedOpIdx >= operands.size")
check(39, "scanner_progress", lambda nx: And(nx > i, nx <= n), j + 1, j - 1, pre=And(i >= 0, j >= i + 1, j < n))
check(39, "operand_index_in_bounds", lambda rej: Implies(Not(rej), And(i >= 0, i < n)),
      Or(i < 0, i >= n), Or(i < 0, i > n), i >= n, pre=n >= 0)

# ---- 43 FlushDeferredReports: a = fallback site, b = same expr, c = same range
need(43, "if (site.isFallbackCallSite)", "if (!covered) { pending.add(site) }")
check(43, "only_fallbacks_are_dropped", lambda cov: And(Implies(Not(a), Not(cov)), Implies(And(a, Or(b, c)), cov)),
      And(a, Or(b, c)), Or(b, c), And(a, b))

# ---- 44 SnapshotIndex: a = tracked length, b = mutable cell, c = parameter, d = same block
need(44, "!arrayLengths[receiver] || cells[receiver] || (ArenaValueTag(src) != ARENA_PARAMETER && body.ReadLink(def).parent != block)")
check(44, "receiver_length_is_current", lambda rej: Implies(Not(rej), And(a, Not(b), Or(c, d))),
      Or(Not(a), b, And(Not(c), Not(d))), Or(Not(a), And(Not(c), Not(d))), Or(Not(a), b))

# ---- 45 CollectDead
need(45, "(UInt64(body.FunctionId()) << 32) | UInt64(b)")
g1, g2, h1, h2 = BitVecs("g1 g2 h1 h2", 32)
check(45, "block_key_injective",
      lambda sh: Implies((ZeroExt(32, g1) << sh | ZeroExt(32, h1)) == (ZeroExt(32, g2) << sh | ZeroExt(32, h2)),
                         And(g1 == g2, h1 == h2)), 32, 16)

# ---- 46 CollectLocalConstDecl: a = root is a global declaration, n = nesting entered
need(46, "repeat: if (rootIsGlobalDecl) { 0 } else { 1 }", "if (funcStack[0] != 0)")
check(46, "global_root_not_local", lambda st: ((st + n) != 0) == Or(Not(a), n > 0), If(a, 0, 1), If(a, 1, 0), pre=n >= 0)

# ---- 47 TranslateIntrinsicCall: CHIR IS_NULL yields "is not null"
need(47, "let isNullVal = emit.CreateUnaryExpression(ExprKind.NOT, resultTy, notNullVal, CurrentBlock())")
check(47, "is_null_polarity", lambda r: r == (off == 0), Not(off != 0), off != 0)

# ---- 48 InferRefExpr
need(48, "typeArgument)) && isWellTyped")
check(48, "ill_typed_argument_is_sticky", lambda r: Implies(Not(And(a, b)), Not(r)), And(a, b), a, Or(a, b))

# ---- 50 ArenaDevirtualization.Rewrite: signature arguments include the return type
need(50, "let firstArg = if (staticCall) { 2u32 } else { 1u32 }", "sig.argLen != dataEnd - firstArg + 1")
check(50, "arity_matches", lambda fa: Implies(i == n - fa + 1, i - 1 == n - If(a, 2, 1)), If(a, 2, 1), IntVal(1), pre=n >= 2)

# ==== inline assembly regression controls ====
ASM = "packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj"
UT = "packages/sema/src/Utils.cj"
need_at(ASM, 55, "acc = acc * 10 + Int64(b - b'0')")
need_at(ASM, 62, "s.size > 1 && s[0] == b'0'")
need_at(ASM, 117, "n >= 0 && n <= 15")
d0, d1 = Ints("d0 d1")
digits = And(d0 >= 0, d0 <= 9, d1 >= 0, d1 <= 9, n == 10 * d0 + d1)
check(27, "canonical_two_digit_register", lambda r: r == And(n >= 10, n <= 15),
      And(d0 != 0, n <= 15), n <= 15, pre=digits)
need_at(ASM, 910, "joined[i] >= 0x80u8")
need_at(ASM, 911, "out.append(joined[start..i])")
ch = BitVec("ch", 8)
converted = If(ULT(ch, 0x80), ch, Concat(BitVecVal(0b110000, 6), Extract(7, 6, ch)))
check(39, "preserve_template_bytes", lambda b: b == ch, ch, converted)
need_at(ASM, 521, "case TokenKind.NOT | TokenKind.BITNOT")
need_at("packages/parse/src/ParseExpr.cj", 346, "Seeing(TokenKind.SUB) || Seeing(TokenKind.NOT)")
tok = Int("tok")  # SUB, NOT, ADD, BITNOT
check(31, "parsed_unary_tokens_evaluated", lambda accepted: Implies(Or(tok == 0, tok == 1), accepted),
      Or(tok == 0, tok == 1, tok == 2, tok == 3), Or(tok == 0, tok == 2, tok == 3))
need_at(UT, 292, "TYPE_INT_NATIVE | TypeKind.TYPE_UINT_NATIVE => Some(PointerLayoutSize())")
need_at(UT, 278, "Is32BitPointer()) { 4 } else { 8 }")
need_at("packages/codegen/src/ArenaCGTypeLayouts.cj", 1153, "archType == ArchType.WASM32")
# a: 32-bit target. The estimate must never exceed the real pointer width.
real_width = If(a, 4, 8)
check(33, "pointer_width_is_a_lower_bound", lambda w: And(n * w <= n * real_width, w >= 4), If(a, 4, 8), IntVal(8),
      pre=And(n >= 0, n <= LIM))
need_at("packages/mangle/src/StdPkg.cj", 77, 'case "std.interop.arkts" => "cs"')
canon = dict(r for r in arms(5, "packages/mangle/src/StdPkg.cj") if r[0].startswith('"std.'))
local = dict(r for r in arms(5) if r[0] != "_")
names = sorted(canon)
agree = lambda rows: Or([And(i == k, BoolVal(canon[x] == rows.get(x))) for k, x in enumerate(names)])
check(5, "chir_table_matches_canonical_mangling", lambda r: Implies(And(i >= 0, i < len(names)), r), agree(local),
      agree({k: v for k, v in local.items() if k != '"std.interop.arkts"'}))
need_at("packages/sema/src/TypeCheckUtil.cj", 525, 'field == "%="')
need_at("packages/lex/src/Tokens.cj", 388, '"%="')
assign = ["+=", "-=", "*=", "**=", "/=", "%=", "<<=", ">>=", "&=", "|=", "^="]
covered = lambda known: Or([And(i == k, BoolVal(o in known)) for k, o in enumerate(assign)])
check(32, "compound_assignments_are_operator_fields", lambda r: Implies(And(i >= 0, i < len(assign)), r),
      covered(ops), covered([o for o in ops if o != "%="]))

for kind in ("theorem", "mutant"):
    absent = set(range(1, 51)) - ranks[kind]
    if absent:
        errors.append(f"symbols without a {kind}: {sorted(absent)}")
    if counts[kind] < 50:
        errors.append(f"only {counts[kind]} {kind}s")
for fid, w in witnesses.items():
    print(f"SAT {fid}: {w}")
for e in errors:
    print("FAIL", e)
elapsed = time.monotonic() - START
print(f"{'FAIL' if errors else 'PASS'}: {counts['theorem']} theorems, {counts['mutant']} mutants killed, "
      f"{counts['finding']} findings, {len(ANCHORS)} symbols, {elapsed:.2f}s")
sys.exit(1 if errors else 0)
