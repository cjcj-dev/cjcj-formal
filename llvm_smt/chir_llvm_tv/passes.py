"""LLVM pass contracts for defined inputs and stable loads."""

import re

import z3 as z

from core import LIB, SC, body, bv, capture, check, cmp, extend, low, need, refinement


def loops():
    file = SC + "CJSimpleRangeAnalysis.cpp"
    version = body(file, "versionLoopsForBoundsChecks")
    guard = body(file, "emitBoundsCheckGuard")
    need(
        version.code,
        "P != ICmpInst::ICMP_ULT || L->isLoopInvariant(Idx)",
        "computeKnownBits(Idx, F.getDataLayout()).getMaxValue()",
        "C.IndexMax = ConstantInt::get(F.getContext(), Max)",
    )
    widths = capture(
        version.code,
        r"Idx->getType\(\)->isIntegerTy\((\d+)\) \|\| Idx->getType\(\)->isIntegerTy\((\d+)\)",
    )
    cap = int(capture(version.code, r"Max.getActiveBits\(\) > (\d+)"))
    pred = capture(guard.code, r"CreateICmp(\w+)\(C.IndexMax, Len")
    need(
        guard.code,
        "Intrinsic::uadd_with_overflow",
        "CreateICmpULT(End, Len",
        "CreateAnd(NoOv, InBounds",
        "Intrinsic::sadd_with_overflow",
        "CreateICmpSGE(LastOffset, Zero",
        "CreateICmp(C.CheckPred, End, Len",
        "CreateAnd(B.CreateAnd(LastNonNeg, NoOv), InBounds",
        "CreateICmp(C.CheckPred, BaseInit, Len",
        "CreateAnd(B.CreateAnd(StartOk, LastNonNeg), NoOv",
        "CreateSub(LatchLimit, LatchInit",
        "CreateSub(Diff, One",
        "CreateICmpNE(LatchLimit",
        "CreateSelect(InRange, IncDiff, Zero",
        "CreateAdd(RawDiff, One",
        "CreateSub(LatchLimit, FirstCmpVal",
    )
    offset = body(file, "provesIndexBound")
    need(
        offset.code,
        "C->ule(*Info.HeaderOffset)",
        "!K->isNegative() && C->ule(*K)",
        "End->hasNoSignedWrap()",
        "End->hasNoUnsignedWrap()",
    )
    need(body(file, "checkedOffset").code, "C->isNegative()", "Add->hasNoUnsignedWrap()")
    for w in map(int, widths):
        idx, zero, length, start, last, k = z.BitVecs("idx knownZero len init last k", w)
        maximum = ~zero
        refinement(
            version,
            f"known_bits_{w}",
            z.ULT(idx, length),
            cmp(pred, maximum, length),
            z.ULE(maximum, length),
            "all defined indices bounded by KnownBits max",
            "use inclusive preheader guard",
            idx & zero == 0,
            z.ULT(maximum, 1 << cap),
        )
        end = start + last
        no_carry = z.UGE(end, start)
        no_signed_ov = (start ^ end) & (last ^ end) >= 0
        for p in ("ULT", "NE", "SLT", "SLE", "SGT", "SGE"):
            at_k = cmp(p, start + k, length)
            if p in ("ULT", "NE"):
                test = z.ULT(end, length)
                ok, bad = z.And(no_carry, test), test
            else:
                test = cmp(p, end if p in ("SLT", "SLE") else start, length)
                ok, bad = z.And(last >= 0, no_signed_ov, test), z.And(last >= 0, test)
            refinement(
                guard,
                f"loop_{p.lower()}_{w}",
                at_k,
                ok,
                bad,
                "fast path preserves predicate at arbitrary iteration k",
                "omit end overflow check",
                z.ULE(k, last),
            )
        # Nonempty strict header and finite inclusive rotated loop. Compare modular
        # last offsets with mathematical trip counts in an extra bit.
        for s in (True, False):
            tag = ("i" if s else "u") + str(w)
            x, y = extend(start, w + 1, s), extend(length, w + 1, s)
            diff = length - start
            check(
                guard,
                "header_last_" + tag,
                y - x - 1,
                extend(diff - 1, w + 1),
                extend(diff, w + 1),
                "strict header loop backedge count",
                "forget to subtract one",
                x < y,
            )
            in_range = start <= length if s else z.ULE(start, length)
            result = z.If(in_range, diff + 1, bv(0, w))
            check(
                guard,
                "latch_last_" + tag,
                z.If(x <= y, y - x + 1, bv(0, w + 1)),
                extend(result, w + 1),
                extend(z.If(in_range, diff, bv(0, w)), w + 1),
                "inclusive latch backedge count",
                "omit inclusive increment",
                length != (1 << (w - int(s))) - 1,
            )
        c, lim = z.BitVecs("offset delta", w)
        refinement(
            offset,
            f"counted_offset_{w}",
            z.ULT(idx + c, length),
            z.ULE(c, lim),
            z.UGE(c, lim),
            "IV below len minus K covers IV plus C",
            "reverse offset comparison",
            c >= 0,
            lim >= 0,
            z.UGE(length, lim),
            z.ULT(idx, length - lim),
            z.UGE(idx + c, idx),
        )


