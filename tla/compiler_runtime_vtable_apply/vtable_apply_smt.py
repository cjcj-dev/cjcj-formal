"""Z3 proofs for rt_apply argument marshalling and TypeInfo/ExtensionDef metadata.

prove() is the only way to register a proof. It needs a satisfiable hypothesis,
an unsat negation, and a mutated model for which the same claim is refutable.
An `unknown` from the solver counts as a failure everywhere.
"""
from z3 import (And, BitVec, BitVecVal, Bool, BoolVal, Concat, Extract, If, Implies, Int, LShR, Not, Or,
                Solver, URem, ULE, ULT, UGE, ZeroExt, sat, unsat)

import source_model as src

W = 64


def bv(value, bits=W):
    return BitVecVal(value, bits)


class Suite:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.proofs = self.controls = self.witnesses = 0
        self.failures, self.findings, self.notes = [], [], []

    def _check(self, *constraints):
        s = Solver()
        s.set(timeout=15000)
        s.add(*constraints)
        result = s.check()
        return result, (s.model() if result == sat else None)

    def _expect(self, label, want, *constraints):
        got, model = self._check(*constraints)
        if got != want:
            self.failures.append(f"{label}: expected {want}, got {got}" + (f" {model}" if model else ""))
        elif self.verbose:
            print(f"  ok {label}")
        return got == want

    def prove(self, name, build, good, bad):
        """build(params) -> (hypotheses, claim); `bad` is the mutated parameter set."""
        hyp, claim = build(good)
        self._expect(f"{name} [hypotheses satisfiable]", sat, *hyp)
        self.proofs += self._expect(f"{name} [proof]", unsat, *hyp, Not(claim))
        hyp, claim = build(bad)
        self.controls += self._expect(f"{name} [negative control]", sat, *hyp, Not(claim))

    def finding(self, where, text, *constraints):
        if self._expect(f"finding witness {where}", sat, *constraints):
            self.witnesses += 1
            self.findings.append(f"{where}: {text}")


# --- argument packing -------------------------------------------------------

ABI = {  # registers and shadow space fixed by the platform ABI documents
    "sysv": dict(G=6, F=8, shared=False, x8=False, shadow=0),
    "win64": dict(G=4, F=4, shared=True, x8=False, shadow=32),
    "aapcs64": dict(G=8, F=8, shared=False, x8=True, shadow=0),
}
GPR, FPR, STACK = bv(0), bv(1), bv(2)


def runtime_put(p, fp, g, f, s):
    """rtPutGpr / rtPutFpr. Returns (accepted, buffer word written, next state)."""
    G, RS = bv(p["G"]), bv(p["G"] + p["F"])
    cur, limit = (f, RS) if fp else (g, G)
    in_reg = ULE(cur, limit) if p.get("off_by_one") else ULT(cur, limit)
    ok = Or(in_reg, Not(UGE(s, bv(p["buf"] - p["margin"]))))
    step_g = in_reg if (not fp or p["shared"]) else BoolVal(False)
    step_f = in_reg if (fp or p["shared"]) else BoolVal(False)
    return ok, If(in_reg, cur, s), (g + If(step_g, bv(1), bv(0)), f + If(step_f, bv(1), bv(0)),
                                    s + If(in_reg, bv(0), bv(1)))


def abi_put(a, fp, ng, nf, ns):
    """The ABI's own assignment. Returns (bank, index, next state)."""
    if a["shared"]:  # Win64: ng is the argument position, nf mirrors it
        in_reg = ULT(ng, bv(a["G"]))
        return (If(in_reg, FPR if fp else GPR, STACK), If(in_reg, ng, ng - bv(a["G"])),
                (ng + 1, nf + 1, If(in_reg, ns, ns + 1)))
    cur, limit = (nf, a["F"]) if fp else (ng, a["G"])
    in_reg = ULT(cur, bv(limit))
    inc = If(in_reg, bv(1), bv(0))
    return (If(in_reg, FPR if fp else GPR, STACK), If(in_reg, cur, ns),
            (ng if fp else ng + inc, nf + inc if fp else nf, ns + bv(1) - inc))


def related(a, state, spec):
    (g, f, s), (ng, nf, ns) = state, spec
    G, RS = bv(a["G"]), bv(a["G"] + a["F"])
    if a["shared"]:
        used = If(ULT(ng, G), ng, G)
        return And(ULT(ng, bv(1 << 20)), nf == ng, ns == ng - used, g == used, f == G + used, s == RS + ns)
    return And(ULE(ng, G), ULE(nf, bv(a["F"])), ULT(ns, bv(1 << 20)), g == ng, f == G + nf, s == RS + ns)


