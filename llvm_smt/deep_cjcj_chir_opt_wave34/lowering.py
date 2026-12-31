"""Source-bound arithmetic, conversion and ABI lemmas for codegen."""
from core import *

WIDTHS = (8, 16, 32, 64)


def overflow(name):
    return cg('OverflowDispatcher', name)


def cast(name):
    return cg('TypeCastImpl', name)


def layout(name):
    return cg('ArenaCGTypeLayouts', name)


def powers():
    gate = cg('ArithmeticOpImpl', 'SmallPowerExponent').need(
        'if (!IsConstantNonNegativeBelow', 'LLVMConstIntGetZExtValue(value)')
    limit = gate.num(r'Below\(value, (\d+)u64')
    valid = overflow('IsConstantNonNegativeBelow').need(
        'constantVal.isNull() || unsafe { LLVMSelfhostIsConstantInt(constantVal) } == 0',
        'width == 0u32 || width > 64u32', 'width == 64u32) { UInt64.Max }',
        '(bits & signBit) == 0u64')
    sign = 64 - valid.num(r'signBit = 1u64 << UInt64\(width - (\d+)u32')
    below = UCMP[valid.get(r'bits ([<>]=?) limit')]
    e = z.BitVec('exponent', 64)
    literal = z.Bool('integer_constant')
    def eligible(bound):
        accept = z.And(literal, e & (1 << sign) == 0, below(e, bound))
        return accept == z.And(literal, z.ULE(e, 8))
    register(gate, 'power_literal_gate', 'expand exactly integer literals 0 through 8 at i64',
             'admit the ninth power', True, eligible(limit), eligible(limit+1))

    fast = cg('ArithmeticOpImpl', 'CreateFastPowerCallForInt64PowerUInt64').need(
        'Some(exponent) <- SmallPowerExponent(rightVal.GetRawValue())',
        'EmitSmallIntegerPower(irBuilder, leftVal.GetRawValue(), exponent, None) return value')
    checked = overflow('GenerateOverflowCheckPow').need('SmallPowerExponent(rhsValue)',
        'EmitSmallIntegerPower(irBuilder, lhsValue, exponent, Some(lhs))',
        'EmitOverflowCheck(irBuilder, overflow, { => value }')
    product = overflow('EmitPowerProduct').need(
        'GenerateOverflowCheckedFunc(ir, ExprKind.MUL, lhs, a, b)',
        'CreateOr(earlierOverflow, ir.CreateExtractValue(pair, 1u32))',
        'return (ir.CreateExtractValue(pair, 0u32), overflow)',
        'return (ir.CreateBinary(ExprKind.MUL, a, b), earlierOverflow)')
    rec = overflow('EmitSmallIntegerPower').need(
        'exponent == 0', 'exponent == 1) { return (base, ir.GetFalse()) }',
        'half, half, earlierOverflow)', 'return (square, overflow)',
        'square, base, overflow)')
    one = rec.num(r'LLVMTypeOf\(base\), (\d+)u64')
    half = rec.num(r'exponent / (\d+)')
    parity = rec.num(r'exponent % (\d+) == 0')
    # The same extracted tree operates over residues, integers and costs.
    def tree(x, n, mul, skip_odd=False):
        if n < 2:
            return x if n else one
        h = tree(x, n//half, mul, skip_odd)
        square = mul(h, h)
        return square if n % parity == 0 or skip_odd else mul(square, x)

    x = z.BitVec('base', 64)
    def modular(skip):
        return z.And(*[tree(x, n, operator.mul, skip) == repeated(x, n)
                       for n in range(limit)])
    register(fast, 'power_wrapping', 'every expanded i64 tree equals the linear product modulo 2^64',
             'drop odd multiply', True, modular(False), modular(True), x == 2)

    # Cost counts the shared recursive call only once.
    def budget(duplicate):
        def cost(n, depth):
            if not depth:
                return z.If(z.ULE(n, 1), 0, 5)
            return z.If(z.ULE(n, 1), 0, duplicate * cost(z.UDiv(n, half), depth-1)
                        + 1 + z.If(z.URem(n, parity) == 0, 0, 1))
        return cost(e, 3) <= 4
    register(rec, 'power_product_budget', 'the shared half-power needs at most four multiplies',
             'recompute half for the second operand', z.ULT(e, limit), budget(1), budget(2))

    # Every exact signed i64 product fits i128. Quantify over the entire
    # wider domain so the flag lemma is independent of multiplier circuits.
    wide = z.BitVec('wide_product', 128)
    earlier = z.Bool('earlier')
    loss = wide != z.SignExt(64, low(wide, 64))
    def sticky(flag):
        return z.Not(flag) == z.And(z.Not(earlier), inside(wide, -2**63, 2**63-1))
    register(product, 'power_sticky_overflow', 'success requires both a clean prefix and a fitting signed product',
             'discard earlier overflow', True, sticky(z.Or(earlier, loss)), sticky(loss),
             z.And(earlier, wide == 0))

    # After the first overflow the sticky bit makes later operands irrelevant
    # to this predicate. Thus exact products may replace wrapped products here.
    base = z.Int('base_int')
    lo, hi = -2**63, 2**63-1
    def exact_flags(omit_last):
        checks = []
        for n in range(2, limit):
            flags = []
            def multiply(a, b):
                flags.append(z.Not(inside(a*b, lo, hi)))
                return a*b
            tree(base, n, multiply)
            flags_to_test = flags[:-1] if omit_last else flags
            checks.append(z.Or(*flags_to_test) == z.Not(inside(repeated(base, n), lo, hi)))
        return z.And(*checks)
    register(checked, 'power_checked_range', 'sticky flags exactly detect out-of-range mathematical i64 powers 2..8',
             'omit final product check', inside(base, lo, hi), exact_flags(False), exact_flags(True),
             base == 2**32)

    sat = overflow('SaturationLimit').need('ir.CreateOr(ir.CreateICmp(LLVMIntPredicate.SGT, left, zero)',
        'LLVMIntPredicate.EQ, parity', 'ir.CreateSelect(positive')
    mask = sat.num(r'parity = .*?LLVMConstInt\(expTy, (\d+)u64')
    def endpoints(bit):
        return z.And(*[z.Implies(z.Not(inside(repeated(base, n), lo, hi)),
                        z.If(z.Or(base > 0, n & bit == 0), hi, lo) ==
                        clamp(repeated(base, n), lo, hi)) for n in range(2, limit)])
    register(sat, 'power_saturation', 'overflow endpoints match clamped signed powers including negative odd powers',
             'test second parity bit', inside(base, lo, hi), endpoints(mask), endpoints(2), base == -2**32)

    fallback = cg('ArithmeticOpImpl', 'HandleExponentIsPositive').need(
        'CreateLShr(irBuilder, exponent, codeGenOne)', 'CreateMul(irBuilder, tmp, tmp)',
        'CreateAnd(irBuilder, exponent, codeGenOne)', 'CreateRet(CreateMul(irBuilder, base, tmp))')
    step = fallback.num(r'LLVMTypeOf\(exponent\), (\d+)u64')
    def decomposition(shift):
        q = z.LShR(e, shift)
        return z.And(z.ULT(q, e), 2*z.ZeroExt(1, q)+z.ZeroExt(1, e & step) == z.ZeroExt(1, e))
    register(fallback, 'power_dynamic_step', 'fallback square and odd factor reconstruct a strictly decreasing exponent',
             'shift by two', z.UGE(e, limit), decomposition(step), decomposition(2))


def repeated(x, n):
    value = 1
    for _ in range(n):
        value *= x
    return value


def shifts_and_division():
    guard = cg('ArithmeticOpImpl', 'EmitShiftCountGuard').need(
        'CreateCondBr(outOfRange, blocks[0], ok)', 'CreateCondBr(isNegative, blocks[1], tooLarge)')
    high = PRED[guard.get(r'LLVMIntPredicate\.(\w+), count, width')]
    negative = PRED[guard.get(r'LLVMIntPredicate\.(\w+), count, zero')]
    count = z.BitVec('count', 64)
    signed = z.Bool('signed_count')
    def classify(test):
        value = z.If(signed, z.SignExt(1, count), z.ZeroExt(1, count))
        return z.And(*[z.If(test(count, w), z.If(z.And(signed, negative(count, 0)), -1, 1), 0)
                       == z.If(value < 0, -1, z.If(value >= w, 1, 0)) for w in WIDTHS])
    register(guard, 'shift_exception_partition', 'all four widths distinguish valid, negative and oversized counts',
             'use signed range comparison', True, classify(high), classify(operator.ge))

    mask_guard = overflow('IsProvenInBoundsShiftCount').need(
        'def.Kind() == ExprKind.BITAND', 'for (idx in 0..2)', 'IsConstantNonNegativeBelow(c, leftBitWidth)')
    mask = z.BitVec('shift_mask', 64)
    def bounded(op):
        return z.And(*[z.Implies(z.ULT(mask, w), z.ULT(op(count, mask), w)) for w in WIDTHS])
    register(mask_guard, 'shift_mask_bound', 'either constant AND operand below width bounds the full shift count',
             'recognize OR instead', True, bounded(operator.and_), bounded(operator.or_))

    div = overflow('GenerateOverflowDivOrMod').need(
        'LLVMIntPredicate.EQ, lhsValue, minValue', 'LLVMIntPredicate.EQ, rhsValue, negativeOne',
        'let overflowFlag = irBuilder.CreateAnd(', 'LLVMConstInt(elemLLVMType, allBits, 1)')
    cutoff, top, dec = map(lambda s: int(s, 0), div.get(
        r'minBits = if \(bitWidth >= (\d+)u32\) { (0x\w+?)u64 } else { 1u64 << UInt64\(bitWidth - (\d+)u32'))
    all_dec = div.num(r'allBits = .*?\(1u64 << UInt64\(bitWidth\)\) - (\d+)u64')
    checked = overflow('EmitCheckedDivOrMod').need('EmitIntegerOption(ir, option, overflow, value)')
    safe = checked.num(r'CreateSelect\(overflow, unsafe { LLVMConstInt\(LLVMTypeOf\(right\), (\d+)u64')
    def division(w, delta, substitute=None):
        x, y = z.BitVecs('lhs rhs', w)
        minimum = top if w >= cutoff else 1 << (w-delta)
        ones = -1 if w >= cutoff else (1 << w)-all_dec
        flag = z.And(x == minimum, y == ones)
        special = z.And(x == -(1 << (w-1)), y == -1)
        if substitute is None:
            return flag == special
        divisor = z.If(flag, bv(substitute, w), y)
        return z.And((divisor == 0) == (y == 0),
                     z.Not(z.And(x == -(1 << (w-1)), divisor == -1)),
                     z.Implies(z.Not(flag), divisor == y))
    def all_widths(delta, substitute=None):
        return z.And(*[division(w, delta, substitute) for w in WIDTHS])
    register(div, 'div_min_width', 'guard singles out MIN and minus one at every signed width',
             'move narrow sign bit down', True, all_widths(dec), all_widths(2))
    register(checked, 'div_checked_substitution', 'checked div/rem avoids poison while preserving zero and normal divisors',
             'substitute zero for overflow', True, all_widths(dec, safe), all_widths(dec, 0))

    bypass = overflow('TryBypassSignedRemainder').need('ExprKind.BITAND, nonnegative, smaller',
        'CreateStore(lhs, resultSlot)', 'CreateAnd(nonnegative, irBuilder.CreateAnd(positive, singleBit))',
        'CreateAnd(rhs, mask)', 'CreateStore(irBuilder.CreateAnd(lhs, mask), resultSlot)')
    nonneg = PRED[bypass.get(r'LLVMIntPredicate\.(\w+), lhs, irBuilder.GetInt64\(0\)')]
    smaller = PRED[bypass.get(r'LLVMIntPredicate\.(\w+), lhs, rhs')]
    x, y = z.Ints('dividend divisor')
    def short(test):
        return z.Implies(z.And(nonneg(x, 0), test(x, y)), z.And(y > 0, x % y == x))
    register(bypass, 'rem_shortcut', 'in-range fast return equals truncating remainder and excludes zero',
             'allow equality', z.And(inside(x, -2**63, 2**63-1), inside(y, -2**63, 2**63-1)),
             short(smaller), short(operator.le), z.And(x == 1, y == 1))
    a, d = z.BitVecs('dividend divisor', 64)
    delta = bypass.num(r'ExprKind.SUB, rhs, irBuilder.GetInt64\((\d+)\)')
    positive = PRED[bypass.get(r'LLVMIntPredicate\.(\w+), rhs, irBuilder.GetInt64\(0\)')]
    def single(k):
        return z.And(positive(d, 0), d & (d-k) == 0) == z.Or(*[d == 1 << i for i in range(63)])
    register(bypass, 'rem_power_recognition', 'bit test accepts exactly positive signed i64 powers of two',
             'subtract two', True, single(delta), single(2))
    def residue(k):
        return z.And(*[(a & ((1 << i)-k)) == z.SRem(a, bv(1 << i, 64)) for i in range(63)])
    register(bypass, 'rem_mask_value', 'masking equals signed remainder for all 63 positive power divisors',
             'use divisor as mask', nonneg(a, 0), residue(delta), residue(0), a == 1)


def strategies():
    neg = overflow('GenerateOverflowCheckedFunc').need('prefix + "sub.with.overflow"',
        'args.add(lhsValue) if (kind != ExprKind.NEG)')
    zero = neg.num(r'LLVMConstInt\(operandType, (\d+)u64')
    x, y = z.BitVecs('x y', 32)
    def negate(start):
        result = bv(start, 33) - z.SignExt(1, x)
        return z.And((result != z.SignExt(1, low(result, 32))) == (x == -2**31),
                     low(result, 32) == ~x+1)
    register(neg, 'negation_checked', 'subtraction encodes negation with unique signed minimum overflow',
             'subtract from one', True, negate(zero), negate(1))

    opt = overflow('EmitIntegerOption').need('CreateStore(none,', 'CreateSelect(none, zero, value)')
    tag, payload = map(int, opt.get(r'slot, (\d+)u32\)\) .*?slot, (\d+)u32'))
    empty = opt.num(r'LLVMTypeOf\(value\), (\d+)u64')
    # Independent reference: signed addition overflows iff the sign changes
    # with two like-signed inputs. Model stores as zero-extended logical slots.
    wide = z.SignExt(1, x) + z.SignExt(1, y)
    none = wide != z.SignExt(1, low(wide, 32))
    overflowed = z.And((x ^ y) >= 0, (x ^ (x+y)) < 0)
    mem = z.Array('option', z.IntSort(), z.BitVecSort(32))
    def option(slot):
        marked = z.Store(mem, tag, z.If(none, bv(1, 32), bv(0, 32)))
        out = z.Store(marked, slot, z.If(none, bv(empty, 32), x+y))
        return z.And(out[0] == z.If(overflowed, bv(1, 32), bv(0, 32)),
                     out[1] == z.If(overflowed, bv(0, 32), x+y))
    register(opt, 'option_checked_add', 'checked sum has independent sign test tag and zero inactive payload',
             'overwrite tag with payload', True, option(payload), option(tag))

    sat = overflow('SaturationLimit').need('ExprKind.BITXOR, left, right',
        'LLVMConstInt(ty, signBit - 1u64, 0)', 'LLVMConstInt(ty, signBit, 0)')
    select = overflow('EmitOverflowCheck').need('CreateSelect(overflowFlag, limit, loadValue())')
    pred = PRED[sat.get(r'LLVMIntPredicate\.(\w+), signs, zero')]
    a, b = z.Ints('multiplicand multiplier')
    exact = a*b
    # The sign of a bitwise XOR is exactly the XOR of the two sign bits.
    def saturate(negative):
        lo, hi = -2**63, 2**63-1
        limit = z.If(pred(z.If(negative, -1, 0), 0), hi, lo)
        result = z.If(inside(exact, lo, hi), exact, limit)
        return result == clamp(exact, lo, hi)
    register(select, 'multiply_saturating', 'signed i64 product selects the correct limit or exact value',
             'ignore right sign', z.And(inside(a, -2**63, 2**63-1), inside(b, -2**63, 2**63-1)),
             saturate(z.Xor(a < 0, b < 0)), saturate(a < 0), z.And(a == 2**62, b == -3))

    branch = select.get(r'CreateCondBr\(expectedFlag, blocks\[(\d+)\], blocks\[(\d+)\]')
    select.need('MakeBlockNameList("normal", "overflow")', 'SetInsertPoint(blocks[1])',
                'CreateOverflowOrArithmeticException', 'SetInsertPoint(blocks[0]) return loadValue()')
    def normal(edges):
        return (z.If(none, *map(int, edges)) == 0) == z.Not(overflowed)
    register(select, 'throwing_add_successor', 'only representable signed additions reach the normal result',
             'reverse cold and normal edges', True, normal(branch), normal(branch[::-1]))


def conversions():
    ranks = Body('packages/chir/src/Enums.cj', 'TypeKindIndex')
    lower = cast('GenerateCondCheckLowerBound').need(
        'IsUInt2Int(sourceTy, targetTy)) { return irBuilder.GetTrue()',
        'GetIntMaxOrMin(irBuilder, targetTy, false)', 'LLVMTypeOf(sourceValue), 0u64, 0')
    upper = cast('GenerateCondCheckUpperBound').need(
        'NeedsUIntToIntConversion(', 'NeedsIntToUIntConversion(',
        'CreateZExtOrTrunc(sourceValue, targetLLVMType)', 'GetUIntMax(irBuilder, targetTy)',
        'GetIntMaxOrMin(irBuilder, targetTy, true)')
    conv = cast('GenerateIntegerConversionExpr').need('if (sourceTy.IsSigned())',
        'GenerateCondCheckLowerBound(', 'GenerateCondCheckUpperBound(',
        'GenerateOverflowSaturatingBasicBlock(', 'GenerateOverflowThrowingBasicBlock(irBuilder, None')
    extensions = re.findall(r'builder.Create([SZ])ExtOrTrunc\(', conv)
    throwing = cast('GenerateOverflowThrowingBasicBlock').need(
        'CreateCondBr(checkLowerBound(), lowerBoundOK, lowerBoundOverflow)',
        'CreateCondBr(checkUpperBound(), upperBoundOK, upperBoundOverflow)',
        'SetInsertPoint(upperBoundOK) let typecastValue = typecast(irBuilder)')
    sat = cast('GenerateOverflowSaturatingBasicBlock').need(
        '[upperBoundOK, lowerBoundOverflow, upperBoundOverflow]',
        'GetIntMaxOrMin(irBuilder, targetTy, false)', 'GetIntMaxOrMin(irBuilder, targetTy, true)')
    incoming = sat.get(r'AddIncoming\(result, ArrayList<LLVMValueRef>\(\[(.*?)\]').split(', ')
    def rank(kind):
        return int(capture(r'^(\d+)', ranks.case('TYPE_'+kind)))

    def compare_width(src, dst):
        if src.startswith('U') == dst.startswith('U'):
            return None
        rule = cast('NeedsUIntToIntConversion' if src.startswith('U') else 'NeedsIntToUIntConversion')
        try:
            arm = rule.case('TYPE_'+src)
        except ValueError:
            return rule.case('_').startswith('true')
        op, kind = capture(r'TypeKindIndex\(targetTyKind\) (>=?) TypeKindIndex\(TypeKind.TYPE_(\w+)\)', arm)
        return CMP[op](rank(dst), rank(kind))

    # A common 65-bit signed domain contains every signed and unsigned source.
    # The implementation compares in the source or target width as selected
    # by the two conversion helpers. Check all 64 pairs, including equal types.
    checks = {key: [[], []] for key in ['i2i', 'i2ui', 'ui2i', 'ui2ui', 'wrap', 'throw']}
    for s in WIDTHS:
        x = z.BitVec('input'+str(s), s)
        saturation = [[], []]
        for t in WIDTHS:
            for signed in (True, False):
                src = ('INT' if signed else 'UINT') + str(s)
                value = resize(x, 65, signed)
                extend = extensions[0 if signed else 1] == 'S'
                bits = resize(x, t, extend)
                for target_signed in (True, False):
                    dst = ('INT' if target_signed else 'UINT') + str(t)
                    key = ('i' if signed else 'ui')+'2'+('i' if target_signed else 'ui')
                    lo, hi = (-2**(t-1), 2**(t-1)-1) if target_signed else (0, 2**t-1)
                    fits = inside(value, lo, hi)
                    wider = signed == target_signed and rank(dst) > rank(src)
                    width = t if compare_width(src, dst) else s
                    operand = resize(x, width)
                    low_ok = z.BoolVal(True)
                    if signed and not wider:
                        pred = PRED[lower.get(r'LLVMIntPredicate\.(\w+), minValue, sourceValue, name: "'+key+r'.lower"')]
                        low_ok = pred(bv(lo, s), x)
                    pred = PRED[upper.get(r'LLVMIntPredicate\.(\w+), \w+, maxVal, name: "'+key+r'.upper"')]
                    high_ok = z.BoolVal(True) if wider else pred(operand, bv(hi, width))
                    accepted = z.And(low_ok, high_ok)
                    reduced = z.BoolVal(True) if wider else pred(operand, bv(hi-1, width))
                    checks[key][0].append(accepted == fits)
                    checks[key][1].append(z.And(low_ok, reduced) == fits)
                    arms = dict(typecastValue=bits, retMin=bv(lo, t), retMax=bv(hi, t))
                    ok, under, over = [arms[k] for k in incoming]
                    for mutant in (0, 1):
                        raw = resize(x, t, not extend) if mutant else bits
                        checks['wrap'][mutant].append(raw == low(value, t))
                        result = z.If(low_ok, z.If(high_ok, ok, over), over if mutant else under)
                        saturation[mutant].append(result == low(clamp(value, lo, hi), t))
                        commit = low_ok if mutant else accepted
                        checks['throw'][mutant].append(z.And(commit == fits,
                            z.Implies(commit, resize(bits, 65, target_signed) == value)))
        register(sat, f'cast_saturating_from_{s}', f'clamp signed or unsigned {s}-bit inputs to every integer target',
                 'take maximum on underflow', True, z.And(*saturation[0]), z.And(*saturation[1]))
    for key, (fixed, mutant) in checks.items():
        body, summary, change = {
            'wrap': (conv, 'extension or truncation gives exact low bits', 'invert extension signedness'),
            'throw': (throwing, 'throwing success preserves exact value iff representable', 'skip upper guard')
        }.get(key, (upper, key+' guards characterize representability', 'lower the upper endpoint by one'))
        register(body, 'cast_'+key, summary+' across all integer widths', change,
                 True, z.And(*fixed), z.And(*mutant))


def scalars():
    finite = cast('GenerateCondCheckInfiniteOrNaN').need('CreateBitCast(sourceValue, integerType)',
        'CreateAnd(integerValue, exponentValue)')
    pred = PRED[finite.get(r'LLVMIntPredicate\.(\w+), andValue, exponentValue')]
    def classify(drop):
        tests = []
        for w, fp in [(16, z.Float16()), (32, z.Float32()), (64, z.Float64())]:
            mask = finite.num(fr'TYPE_FLOAT{w}\] = \({w}u32, (0x[0-9A-F]+)u64, unsafe {{ LLVMInt{w}Type')
            mask &= mask-1 if drop else mask
            raw = z.BitVec('float'+str(w), w)
            val = z.fpBVToFP(raw, fp)
            tests.append(pred(raw & mask, mask) == z.Not(z.Or(z.fpIsInf(val), z.fpIsNaN(val))))
        return z.And(*tests)
    register(finite, 'cast_finite', 'IEEE half, single and double bit masks exclude all infinities and NaNs',
             'omit low exponent bit', True, classify(False), classify(True))

    rune = cast('GenerateUnicodeScalarValueCheck').need('TYPE_UINT8) { return }',
        'TYPE_INT8 || sourceTyKind == TypeKind.TYPE_INT16) { compareResult = cond1',
        'TYPE_UINT16) { compareResult = combo1', 'CreateCondBr(compareResult, throwBlock, endBlock)',
        'CreateOr(combo2, cond4)', 'CreateOr(combo1, cond3)')
    bounds = [rune.num(fr'bound{i} = unsafe {{ LLVMConstInt\(llvmType, (\w+?)u64') for i in range(1, 5)]
    preds = [PRED[k] for k in re.findall(r'LLVMIntPredicate\.(\w+), sourceValue, bound\d', rune)]
    out = cast('GenerateIntegerToRuneTypeCast').need('GenerateUnicodeScalarValueCheck(',
        'GetUInt32CGType', 'CreateZExtOrTrunc(sourceValue, targetType.GetLLVMType())')
    def valid(surrogate):
        tests = []
        for w in WIDTHS:
            v = z.BitVec('code'+str(w), w)
            for signed in (True, False):
                n = resize(v, 65, signed)
                scalar = z.Or(inside(n, 0, 0xd7ff), inside(n, 0xe000, 0x10ffff))
                comparisons = preds[:4] if signed else preds[4:]
                bad = [op(v, c) for op, c in zip(comparisons, [bounds[0], surrogate, bounds[2], bounds[3]] if signed
                                                  else [surrogate, bounds[2], bounds[3]])]
                if signed:
                    reject = bad[0] if w <= 16 else z.Or(bad[0], z.And(bad[1], bad[2]), bad[3])
                else:
                    reject = z.BoolVal(False) if w == 8 else z.Or(z.And(bad[0], bad[1]), z.And(w > 16, bad[2]))
                tests.append(z.Not(reject) == scalar)
        return z.And(*tests)
    register(rune, 'rune_scalar_domain', 'integer guards admit exactly Unicode scalar values at every width',
             'admit first surrogate', True, valid(bounds[1]), valid(bounds[1]+1))
    code = z.BitVec('u16_code', 16)
    signed = out.get(r'Create([SZ])ExtOrTrunc') == 'S'
    def point(sign):
        return resize(code, 32, sign) == z.Concat(bv(0, 16), code)
    register(out, 'rune_preserve_value', 'accepted unsigned 16-bit values retain their full code point',
             'sign extend unsigned input', z.Or(z.ULE(code, bounds[1]), z.UGE(code, bounds[2])),
             point(signed), point(not signed))


def globals_and_guards():
    gv = cg('EmitGlobalVariableIR', 'GlobalVariableGeneratorImpl.EmitIR').need(
        'if (!quickGVs.contains(chirGV)) { continue }', 'LLVMGlobalGetValueType(rawGlobal)',
        'max(cgMod.GetPrefTypeAlignment(unsafe { LLVMTypeOf(rawGlobal) }), cgMod.GetABITypeAlignment(storageType))',
        'GetArenaCGType(chirTy).GetAlign()', 'GetLLVMTypeAlignment(storageType)',
        'preferredAlignment != 0u32', 'LLVMSetAlignment(rawGlobal, preferredAlignment)')
    ptr = cg('IRBuilder', 'IRBuilder2.GetPtrSize').need('target.Is32BitPointer()')
    small, large = map(int, ptr.get(r'{ (\d+)u64 } else { (\d+)u64 }'))
    wide = z.Bool('target64')
    # Natural pointer preference on the two ABIs. Zero denotes absent metadata.
    p = z.If(wide, large, small)
    abi, chir, override = z.Ints('storage_abi chir_alignment llvm_alignment')
    pre = z.And(inside(abi, 1, 2**32-1), inside(chir, 0, 2**32-1), inside(override, 0, 2**32-1))
    first = CMP[gv.get(r'UInt32\(typeAlignment\) ([<>]+) preferredAlignment')]
    second = CMP[gv.get(r'if \(typeAlignment ([<>]+) preferredAlignment')]
    def align(start, explicit, custom):
        result = z.If(first(explicit, start), explicit, start)
        return z.If(second(custom, result), custom, result)
    result = align(mx(p, abi), chir, override)
    def covers(a):
        return z.And(a >= abi, a >= p)
    register(gv, 'global_storage_alignment', 'pointer preference and stored value ABI are both lower bounds',
             'use pointer preference alone', pre, covers(result), covers(align(p, chir, override)),
             z.And(z.Not(wide), abi == 8, chir == 0, override == 0))
    def least(a):
        return z.And(a >= chir, a >= override, z.Or(a == p, a == abi, a == chir, a == override))
    register(gv, 'global_explicit_alignment', 'both optional alignment promises hold without inventing a larger alignment',
             'lose per-storage override', pre, least(result), least(align(mx(p, abi), chir, 0)))

    gv.need('var needZeroSizeGuard = false', '!needZeroSizeGuard && unsafe { LLVMIsGlobalConstant(rawGlobal) } == 0',
            '!initValue.isNull() && unsafe { LLVMIsNull(initValue) } != 0', '&& needZeroSizeGuard) { AppendZeroSizeGVGuard')
    test, size = gv.get(r'GetTypeSize\(unsafe { LLVMGlobalGetValueType\(rawGlobal\) }\) (==|!=) (\d+)u64')
    cmp, minimum = gv.get(r'splitNum (>=?) (\d+) &&')
    split = z.Int('shards')
    old, local, const, init, zero = z.Bools('prefix_has_bss local constant initializer null_value')
    storage = z.BitVec('storage', 64)
    candidate = z.And(local, z.Not(const), init, zero)
    def latch(previous):
        return z.If(z.And(z.Not(previous), candidate), CMP[test](storage, int(size)), previous)
    expected = z.Or(old, z.And(candidate, storage == 0))
    register(gv, 'global_guard_latch', 'one scan step preserves the existential zero-sized mutable BSS invariant',
             'reset latch before each global', True, latch(old) == expected, latch(False) == expected)
    def emit(bound):
        return z.And(CMP[cmp](split, bound), latch(old)) == z.And(split >= 2, expected)
    register(gv, 'global_guard_shards', 'only split modules containing a qualifying global request a guard',
             'include a single module', split >= 1, emit(int(minimum)), emit(0))

    guard = cg('EmitGlobalVariableIR', 'AppendZeroSizeGVGuard').need('LLVMConstNull(guardType)',
        'if (guardGlobal.isNull())', 'LLVMLinkage.Internal', 'AddLLVMUsedVars(ZERO_SIZE_GV_GUARD)')
    bits = guard.num(r'let guardType = unsafe { LLVMInt(\d+)TypeInContext')
    alignment = guard.num(r'LLVMSetAlignment\(guardGlobal, (\d+)u32')
    end = z.Int('old_bss_end')
    def extent(a):
        start = ((end+a-1)/a)*a
        return z.And(start == end, start + bits//8 == end+1)
    register(guard, 'global_guard_extent', 'a trailing guard extends even an odd BSS end by exactly one byte',
             'force two-byte guard alignment', end >= 0, extent(alignment), extent(2))


def alignment():
    rounding = cg('CGUtils', 'AlignedUpTo', 192).need('align != 0u64', '/ align) * align')
    bias = rounding.num(r'offset \+ align - (\d+)u64')
    size = z.BitVec('size', 64)
    # Include packed, pointer-sized, and over-aligned records. Exclude
    # unrepresentable intermediate sums in the source UInt64 expression.
    alignments = (1, 2, 4, 8, 16, 32, 64)
    pre = z.ULE(size, 2**64-1-max(alignments))
    def rounded(a, k=bias):
        return z.UDiv(size+a-k, a)*a
    def minimal(k):
        return z.And(*[z.And(z.UGE(rounded(a, k), size), z.ULT(rounded(a, k)-size, a),
                             (rounded(a, k) & (a-1)) == 0) for a in alignments])
    register(rounding, 'abi_round_up', 'rounding yields the least aligned UInt64 offset at or above the input',
             'round exact multiples up again', pre, minimal(bias), minimal(0))

    padding = layout('AppendStructAlignmentPadding').need('if (packed) { 1 } else { 0 }',
        'GetTypeAllocSize(temporary)', 'AlignedUpTo(size, UInt64(alignment)) - size',
        'if (padding != 0)', 'LLVMArrayType(LLVMInt8TypeInContext(ctx.raw), UInt32(padding))')
    def padded(extra):
        tests = []
        for a in alignments:
            count = low(rounded(a)-size, 32)
            new = size + z.If(count == 0, bv(0, 64), resize(count, 64)+extra)
            tests.append(new == (size+a-1) & -a)
        return z.And(*tests)
    register(padding, 'abi_tail_padding', '32-bit byte array count closes the gap to requested alignment',
             'append one extra byte', pre, padded(0), padded(1))

    wrap = layout('AlignedStructFieldType').need('LLVMVectorType(byteType, UInt32(alignment))',
        'fields.value.write(fieldType)', '(fields.value + 1).write(alignmentMember)')
    length = wrap.num(r'LLVMArrayType\(alignedType, (\d+)u32')
    skip = CMP[wrap.get(r'if \(alignment ([<>=]+) UInt64\(data.GetABITypeAlignment')]
    # ABI model: an array of N vectors has size N*a and alignment a.
    def wrapper(n):
        tests = []
        for a in (4, 8, 16, 32):
            for natural in (4, 8):
                extent = rounded(natural)
                result = extent if skip(a, natural) else ((extent+a-1) & -a)+n*a
                required = max(natural, a)
                tests.append(result == (size+required-1) & -required)
        return z.And(*tests)
    register(wrap, 'abi_field_wrapper', 'over-alignment member raises stride without adding a vector of storage',
             'use a one-element alignment member', pre, wrapper(length), wrapper(1))

    at = cg('IRBuilderMemory', 'IRBuilder2.AlignmentAtOffset').need(
        'offset % UInt64(result) != 0u64', 'var result = alignment', 'return result')
    floor = at.num(r'while \(result > (\d+)u32')
    step = at.num(r'result /= (\d+)u32')
    def reduce(a, offset, stop=floor):
        if a <= stop:
            return bv(a, 64)
        return z.If(z.URem(offset, a) == 0, bv(a, 64), reduce(a//step, offset, stop))
    def greatest(stop):
        # gcd(power of two, offset) is the low bit of alignment | offset.
        return z.And(*[reduce(a, size, stop) == ((size | a) & -(size | a)) for a in alignments])
    register(at, 'abi_offset_gcd', 'halving computes the greatest guaranteed alignment at a byte offset',
             'stop at two bytes', True, greatest(floor), greatest(2))

    gep = cg('IRBuilderMemory', 'IRBuilder2.GetAddressAlignment').need(
        'AlignmentAtOffset(alignment, cgMod.GetOffsetOfElement(element, field))',
        'LLVMConstIntGetZExtValue(operand) } % UInt64(alignment)',
        'AlignmentAtOffset(alignment, (stride % UInt64(alignment)) * factor)')
    unknown = gep.num(r'% UInt64\(alignment\) } else { (\d+)u64')
    idx = z.BitVec('index', 64)
    def stride_at(a, factor):
        return reduce(a, z.URem(size, a)*factor)
    def exact(change):
        return z.And(*[stride_at(a, z.URem(idx, a)+change) == reduce(a, size*idx) for a in (4, 8, 16)])
    register(gep, 'abi_gep_constant', 'reducing both factors preserves alignment for signed and wrapping indices',
             'advance index by one', True, exact(0), exact(1))
    def dynamic(factor):
        return z.And(*[z.ULE(stride_at(a, factor), reduce(a, size*idx)) for a in (4, 8, 16)])
    register(gep, 'abi_gep_dynamic', 'unit factor gives a conservative alignment for every dynamic index',
             'assume an even index', True, dynamic(unknown), dynamic(2))


def offsets():
    gep = cg('IRBuilderMemory', 'IRBuilder2.IsFreshHeapAllocPayloadPointer').need(
        'fieldOffset = cgMod.GetOffsetOfElement(element, field)', 'totalOffset += fieldOffset',
        'totalOffset += elemSize * idxVal', 'if (idxVal > maxOffset)', 'return totalOffset >= headerSize')
    threshold, narrow, wide = map(int, gep.get(
        r'GetPtrSize\(\) == (\d+)u64\) { UInt64\(Int(\d+).Max\) } else { UInt64\(Int(\d+).Max\) }'))
    reject = CMP[gep.get(r'fieldOffset ([<>]=?) maxOffset - totalOffset')]
    excess = CMP[gep.get(r'idxVal ([<>]=?) \(maxOffset - totalOffset\) / elemSize')]
    total, offset, index = z.Ints('current_offset field_offset index')
    for width in (32, 64):
        maximum = (1 << ((narrow if width//8 == threshold else wide)-1))-1
        spec_max = 2**(width-1)-1
        def guard(limit):
            return z.Not(reject(offset, limit-total)) == (total+offset <= spec_max)
        register(gep, f'abi_struct_offset_{width}', f'field addition accepts exactly nonnegative signed i{width} totals',
                 'compare against unsigned maximum', z.And(inside(total, 0, spec_max), inside(offset, 0, 2**64-1)),
                 guard(maximum), guard(2**width-1))
        def guard_product(remaining):
            return z.And(*[z.Not(excess(index, remaining/s))
                           == (total+s*index <= spec_max) for s in (1, 3, width//8, 16, 24)])
        register(gep, f'abi_index_stride_{width}', f'pre-multiply test accounts for prior i{width} offsets including odd strides',
                 'ignore accumulated offset', z.And(inside(total, 0, spec_max), inside(index, 0, maximum)),
                 guard_product(maximum-total), guard_product(z.IntVal(maximum)))

    sign = gep.num(r'idxVal >> \(idxWidth - (\d+)u32')
    def backward(k):
        tests = []
        for w in WIDTHS:
            value = z.BitVec('idx'+str(w), w)
            tests.append((z.LShR(resize(value, 64), w-k) != 0) == (value < 0))
        return z.And(*tests)
    register(gep, 'abi_signed_gep_index', 'reject negative constant indices before extending to target pointer width',
             'shift out sign bit', True, backward(sign), backward(0))

    native = cg('IRBuilder', 'IRBuilder2.GetSizetLLVMType').need('target.Is32BitPointer()')
    w32, w64 = map(int, re.findall(r'LLVMInt(\d+)TypeInContext', native))
    indexed = cg('IRBuilderMemory', 'IRBuilder2.CreateIndexedGEP').need('target.Is32BitPointer()',
        'word = GetSizetLLVMType()', 'operands.Copy(addressIndices)')
    extension = indexed.get(r'native.add\(Create([ZS])ExtOrTrunc') == 'S'
    def address(sign_extend):
        tests = []
        for w in WIDTHS:
            value = z.BitVec('gep_operand'+str(w), w)
            # LLVM itself sign-extends/truncates unmodified 64-bit-target indices.
            full = resize(value, w64, True)
            tests.append(resize(value, w32, sign_extend) == low(full, 32))
        return z.And(*tests)
    register(indexed, 'abi_gep_narrowing', '32-bit address formation preserves the low word of signed i64 indices',
             'zero extend narrow negative indices', True, address(extension), address(False))


def records():
    reorder = layout('ArenaCGTypeLayouts.TryReorderStructFields').need(
        'rightAlign.compare(leftAlign)', 'left.compare(right)', 'HasNonNullRefAtStart(ty, ArenaCGTypeLayout(original',
        '!HasNonNullRefAtStart(ty, ArenaCGTypeLayout(reordered')
    reject = CMP[reorder.get(r'reorderedSize ([>=]+) originalSize')]
    before, after = z.Ints('original_size reordered_size')
    old, new = z.Bools('original_niche reordered_niche')
    def choose(check):
        use = z.Not(z.Or(reject(after, before), z.And(check, old, z.Not(new))))
        return z.And(z.If(use, after, before) <= before, z.Implies(old, z.If(use, new, old)),
                     use == z.And(after < before, z.Implies(old, new)))
    register(reorder, 'abi_reorder_niche', 'accept exactly strictly smaller layouts preserving any offset-zero reference',
             'omit the niche guard', z.And(before >= 0, after >= 0), choose(True), choose(False))

    inverse = layout('StructFieldOrder.init').need('for (physical in 0..physicalToLogical.size)',
        'logicalToPhysical[Int64(physicalToLogical[physical])] = UInt32(physical)')
    layout('ArenaCGTypeLayout.PhysicalFieldIndex').need('order.logicalToPhysical[Int64(logical)]', '?? logical')
    layout('ArenaCGTypeLayout.LogicalFieldIndex').need('order.physicalToLogical[Int64(physical)]', '?? physical')
    layout('ArenaCGTypeLayouts.FinishRecord').need('fields.size >= 3', 'fields[Int64(order.physicalToLogical[physical])]')
    # All permutations at the smallest reorderable arity, including non-involutions.
    order = z.Array('order', z.IntSort(), z.IntSort())
    i = z.Int('slot')
    fields = [order[k] for k in range(3)]
    pre = z.And(inside(i, 0, 2), z.Distinct(*fields), *[inside(k, 0, 2) for k in fields])
    def invert(skip):
        inv = z.K(z.IntSort(), 0)
        for k in range(3-skip):
            inv = z.Store(inv, order[k], k)
        return inv
    inv = invert(0)
    def bijection(mapping):
        return z.And(mapping[order[i]] == i, order[mapping[i]] == i)
    register(inverse, 'abi_field_permutation', 'both index round trips hold for every three-field permutation',
             'skip the last physical field', pre, bijection(inv), bijection(invert(1)))

    info = cg('ArenaCGTypeInfos', 'ArenaCGTypeInfos.DefineConcrete').need(
        'GetOffsetOfElement(layout.layoutType, UInt32(i))', 'LLVMConstInt(i32, offset, 0)')
    cg('ArenaCGTypeInfos', 'ArenaCGTypeInfos.Fields').need('members[Int64(layout.LogicalFieldIndex(UInt32(i)))]')
    di = cg('DIBuilder', 'DIBuilder.CreateStructMemberType').need('layout.PhysicalFieldIndex(UInt32(idx))',
        'GetOffsetOfElement(cgType, physical)')
    scale = di.num(r'GetOffsetOfElement\(cgType, physical\) \* (\d+)u64')
    header = di.num(r'boxTy.isSome\(\)\) { (\d+)u64')
    boxed = z.Bool('boxed')
    offsets = z.Array('field_offsets', z.IntSort(), z.BitVecSort(64))
    fit = z.And(pre, *[z.ULE(offsets[k], 2**32-1) for k in range(3)])
    def metadata(slot):
        return z.And(order[slot] == i, resize(low(offsets[slot], 32), 64) == offsets[inv[i]])
    register(info, 'abi_metadata_pair', 'each logical member recovers its type and byte offset from physical metadata',
             'index physical tables by logical slot', fit, metadata(inv[i]), metadata(i))
    def debug(slot):
        bit_offset = offsets[slot]*scale + z.If(boxed, bv(header, 64), bv(0, 64))
        return bit_offset == (resize(low(offsets[i], 32), 64)+z.If(boxed, bv(8, 64), bv(0, 64)))*8
    register(di, 'abi_debug_offset', 'boxed and unboxed debug bits agree with physical TypeInfo byte offsets',
             'omit inverse permutation', fit, debug(inv[order[i]]), debug(order[i]))


def type_info():
    body = cg('CGCommonDef', 'ArenaCGType.GetOrCreateTypeInfoType').need(
        'TypeInfoLayout.FieldCount', 'SetStructTypeBody(result, body)')
    cg('CGUtils', 'SetStructTypeBody').need('packed!: Bool = false', '(bodyPtr.value + idx).write(body[idx])')
    # RuntimeLayout is generated data, not a function declaration. Pin it as
    # an additional dependency of the actual codegen body.
    path = CG+'RuntimeLayout.cj'
    lines, _ = source(path)
    raw = '\n'.join(lines)
    pins[path] = dict(sha256=hashlib.sha256(raw.encode()).hexdigest())
    data = {k: int(v) for k, v in re.findall(r'static let (\w+): U?Int64 = (\d+)', raw)}
    assignments = re.findall(r'body\[TypeInfoLayout\.(\w+)Index\] = (\w+)', body)
    if sorted(data[name+'Index'] for name, _ in assignments) != list(range(data['FieldCount'])):
        raise ValueError('incomplete or overlapping TypeInfo slots')
    assignments.sort(key=lambda pair: data[pair[0]+'Index'])
    small = z.Bool('ptr32')
    base = z.Int('aligned_base')
    def abi(pointer):
        end = base
        checks = []
        previous_pointers = 0
        for name, ty in assignments:
            ptr = ty.endswith('PtrTy')
            width = pointer if ptr else int(capture(r'i(\d+)Ty', ty))//8
            # Naturally aligned, unpacked record. The 32-bit projection
            # removes four bytes per preceding pointer from the 64-bit map.
            start = ((end+width-1)/width)*width
            expected = data[name+'Offset'] - z.If(small, 4*previous_pointers, 0)
            checks.append(start-base == expected)
            end = start+width
            previous_pointers += int(ptr)
        checks.append(end-base == data['TypeInfoSize'] - z.If(small, 4*previous_pointers, 0))
        return z.And(*checks)
    def targets(narrow):
        return z.If(small, abi(narrow), abi(8))
    register(body, 'abi_typeinfo_offsets', 'all 18 TypeInfo offsets and total extent agree with the projected runtime map',
             'retain eight-byte pointers on 32-bit targets', z.And(base >= 0, base % 8 == 0),
             targets(4), targets(8))


def build():
    powers()
    shifts_and_division()
    strategies()
    conversions()
    scalars()
    globals_and_guards()
    alignment()
    offsets()
    records()
    type_info()
