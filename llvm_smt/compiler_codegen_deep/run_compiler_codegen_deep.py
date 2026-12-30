#!/usr/bin/env python3
"""Bounded-exhaustive models of cjcj codegen: C ABI, EH CFG, closure layout, dispatch keys.

The models are hand transcriptions of the sources named in anchors.json. They prove
properties of the transcribed rules over the stated bounds, not of the compiled binary.
No third-party package is required; z3, when importable, only adds a cross-check.
Exit 0: every proof holds outside the reported [FIND] sets and every negative control
is caught. A [FIND] is a defect of the modelled source and does not fail the run.
"""
import argparse
import itertools
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
FINDS = []


def check(name, bad, detail=""):
    print("  [%s] %s%s" % ("FAIL" if bad else "PASS", name, (" -- " + detail) if detail else ""))
    if bad:
        FAILS.append(name)
        print("         counterexample: %r" % (bad[0],))


def control(name, bad):
    if bad:
        print("  [PASS] control caught: %s -- e.g. %r" % (name, bad[0]))
    else:
        FAILS.append("control " + name)
        print("  [FAIL] control NOT caught: %s" % name)


def find(title, lines):
    FINDS.append(title)
    print("  [FIND] " + title)
    for line in lines:
        print("         " + line)


def up(n, a):
    return (n + a - 1) // a * a


# ---------------------------------------------------------------- Proof 1: C ABI
LEAF = {"bool": 1, "i8": 1, "i16": 2, "i32": 4, "i64": 8, "f32": 4, "f64": 8}


class Rec:
    """@C record; a field is (leaf, forced) with forced = 0 or the @C[align: N] of a one-leaf nested record."""

    def __init__(self, fields):
        self.fields = fields
        off, self.align, self.leaves, self.spans = 0, 1, [], []
        for leaf, forced in fields:
            size = LEAF[leaf]
            align = max(size, forced)
            off = up(off, align)
            self.leaves.append((off, leaf))
            self.spans.append((off, up(size, align)))
            off += up(size, align)
            self.align = max(self.align, align)
        self.size = up(off, self.align)

    def __repr__(self):
        body = ", ".join(l + ("@align%d" % f if f else "") for l, f in self.fields)
        return "{%s} size=%d leaves=%s" % (body, self.size, [o for o, _ in self.leaves])


def records():
    opts = [(l, f) for l in LEAF for f in (0, 8, 16)]
    for n in (1, 2, 3):
        for fs in itertools.product(opts, repeat=n):
            yield Rec(fs)
    for fs in itertools.product([(l, 0) for l in LEAF], repeat=4):
        yield Rec(fs)
    for n in range(5, 25):
        yield Rec((("i8", 0),) * n)
    for n in range(5, 9):
        yield Rec((("f32", 0),) * n)


def is_float(leaf):
    return leaf[0] == "f"


# A register piece is (class, bytes loaded, ABI alignment, fully defined?).
def int_piece(n):
    align = 1
    while align < n:
        align *= 2
    return ("INT", n, align, True)


FLOAT, DOUBLE, V2F32 = ("SSE", 4, 4, True), ("SSE", 8, 8, True), ("SSE", 8, 8, True)


def register_type(rec, offset, fix):
    """ArenaCGCFunctionType.RegisterType."""
    inside = [(o, l) for o, l in rec.leaves if offset <= o < offset + 8]
    if any(not is_float(l) for _, l in inside):
        first = [l for o, l in inside if o == offset]
        if len(inside) == 1 and first:
            if first[0] == "bool" and not fix:
                return ("INT", 1, 1, False)       # LLVM i1, no zeroext: bits 1..7 undefined
            return int_piece(LEAF[first[0]])
        return int_piece(min(8, rec.size - offset))
    last = max([o + LEAF[l] for o, l in inside] or [offset])
    if last <= offset + 4:
        return FLOAT
    return V2F32 if sum(l == "f32" for _, l in inside) == 2 else DOUBLE


def homogeneous(rec):
    """ArenaCGCFunctionType.Homogeneous on the lowered LLVM struct (padding is an i8 array)."""
    base, total = None, 0
    for (leaf, _), (off, span) in zip(rec.fields, rec.spans):
        if off != total or span != LEAF[leaf] or not is_float(leaf) or base not in (None, leaf):
            return None
        base, total = leaf, total + span
    return (base, len(rec.fields)) if total == rec.size and len(rec.fields) <= 4 else None