def products():
    file = SC + "CJWideMulOpt.cpp"
    match = body(file, "matchLowHalf")
    run = body(file, "CJWideMulOpt.run")
    need(
        run.code,
        "!TT.isX86_64() && !TT.isAArch64()",
        "Builder.CreateMul(X, Y)",
        "Builder.CreateAdd(L.Cross1, L.Cross2)",
        "Builder.CreateAdd(Builder.CreateShl(Sum, 32), L.Low)",
    )
    need(
        match.code,
        "m_c_Add(m_Shl(m_Add(m_Value(Cross1), m_Value(Cross2))",
        "m_Mul(m_Value(X0), m_Value(Y0))",
        "IsCross(Cross1, X0, Y) && IsCross(Cross2, Y0, X)",
    )
    width = int(capture(match.code, r"isIntegerTy\((\d+)\)"))
    shift, xmask, ymask, split = [int(v, 0) for v in re.findall(r"m_SpecificInt\((\w+)\)", match.code)]
    x, y = z.BitVecs("X Y", width)

    # Two compositional lemmas. The first recovers unrestricted operands from
    # matched parts. The second distributes multiplication modulo 2^64.
    def join(v, m):
        return (v & m) + (z.LShR(v, split) << shift)

    check(
        match,
        "wide_mul_split",
        z.Concat(x, y),
        z.Concat(join(x, xmask), join(y, ymask)),
        z.Concat(join(x, xmask >> 1), join(y, ymask)),
        "reconstruct both operands from matched limbs",
        "shorten X0 mask",
    )
    a, b, c, d = [extend(v, width) for v in z.BitVecs("xl xh yl yh", split)]
    scale = 1 << shift
    whole = (a + scale * b) * (c + scale * d)
    check(
        run,
        "wide_mul_low64",
        whole,
        a * c + (a * d + b * c) * scale,
        a * c + a * d * scale,
        "two cross products and low limb equal full product modulo 2^64",
        "drop Y0 times X1",
    )