def bank_of(a, word):
    G, RS = bv(a["G"]), bv(a["G"] + a["F"])
    return (If(ULT(word, G), GPR, If(ULT(word, RS), FPR, STACK)),
            If(ULT(word, G), word, If(ULT(word, RS), word - G, word - RS)))


def packing(S, t):
    a, name = ABI[t["abi"]], t["name"]
    S0 = [BitVec(n, W) for n in ("g", "f", "s")]
    N0 = [BitVec(n, W) for n in ("ng", "nf", "ns")]
    RS, last = t["G"] + t["F"], t["buf"] - t["margin"]
    if (t["G"], t["F"], t["shared"]) != (a["G"], a["F"], a["shared"]):
        S.failures.append(f"{name}: register configuration differs from the {t['abi']} ABI")

    def init(p):
        zero = (bv(0), bv(0), bv(0))
        return [BoolVal(True)], related(a, (bv(0), bv(p["f0"]), bv(p["G"] + p["F"])), zero)
    S.prove(f"{name}: initial cursors match the ABI's empty state", init, dict(t, f0=t["G"]), dict(t, f0=0))

    for fp in (False, True):
        kind = "FPR" if fp else "GPR"

        def step(p, fp=fp):
            ok, word, nxt = runtime_put(p, fp, *S0)
            bank, idx, spec = abi_put(a, fp, *N0)
            got = bank_of(a, word)
            return [related(a, S0, N0), ok], And(got[0] == bank, got[1] == idx, related(a, nxt, spec))
        S.prove(f"{name}: put{kind} preserves ABI placement (no register overflow)", step, t, dict(t, off_by_one=True))

        def bounds(p, fp=fp):
            ok, word, nxt = runtime_put(p, fp, *S0)
            return [related(a, S0, N0), ULE(S0[2], bv(p["buf"] - p["margin"])), ok], And(
                ULT(word, bv(p["buf"])), ULE(nxt[2], bv(p["buf"] - p["margin"])),
                Implies(URem(nxt[2], bv(2)) == 1, ULT(nxt[2], bv(p["buf"]))))
        S.prove(f"{name}: put{kind} and the padding word stay inside the argument buffer", bounds, t, dict(t, margin=-1))

    if t["shared"]:
        def lockstep(p):
            hyp, claim = [S0[0] + bv(4) == S0[1], ULE(S0[0], bv(4))], []
            for fp in (False, True):
                _, _, nxt = runtime_put(p, fp, *S0)
                claim.append(nxt[0] + bv(4) == nxt[1])
            return hyp, And(*claim)
        S.prove(f"{name}: positional slots advance GPR and FPR cursors together", lockstep, t, dict(t, shared=False))

    word, sp = BitVec("word", W), BitVec("sp", W)

    def spill(p):
        s = S0[2]
        padded = If(And(p["pad"], URem(s, bv(2)) == 1), s + 1, s)
        size = (padded - bv(RS)) * 8
        # The stub pushes the block top-down, then reserves shadow space.
        call_sp = sp - size - bv(p["stub"]["shadow"])
        src_word = LShR(bv(p["stub"]["base"]), 3) + word
        callee_reads = call_sp + bv(a["shadow"]) + word * 8
        stored_at = sp - size + (src_word - bv(RS)) * 8
        return ([UGE(s, bv(RS)), ULE(s, bv(last)), ULT(word, s - bv(RS)), URem(sp, bv(16)) == 0, UGE(sp, bv(1 << 16))],
                And(URem(call_sp, bv(16)) == 0, callee_reads == stored_at, ULT(word * 8, size)))
    S.prove(f"{name}: spilled words are where the callee reads them, SP 16-byte aligned", spill,
            dict(t, pad=True), dict(t, pad=False))
    S.prove(f"{name}: stub spill base and shadow space match the buffer layout", spill, dict(t, pad=True),
            dict(t, pad=True, stub=dict(t["stub"], base=t["stub"]["base"] + 8)))

    reg = BitVec("reg", W)

    def reload(p):
        def table(regs):
            value = bv(1 << 40)
            for i, off in regs.items():
                value = If(reg == bv(i), bv(off), value)
            return value
        return [ULT(reg, bv(a["G"]))], And(
            table(p["stub"]["gpr"]) == reg * 8,
            *[bv(p["stub"]["fpr"][i]) == bv(8 * (a["G"] + i)) for i in range(a["F"])])
    swapped = dict(t["stub"]["gpr"])
    swapped[0], swapped[1] = swapped[1], swapped[0]
    S.prove(f"{name}: stub reloads every register from its own word", reload, t,
            dict(t, stub=dict(t["stub"], gpr=swapped)))

    sret, arg0 = BitVec("sret", W), BitVec("arg0", W)

    def sret_slot(p):
        g0 = If(BoolVal(p["x8"]), arg0, sret)
        x8 = If(BoolVal(p["x8"] and p["stub"]["x8"]), sret, bv(0))
        used = bv(0) if p["x8"] else bv(1)
        want = And(x8 == sret, g0 == arg0, used == 0) if a["x8"] else And(g0 == sret, used == 1)
        return [sret != arg0, sret != 0], want
    S.prove(f"{name}: sret pointer uses only its ABI register", sret_slot, t, dict(t, x8=not t["x8"]))


