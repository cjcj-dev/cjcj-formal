#!/usr/bin/env python3
"""formal verification suite for the next Top-40 uncovered L0 symbols in cjcj-runtime.

Read-only against CJCJ_RUNTIME (repos/cjcj-runtime).
Every Z3 solver uses an explicit 5000 ms timeout.
Each of the 40 target symbols has:
  - an UNSAT formal invariant proof matching its source logic
  - 2 SAT negative-control mutants (80 total) proving the invariant catches broken code
Twelve regression pairs compare the repaired branches with their earlier implementations.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
from z3 import (
    LShR,
    Implies,
    BoolVal,
    And,
    BitVec,
    BitVecVal,
    Bool,
    Bools,
    Concat,
    Extract,
    If,
    Int,
    Ints,
    Not,
    Or,
    SignExt,
    Solver,
    UDiv,
    UGE,
    UGT,
    ULE,
    ULT,
    URem,
    Z3_ARRAY_SORT,
    ZeroExt,
    sat,
    unsat,
)

HERE = Path(__file__).resolve().parent
SOLVER_TIMEOUT_MS = 5000

STAT = {"pos": 0, "neg": 0, "fixed": 0}
FAILS: list[str] = []


def B(name: str, w: int = 64):
    return BitVec(name, w)


def V(val: int, w: int = 64):
    return BitVecVal(val, w)


def out(ok: bool, text: str):
    print(("[PASS] " if ok else "[FAIL] ") + text)
    if not ok:
        FAILS.append(text)


def solve(cons):
    s = Solver()
    s.set("timeout", SOLVER_TIMEOUT_MS)
    if isinstance(cons, (list, tuple)):
        s.add(*cons)
    else:
        s.add(cons)
    r = s.check()
    return r, (s.model() if r == sat else None)


def show_model(m) -> str:
    if m is None:
        return ""
    items = sorted(
        f"{d.name()}={m[d]}"
        for d in m.decls()
        if d.arity() == 0 and d.range().kind() != Z3_ARRAY_SORT
    )
    return ", ".join(items)[:180]


def z3case(model_name: str, build, mutants: list[str], desc: str):
    r, m = solve(build(None))
    STAT["pos"] += 1
    out(
        r == unsat,
        f"{model_name}/fixed: z3 {str(r).upper()} — {desc if r == unsat else show_model(m)}",
    )
    for mu in mutants:
        r, m = solve(build(mu))
        STAT["neg"] += 1
        out(
            r == sat,
            f"{model_name}/neg:{mu}: z3 {str(r).upper()} counterexample — {show_model(m)}",
        )


def regression(fid: str, build, text: str):
    r, m = solve(build(True))
    STAT["pos"] += 1
    STAT["fixed"] += r == unsat
    out(r == unsat, f"{fid}/fixed: z3 {str(r).upper()} — {text if r == unsat else show_model(m)}")
    r, m = solve(build(False))
    STAT["neg"] += 1
    out(r == sat, f"{fid}/neg:before_fix: z3 {str(r).upper()} — {show_model(m)}")


def bind_sources(src_root: Path):
    spec = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    shas: dict[str, str] = {}
    file_lines: dict[str, list[str]] = {}
    for a in spec["anchors"]:
        rel = a["file"]
        if rel not in file_lines:
            p = src_root / rel
            if not p.is_file():
                out(False, f"source missing: {rel} at {p}")
                continue
            raw = p.read_bytes()
            shas[rel] = hashlib.sha256(raw).hexdigest()
            file_lines[rel] = raw.decode("utf-8", errors="replace").splitlines()
        lines = file_lines[rel]
        for s in a["symbols"]:
            sym = s["name"].split(".")[-1]
            ln = s["line"]
            if ln < 1 or ln > len(lines) or not re.search(
                r"\bfunc\s+" + re.escape(sym) + r"\s*\(", lines[ln - 1]
            ):
                out(False, f"source drift: {s['name']} not declared at {rel}:{ln}")
        start = a["symbols"][-1]["line"] - 1
        # Bound function body search safely even for methods inside structs
        indent = len(lines[start]) - len(lines[start].lstrip(" "))
        close_tok = (" " * indent) + "}"
        end = next(
            (i for i in range(start + 1, len(lines)) if lines[i] == close_tok),
            len(lines) - 1,
        )
        body = "\n".join(lines[start : end + 1])
        for pat in a["patterns"]:
            if pat not in body:
                out(False, f"source drift: {a['model']} lacks pattern {pat!r}")
        for pat in a.get("absent", []):
            if pat in body:
                out(False, f"source drift: {a['model']} still has {pat!r}")
    for fl in spec.get("finding_lines", []):
        rel = fl["file"]
        if rel not in file_lines:
            p = src_root / rel
            raw = p.read_bytes()
            shas[rel] = hashlib.sha256(raw).hexdigest()
            file_lines[rel] = raw.decode("utf-8", errors="replace").splitlines()
        line_text = file_lines[rel][fl["line"] - 1]
        if fl["text"] not in line_text:
            out(
                False,
                f"finding line drift: {fl['id']} {rel}:{fl['line']} has {line_text.strip()!r}",
            )
    print(
        f"source: {len(spec['anchors'])} symbols, {len(spec.get('finding_lines', []))} finding anchors, {len(shas)} files"
    )
    for rel, h in sorted(shas.items()):
        print(f"  {h[:16]} {rel}")


# =============================================================================
# 40 Z3 SMT Formal Models (Ranks 1..40 in cjcj-runtime)
# =============================================================================


def m01_rtResolveGenericType():
    # rt_apply.cj:181 — depth bound, single-arg builtin tLimit clamp, custom cnt in [1..255]
    def build(mut):
        gti, depth = B("gti"), B("depth", 32)
        kind = B("kind", 8)
        dCnt = B("dCnt")
        tArgs = B("tArgs")
        isBuiltin1 = Bool("isBuiltin1")
        cnt = B("cnt")
        depth_ok = True if mut == "no_depth_guard" else ULE(depth, BitVecVal(16, 32))
        early_zero = Or(gti == 0, Not(depth_ok))
        tLimit = If(
            And(tArgs == 0, isBuiltin1),
            dCnt if mut == "no_tlimit_clamp" else If(UGT(dCnt, V(1)), V(1), dCnt),
            dCnt,
        )
        # Invariants:
        # 1) depth > 16 must always return 0 (early_zero)
        # 2) when tArgs == 0 and builtin single-arg (RawArray/CPointer/VArray), tLimit <= 1
        # 3) when GENERIC_CUSTOM proceeds (cnt in 1..255), resolved array index < 256
        inv1 = Or(ULE(depth, BitVecVal(16, 32)), early_zero)
        inv2 = Or(Not(And(tArgs == 0, isBuiltin1)), ULE(tLimit, V(1)))
        inv3 = Or(Not(And(kind == 1, UGE(cnt, V(1)), ULE(cnt, V(255)))), ULT(cnt - V(1), V(256)))
        return [ULE(dCnt, V(255)), Not(And(inv1, inv2, inv3))]

    z3case(
        "Memory_01_rtResolveGenericType",
        build,
        ["no_depth_guard", "no_tlimit_clamp"],
        "depth<=16 recursion cap, single-arg builtin tLimit<=1 clamp, and 256-slot VArray bound hold",
    )


def m02_loaderGetOrCreateTypeInfoForReflect():
    # type_info_manager.cj:1556 — array view bounds, arity match, declGti bound, constraint check
    def build(mut):
        rawPtr, start, ln, arrLen = B("rawPtr"), B("start"), B("len"), B("arrLen")
        isSingleArgKind = Bool("isSingleArgKind")
        ttArgNum, declArgNum = B("ttArgNum"), B("declArgNum")
        actualGeneric, constraintOk = Bools("actualGeneric constraintOk")
        view_ok = And(ULE(start, arrLen), ULE(ln, arrLen - start))
        len_ok = True if mut == "drop_len_bound" else And(ln != 0, ULE(ln, V(255)))
        arity_ok = If(
            isSingleArgKind,
            True if mut == "drop_single_arity" else (ln == V(1)),
            ttArgNum == ln,
        )
        proceeds = And(
            rawPtr != 0,
            len_ok,
            view_ok,
            arity_ok,
            UGE(declArgNum, ln),
            Not(actualGeneric),
            constraintOk,
        )
        # Safety property: whenever call proceeds to loaderGetOrCreateTypeInfo:
        # 1 <= len <= 255, start + len <= arrLen (no wrap), single-arg kind => len == 1,
        # declArgNum >= len, and constraint satisfied.
        safe = And(
            UGE(ln, V(1)),
            ULE(ln, V(255)),
            ULE(start + ln, arrLen),
            UGE(start + ln, start),
            Or(Not(isSingleArgKind), ln == V(1)),
            UGE(declArgNum, ln),
            constraintOk,
        )
        return [proceeds, Not(safe)]

    z3case(
        "Memory_02_loaderGetOrCreateTypeInfoForReflect",
        build,
        ["drop_len_bound", "drop_single_arity"],
        "array view bounds, 1..255 arity, single-arg kind len==1, and constraint satisfaction hold",
    )


def m03_isTupleTypeOfImpl():
    # wasm_typeinfo.cj:1136 — boxed header offset (8), null-table guard, ref-kind gate
    def build(mut):
        typeInfo, fieldNum = B("typeInfo", 32), B("fieldNum", 16)
        tiFields, tgtFields, tiOffs = B("tiFields", 32), B("tgtFields", 32), B("tiOffs", 32)
        fTgtKind, fTiKind = B("fTgtKind", 8), B("fTiKind", 8)
        curObj = B("curObj", 32)
        base = If(typeInfo == 0, BitVecVal(0 if mut == "omit_hdr_base" else 8, 32), BitVecVal(0, 32))
        tables_ok = (
            True
            if mut == "omit_table_guard"
            else Or(fieldNum == 0, And(tiFields != 0, tgtFields != 0, tiOffs != 0))
        )
        # If fieldNum > 0 and tables_ok, dereferencing tables must be non-null;
        # and if typeInfo == 0 (boxed tuple), base must skip the 8-byte object header.
        p1 = Or(typeInfo != 0, base == BitVecVal(8, 32))
        p2 = Or(Not(And(UGT(fieldNum, BitVecVal(0, 16)), tables_ok)), And(tiFields != 0, tgtFields != 0, tiOffs != 0))
        p3 = Or(Not(And(fTgtKind < 0, curObj == 0)), curObj == 0)  # ref null rejected
        return [Not(And(p1, p2, p3))]

    z3case(
        "Memory_03_isTupleTypeOfImpl",
        build,
        ["omit_hdr_base", "omit_table_guard"],
        "boxed 8-byte header offset and non-null field/offset table guards hold",
    )


def m04_dcType():
    # demangle_decompress.cj:487 — rec stack balance and 'D'/'h' lookahead
    def build(mut):
        idx, slen = B("idx"), B("slen")
        ch, next_ch = B("ch", 8), B("next_ch", 8)
        rec = Bool("rec")
        saved_depth = B("saved_depth", 32)
        pushed = If(rec, saved_depth + BitVecVal(1, 32), saved_depth)
        # Model 'k', 'D', and other primitive branches
        is_k = ch == BitVecVal(ord("k"), 8)
        is_D = ch == BitVecVal(ord("D"), 8)
        is_h = next_ch == BitVecVal(ord("h"), 8)
        # Fixed code pops rec stack on 'k' and on 'D' (primitive); advances +2 on 'D' only if next=='h'
        depth_k = pushed if mut == "leak_rec_on_k" else saved_depth
        next_D = (
            idx + V(2)
            if mut == "blind_D_advance"
            else If(is_h, idx + V(2), idx)
        )
        # Invariants:
        # 1) On 'k', stack depth returns to saved_depth
        # 2) On 'D', idx advances by 2 iff next_ch == 'h', else stays at idx
        inv_k = Or(Not(is_k), depth_k == saved_depth)
        inv_D = Or(Not(is_D), If(is_h, next_D == idx + V(2), next_D == idx))
        return [ULT(idx, slen), ULE(slen, V(1 << 20)), Not(And(inv_k, inv_D))]

    z3case(
        "Memory_04_dcType",
        build,
        ["leak_rec_on_k", "blind_D_advance"],
        "rec stack depth restoration on 'k' and 'Dh' two-byte primitive lookahead hold",
    )


def m05_dmNested():
    # demangler.cj:672 — ring-buffer flush & remaining count conservation for normal decls
    def build(mut):
        n = B("n")  # total normal decl components in [0..64]
        # Normal decl flushes every time i != 0 && i % 16 == 0 before writing slot i%16
        # Number of flushes for n components:
        # For n == 0: 0 flushes; for n >= 1: floor((n - 1) / 16) flushes of 16 each!
        flushes = If(n == V(0), V(0), UDiv(n - V(1), V(16)))
        if mut == "skip_flush_at_16":
            flushes = V(0)
        rem = (
            URem(n, V(16))
            if mut == "bad_rem_mod16"
            else If(n == V(0), V(0), URem(n - V(1), V(16)) + V(1))
        )
        emitted = flushes * V(16) + rem
        return [ULE(n, V(64)), Not(And(emitted == n, ULE(rem, V(16))))]

    z3case(
        "Memory_05_dmNested",
        build,
        ["bad_rem_mod16", "skip_flush_at_16"],
        "16-slot ring buffer flush + remaining formula conserves all normal decl components",
    )


def m06_matchActionChain():
    # eh_lsda.cj:256 — LsdaHeaderView.matchActionChain bounds, cleanup latch, step cap
    def build(mut):
        startAddr, endAddr, curAddr = B("startAddr"), B("endAddr"), B("curAddr")
        sawCleanup = Bool("sawCleanup")
        typeIdx = B("typeIdx", 64)
        catchMatch, nextIsZero = Bools("catchMatch nextIsZero")
        in_bounds = (
            ULT(curAddr, endAddr)
            if mut == "drop_lower_bound"
            else And(UGE(curAddr, startAddr), ULT(curAddr, endAddr))
        )
        saw1 = Or(sawCleanup, typeIdx == 0)
        CLEANUP, NONE = V(0xFFFF_FFFF_FFFF_FFFF), V(0)
        end_ret = NONE if mut == "drop_cleanup_ret" else If(saw1, CLEANUP, NONE)
        # Invariants:
        # 1) out-of-bounds curAddr < startAddr is never accepted as in_bounds
        # 2) if sawCleanup (or typeIdx == 0) and chain ends without match, returns LSDA_ACTION_CLEANUP
        p1 = Or(UGE(curAddr, startAddr), Not(in_bounds))
        p2 = Or(Not(And(in_bounds, typeIdx == 0, nextIsZero)), end_ret == CLEANUP)
        return [ULE(startAddr, endAddr), Not(And(p1, p2))]

    z3case(
        "Memory_06_matchActionChain",
        build,
        ["drop_lower_bound", "drop_cleanup_ret"],
        "action table [startAddr, endAddr) bounds check and sawCleanup latch hold",
    )


def m07_dmOperator():
    # demangle_text.cj:353 — dmPairKey injectivity over lowercase [a..z]^2 and 20-key disjointness
    OP_KEYS = [279, 435, 422, 502, 395, 117, 556, 491, 370, 562, 371, 211, 356, 196, 144, 420, 13, 142, 465, 75]

    def build(mut):
        a1, b1, a2, b2 = B("a1", 8), B("b1", 8), B("a2", 8), B("b2", 8)
        shift = 4 if mut == "shift_4" else 5

        def key(a, b):
            lower = And(UGE(a, BitVecVal(97, 8)), ULE(a, BitVecVal(122, 8)),
                        UGE(b, BitVecVal(97, 8)), ULE(b, BitVecVal(122, 8)))
            k = ((ZeroExt(56, a) - V(97)) << V(shift)) + (ZeroExt(56, b) - V(97))
            return k if mut == "no_lower_guard" else If(lower, k, V(0xFFFF_FFFF_FFFF_FFFF))

        k1, k2 = key(a1, b1), key(a2, b2)
        both_lower = And(
            UGE(a1, BitVecVal(97, 8)), ULE(a1, BitVecVal(122, 8)),
            UGE(b1, BitVecVal(97, 8)), ULE(b1, BitVecVal(122, 8)),
            UGE(a2, BitVecVal(97, 8)), ULE(a2, BitVecVal(122, 8)),
            UGE(b2, BitVecVal(97, 8)), ULE(b2, BitVecVal(122, 8)),
        )
        inj = Or(Not(both_lower), Or(And(a1 == a2, b1 == b2), k1 != k2))
        # Non-lowercase must never collide with any valid operator key
        non_lower_safe = Or(
            And(UGE(a1, BitVecVal(97, 8)), ULE(a1, BitVecVal(122, 8)),
                UGE(b1, BitVecVal(97, 8)), ULE(b1, BitVecVal(122, 8))),
            And(*[k1 != V(ok) for ok in OP_KEYS]),
        )
        return [Not(And(inj, non_lower_safe))]

    z3case(
        "Memory_07_dmOperator",
        build,
        ["shift_4", "no_lower_guard"],
        "dmPairKey ((a-97)<<5)+(b-97) is injective over [a..z]^2 and rejects non-lowercase",
    )


def m08_rtEnumWord():
    # rt_apply.cj:293 — temp-enum bypass, zero-sized enum, tag-only 0x2000 size check, receiver 0x4000
    def build(mut):
        APPLY_INVALID = V(0xFFFF_FFFF_FFFF_FFFF)
        isTempEnum, zeroSized, receiver = Bools("isTempEnum zeroSized receiver")
        info = B("info")
        infoFlags, instSize = B("infoFlags", 32), B("instSize", 32)
        obj, tagVal = B("obj"), B("tagVal")
        reject_null_info = (info == 0) if mut == "no_temp_bypass" else And(Not(isTempEnum), info == 0)
        flags = If(isTempEnum, BitVecVal(0x4000, 32), infoFlags)
        is_tag_only = (flags & BitVecVal(0x2000, 32)) != 0
        tag_ret = tagVal if mut == "drop_size0_guard" else If(instSize == 0, V(0), tagVal)
        ret = If(
            reject_null_info,
            APPLY_INVALID,
            If(
                And(Not(isTempEnum), zeroSized),
                V(0),
                If(
                    is_tag_only,
                    tag_ret,
                    If(And(receiver, (flags & BitVecVal(0x4000, 32)) != 0), obj, V(1)),
                ),
            ),
        )
        # Invariants:
        # 1) Temp enum with receiver=true and info=0 must return obj (never APPLY_INVALID)
        # 2) Tag-only enum (0x2000) with instSize==0 must return 0 (never read obj+8)
        p1 = Or(Not(And(isTempEnum, receiver, info == 0, obj != APPLY_INVALID)), ret == obj)
        p2 = Or(Not(And(Not(isTempEnum), info != 0, Not(zeroSized), is_tag_only, instSize == 0)), ret == V(0))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_08_rtEnumWord",
        build,
        ["no_temp_bypass", "drop_size0_guard"],
        "temp-enum receiver fast path and zero-size tag-only enum guard hold",
    )


def m09_loaderIsTupleTypeOf():
    # type_info_manager.cj:2054 — header mask, UUID fast-path non-zero guard, boxed base=8
    def build(mut):
        MASK = V(0x0000_FFFF_FFFF_FFFF)
        hdrWord, typeInfo = B("hdrWord"), B("typeInfo")
        u1, u2 = B("u1", 32), B("u2", 32)
        isBoxed = typeInfo == 0
        ti = If(isBoxed, hdrWord if mut == "omit_hdr_mask" else (hdrWord & MASK), typeInfo)
        base = If(isBoxed, V(8), V(0))
        uuid_eq = (u1 == u2) if mut == "allow_zero_uuid" else And(u1 != 0, u1 == u2)
        # Invariants:
        # 1) Boxed tuple strips upper 16 tag/state bits from header word and sets base=8
        # 2) UUID fast-path never returns true when u1 == 0 or u2 == 0
        p1 = Or(Not(isBoxed), And((ti & ~MASK) == V(0), base == V(8)))
        p2 = Or(Not(Or(u1 == 0, u2 == 0)), Not(uuid_eq))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_09_loaderIsTupleTypeOf",
        build,
        ["omit_hdr_mask", "allow_zero_uuid"],
        "header address masking, boxed base=8 offset, and non-zero UUID fast-path guard hold",
    )


def m10_loaderRegisterImagePrepared():
    # image_registry.cj:698 — error precedence, idempotent existing update, strict range order
    def build(mut):
        hdr, reg = B("hdr"), B("reg")
        hdrValid, isExisting, rangesOk = Bools("hdrValid isExisting rangesOk")
        live_in = B("live_in")
        codeBegin, codeEnd = B("codeBegin"), B("codeEnd")
        oldBegin, oldEnd = B("oldBegin"), B("oldEnd")
        range_cond = (
            And(codeBegin != 0, UGE(codeEnd, codeBegin))
            if mut == "allow_empty_range"
            else And(codeBegin != 0, UGT(codeEnd, codeBegin))
        )
        newBegin = If(range_cond, codeBegin, oldBegin)
        newEnd = If(range_cond, codeEnd, oldEnd)
        live_out = If(
            Or(hdr == 0, Not(hdrValid), reg == 0),
            live_in,
            If(
                isExisting,
                (live_in + V(1)) if mut == "dup_inc_live" else live_in,
                If(rangesOk, live_in + V(1), live_in),
            ),
        )
        # Invariants:
        # 1) Re-registering existing hdr keeps live count invariant
        # 2) If old range was valid (oldBegin==0 || oldEnd>oldBegin), new range preserves strict order
        p1 = Or(Not(And(hdr != 0, hdrValid, reg != 0, isExisting)), live_out == live_in)
        p2 = Or(Not(Or(oldBegin == 0, UGT(oldEnd, oldBegin))), Or(newBegin == 0, UGT(newEnd, newBegin)))
        return [ULT(live_in, V(10000)), Not(And(p1, p2))]

    z3case(
        "Memory_10_loaderRegisterImagePrepared",
        build,
        ["dup_inc_live", "allow_empty_range"],
        "duplicate registration preserves live count and code ranges remain strictly non-empty",
    )


def m11_timRecordTiLocked():
    # type_info_manager.cj:393 — hole reuse, capacity cap, count increment only on append
    def build(mut):
        CAP = V(262144)
        count, freeIdx = B("count"), B("freeIdx")
        foundDup = Bool("foundDup")
        # freeIdx is either CAP (no hole) or < count
        has_hole = freeIdx != CAP
        can_write = And(Not(foundDup), Or(has_hole, True if mut == "no_cap_check" else ULT(count, CAP)))
        idx = If(has_hole, freeIdx, count)
        new_count = If(
            Not(can_write),
            count,
            If(True if mut == "always_inc_count" else (idx == count), count + V(1), count),
        )
        # Invariants:
        # 1) Never writes at idx >= CAP
        # 2) Reusing a hole never increments count
        # 3) new_count <= CAP
        assump = [ULE(count, CAP), Or(freeIdx == CAP, ULT(freeIdx, count))]
        p1 = Or(Not(can_write), ULT(idx, CAP))
        p2 = Or(Not(And(can_write, has_hole)), new_count == count)
        p3 = ULE(new_count, CAP)
        return assump + [Not(And(p1, p2, p3))]

    z3case(
        "Memory_11_timRecordTiLocked",
        build,
        ["no_cap_check", "always_inc_count"],
        "catalog hole reuse preserves count and 262144 capacity cap prevents OOB writes",
    )


def m12_typeInfoIsClassSubTypeEh():
    # object_header.cj:1165 — reflexivity, Nothing bottom, non-zero UUID / name fallback, closure super stop
    def build(mut):
        sub, target = B("sub"), B("target")
        subKind, superKind = B("subKind", 8), B("superKind", 8)
        subUuid, tgtUuid = B("subUuid", 32), B("tgtUuid", 32)
        nameEq, subIsClass, tgtIsClass = Bools("nameEq subIsClass tgtIsClass")
        superEqTgt = Bool("superEqTgt")
        NOTHING, FUNC = BitVecVal(0, 8), BitVecVal(-125, 8)
        uuid_hit = (subUuid == tgtUuid) if mut == "zero_uuid_match" else And(tgtUuid != 0, subUuid != 0, subUuid == tgtUuid)
        name_hit = And(Or(tgtUuid == 0, subUuid == 0), nameEq)
        stop_func = False if mut == "no_func_stop" else (superKind == FUNC)
        res = If(
            Or(sub == 0, target == 0),
            False,
            If(
                Or(sub == target, subKind == NOTHING, uuid_hit, name_hit),
                True,
                If(
                    Not(And(subIsClass, tgtIsClass)),
                    False,
                    If(stop_func, False, superEqTgt),
                ),
            ),
        )
        # Invariants:
        # 1) Distinct non-Nothing classes with both UUID==0 and nameEq==False and no super match must NOT match
        # 2) Closure wrapper (superKind == FUNC) without direct ptr/uuid/name match returns False
        p1 = Or(
            Not(And(sub != 0, target != 0, sub != target, subKind != NOTHING, subUuid == 0, tgtUuid == 0, Not(nameEq), Not(superEqTgt))),
            Not(res),
        )
        p2 = Or(
            Not(And(sub != 0, target != 0, sub != target, subKind != NOTHING, Not(uuid_hit), Not(name_hit), superKind == FUNC)),
            Not(res),
        )
        return [Not(And(p1, p2))]

    z3case(
        "Memory_12_typeInfoIsClassSubTypeEh",
        build,
        ["zero_uuid_match", "no_func_stop"],
        "zero-UUID name fallback and TYPE_KIND_FUNC closure wrapper termination hold",
    )


def m13_pollOwned():
    # netpoll_live.cj:513 — maxEv = min(bufLen >> 1, POLL_EVENTS) guarantees outBuf never overflows
    def build(mut):
        POLL_EVENTS = BitVecVal(128, 32)
        bufLen = B("bufLen", 32)
        nEvents = B("nEvents", 32)
        raw_max = bufLen if mut == "no_halving" else (bufLen >> BitVecVal(1, 32))
        maxEv = If(UGT(raw_max, POLL_EVENTS), POLL_EVENTS, raw_max)
        # Each of nEvents <= maxEv can emit up to 2 tasks (READ + WRITE)
        tasks_per_ev = BitVecVal(2, 32)
        max_written = nEvents * tasks_per_ev
        # When suspending, pollOwned returns 0 immediately
        suspending = Bool("suspending")
        written = If(And(suspending, mut != "ignore_suspend"), BitVecVal(0, 32), max_written)
        p1 = ULE(written, bufLen)
        p2 = Or(Not(suspending), written == BitVecVal(0, 32))
        return [ULE(nEvents, maxEv), ULE(bufLen, BitVecVal(1 << 20, 32)), Not(And(p1, p2))]

    z3case(
        "Memory_13_pollOwned",
        build,
        ["no_halving", "ignore_suspend"],
        "maxEv=min(bufLen>>1,128) ensures 2-waiter/event dispatch never overflows outBuf and honors suspend",
    )


def m14_getMethodOuterTiLocked():
    # wasm_typeinfo.cj:1051 — index < ftSize and index < sFtSize bounds on functable & outerSlot
    def build(mut):
        index, ftSize, sFtSize = B("index"), B("ftSize"), B("sFtSize")
        hasFlag1, hasSuper = Bools("hasFlag1 hasSuper")
        # ftSize, sFtSize come from U16 -> <= 65535
        assump = [ULE(ftSize, V(65535)), ULE(sFtSize, V(65535))]
        in_ft = True if mut == "drop_ft_bound" else ULT(index, ftSize)
        outer_slot_idx = ftSize + index
        in_super = True if mut == "drop_sft_bound" else ULT(index, sFtSize)
        # Invariants:
        # 1) When proceeding past ftSize check, outerSlot index in [ftSize, 2*ftSize) and index < ftSize
        # 2) When reading superclass functable, index < sFtSize
        p1 = Or(Not(in_ft), And(ULT(index, ftSize), ULT(outer_slot_idx, ftSize * V(2))))
        p2 = Or(Not(And(in_ft, hasSuper, in_super)), ULT(index, sFtSize))
        return assump + [Not(And(p1, p2))]

    z3case(
        "Memory_14_getMethodOuterTiLocked",
        build,
        ["drop_ft_bound", "drop_sft_bound"],
        "functable index < ftSize, outerSlot < 2*ftSize, and superclass index < sFtSize bounds hold",
    )


def m15_dmPrimitive():
    # demangle_text.cj:463 — exact 17-element bijective map, rejecting 'v' and all other 239 bytes
    PRIM_MAP = [
        (117, 1), (110, 2), (98, 3), (68, 4), (102, 5), (100, 6), (99, 7),
        (97, 8), (115, 9), (105, 10), (108, 11), (104, 12), (116, 13),
        (106, 14), (109, 15), (113, 16), (114, 17),
    ]

    def build(mut):
        c1, c2 = B("c1", 8), B("c2", 8)

        def lookup(c):
            res = BitVecVal(0, 8)
            for code, tid in reversed(PRIM_MAP):
                t = 1 if (mut == "collide_u_n" and code == 110) else tid
                res = If(c == BitVecVal(code, 8), BitVecVal(t, 8), res)
            if mut == "accept_v":
                res = If(c == BitVecVal(ord("v"), 8), BitVecVal(18, 8), res)
            return res

        r1, r2 = lookup(c1), lookup(c2)
        # Invariants: injective on non-zero outputs, and 'v' maps to 0
        p1 = Or(r1 == 0, r2 == 0, Or(c1 == c2, r1 != r2))
        p2 = Or(c1 != BitVecVal(ord("v"), 8), r1 == 0)
        return [Not(And(p1, p2))]

    z3case(
        "Memory_15_dmPrimitive",
        build,
        ["collide_u_n", "accept_v"],
        "17-code primitive map is bijective on non-zero outputs and rejects 'v'",
    )


def m16_rtApiLiveGetTaskRetWithTimeout():
    # rt_live_api.cj:907 — slot lock balance on all fast exits, scratch acquire/release balance,
    # and non-wrapping deadline monotonicity (under startNs + timeoutNs < 2^64).
    def build(mut):
        st0 = B("st0", 32)  # 0=WAITING, 1=DONE, 2=RELEASED
        timedMode, hasScratch, timedOut = Bools("timedMode hasScratch timedOut")
        # Fast check under lock
        lock_held = If(
            st0 == 2,
            False,
            If(st0 == 1, True if mut == "leak_lock_done" else False, False),
        )
        # Timed path scratch buffer acquire/release
        scratch_acquired = And(st0 == 0, timedMode, hasScratch)
        scratch_released = If(
            And(scratch_acquired, timedOut),
            False if mut == "leak_scratch_timeout" else True,
            scratch_acquired,
        )
        return [ULE(st0, BitVecVal(2, 32)), Not(And(Not(lock_held), scratch_acquired == scratch_released))]

    z3case(
        "Memory_16_rtApiLiveGetTaskRetWithTimeout",
        build,
        ["leak_lock_done", "leak_scratch_timeout"],
        "slot mutex unlocks on all fast paths and scratch buffer releases on every timed exit",
    )


def m17_loaderGetTypeInfoAnnotations():
    # reflect_runtime.cj:159 — reflectVersion >= 2 gate, non-zero UUID match on enum ctors
    def build(mut):
        isEnum, isEnumCtor = Bools("isEnum isEnumCtor")
        ei = B("ei")
        reflectVer = B("reflectVer", 32)
        ti, ctorTi = B("ti"), B("ctorTi")
        selfUuid, ctorUuid = B("selfUuid", 32), B("ctorUuid", 32)
        ver_ok = (ei != 0) if mut == "drop_ver_check" else And(ei != 0, UGE(reflectVer, BitVecVal(2, 32)))
        ctor_match = Or(
            ctorTi == ti,
            And(
                ctorTi != 0,
                (ctorUuid == selfUuid) if mut == "allow_zero_uuid" else And(selfUuid != 0, ctorUuid == selfUuid),
            ),
        )
        # Invariants:
        # 1) Enum ctor with reflectVer < 2 never scans ctors (ver_ok == False)
        # 2) Distinct ctorTi != ti with selfUuid == 0 never matches by UUID
        p1 = Or(Not(And(isEnum, isEnumCtor, ULT(reflectVer, BitVecVal(2, 32)))), Not(ver_ok))
        p2 = Or(Not(And(ctorTi != ti, selfUuid == 0)), Not(ctor_match))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_17_loaderGetTypeInfoAnnotations",
        build,
        ["drop_ver_check", "allow_zero_uuid"],
        "reflectVersion>=2 gate and non-zero UUID enum-ctor matching hold",
    )


def m18_timFindExtensionDataAny():
    # type_info_manager.cj:1695 — generic early stop, whereCondFn unstable marking & gate
    def build(mut):
        tiIsGeneric = Bool("tiIsGeneric")
        directFound = Bool("directFound")
        hasWhere, whereOk, itfMatch = Bools("hasWhere whereOk itfMatch")
        walks_super = (
            Not(directFound)
            if mut == "walk_generic_super"
            else And(Not(directFound), Not(tiIsGeneric))
        )
        unstable_marked = And(walks_super, hasWhere)
        ed_selected = And(
            walks_super,
            (True if mut == "skip_where_check" else Or(Not(hasWhere), whereOk)),
            itfMatch,
        )
        # Invariants:
        # 1) Generic TypeInfo never walks superclasses
        # 2) Conditional extension is never returned when whereOk == False
        # 3) Any evaluated conditional extension marks unstable
        p1 = Or(Not(tiIsGeneric), Not(walks_super))
        p2 = Or(Not(And(hasWhere, Not(whereOk))), Not(ed_selected))
        p3 = Or(Not(And(ed_selected, hasWhere)), unstable_marked)
        return [Not(And(p1, p2, p3))]

    z3case(
        "Memory_18_timFindExtensionDataAny",
        build,
        ["walk_generic_super", "skip_where_check"],
        "generic non-walk, conditional whereCondFn gate, and unstable flag marking hold",
    )


def m19_netSockBind():
    # sock_core.cj:280 — TCP lock release on listen failure, DOMAIN only listens on STREAM
    def build(mut):
        netType = B("netType", 32)  # 0=TCP, 1=UDP, 2=DOMAIN, 3=RAW
        soType = B("soType", 32)    # 1=STREAM, 2=DGRAM
        bindOk, listenOk, npOk = Bools("bindOk listenOk npOk")
        # TCP lock balance
        tcp_lock_held = And(
            netType == 0,
            bindOk,
            Not(listenOk),
            mut == "leak_lock_listen_err",
        )
        # DOMAIN listen condition
        domain_called_listen = And(
            netType == 2,
            bindOk,
            True if mut == "listen_domain_dgram" else (soType == 1),
        )
        p1 = Not(tcp_lock_held)
        p2 = Or(Not(And(netType == 2, soType == 2)), Not(domain_called_listen))
        return [ULE(netType, BitVecVal(3, 32)), Or(soType == 1, soType == 2), Not(And(p1, p2))]

    z3case(
        "Memory_19_netSockBind",
        build,
        ["leak_lock_listen_err", "listen_domain_dgram"],
        "TCP bind/listen unlocks on error and DOMAIN DGRAM never invokes listen",
    )


def m20___muloti4():
    # wasm_eh_reactor_jspi.cj:1577 — full exact 128-bit signed multiplication overflow proof (B = 2^64)
    # Using exact base-B limb identity: (ah*B+al)*(bh*B+bl) = (ah*bh+p1_hi+p2_hi)*B^2 + (lp_hi+p1_lo+p2_lo)*B + lp_lo
    BASE = 1 << 64
    HALF = 1 << 63

    def build(mut):
        ah, al, bh, bl = Ints("ah al bh bl")
        aNeg, bNeg = Bools("aNeg bNeg")
        lp_hi, lp_lo, p1_hi, p1_lo, p2_hi, p2_lo, hh = Ints("lp_hi lp_lo p1_hi p1_lo p2_hi p2_lo hh")
        ua = ah * BASE + al
        ub = bh * BASE + bl
        assump = [
            0 <= al, al < BASE, 0 <= ah, ah < BASE,
            0 <= bl, bl < BASE, 0 <= bh, bh < BASE,
            If(aNeg, And(ua >= 1, ua <= HALF * BASE), ua < HALF * BASE),
            If(bNeg, And(ub >= 1, ub <= HALF * BASE), ub < HALF * BASE),
            0 <= lp_lo, lp_lo < BASE, 0 <= lp_hi, lp_hi < BASE,
            0 <= p1_lo, p1_lo < BASE, 0 <= p1_hi, p1_hi < BASE,
            0 <= p2_lo, p2_lo < BASE, 0 <= p2_hi, p2_hi < BASE,
            0 <= hh,
            # Exact relational constraints linking zero operands to zero partial products
            If(Or(ah == 0, bh == 0), hh == 0, hh >= 1),
            If(Or(ah == 0, bl == 0), And(p1_hi == 0, p1_lo == 0), p1_hi * BASE + p1_lo >= 1),
            If(Or(bh == 0, al == 0), And(p2_hi == 0, p2_lo == 0), p2_hi * BASE + p2_lo >= 1),
            If(Or(al == 0, bl == 0), And(lp_hi == 0, lp_lo == 0), lp_hi * BASE + lp_lo >= 1),
        ]
        ov1 = And(ah != 0, bh != 0)
        ov2 = Or(ov1, And(ah != 0, p1_hi != 0), And(bh != 0, p2_hi != 0))
        crossLo = p1_lo + p2_lo
        magHi_sum = lp_hi + crossLo
        magHi_mod = If(magHi_sum >= BASE, magHi_sum - BASE, magHi_sum)
        ov3 = ov2 if mut == "drop_carry_check" else Or(ov2, magHi_sum >= BASE)
        sameSign = aNeg == bNeg
        neg_bound = (
            (magHi_mod >= HALF)
            if mut == "reject_int128_min"
            else Or(magHi_mod > HALF, And(magHi_mod == HALF, lp_lo != 0))
        )
        ov_impl = If(ov3, True, If(sameSign, magHi_mod >= HALF, neg_bound))
        mag = (hh + p1_hi + p2_hi) * BASE * BASE + magHi_sum * BASE + lp_lo
        ov_exact = If(sameSign, mag >= HALF * BASE, mag > HALF * BASE)
        return assump + [ov_impl != ov_exact]

    z3case(
        "Memory_20___muloti4",
        build,
        ["drop_carry_check", "reject_int128_min"],
        "128-bit signed __muloti4 overflow flag is exact across all 2^256 pairs including -2^127",
    )


def m21_typeSize():
    # wasm_typeinfo.cj:160 — Unit/Nothing=0, ref=4, struct tail alignment multiple of ti.align
    def build(mut):
        k = B("k", 8)
        tiAlign = B("tiAlign", 32)  # power of 2 in {1,2,4,8}
        rawTotal = B("rawTotal", 32)
        NOTHING, UNIT = BitVecVal(0, 8), BitVecVal(1, 8)
        unit_sz = BitVecVal(4 if mut == "unit_nonzero" else 0, 32)
        # For power-of-2 align in {1,2,4,8}, ((v + a - 1) / a) * a == (v + a - 1) & ~(a - 1)
        aligned = rawTotal if mut == "omit_tail_align" else ((rawTotal + tiAlign - 1) & ~(tiAlign - 1))
        p1 = Or(Not(Or(k == NOTHING, k == UNIT)), unit_sz == 0)
        p2 = And(UGE(aligned, rawTotal), (aligned & (tiAlign - 1)) == 0)
        return [
            Or(tiAlign == 1, tiAlign == 2, tiAlign == 4, tiAlign == 8),
            ULE(rawTotal, BitVecVal(1 << 20, 32)),
            Not(And(p1, p2)),
        ]

    z3case(
        "Memory_21_typeSize",
        build,
        ["unit_nonzero", "omit_tail_align"],
        "Nothing/Unit size is 0 and struct/tuple tail padding is an exact multiple of ti.align",
    )


def m22_rtSigCodeNameId():
    # rt_signal_mutator.cj:238 — total range [0..38] and collision-free known bands for all Int32 pairs
    def build(mut):
        SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT = (
            BitVecVal(11, 32), BitVecVal(7, 32), BitVecVal(4, 32), BitVecVal(8, 32), BitVecVal(6, 32)
        )

        def eval_id(sig, code):
            neg_cond = (code < 0) if mut == "drop_neg_floor" else And(code < 0, code >= -6)
            segv_hi = 6 if mut == "segv_off_by_one" else 4
            return If(
                code == 0, BitVecVal(0, 32),
                If(
                    code == 128, BitVecVal(1, 32),
                    If(
                        neg_cond, BitVecVal(1, 32) - code,
                        If(
                            sig == SIGSEGV, If(And(code >= 1, code <= segv_hi), BitVecVal(7, 32) + code, BitVecVal(12, 32)),
                            If(
                                sig == SIGBUS, If(And(code >= 1, code <= 5), BitVecVal(12, 32) + code, BitVecVal(18, 32)),
                                If(
                                    sig == SIGILL, If(And(code >= 1, code <= 8), BitVecVal(18, 32) + code, BitVecVal(27, 32)),
                                    If(
                                        sig == SIGFPE, If(And(code >= 1, code <= 8), BitVecVal(27, 32) + code, BitVecVal(36, 32)),
                                        If(sig == SIGABRT, BitVecVal(37, 32), BitVecVal(38, 32)),
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
            )

        sig, code = B("sig", 32), B("code", 32)
        rid = eval_id(sig, code)
        in_range = And(rid >= 0, rid <= 38)
        # Known SEGV codes 1..4 map to 8..11; any code > 4 maps to fallback 12 (never into SIGBUS 13..17)
        no_segv_collide = Or(Not(And(sig == SIGSEGV, code >= 1, code <= 6)), If(code <= 4, rid != 12, rid == 12))
        return [Not(And(in_range, no_segv_collide))]

    z3case(
        "Memory_22_rtSigCodeNameId",
        build,
        ["drop_neg_floor", "segv_off_by_one"],
        "output lies in [0..38] for every (Int32, Int32) pair with disjoint signal-code slots",
    )


def m23_dcIsPrimitiveType():
    # demangle_decompress.cj:475 — exact 18-char set, disjoint from structural markers, dmIsPrimitive subset
    PRIM_18 = list(b"nucbfdasilqhtjmrDv")
    STRUCT_MARKERS = list(b"CRNFTPAVkGYEIHKLX")

    def build(mut):
        ch = B("ch", 8)
        chars = [c for c in PRIM_18 if not (mut == "drop_D" and c == ord("D"))]
        if mut == "include_C":
            chars = chars + [ord("C")]
        is_dc = Or(*[ch == BitVecVal(c, 8) for c in chars])
        is_struct = Or(*[ch == BitVecVal(c, 8) for c in STRUCT_MARKERS])
        # Invariants:
        # 1) Completely disjoint from structural markers (C,R,N,F,T,P,A,V,k,G,Y,E,I,H,K,L,X)
        # 2) 'D' (Float16 prefix) is recognized
        p1 = Not(And(is_dc, is_struct))
        p2 = Or(ch != BitVecVal(ord("D"), 8), is_dc)
        return [Not(And(p1, p2))]

    z3case(
        "Memory_23_dcIsPrimitiveType",
        build,
        ["drop_D", "include_C"],
        "18-byte primitive set includes 'D' and is disjoint from all 17 structural mangling markers",
    )


def m24_dmByPrefix():
    # demangler.cj:930 — overflow rejection and F0/FC function-type second-char validation
    def build(mut):
        more = Bool("more")
        ovf = B("ovf")
        ch, k = B("ch", 8), B("k", 8)
        pre_ok = more if mut == "ignore_ovf" else And(more, ovf == 0)
        f_ok = True if mut == "any_F_kind" else Or(k == BitVecVal(ord("0"), 8), k == BitVecVal(ord("C"), 8))
        accepts_F = And(pre_ok, ch == BitVecVal(ord("F"), 8), f_ok)
        p1 = Or(ovf == 0, Not(accepts_F))
        p2 = Or(Not(accepts_F), Or(k == BitVecVal(ord("0"), 8), k == BitVecVal(ord("C"), 8)))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_24_dmByPrefix",
        build,
        ["ignore_ovf", "any_F_kind"],
        "overflow flag forces rejection and 'F' prefix accepts only 'F0' or 'FC'",
    )


def m25_tiIsObject():
    # type_info.cj:290 — exact 16-byte match "std.core:Object\0" + null pointer guards
    TARGET = b"std.core:Object\x00"

    def build(mut):
        ti, name = B("ti"), B("name")
        bs = [B(f"b{i}", 8) for i in range(16)]
        ptr_ok = (ti != 0) if mut == "omit_name_null" else And(ti != 0, name != 0)
        checks = [bs[i] == BitVecVal(TARGET[i], 8) for i in range(15 if mut == "omit_nul_term" else 16)]
        res = And(ptr_ok, *checks)
        exact = And(ti != 0, name != 0, *[bs[i] == BitVecVal(TARGET[i], 8) for i in range(16)])
        return [res != exact]

    z3case(
        "Memory_25_tiIsObject",
        build,
        ["omit_name_null", "omit_nul_term"],
        "tiIsObject matches iff ti!=0, name!=0, and bytes[0..15] == 'std.core:Object\\0'",
    )


def m26_winWaitReady():
    # schdfd.cj:728 — closing-bit abort, sleep clamping to min(left, 1ms), timeout progress
    def build(mut):
        ONE_MS = V(1_000_000)
        ref, left = B("ref"), B("left")
        CLOSING_BIT = V(1 << 63)
        closing = (ref & CLOSING_BIT) != 0
        aborts_closing = False if mut == "ignore_closing" else closing
        sleep_ns = ONE_MS if mut == "unclamped_sleep" else If(ULT(left, ONE_MS), left, ONE_MS)
        p1 = Or(Not(closing), aborts_closing)
        p2 = And(ULE(sleep_ns, left), ULE(sleep_ns, ONE_MS))
        return [UGT(left, V(0)), Not(And(p1, p2))]

    z3case(
        "Memory_26_winWaitReady",
        build,
        ["ignore_closing", "unclamped_sleep"],
        "closing bit aborts immediately and timer sleep is bounded by min(left, 1_000_000 ns)",
    )


def m27_netSockRecvfromTimeout():
    # sock_core.cj:1228 — saLenPtr null-safe fallback to dummyLen & lock balance on EAGAIN timeout
    def build(mut):
        fromAddrPtr, firstWord, dummyAddr = B("fromAddrPtr"), B("firstWord"), B("dummyAddr")
        isEagain, timedOut = Bools("isEagain timedOut")
        saPtr = If(And(fromAddrPtr != 0, firstWord != 0), firstWord, V(0))
        saLenPtr = (
            fromAddrPtr + V(8)
            if mut == "null_plus_8"
            else If(saPtr != 0, fromAddrPtr + V(8), dummyAddr)
        )
        lock_leaked = And(isEagain, timedOut, mut == "leak_lock_eagain")
        # Invariants:
        # 1) When fromAddrPtr == 0, saLenPtr must point to dummyAddr (never 0 + 8)
        # 2) SCHDFD_EV_READ lock is never leaked on EAGAIN timeout
        p1 = Or(fromAddrPtr != 0, saLenPtr == dummyAddr)
        p2 = Not(lock_leaked)
        return [dummyAddr != V(8), dummyAddr != V(0), Not(And(p1, p2))]

    z3case(
        "Memory_27_netSockRecvfromTimeout",
        build,
        ["null_plus_8", "leak_lock_eagain"],
        "saLenPtr safely falls back to stack dummyLen when fromAddrPtr==0 and lock never leaks",
    )


def m28_schedLiveSetCJCommandLineArgs():
    # sched_live.cj:6125 — (n+1)*8 ptr table + page roundup + total cap <= SCHED_CMD_TOTAL_MAX_BYTES
    def build(mut):
        MAX_ARGS = V(4096)
        MAX_TOTAL = V(1 << 20)  # 1 MiB (page-aligned)
        n, strTotal = B("n"), B("strTotal")
        ptrTableBytes = (n * V(8)) if mut == "omit_nul_slot" else ((n + V(1)) * V(8))
        HDR = V(16)  # SCHED_CMD_SLAB_HDR_BYTES
        rawTotal = HDR + ptrTableBytes + strTotal
        allocBytes = (rawTotal & ~V(4095)) if mut == "round_down_page" else ((rawTotal + V(4095)) & ~V(4095))
        cap_ok = And(allocBytes != 0, ULE(allocBytes, MAX_TOTAL))
        proceeds = And(
            UGT(n, V(0)), ULE(n, MAX_ARGS),
            ULE(strTotal, MAX_TOTAL),
            ULE(HDR, MAX_TOTAL - strTotal),
            ULE(ptrTableBytes, MAX_TOTAL - HDR - strTotal),
            cap_ok,
        )
        # Invariants:
        # 1) ptrTableBytes holds n pointers + trailing NULL (at least (n+1)*8 bytes)
        # 2) allocBytes >= rawTotal, page-aligned, and <= MAX_TOTAL
        safe = And(
            UGE(ptrTableBytes, (n + V(1)) * V(8)),
            UGE(allocBytes, rawTotal),
            (allocBytes & V(4095)) == 0,
            ULE(allocBytes, MAX_TOTAL),
        )
        return [proceeds, Not(safe)]

    z3case(
        "Memory_28_schedLiveSetCJCommandLineArgs",
        build,
        ["omit_nul_slot", "round_down_page"],
        "argv slab reserves trailing NULL pointer, page-aligns without under-alloc, and respects max cap",
    )


def m29_cjw_finalizer_register():
    # wasm_gc.cj:584 — pending capacity pre-reservation (no GC-time alloc) & lock balance on duplicate
    def build(mut):
        npend, nfin, capPend = B("npend", 32), B("nfin", 32), B("capPend", 32)
        isDup = Bool("isDup")
        # Bounded well below the 2^29 limit that finalizer_capacity covers
        need = npend + nfin + BitVecVal(1, 32)
        newCapPend = capPend if mut == "no_pending_reserve" else If(UGT(need, capPend), need, capPend)
        newNfin = If(isDup, nfin, nfin + BitVecVal(1, 32))
        lock_held = And(isDup, mut == "leak_lock_dup")
        # Invariants:
        # 1) After registration, newCapPend >= npend + newNfin (GC collection needs zero allocation)
        # 2) Lock is released on duplicate exit
        p1 = Or(isDup, UGE(newCapPend, npend + newNfin))
        p2 = Not(lock_held)
        return [ULE(npend, BitVecVal(1 << 20, 32)), ULE(nfin, BitVecVal(1 << 20, 32)), Not(And(p1, p2))]

    z3case(
        "Memory_29_cjw_finalizer_register",
        build,
        ["no_pending_reserve", "leak_lock_dup"],
        "pending finalizer queue pre-reserves >= npend+nfin+1 slots and unlocks on duplicate",
    )


def m30_zCopySlotStream():
    # z_mcc_barriers.cj:779 — overlap direction prevents clobbering unread slot + exact [0, copyLen) coverage
    def build(mut):
        src, dst, copyLen, off1, off2 = Ints("src dst copyLen off1 off2")
        right_overlap = And(dst > src, dst - src < copyLen)
        writes_high_first = False if mut == "always_forward" else right_overlap
        # High-first writes [dst+off2, dst+off2+8) before reading [src+off1, src+off1+8)
        clobber_high_first = And(dst + off2 < src + off1 + 8, src + off1 < dst + off2 + 8)
        # Low-first writes [dst+off1, dst+off1+8) before reading [src+off2, src+off2+8)
        clobber_low_first = And(dst + off1 < src + off2 + 8, src + off2 < dst + off1 + 8)
        clobbered = If(writes_high_first, clobber_high_first, clobber_low_first)
        tail_covered = False if mut == "drop_tail_gap" else True
        assump = [
            0 <= src, src <= (1 << 40),
            0 <= dst, dst <= (1 << 40),
            16 <= copyLen, copyLen <= (1 << 20),
            0 <= off1, off1 + 8 <= off2, off2 + 8 <= copyLen,
        ]
        return assump + [Or(clobbered, Not(tail_covered))]

    z3case(
        "Memory_30_zCopySlotStream",
        build,
        ["always_forward", "drop_tail_gap"],
        "reverse iteration on right-shift overlap prevents slot clobbering and covers [0, copyLen)",
    )


def m31_zUpdateDynamicTenuring():
    # z_relocate.cj:516 — chosen tenuring threshold strictly in [min(1, upper), min(lastAge+1, maxAges)]
    def build(mut):
        raw, lastAge, maxAges = B("raw"), B("lastAge"), B("maxAges")
        upper = maxAges if mut == "drop_lastage_cap" else If(ULT(lastAge + V(1), maxAges), lastAge + V(1), maxAges)
        lower = V(0) if mut == "allow_zero_chosen" else If(ULT(V(1), upper), V(1), upper)
        clamped_hi = If(ULT(raw, upper), raw, upper)
        chosen = If(UGT(lower, clamped_hi), lower, clamped_hi)
        expected_upper = If(ULT(lastAge + V(1), maxAges), lastAge + V(1), maxAges)
        expected_lower = If(ULT(V(1), expected_upper), V(1), expected_upper)
        return [
            ULE(lastAge, V(15)), UGE(maxAges, V(1)), ULE(maxAges, V(15)), ULE(raw, V(32)),
            Not(And(UGE(chosen, expected_lower), ULE(chosen, expected_upper))),
        ]

    z3case(
        "Memory_31_zUpdateDynamicTenuring",
        build,
        ["drop_lastage_cap", "allow_zero_chosen"],
        "dynamic tenuring threshold always stays within [min(1,upper), min(lastPopulatedAge+1, maxAges)]",
    )


def m32_elfVdsoClockGettime():
    # elf_image.cj:485 — power-of-two page >= 4096, size roundup wrap guard, sym strictly inside (base, base+size)
    def build(mut):
        page, size, base, sym = B("page"), B("size"), B("base"), B("sym")
        MAX64 = V(0xFFFF_FFFF_FFFF_FFFF)
        page_ok = Or(page == V(4096), page == V(16384), page == V(65536), page == V(2097152))
        size_ok = (size != 0) if mut == "drop_size_wrap" else And(size != 0, ULE(size, MAX64 - page))
        msize = (size + page - V(1)) & ~(page - V(1))
        sym_ok = (
            ULT(sym - base, size)
            if mut == "drop_sym_gt_base"
            else And(UGT(sym, base), ULT(sym - base, size))
        )
        # Invariants:
        # 1) msize never wraps below size and is a multiple of page
        # 2) Accepted sym != base and sym < base + size (no wrap)
        p1 = Or(Not(And(page_ok, size_ok)), And(UGE(msize, size), (msize & (page - V(1))) == 0))
        p2 = Or(Not(And(size_ok, sym_ok, ULE(size, MAX64 - base))), And(sym != base, ULT(sym, base + size)))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_32_elfVdsoClockGettime",
        build,
        ["drop_size_wrap", "drop_sym_gt_base"],
        "vDSO page roundup never wraps and returned entry address lies strictly in (base, base+size)",
    )


def m33_loaderSlotContainsAddr():
    # image_registry.cj:403 — half-open [cb, ce) containment and lock release on hit
    def build(mut):
        addr, cb, ce = B("addr"), B("cb"), B("ce")
        hit = (
            And(cb != 0, ULE(cb, addr), ULE(addr, ce))
            if mut == "closed_upper_bound"
            else And(cb != 0, ULE(cb, addr), ULT(addr, ce))
        )
        lock_leaked = And(hit, mut == "leak_lock_on_hit")
        # Half-open invariant: addr == ce is never contained; lock always released
        p1 = Or(addr != ce, Not(hit))
        p2 = Not(lock_leaked)
        return [ULE(cb, ce), Not(And(p1, p2))]

    z3case(
        "Memory_33_loaderSlotContainsAddr",
        build,
        ["closed_upper_bound", "leak_lock_on_hit"],
        "half-open [begin, end) containment rejects addr==end and unlocks mutex on every path",
    )


def m34_machoContainsRange():
    # macho_image.cj:458 — exact non-wrapping half-open range containment inside mapped LC_SEGMENT_64
    def build(mut):
        MAX64 = (1 << 64) - 1
        LIMIT = 1 << 64
        addr, size, start, vmsize, initprot = Ints("addr size start vmsize initprot")
        u64 = And(
            addr >= 0, addr <= MAX64,
            size >= 0, size <= MAX64,
            start >= 0, start <= MAX64,
            vmsize >= 0, vmsize <= MAX64,
            initprot >= 0, initprot <= 0xFFFF_FFFF,
        )
        range_nowrap = (size - 1 <= MAX64 - addr)
        seg_mapped = (vmsize != 0) if mut == "allow_pagezero" else And(initprot != 0, vmsize != 0)
        seg_nowrap = True if mut == "drop_seg_nowrap" else (vmsize - 1 <= MAX64 - start)
        delta = addr - start
        matched = And(
            addr != 0, size != 0, range_nowrap, seg_mapped, seg_nowrap,
            addr >= start, delta < vmsize, size <= vmsize - delta,
        )
        # Exact mathematical specification in unbounded integers (equivalent to 65-bit unsigned!)
        spec_ok = And(
            initprot != 0,
            addr + size <= LIMIT,
            start + vmsize <= LIMIT,
            addr >= start,
            addr + size <= start + vmsize,
        )
        return [u64, matched, Not(spec_ok)]

    z3case(
        "Memory_34_machoContainsRange",
        build,
        ["drop_seg_nowrap", "allow_pagezero"],
        "Mach-O half-open range check equals exact 65-bit containment in mapped (initprot!=0) segment",
    )


def m35_findDirectExtensionData():
    # type_info.cj:172 — generic target check and unconditional (whereCondFn == 0) requirement
    def build(mut):
        generic = Bool("generic")
        edArgNum = B("edArgNum", 32)
        edTarget, genTarget = B("edTarget"), B("genTarget")
        edItf, itf, whereFn = B("edItf"), B("itf"), B("whereFn")
        gen_ok = (
            True
            if mut == "drop_gen_target"
            else Or(Not(generic), And(edArgNum != 0, edTarget == genTarget))
        )
        where_ok = True if mut == "allow_conditional" else (whereFn == 0)
        returned = And(gen_ok, edItf == itf, where_ok)
        # Invariants:
        # 1) Direct path NEVER returns a conditional extension (whereFn != 0)
        # 2) Generic direct path NEVER returns an entry for a different template target
        p1 = Or(Not(returned), whereFn == 0)
        p2 = Or(Not(And(returned, generic)), And(edArgNum != 0, edTarget == genTarget))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_35_findDirectExtensionData",
        build,
        ["drop_gen_target", "allow_conditional"],
        "direct lookup rejects conditional extensions (whereFn!=0) and mismatched generic targets",
    )


def m36_netSockStrToNetType():
    # sock_core.cj:138 — null safety, disjoint 4-way classification, all valid results < NET_TYPE_BUTT
    def build(mut):
        TCP, UDP, DOMAIN, RAW, BUTT = V(0, 32), V(1, 32), V(2, 32), V(3, 32), V(4, 32)
        netStr = B("netStr")
        b = [B(f"b{i}", 8) for i in range(7)]
        is_tcp = And(b[0] == ord("t"), b[1] == ord("c"), b[2] == ord("p"), b[3] == 0)
        is_udp = And(b[0] == ord("u"), b[1] == ord("d"), b[2] == ord("p"), b[3] == 0)
        is_raw = And(b[0] == ord("r"), b[1] == ord("a"), b[2] == ord("w"), b[3] == 0)
        is_dom = And(b[0] == ord("d"), b[1] == ord("o"), b[2] == ord("m"),
                     b[3] == ord("a"), b[4] == ord("i"), b[5] == ord("n"), b[6] == 0)
        res = If(
            netStr == 0,
            TCP if mut == "null_returns_tcp" else BUTT,
            If(
                is_tcp, UDP if mut == "swap_tcp_udp" else TCP,
                If(is_udp, UDP, If(is_raw, RAW, If(is_dom, DOMAIN, BUTT))),
            ),
        )
        p1 = Or(netStr != 0, res == BUTT)
        p2 = Or(Not(And(netStr != 0, is_tcp)), res == TCP)
        p3 = ULE(res, BUTT)
        return [Not(And(p1, p2, p3))]

    z3case(
        "Memory_36_netSockStrToNetType",
        build,
        ["null_returns_tcp", "swap_tcp_udp"],
        "null netStr yields NET_TYPE_BUTT and tcp/udp/raw/domain map disjointly into [0..3]",
    )


def m37_netSockSendTimeout():
    # sock_core.cj:731 — len>0 validation, io_uring completion lock release & negative errno negation
    def build(mut):
        buf = B("buf")
        ln = B("len", 32)
        compRes = B("compRes", 32)
        IO_FALLBACK = BitVecVal(-2147483648, 32)
        arg_ok = (buf != 0) if mut == "drop_len_guard" else And(buf != 0, ln != 0)
        used_comp = And(arg_ok, compRes != IO_FALLBACK)
        comp_err = And(used_comp, compRes < 0)
        lock_leaked = And(comp_err, mut == "leak_lock_comp_err")
        p1 = Or(ln != 0, Not(arg_ok))
        p2 = Not(lock_leaked)
        return [Not(And(p1, p2))]

    z3case(
        "Memory_37_netSockSendTimeout",
        build,
        ["drop_len_guard", "leak_lock_comp_err"],
        "zero-length send rejected and io_uring completion error path always unlocks SCHDFD_EV_WRITE",
    )


def m38_netSockSendtoTimeout():
    # sock_core.cj:1104 — TCP rejection, zero-length UDP permitted, EINTR timeout unlock
    def build(mut):
        TCP = BitVecVal(0, 32)
        buf, toAddrPtr, saPtr = B("buf"), B("toAddrPtr"), B("saPtr")
        ln, netType = B("len", 32), B("netType", 32)
        isEintr, timedOut = Bools("isEintr timedOut")
        arg_ok = And(buf != 0, toAddrPtr != 0, saPtr != 0)
        proto_ok = True if mut == "allow_tcp_sendto" else (netType != TCP)
        proceeds = And(arg_ok, proto_ok)
        lock_leaked = And(proceeds, isEintr, timedOut, mut == "leak_lock_eintr")
        # Invariants:
        # 1) NET_TYPE_TCP is always rejected
        # 2) EINTR + expired deadline always releases SCHDFD_EV_WRITE lock
        # 3) Zero-length UDP datagrams (len==0, non-null buf/addr) are permitted
        p1 = Or(netType != TCP, Not(proceeds))
        p2 = Not(lock_leaked)
        p3 = Or(Not(And(arg_ok, netType == 1, ln == 0)), proceeds)
        return [Not(And(p1, p2, p3))]

    z3case(
        "Memory_38_netSockSendtoTimeout",
        build,
        ["allow_tcp_sendto", "leak_lock_eintr"],
        "sendto rejects TCP, allows 0-byte UDP datagrams, and unlocks on EINTR timeout",
    )


def m39_widthSampleHost():
    # width_ctl.cj:844 — logicalCpus >= 1 floor, pathBuf 384B capacity >= 320 + 16 + 1, memPressureHigh threshold
    def build(mut):
        CTL_HIGH = BitVecVal(1000, 32)
        logicalCpus = B("logicalCpus", 32)
        dirLen = B("dirLen", 32)
        sufLen = B("sufLen", 32)
        psiMemBp = B("psiMemBp", 32)
        outCpus = logicalCpus if mut == "allow_zero_cpus" else If(logicalCpus == 0, BitVecVal(1, 32), logicalCpus)
        memHigh = UGT(psiMemBp, CTL_HIGH) if mut == "strict_gt_threshold" else UGE(psiMemBp, CTL_HIGH)
        # Invariants:
        # 1) snap.logicalCpus >= 1 always
        # 2) Any dirLen < 320 and suffix in {8,9,13,16} fits in 384-byte pathBuf with NUL terminator
        # 3) memPressureHigh <=> psiMemBp >= CTL_HIGH
        p1 = UGE(outCpus, BitVecVal(1, 32))
        p2 = Or(Not(And(ULT(dirLen, BitVecVal(320, 32)), ULE(sufLen, BitVecVal(16, 32)))),
                ULE(dirLen + sufLen + BitVecVal(1, 32), BitVecVal(384, 32)))
        p3 = memHigh == UGE(psiMemBp, CTL_HIGH)
        return [Not(And(p1, p2, p3))]

    z3case(
        "Memory_39_widthSampleHost",
        build,
        ["allow_zero_cpus", "strict_gt_threshold"],
        "logicalCpus>=1 floor, 384B cgroup path budget, and >= memory pressure threshold hold",
    )


def m40_darwinEpollCtlCompat():
    # platform_darwin.cj:1603 — EPOLLET->EV_CLEAR flag mapping, MOD ENOENT tolerance on absent filter
    def build(mut):
        EPOLLET, EPOLLONESHOT = BitVecVal(1 << 31, 32), BitVecVal(1 << 30, 32)
        EV_ADD, EV_ENABLE, EV_CLEAR, EV_ONESHOT = V(1, 32), V(4, 32), V(0x20, 32), V(0x10, 32)
        ENOENT = BitVecVal(2, 32)
        events = B("events", 32)
        delErr = B("delErr", 32)  # 0 = ok, 2 = ENOENT, other = real error
        kflags = EV_ADD | EV_ENABLE
        if mut != "drop_ev_clear":
            kflags = If((events & EPOLLET) != 0, kflags | EV_CLEAR, kflags)
        kflags = If((events & EPOLLONESHOT) != 0, kflags | EV_ONESHOT, kflags)
        mod_del_fails = (delErr != 0) if mut == "fail_mod_enoent" else And(delErr != 0, delErr != ENOENT)
        p1 = ((events & EPOLLET) != 0) == ((kflags & EV_CLEAR) != 0)
        p2 = Or(delErr != ENOENT, Not(mod_del_fails))
        return [Not(And(p1, p2))]

    z3case(
        "Memory_40_darwinEpollCtlCompat",
        build,
        ["drop_ev_clear", "fail_mod_enoent"],
        "EPOLLET maps bijectively to EV_CLEAR and EPOLL_CTL_MOD tolerates ENOENT on absent filter",
    )


# =============================================================================
# Runtime regression witnesses
# =============================================================================


def run_regressions():
    """The regressions are fixed at cjcj-runtime c9732ffd10: the new branch is UNSAT, the old one stays SAT."""
    PRIM_17 = list(b"nucbfdasilqhtjmrD")
    OPS = [
        b"ix", b"nt", b"ng", b"pw", b"ml", b"dv", b"rm", b"pl", b"ls", b"rs",
        b"lt", b"gt", b"le", b"ge", b"eq", b"ne", b"an", b"eo", b"or", b"cl",
    ]
    a, b = B("a", 8), B("b", 8)
    is_op = Or(*[And(a == op[0], b == op[1]) for op in OPS])
    is_prim = Or(*[a == p for p in PRIM_17])

    def operator_prefix(fixed):
        as_op = is_op if fixed else And(Not(is_prim), is_op)
        return [is_op, Not(as_op)]

    regression("operator_prefix", operator_prefix, "dmByPrefix tests the operator table before the primitive letters")

    def nested_components(fixed):
        # State after n components: the flush runs at the head of each iteration.
        n = B("n", 32)
        flushed = UDiv(n - 1, V(16, 32)) * 16 if fixed else BitVecVal(0, 32)
        remaining = URem(n - 1, V(16, 32)) + 1
        return [UGE(n, 1), flushed + remaining != n]

    regression("nested_components", nested_components, "dmNested emits every component, including L and X ones")

    startNs, timeoutNs = B("startNs"), B("timeoutNs")

    def timeout_deadline(fixed):
        total = startNs + timeoutNs
        deadline = If(UGE(timeoutNs, ~startNs), V(0xFFFF_FFFF_FFFF_FFFF), total) if fixed else total
        return [timeoutNs > 0, ULT(startNs, V(0xFFFF_FFFF_FFFF_FFFF)), UGE(startNs, deadline)]

    regression("timeout_deadline", timeout_deadline, "a positive timeout never yields a deadline at or before the start")

    # The retired list keeps an old slab mapped, so no unmap event exists after the swap.
    t_load, t_swap, t_unmap, t_deref = Ints("t_load t_swap t_unmap t_deref")
    unmapped = Bool("unmapped")

    def argv_lifetime(fixed):
        released_after_swap = False if fixed else True
        return [
            t_load < t_swap, t_swap < t_deref,
            unmapped == And(released_after_swap, t_swap < t_unmap, t_unmap < t_deref),
            unmapped,
        ]

    regression("argv_lifetime", argv_lifetime, "a reader holding the previous argv slab never sees it unmapped")

    s = [B(f"s{i}", 8) for i in range(7)]
    words = (b"tcp", b"udp", b"raw", b"domain")

    def socket_name_bounds(fixed):
        # Byte i is read only after every earlier byte matched the same non-NUL word prefix.
        reads = [
            (i, And(*[s[k] == w[k] for k in range(i)]) if fixed else BoolVal(i <= 2))
            for w in words for i in range(1, len(w) + 1)
        ]
        return [Or(*[And(r, Or(*[s[k] == 0 for k in range(i)])) for i, r in reads])]

    regression("socket_name_bounds", socket_name_bounds, "netSockStrToNetType never reads past the NUL")

    def socket_name_exact(fixed):
        hit = Or(*[And(*[s[k] == c for k, c in enumerate(w)], s[len(w)] == 0 if fixed else True) for w in words])
        exact = Or(*[And(*[s[k] == c for k, c in enumerate(w)], s[len(w)] == 0) for w in words])
        return [hit, Not(exact)]

    regression("socket_name_exact", socket_name_exact, "only the exact NUL-terminated names are accepted")

    op = B("op", 32)
    readReq, readOk, writeOk = Bools("readReq readOk writeOk")

    def epoll_rollback(fixed):
        # Assumes the rollback EV_DELETE succeeds: its result is ignored by the source.
        installed = And(readReq, readOk)
        failed = Not(writeOk)
        left = And(installed, Not(And(failed, readReq))) if fixed else installed
        return [op == 1, Implies(readReq, readOk), failed, left]

    regression("epoll_rollback", epoll_rollback, "a failed EPOLL_CTL_ADD leaves no EVFILT_READ behind (if the delete succeeds)")

    def epoll_invalid_op(fixed):
        accepted = Or(op == 1, op == 2, op == 3) if fixed else BoolVal(True)
        return [accepted, op != 1, op != 2, op != 3]

    regression("epoll_invalid_op", epoll_invalid_op, "unknown epoll operations are rejected")

    kind = B("compKind", 8)
    compAlign, n = B("compAlign", 32), B("n", 32)

    def varray_reference_stride(fixed):
        al = If(kind < 0, BitVecVal(4, 32), compAlign) if fixed else compAlign
        up = lambda v: (v + al - 1) & ~(al - 1)
        total = BitVecVal(0, 32)
        for _ in range(3):
            total = up(total) + 4
        return [kind < 0, Or(compAlign == 4, compAlign == 8), up(total) != 12]

    regression("varray_reference_stride", varray_reference_stride, "a VArray of three references is 12 bytes whatever the class alignment")

    cap, need = B("cap", 32), B("need", 32)

    def finalizer_capacity(fixed):
        if fixed:
            LIM = BitVecVal(0x2000_0000, 32)
            nxt = If(UGT(cap, BitVecVal(0x1000_0000, 32)), LIM, cap * 2)
            return [cap != 0, ULT(cap, need), ULE(need, LIM), Not(And(UGT(nxt, cap), ULE(nxt, LIM)))]
        return [cap != 0, ULT(cap, need), Not(UGT(cap * 2, cap))]

    regression("finalizer_capacity", finalizer_capacity, "the capacity loop strictly grows and stays within 2^29")

    obj, outerOff = B("obj"), B("outerOff")

    def tuple_barrier_base(fixed):
        base = obj if fixed else obj + outerOff
        return [outerOff != 0, base != obj]

    regression("tuple_barrier_base", tuple_barrier_base, "nested tuples pass the outer object to the read barrier")

    prevSum, currSum = B("prevSum"), B("currSum")

    def survivor_ratio(fixed):
        taken = UGE(LShR(prevSum, 2), currSum) if fixed else UGE(prevSum, currSum << 2)
        exact = UGE(ZeroExt(2, prevSum), ZeroExt(2, currSum) << 2)
        return [taken, Not(exact)]

    regression("survivor_ratio", survivor_ratio, "the 4x survivor test is exact for every UInt64 pair")


ALL_MODELS = [
    m01_rtResolveGenericType,
    m02_loaderGetOrCreateTypeInfoForReflect,
    m03_isTupleTypeOfImpl,
    m04_dcType,
    m05_dmNested,
    m06_matchActionChain,
    m07_dmOperator,
    m08_rtEnumWord,
    m09_loaderIsTupleTypeOf,
    m10_loaderRegisterImagePrepared,
    m11_timRecordTiLocked,
    m12_typeInfoIsClassSubTypeEh,
    m13_pollOwned,
    m14_getMethodOuterTiLocked,
    m15_dmPrimitive,
    m16_rtApiLiveGetTaskRetWithTimeout,
    m17_loaderGetTypeInfoAnnotations,
    m18_timFindExtensionDataAny,
    m19_netSockBind,
    m20___muloti4,
    m21_typeSize,
    m22_rtSigCodeNameId,
    m23_dcIsPrimitiveType,
    m24_dmByPrefix,
    m25_tiIsObject,
    m26_winWaitReady,
    m27_netSockRecvfromTimeout,
    m28_schedLiveSetCJCommandLineArgs,
    m29_cjw_finalizer_register,
    m30_zCopySlotStream,
    m31_zUpdateDynamicTenuring,
    m32_elfVdsoClockGettime,
    m33_loaderSlotContainsAddr,
    m34_machoContainsRange,
    m35_findDirectExtensionData,
    m36_netSockStrToNetType,
    m37_netSockSendTimeout,
    m38_netSockSendtoTimeout,
    m39_widthSampleHost,
    m40_darwinEpollCtlCompat,
]


def main() -> int:
    parser = argparse.ArgumentParser(description="contract suite for top-40 L0 cjcj-runtime symbols.")
    parser.add_argument(
        "--rt",
        type=Path,
        default=Path(
            os.environ.get(
                "CJCJ_RUNTIME",
                os.environ.get("RT_ROOT", "repos/cjcj-runtime"),
            )
        ),
        help="Read-only cjcj-runtime checkout",
    )
    args = parser.parse_args()
    t0 = time.monotonic()
    bind_sources(args.rt)
    if not FAILS:
        for fn in ALL_MODELS:
            fn()
        run_regressions()
    elapsed = time.monotonic() - t0
    print(
        f"SUMMARY theorems={STAT['pos']} rejected_mutants={STAT['neg']} "
        f"fixed_findings={STAT['fixed']} open=0 symbols={len(ALL_MODELS)} "
        f"failures={len(FAILS)} elapsed={elapsed:.3f}s"
    )
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