def memory():
    boolfile = SC + "CJBoolSlotOpt.cpp"
    site = body(boolfile, "widenAccess")
    need(
        site.code,
        "Builder.CreateZExt(SI->getValueOperand()",
        "Builder.CreateTrunc(Wide, LI->getType())",
    )
    w = int(capture(site.code, r"CreateZExt\(SI->getValueOperand\(\), Builder.getInt(\d+)Ty"))
    need(
        body(boolfile, "collectFlagAccesses").code,
        "AccessTy->isIntegerTy(1)",
        "LI->isSimple()",
        "SI->isSimple()",
    )
    f, b = z.BitVec("flag", 1), z.BitVec("byte", 8)
    check(
        site,
        "bool_store",
        z.If(f == 1, bv(1, 8), bv(0, 8)),
        extend(f, w),
        extend(f, w, True),
        "byte copy after local i1 store",
        "sign extend i1",
    )
    check(
        site,
        "bool_load",
        (b & 1) != 0,
        low(b, 1) == 1,
        b != 0,
        "i1 load from copied aggregate byte",
        "test all bits for nonzero",
    )
    endian = SC + "CJEndianLoadOpt.cpp"
    combine = body(endian, "combineLittleEndianLoads")
    collect = body(endian, "collectLittleEndianBytes")
    need(
        collect.code,
        "Instruction::Or || Opcode == Instruction::Add",
        "Info.Bytes[Pos].Load != nullptr",
        "OuterShiftBits + LoadBits > Info.ResultBits",
    )
    need(
        combine.code,
        "if (DL.isBigEndian()) return false",
        "(Info.Bytes[i].Offset - BaseOff) != i",
        "if (Clobbered) continue",
        "Builder.CreateZExt(NewLoad, Root->getType()",
    )
    byte = int(capture(combine.code, r"IntegerType::get\(Ctx, CombinedBytes \* (\d+)\)"))
    for n in map(int, re.findall(r"CombinedBytes != (\d+)", combine.code)):
        xs = [z.BitVec("byte" + str(i), byte) for i in range(n)]
        for size in (16, 32, 64):
            if size < n * byte:
                continue
            ref = sum(extend(v, size) << (8 * i) for i, v in enumerate(xs))
            wide = z.Concat(*reversed(xs))
            check(
                combine,
                f"endian_load_{n}x8_i{size}",
                ref,
                extend(wide, size),
                extend(z.Concat(*xs), size),
                "contiguous add tree versus little-endian load with extension",
                "reverse byte order",
            )
    site = body(endian, "emitFastEndianRead")
    need(
        site.code,
        "if (Spec.ByteSwap) Val = B.CreateUnaryIntrinsic(Intrinsic::bswap",
        "B.CreateICmpNE(Val, ConstantInt::get(LoadTy, 0)",
    )
    specs = body(endian, "matchStdBinaryRead").code
    for n in (2, 4, 8):
        need(
            specs, f'readBigEndianHRNat5ArrayIhE", StdBinaryReadSpec{{{n}, true, EndianReadKind::Int}}'
        )
        v = z.BitVec("load", 8 * n)
        swapped = z.Concat(*[z.Extract(i * 8 + 7, i * 8, v) for i in range(n)])
        ref = sum(((z.LShR(v, i * 8) & 255) << (8 * (n - i - 1))) for i in range(n))
        check(
            site,
            f"endian_swap_{8 * n}",
            ref,
            swapped,
            v,
            "big endian decode via bswap",
            "omit byte swap",
        )
    barrier = LIB + "CJBarrierOpt.cpp"
    disjoint = body(barrier, "rangesDisjoint")
    need(
        disjoint.code,
        "AOff < 0 || BOff < 0",
        "UA > UINT64_MAX - ASize || UB > UINT64_MAX - BSize",
        "UA + ASize <= UB || UB + BSize <= UA",
    )
    a, b, m, n = z.BitVecs("offA offB sizeA sizeB", 64)
    ae, be = extend(a, 65) + extend(m, 65), extend(b, 65) + extend(n, 65)
    apart = z.Or(z.ULE(a + m, b), z.ULE(b + n, a))
    positive = z.And(a >= 0, b >= 0)
    valid = z.And(positive, z.ULE(a, ~m), z.ULE(b, ~n))
    ref = z.And(
        positive,
        z.ULE(ae, 2**64 - 1),
        z.ULE(be, 2**64 - 1),
        z.Not(z.And(z.UGT(ae, extend(b, 65)), z.UGT(be, extend(a, 65)))),
    )
    check(
        disjoint,
        "barrier_disjoint",
        ref,
        z.And(valid, apart),
        z.And(positive, apart),
        "half-open ranges including endpoint wrap rejection",
        "skip overflow guard",
    )
    site = body(barrier, "createStoreOrMems")
    need(
        site.code,
        "CreateAlignedStore(Val, cangjie::getPointerArg(CI)",
        "ABIAlign(Val->getType())",
        "CreateMemMove(",
        "ArrayCopy::DstPtr",
        "ArrayCopy::SrcPtr",
    )
    for w in (32, 64):
        mem = z.Array("memory", z.BitVecSort(w), z.BitVecSort(w))
        slot, base, q, value = z.BitVecs("slot base q value", w)
        check(
            site,
            f"barrier_slot_{w}",
            z.If(q == slot, value, mem[q]),
            z.Store(mem, slot, value)[q],
            z.Store(mem, base, value)[q],
            "nonheap write observed at arbitrary address",
            "store via base object",
        )
        ref = z.Store(z.Store(mem, slot + 1, mem[slot]), slot + 2, mem[slot + 1])
        step = z.Store(mem, slot + 1, mem[slot])
        check(
            site,
            f"barrier_move_{w}",
            z.If(q == slot + 2, mem[slot + 1], z.If(q == slot + 1, mem[slot], mem[q])),
            ref[q],
            z.Store(step, slot + 2, step[slot + 1])[q],
            "overlapping two-reference copy preserves source snapshot",
            "copy forward with clobbered second word",
            z.ULT(slot, bv(-2, w)),
        )


def build():
    loops()
    products()
    memory()