# --- metadata layout --------------------------------------------------------

def metadata(S, m):
    k, j = Int("k"), Int("j")
    rows = m["ti"]

    def pick(index, column):
        value = Int("undefined")
        for i, row in enumerate(column):
            value = If(index == i, row, value)
        return value

    def ti(p):
        comp, loader, obj, width = ([r[c] for r in p] for c in (1, 2, 3, 4))
        return [0 <= k, k < j, j < len(p)], And(
            pick(k, comp) == pick(k, loader), pick(k, comp) == pick(k, obj),
            pick(j, comp) == pick(j, loader), pick(j, comp) == pick(j, obj),
            pick(k, loader) + pick(k, width) <= pick(j, loader),
            pick(j, loader) + pick(j, width) <= m["ti_size"][1])
    mutated = [tuple(r) for r in rows]
    a, b = mutated[15], mutated[16]
    mutated[15], mutated[16] = (*a[:2], b[2], *a[3:]), (*b[:2], a[2], *b[3:])
    S.prove("TypeInfo: compiler, rt_loader and rt_obj agree on all 18 offsets, no overlap", ti, rows, mutated)
    if m["ti_size"][0] != m["ti_size"][1] or m["ti_count"] != len(rows):
        S.failures.append(f"TypeInfo size/field count differs: {m['ti_size']} {m['ti_count']}")

    def ed(p):
        offs = [Int(f"off{i}") for i in range(len(p["types"]))]
        hyp = [offs[0] == 0]
        for i in range(1, len(offs)):
            end, al = offs[i - 1] + p["types"][i - 1], p["types"][i]
            hyp += [offs[i] >= end, offs[i] < end + al, offs[i] % al == 0]
        return hyp, And(*[offs[i] == off for i, _, off in p["roles"]])
    good = dict(types=m["ed_types"], roles=m["ed"])
    roles = list(m["ed"])
    roles[5], roles[6] = (5, "x", roles[6][2]), (6, "x", roles[5][2])
    S.prove("ExtensionDef: LLVM struct layout equals the ED_OFF_* reader offsets", ed, good, dict(good, roles=roles))

    direct, same, iface = Bool("direct"), Bool("same_root"), Bool("iface_is_ti")
    size = BitVec("func_table_size", 16)

    def flags(p):
        base, d_bit, s_bit = (bv(x, 8) for x in m["ed_flag"])
        flag = base | If(direct, d_bit, bv(0, 8)) | If(same, s_bit, bv(0, 8))
        word = Concat(size, flag, If(iface, bv(1, 8), bv(0, 8)))  # little-endian u32 at ED+4
        upd, lock = bv(p["updated"], 32), bv(p["lock"], 32)
        locked, published = (word & ~upd) | lock, word | upd
        keep = [And(Extract(31, 16, w) == size, Extract(7, 0, w) == Extract(7, 0, word),
                    (Extract(15, 8, w) & bv(p["direct"] | p["outer"], 8)) == (flag & bv(p["direct"] | p["outer"], 8)))
                for w in (locked, published)]
        return [BoolVal(True)], And(
            (flag & bv(p["outer"], 8)) != 0, ((flag & bv(p["direct"], 8)) != 0) == direct,
            ((word & upd) == upd) == same, Implies(Not(same), (word & upd) == 0),
            (locked & upd) == lock, lock & upd == lock, *keep)
    S.prove("ExtensionDef flag: emitted bits decode correctly, VMT lock/publish keeps neighbours", flags,
            m["rt_flag"], dict(m["rt_flag"], updated=0x300))

    n, i = BitVec("n", W), BitVec("i", W)

    def table(p):
        fn_at = lambda x: x * 8
        outer_at = lambda x: (n + x) * 8
        read = (n + p["bias"]) * 8 + i * 8
        return [ULT(n, bv(1 << 16)), ULT(i, n)], And(
            fn_at(i) == i * 8, read == outer_at(i), UGE(read, n * 8), ULT(read, n * 16))
    S.prove("Function table: timOuterTI reads the outer entry the compiler emitted for slot i", table,
            dict(bias=0), dict(bias=1))

    x = BitVec("modifier", 32)

    def sret_bits(p):
        bits = [bv(b, 32) for b in p["bits"]]
        return [BoolVal(True)], And(((x & bv(p["mask"], 32)) != 0) == Or(*[(x & b) != 0 for b in bits]),
                                    *[bits[u] & bits[v] == 0 for u in range(4) for v in range(u)],
                                    *[b & bv(p["mut"], 32) == 0 for b in bits])
    S.prove("MethodInfo modifier: SRET_MASK is exactly the four disjoint HAS_SRET bits", sret_bits,
            m["sret"], dict(m["sret"], mask=m["sret"]["mask"] & ~m["sret"]["bits"][3]))