def classify(target, rec, fix=False):
    """ArenaCGCFunctionType.Classify -> None (sret/indirect) or a list of (offset, piece)."""
    if target == "sysv":
        if rec.size > 16:
            return None
        low = register_type(rec, 0, fix)
        if rec.size <= 8 or rec.leaves[-1][0] < 8:
            return [(0, low)]
        high = register_type(rec, 8, fix)
        if fix and up(low[1], high[2]) != 8:      # clang GetX86_64ByValArgumentPair
            low = DOUBLE if low[0] == "SSE" else int_piece(8)
        return [(0, low), (up(up(low[1], low[2]), high[2]), high)]   # LiteralStruct([low, high])
    if target == "win64":
        return [(0, int_piece(rec.size))] if rec.size in (1, 2, 4, 8) else None
    hfa = homogeneous(rec)
    if hfa:
        step = LEAF[hfa[0]]
        return [(i * step, ("SSE", step, step, True)) for i in range(hfa[1])]
    if rec.size > 16:
        return None
    return [(i * 8, int_piece(8)) for i in range(up(rec.size, 8) // 8)]


def abi_reference(target, rec):
    """Written from the psABI documents: None, or {record byte: (class, register ordinal, byte in register)}."""
    data = [(o + k, l) for o, l in rec.leaves for k in range(LEAF[l])]
    if target == "win64":
        if rec.size > 8 or bin(rec.size).count("1") != 1:
            return None
        return {b: ("INT", 0, b) for b, _ in data}
    if target == "sysv":
        if rec.size > 16:
            return None
        cls = {}
        for b, l in data:
            cls[b // 8] = "INT" if not is_float(l) or cls.get(b // 8) == "INT" else "SSE"
        return {b: (cls[b // 8], b // 8, b % 8) for b, _ in data}
    kinds = {l for _, l in rec.leaves}
    if len(kinds) == 1 and is_float(next(iter(kinds))) and len(rec.leaves) <= 4:
        step = LEAF[next(iter(kinds))]
        if step * len(rec.leaves) == rec.size:
            return {b: ("SSE", b // step, b % step) for b, _ in data}
    if rec.size > 16:
        return None
    return {b: ("INT", b // 8, b % 8) for b, _ in data}


def transfer(rec, pieces):
    """Byte provenance of memcpy(min(size, sizeof(pair))) followed by the per-piece loads."""
    out, undefined = {}, False
    for index, (off, (cls, size, _, full)) in enumerate(pieces):
        for k in range(size):
            if off + k < rec.size:
                out[off + k] = (cls, index, k)
        undefined = undefined or not full
    return out, undefined


def proof1():
    print("== Proof 1: target ABI sret and register/stack coercion")
    recs = list(records())
    detail = "%d record shapes" % len(recs)
    pair, boolean = [], []
    for target in ("sysv", "aarch64", "win64"):
        sret, bytes_bad = [], []
        for rec in recs:
            impl, ref = classify(target, rec), abi_reference(target, rec)
            if (impl is None) != (ref is None):
                sret.append(rec)
            if impl is None or ref is None:
                continue
            got, undefined = transfer(rec, impl)
            if any(got.get(b) != want for b, want in ref.items()):
                (pair if target == "sysv" and len(impl) == 2 else bytes_bad).append(rec)
            elif undefined:
                (boolean if target == "sysv" else bytes_bad).append(rec)
        check("%s: caller and callee agree on sret vs register" % target, sret, detail)
        check("%s: every data byte lands in its ABI register outside the [FIND] sets" % target, bytes_bad)

    # The defect sets are derived above; pin them to the predicate that explains them.
    def misplaced(rec):
        info = classify("sysv", rec)
        return info is not None and len(info) == 2 and info[1][0] != 8

    want = [repr(r) for r in recs if misplaced(r)]
    check("sysv pair defect set is exactly {second piece not at offset 8}",
          [] if [repr(r) for r in pair] == want else [(len(pair), len(want))], "%d shapes" % len(pair))
    outer = Rec((("i32", 0), ("i32", 8)))
    mem = (11).to_bytes(4, "little") + bytes(4) + (22).to_bytes(4, "little") + bytes(4)
    info = classify("sysv", outer)
    edi, esi = (int.from_bytes(mem[o:o + p[1]], "little") for o, p in info)
    check("model reproduces the observed takeOuter({11,{22}}) == 11000, C expects 11022",
          [] if edi * 1000 + esi == 11000 else [(edi, esi)])
    if pair:
        find("ArenaCGCFunctionType.cj Classify/RegisterType: SysV EXPAND pair drops the second eightbyte", [
            "@C struct Outer { a: Int32; b: @C[align: 8] struct Inner { x: Int32 } }: size 16, leaves at 0 and 8.",
            "Classify returns Expand(i32, i32); LiteralStruct {i32,i32} is 8 bytes with element 1 at offset 4,",
            "so ProcessInvocation/ProcessParam/StoreCoercion move bytes 4..8 instead of 8..12.",
            "Reproduced on a stage2 cjc at -O0 and -O2: a=11, b.x=22 -> C receives b.x=0 (11000, not 11022).",
            "Also float/float and i32/float pairs. Fix: widen the low piece to i64/double, as clang does."])
    if boolean:
        find("ArenaCGCFunctionType.cj RegisterType: a lone Bool leaf is passed as bare i1", [
            "@C struct { b: Bool } -> i1 without zeroext; bits 1..7 are undefined, clang passes i8.",
            "Observed on stage2 -O2 only: C read byte 3 for a true Bool. %d shapes, e.g. a trailing Bool:" % len(boolean),
            "%r." % next(r for r in boolean if r.fields == (("i64", 0), ("bool", 0)))])
    fixed = []
    for rec in recs:
        impl, ref = classify("sysv", rec, fix=True), abi_reference("sysv", rec)
        if ref is not None:
            got, undefined = transfer(rec, impl)
            if undefined or any(got.get(b) != w for b, w in ref.items()):
                fixed.append(rec)
    check("sysv with the proposed fix (widened low piece, i8 Bool): all bytes exact", fixed, detail)

    # AddParam register budget. All (gpr, sse, shape) states, hence sequences of any length.
    def budget(state, need, revert=True):
        gpr, sse = state
        if need[0] > gpr or need[1] > sse:
            return ("stack", state if revert else (max(0, gpr - need[0]), max(0, sse - need[1])))
        return ("regs", (gpr - need[0], sse - need[1]))

    def psabi(state, need):
        left = list(state)
        for cls in [0] * need[0] + [1] * need[1]:
            if left[cls] == 0:
                return ("stack", state)
            left[cls] -= 1
        return ("regs", tuple(left))

    states = [((g, s), n) for g in range(7) for s in range(9) for n in ((1, 0), (0, 1), (2, 0), (0, 2), (1, 1))]
    check("sysv AddParam budget: whole aggregate in registers or whole on stack",
          [x for x in states if budget(*x) != psabi(*x)], "%d states, inductive" % len(states))
    control("budget not restored after a stack spill", [x for x in states if budget(*x, revert=False) != psabi(*x)])
    wrong = sorted({r.size for r in recs if (r.size > 16) != (abi_reference("win64", r) is None)})
    control("Win64 using the SysV <=16B rule", [wrong] if {3, 6, 12} <= set(wrong) else [])
    wrong = sorted({r.size for r in recs if (r.size > 8) != (abi_reference("win64", r) is None)})
    control("Win64 using a plain <=8B rule", [wrong] if {3, 6} <= set(wrong) else [])


# ---------------------------------------------------------------- Proof 2: EH CFG
def trees(leaves):
    if leaves == 1:
        yield ("call",)
        return
    for left in range(1, leaves):
        for a in trees(left):
            for b in trees(leaves - left):
                for op in ("seq", "finally", "catch"):
                    yield (op, a, b)


def number(tree, counter):
    if tree[0] == "call":
        return ("call", next(counter))
    return (tree[0], number(tree[1], counter), number(tree[2], counter))


def source_run(tree, throws, trace):
    """Source semantics. Returns None or the in-flight exception."""
    if tree[0] == "call":
        for point in ((tree[1], 0), (tree[1], 1)):    # one CHIR call lowers to helper + callee
            trace.append(point)
            if point in throws:
                return point
        return None
    exc = source_run(tree[1], throws, trace)
    if tree[0] == "seq":
        return exc if exc else source_run(tree[2], throws, trace)
    if tree[0] == "catch":
        return source_run(tree[2], throws, trace) if exc else None
    return source_run(tree[2], throws, trace) or exc


class Lower:
    """HandleWithExceptionTerminator + CodeGenUnwindBlockScope + CreateCallOrInvoke + EmitLandingPad.

    TranslateFinally/TranslateCatchBlocks run BEGIN_CATCH (PostThrowException) first in the pad, which
    ends the active state and yields the exception object that HandleRaiseException throws again.
    """

    def __init__(self, mutant=None):
        self.mutant, self.blocks, self.stack, self.cleanups = mutant, {}, [None], []
        self.cur = self.block()

    def block(self):
        self.blocks[len(self.blocks)] = []
        return len(self.blocks) - 1

    def emit(self, *ins):
        self.blocks[self.cur].append(ins)

    def call(self, point):
        unwind = self.stack[-1]
        if self.mutant == "helper call outside the unwind scope" and point[1] == 0:
            unwind = None
        if unwind is None:
            self.emit("call", point)
            return
        normal = self.block()
        self.emit("invoke", point, normal, unwind)
        self.cur = normal

    def lower(self, tree):
        if tree[0] == "call":
            self.call((tree[1], 0))
            self.call((tree[1], 1))
            return
        if tree[0] == "seq":
            self.lower(tree[1])
            self.lower(tree[2])
            return
        pad, done = self.block(), self.block()
        self.stack.append(pad)
        self.lower(tree[1])
        if self.mutant != "unwind scope never closed":
            self.stack.pop()
        if tree[0] == "finally":
            self.lower(tree[2])                       # normal-path copy
        self.emit("br", done)
        self.cur = pad
        self.emit("landingpad", pad)
        late = self.mutant == "BEGIN_CATCH after the cleanup" and tree[0] == "finally"
        if self.mutant != "caught exception never cleared" and not late:
            self.emit("begin_catch", pad)
        if tree[0] == "catch":
            self.lower(tree[2])
            self.emit("br", done)
        else:
            first = len(self.blocks)
            if self.mutant != "unwind path skips the cleanup":
                self.lower(tree[2])
            self.cleanups.append((pad, [pad] + list(range(first, len(self.blocks)))))
            if late:
                self.emit("begin_catch", pad)
            self.emit("raise", pad, self.stack[-1])   # HandleRaiseException under the outer scope
        self.cur = done

    def run(self, throws):
        trace, at, pc, inflight, active, saved = [], 0, 0, None, [], {}
        for _ in range(400):
            ins = self.blocks[at][pc]
            pc += 1
            if ins[0] in ("call", "invoke"):
                trace.append(ins[1])
                if ins[1] in throws:
                    if ins[0] == "call":
                        return trace, ins[1], len(active)
                    inflight, at, pc = ins[1], ins[3], 0
                elif ins[0] == "invoke":
                    at, pc = ins[2], 0
            elif ins[0] == "landingpad":
                active.append(inflight)
                saved[ins[1]] = inflight
            elif ins[0] == "begin_catch":
                active.pop()
            elif ins[0] == "raise":
                if ins[2] is None:
                    return trace, saved[ins[1]], len(active)
                inflight, at, pc = saved[ins[1]], ins[2], 0
            elif ins[0] == "br":
                at, pc = ins[1], 0
            else:
                return trace, None, len(active)
        return trace, "diverged", 0

    def edges(self):
        for b, body in self.blocks.items():
            for ins in body:
                if ins[0] == "invoke":
                    yield b, ins[2], False
                    yield b, ins[3], True
                elif ins[0] == "br":
                    yield b, ins[1], False
                elif ins[0] == "raise" and ins[2] is not None:
                    yield b, ins[2], True

    def structure(self):
        """Pads are entered only by unwind edges and dominate every block of their cleanup."""
        succ = {}
        for a, b, unwind in self.edges():
            is_pad = bool(self.blocks[b]) and self.blocks[b][0][0] == "landingpad"
            if unwind != is_pad:
                return ("edge", a, b)
            succ.setdefault(a, []).append(b)
        for pad, region in self.cleanups:
            seen, work = {0}, [0]
            while work:
                for n in succ.get(work.pop(), ()):
                    if n != pad and n not in seen:
                        seen.add(n)
                        work.append(n)
            if seen & set(region):
                return ("dominance", pad)
        return None


def eh_scan(mutant=None, limit=4):
    behaviour, structure, runs = [], [], 0
    for n in range(1, limit + 1):
        for shape in trees(n):
            tree = number(shape, itertools.count())
            low = Lower(mutant)
            low.lower(tree)
            low.emit("ret")
            if low.structure():
                structure.append((tree, low.structure()))
            points = [(i, k) for i in range(n) for k in (0, 1)]
            for mask in range(1 << len(points)):
                throws = {p for i, p in enumerate(points) if mask >> i & 1}
                trace = []
                exc = source_run(tree, throws, trace)
                runs += 1
                if low.run(throws) != (trace, exc, 0):
                    behaviour.append((tree, sorted(throws)))
                    if mutant:
                        return behaviour, structure, runs
    return behaviour, structure, runs


def proof2():
    print("== Proof 2: landing pads and cleanup dominance")
    behaviour, structure, runs = eh_scan()
    check("unwind runs every enclosing cleanup once, in order, with no exception left active", behaviour,
          "%d executions, all try/finally/catch trees with <=4 calls" % runs)
    check("pads have only unwind predecessors and dominate their cleanup", structure)
    for mutant in ("helper call outside the unwind scope", "unwind scope never closed",
                   "caught exception never cleared", "BEGIN_CATCH after the cleanup",
                   "unwind path skips the cleanup"):
        control(mutant, eh_scan(mutant, 3)[0])

    def literal_cache(calls, thrower, scoped=True):   # EmitCjStringLiteralIR cache.unwind
        log = ["claim"]
        for i in range(calls):
            if i == thrower:
                return log + ["fail", "resume"] if scoped else log + ["escape"]
        return log + ["complete"]

    def released(log):
        return sum(x in ("fail", "complete") for x in log) == 1

    cases = [(n, t) for n in range(1, 9) for t in range(-1, n)]
    check("string-literal cache token is released exactly once", [c for c in cases if not released(literal_cache(*c))])
    control("string-literal body without cache.unwind", [c for c in cases if not released(literal_cache(*c, scoped=False))])


# ---------------------------------------------------------------- Proof 3: closure environment
# kind -> (size, align, offsets of GC references inside the field)
CAPTURE = {"i8": (1, 1, ()), "i16": (2, 2, ()), "i32": (4, 4, ()), "f64": (8, 8, ()),
           "ref": (8, 8, (0,)), "box": (8, 8, (0,)), "rec{ref,i32}": (16, 8, (0,)), "rec{i32,ref}": (16, 8, (8,))}
WORD = (8, 8, ())
AUTOENV_WORDS = 2


def struct_layout(fields):
    """LLVM StructLayout, used by CreateStructGEP."""
    offsets, off = [], 0
    for size, align, _ in fields:
        off = up(off, align)
        offsets.append(off)
        off += size
    return offsets


def runtime_offset(fields, index):
    """TypeInfo-driven offset, used by CallGetFieldOffset. Premise: the runtime uses natural alignment."""
    off = 0
    for size, align, _ in fields[:index]:
        off = (off + align - 1 & -align) + size
    return off + fields[index][1] - 1 & -fields[index][1]


def closure_errors(kinds, shift=AUTOENV_WORDS, info_words=AUTOENV_WORDS, methods=("G", "I")):
    caps = [CAPTURE[k] for k in kinds]
    llvm, info = [WORD] * AUTOENV_WORDS + caps, [WORD] * info_words + caps
    offsets, owner, errors = struct_layout(llvm), {}, []
    for slot in range(max(AUTOENV_WORDS, len(methods))):          # InitializeAutoEnvCallableAbi
        for b in range(8):
            owner[slot * 8 + b] = "method"
    for i, (size, align, _) in enumerate(caps):
        off = offsets[i + shift]
        if off % align:
            errors.append("misaligned")
        if i + shift < len(info) and off != runtime_offset(info, i + shift):
            errors.append("static/dynamic offset mismatch")
        for b in range(off, off + size):
            if b in owner:
                errors.append("overlap with %s" % owner[b])
            owner[b] = i
    real = {offsets[i + AUTOENV_WORDS] + r for i, c in enumerate(caps) for r in c[2]}
    seen = {runtime_offset(info, i) + r for i, f in enumerate(info) for r in f[2]}
    if real != seen:
        errors.append("GC map differs from the reference slots")
    for slot, name in enumerate(("G", "I")):                      # GetMethodIdxInAutoEnvObject
        if name in methods and methods.index(name) != slot:
            errors.append("method %s stored in the wrong slot" % name)
    return errors


def capture_scan(methods=(("G",), ("G", "I")), **mutant):
    return [(kinds, ms, errs[0]) for n in range(5) for kinds in itertools.product(CAPTURE, repeat=n)
            for ms in methods for errs in [closure_errors(kinds, methods=ms, **mutant)] if errs]


def mutable_scan(boxed):
    """A captured `var`: every interleaving of 5 writes/reads by the owner and the closure."""
    bad = []
    for ops in itertools.product(("own=", "own?", "clo=", "clo?"), repeat=5):
        ref, own, clo, want, got = 0, 0, 0, [], []
        for value, op in enumerate(ops, 1):
            if op[3] == "=":
                ref = value
                if boxed or op[:3] == "own":
                    own = value
                if boxed or op[:3] == "clo":
                    clo = value
            else:
                want.append(ref)
                got.append(own if op[:3] == "own" else clo)
        if want != got:
            bad.append(ops)
    return bad


def proof3():
    print("== Proof 3: closure environment layout")
    total = sum(len(CAPTURE) ** n for n in range(5)) * 2
    check("captures never overlap the method words, both offset paths agree, GC map is exact", capture_scan(),
          "%d layouts, <=4 captures, methods [G] and [G, I]" % total)
    check("boxed mutable capture is shared by owner and closure", mutable_scan(True), "1024 interleavings")
    control("mutable capture copied by value", mutable_scan(False))
    control("field index without offsetForAutoEnv", capture_scan(shift=0))
    control("TypeInfo fields without the two method words", capture_scan(info_words=0))
    control("third method overwrites capture 0", capture_scan(methods=(("G", "I", "X"),)))
    control("methods defined in Inst, Generic order", capture_scan(methods=(("I", "G"),)))


# ---------------------------------------------------------------- Proof 4: dispatch keys
def type_name(ty, drop=None):
    """ArenaCGDeclarations.Name for the constructors in scope."""
    kind = ty[0]
    if kind in ("prim", "generic"):
        return ty[1]
    if kind == "varray":
        return "VArray<%s,%d>" % (type_name(ty[1], drop), ty[2])
    args = [type_name(a, drop) for a in ty[-1]]
    if kind == "func":
        return "(%s)->%s" % (",".join(args[:-1]), args[-1])
    if kind == "nominal":
        head = ty[2] if drop == "package" else ty[1] + ":" + ty[2]
        return head + ("<%s>" % ",".join(args) if args and drop != "args" else "")
    return "%s<%s>" % (ty[1], ",".join(args))


def universe(depth, packages=("p", "p.q", "r/s"), names=("A", "Tuple")):
    level = [("prim", "Int64"), ("prim", "Bool"), ("generic", "T.0"), ("generic", "T.1")]
    level += [("nominal", p, n, ()) for p in packages for n in names]
    small = list(level)
    for step in range(depth):
        args = level if step == 0 else level[:40] + level[-40:]
        new = [("nominal", p, "G", (a,)) for p in packages[:2] for a in args]
        new += [("nominal", "p", "G", (a, b)) for a in args for b in small]
        new += [("func", (a, b)) for a in args for b in small] + [("func", (a,)) for a in args]
        new += [("func", (b, a, b)) for a in args for b in small[:4]]
        new += [("ctor", c, (a,)) for c in ("RawArray", "CPointer") for a in args]
        new += [("ctor", c, (a, b)) for c in ("Tuple",) for a in args for b in small]
        new += [("varray", a, n) for a in args for n in (1, 11)]
        level = list(dict.fromkeys(level + new))
    return level


def collisions(items, key):
    seen, bad = {}, []
    for item in items:
        k = key(item)
        if seen.setdefault(k, item) != item:
            bad.append((k, seen[k], item))
    return bad


def proof4():
    print("== Proof 4: vtable / extension-def key uniqueness")
    types = universe(2)
    check("type names are injective over generic instantiations", collisions(types, type_name),
          "%d types, nesting <=2" % len(types))
    targets = universe(1)
    interfaces = [t for t in targets if t[0] == "nominal"]
    pairs = [(t, i) for t in targets for i in interfaces]

    def key(pair, drop=None):
        return type_name(pair[0], drop) + "_ed_" + type_name(pair[1], drop)

    check("(target, interface) extension-def keys are unique when no package name contains '_ed_'",
          collisions(pairs, key), "%d pairs" % len(pairs))
    control("key without type arguments", collisions(pairs, lambda p: key(p, "args")))
    control("key without package qualification", collisions(pairs, lambda p: key(p, "package")))
    first = (("nominal", "p", "A", ()), ("nominal", "X_ed_q", "J", ()))
    second = (("nominal", "p", "A_ed_X", ()), ("nominal", "q", "J", ()))
    if key(first) == key(second):
        find("InterfaceExtensionDef.cj CreateExtensionDefForType: ambiguous '_ed_' key drops a vtable", [
            "p.A <: X_ed_q.J and p.A_ed_X <: q.J both name their extension def %s;" % key(first),
            "the second finds the global already defined, returns false, and its method table is never emitted.",
            "Reproduced on a stage2 cjc without -O: `case x: q.J` on an A_ed_X object does not match (-1, not 2).",
            "Renaming the class to A_ed_Y gives 2; -O2 also printed 2 for the original names.",
            "Fix: use a separator that cannot occur in an identifier or package name."])
    separated = [first, second] + pairs
    check("keys with a separator outside the identifier alphabet are unique, colliding pair included",
          collisions(separated, lambda q: type_name(q[0]) + "|ed|" + type_name(q[1])))


# ---------------------------------------------------------------- z3, anchors, IR
def z3_part():
    try:
        import z3
        size = z3.BitVec("size", 64)
        solver = z3.Solver()
        solver.set("timeout", 15000)
        solver.add((z3.Or([size == n for n in (1, 2, 4, 8)])) !=
                   z3.And(size != 0, z3.ULE(size, 8), size & (size - 1) == 0))
        verdict = str(solver.check())
    except Exception as err:                          # z3 is optional; proofs above are self-contained
        print("  [SKIP] z3 cross-check (%s); the built-in exhaustive solver is used" % type(err).__name__)
        return
    check("z3: Win64 size set equals 'power of two <= 8' over 64 bits", [] if verdict == "unsat" else [verdict])


def anchors(cjcj):
    print("== Source anchors in %s" % cjcj)
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as handle:
        entries = json.load(handle)["anchors"]
    missing = []
    for entry in entries:
        try:
            with open(os.path.join(cjcj, entry["file"]), encoding="utf-8") as handle:
                text = handle.read()
        except OSError as err:
            missing.append((entry["file"], str(err)))
            continue
        missing += [(entry["file"], s) for s in entry["symbols"] if s not in text]
    check("all anchored symbols exist", missing, "%d symbols" % sum(len(e["symbols"]) for e in entries))


def ir_cases():
    print("== LLVM IR cases")
    tool = shutil.which("llvm-as")
    if not tool:
        print("  [SKIP] llvm-as not found")
        return
    for name in ("abi_sret_win64_sysv.ll", "eh_invoke_cleanup_cfg.ll"):
        done = subprocess.run([tool, "-o", os.devnull, os.path.join(HERE, name)], capture_output=True, text=True)
        check("llvm-as " + name, [done.stderr[:300]] if done.returncode else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cjcj", metavar="DIR", default="/tmp/wt_cjcj_integrated")
    args = parser.parse_args()
    proof1()
    proof2()
    proof3()
    proof4()
    z3_part()
    ir_cases()
    anchors(args.cjcj)
    if FAILS:
        print("== FAILED: %s" % "; ".join(FAILS))
        return 1
    print("== ALL PASS; %d finding(s)" % len(FINDS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