# --- outer TypeInfo dispatch -------------------------------------------------

def outer_type_info(S, m):
    args, dynamic = Int("target_type_args"), Bool("target_is_dynamic_gi")
    arg_num = If(dynamic, args, 0)               # GetEmptyExtensionDefContent
    is_fn = args != 0                            # GenerateFuncTableForType
    # A matching receiver has type arguments exactly when the target does.
    base = [args >= 0, args <= 255, Implies(dynamic, args > 0)]
    static_gi = And(args != 0, Not(dynamic))
    current = And(arg_num != 0, args != 0)       # calls the entry, otherwise returns it raw

    def agree(p):
        return base + ([] if p["static_gi"] else [Not(static_gi)]), p["calls"] == is_fn
    S.prove("Outer TI: non-generic and open-generic targets decode as emitted", agree,
            dict(calls=current, static_gi=False), dict(calls=current, static_gi=True))
    S.prove("Outer TI: deciding on the receiver's type-argument count is right for every target", agree,
            dict(calls=args != 0, static_gi=True), dict(calls=current, static_gi=True))
    if m["emit_fn_for_args"] and m["read_raw_on_argnum0"]:
        rt, cj = m["rt"], m["cj"]
        line = rt.line(src.TIM, "TypeInfo* or SentinelI8Ptr (0x1), never an `outerTiFunc` callback") + 2
        emit = cj.line(src.IED, "GenerateOuterTiFn(method, parent)")
        num = cj.line(src.IED, "IsDynamicGI()) { UInt64(targetType.GetTypeArgs().size) } else { 0u64 }")
        S.finding(f"{src.TIM}:{line}",
                  "timOuterTI returns a GetOuterTiFn code address as a TypeInfo* when the ExtensionDef target is a "
                  f"closed generic instance (e.g. `extend R<Int64> <: I`). {src.IED}:{num} emits argNum 0 for it, but "
                  f"{src.IED}:{emit} still fills the outer slots with functions. The C++ GetOuterTi tests the "
                  "receiver's type-argument count and calls the entry. Source-level; not reproduced at run time.",
                  *base, is_fn, Not(current))
    else:
        S.notes.append("outer TypeInfo mismatch for closed generic targets is no longer present in the sources")


# --- Darwin arm64 stack packing ----------------------------------------------

def darwin_packing(S, m):
    w1, w2 = Int("size1"), Int("size2")
    size_ok = lambda w: Or(w == 1, w == 2, w == 4, w == 8)
    packed = lambda: ((w1 + w2 - 1) / w2) * w2   # second argument, aligned to its own size

    def adjacent(p):
        return [size_ok(w1), size_ok(w2)] + ([w1 == 8, w2 == 8] if p["words_only"] else []), packed() == 8
    S.prove("aarch64-darwin: two spilled 8-byte arguments land where the callee reads them", adjacent,
            dict(words_only=True), dict(words_only=False))
    rt = m["rt"]
    gpr = rt.line(src.APPLY, "rawWriteU64(buf + sIdx * 8u64, word)")
    fpr = rt.line(src.APPLY, "rawWriteU64(buf + sIdx * 8u64, bits)")
    S.finding(f"{src.APPLY}:{gpr}",
              f"(also :{fpr}) on aarch64-darwin every spilled argument gets an 8-byte slot, but the Apple arm64 "
              "convention packs stack arguments at natural size, so a reflected call with two adjacent spilled "
              "Bool/Int8..Int32/Float16/Float32 arguments passes the second one at the wrong offset. The C++ "
              "ArgValue.h also uses 8-byte slots. Assumes Cangjie functions keep LLVM's default C convention. "
              "Source-level; not reproduced on a device.",
              size_ok(w1), size_ok(w2), packed() != 8)


def run(m, verbose=False):
    S = Suite(verbose)
    for t in m["targets"]:
        packing(S, t)
    metadata(S, m)
    outer_type_info(S, m)
    darwin_packing(S, m)
    t = m["targets"][0]
    words = [f"{x['name']} {x['buf'] - x['margin'] - x['G'] - x['F']}" for x in m["targets"]]
    line = m["rt"].line(src.APPLY, "if (sIdx >= APPLY_BUF_WORDS")
    S.notes.append(f"{src.APPLY}:{line}: rt_apply returns 0 with no exception once the spill area is full (stack words: "
                   f"{', '.join(words)}); the C++ ArgValue buffer grows instead")
    return S
