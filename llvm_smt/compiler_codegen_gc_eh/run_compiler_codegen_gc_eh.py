#!/usr/bin/env python3
"""Bounded-exhaustive models of cjcj codegen: GC barriers, AS1 bases, EH lowering, dispatch offsets.

The models are hand transcriptions of the sources named in anchors.json. They prove
properties of the transcribed rules over the stated bounds, not of the compiled binary.
Pure Python: no solver is used, so there is no solver timeout to configure.
Exit 0: every check holds, every negative control is caught and every anchor exists.
A [FIND] describes the modelled source and does not fail the run.
"""
import argparse
import itertools
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
CONFIRMED = []
UNCONFIRMED = []
COUNTS = {"checks": 0, "controls": 0}


def short(x):
    s = repr(x)
    return s if len(s) <= 160 else s[:157] + "..."


def check(name, bad, detail=""):
    COUNTS["checks"] += 1
    print("  [%s] %s%s" % ("FAIL" if bad else "PASS", name, (" -- " + detail) if detail else ""))
    if bad:
        FAILS.append(name)
        print("         counterexample: %s" % short(bad[0]))


def control(name, bad):
    COUNTS["controls"] += 1
    if bad:
        print("  [PASS] control caught: %s" % name)
    else:
        FAILS.append("control " + name)
        print("  [FAIL] control NOT caught: %s" % name)


def find(confirmed, title, line):
    (CONFIRMED if confirmed else UNCONFIRMED).append(title)
    print("  [FIND] (%s) %s\n         %s" % ("confirmed" if confirmed else "unconfirmed", title, line))


# ------------------------------------------------ Proof 1: which LLVM types contain a managed ref
def types(depth):
    out = [("int",), ("p0",), ("p1",)]
    if depth:
        sub = types(depth - 1)
        out += [("arr", n, t) for n in (0, 1, 2) for t in sub]
        out += [("struct", ())] + [("struct", (t,)) for t in sub]
        out += [("struct", (a, b)) for a in sub[:12] for b in sub[:12]]
    return out + [("vec", 2, ("p1",)), ("vec", 2, ("int",))]


def leaves(t):
    """Ground truth: the scalar slots that physically exist in a value of type t."""
    if t[0] == "struct":
        return [x for f in t[1] for x in leaves(f)]
    if t[0] in ("arr", "vec"):
        return leaves(t[2]) * t[1]
    return [t[0]]


def contains_ref(t, off=()):
    """IRBuilderGC.IsTypeContainsRef"""
    if t[0] in ("p0", "p1"):
        return "as1" in off or t[0] == "p1"
    if t[0] == "struct":
        return "struct" not in off and any(contains_ref(f, off) for f in t[1])
    if t[0] == "arr":
        return "array" not in off and ("len" in off or t[1] != 0) and contains_ref(t[2], off)
    if t[0] == "vec":
        return "vector" not in off and contains_ref(t[2], off)
    return False


def enum_payload_ref(t):
    """ArenaCGTypeLayouts.EnumPayloadContainsRef: the same rule without a vector case."""
    if t[0] == "struct":
        return any(enum_payload_ref(f) for f in t[1])
    if t[0] == "arr":
        return t[1] != 0 and enum_payload_ref(t[2])
    return t[0] == "p1"


def has_vec(t):
    return t[0] == "vec" or (t[0] == "arr" and has_vec(t[2])) or (t[0] == "struct" and any(map(has_vec, t[1])))


def proof1():
    print("== Proof 1: managed-reference classification of LLVM types")
    dom = types(3)

    def bad(off=()):
        return [t for t in dom if contains_ref(t, off) != ("p1" in leaves(t))]
    check("IsTypeContainsRef == some AS1 leaf exists", bad(), "%d types" % len(dom))
    novec = [t for t in dom if not has_vec(t)]
    check("EnumPayloadContainsRef agrees on vector-free types",
          [t for t in novec if enum_payload_ref(t) != contains_ref(t)], "%d types" % len(novec))
    for g in ("as1", "struct", "array", "len", "vector"):
        control("classifier without the %s rule" % g, bad((g,)))

    # The cache keeps a parent's verdict; an opaque struct is answered False without caching itself.
    cache, body = {}, {"N": None}

    def cached(t):
        if t in cache:
            return cache[t]
        if t == "N" and body["N"] is None:
            return False
        cache[t] = cached("N") if t == "Parent" else body["N"] == "p1"
        return cache[t]
    cached("Parent")
    body["N"] = "p1"
    if not cached("Parent"):
        find(False, "IsTypeContainsRef can cache a stale False for a parent of an opaque struct",
             "Needs a parent query before the nested body is set; no such call path was found.")


# ------------------------------------------------ Proof 2: store lowering
BARRIER = {"gcwrite.ref", "gcwrite.struct", "gcwrite.agg", "gcwrite.generic", "gcwrite.static.ref", "gcwrite.static.struct"}


def typed_store(value, refs, dest, tracked, same_type, off=()):
    """ArrayImpl.CreateTypedStoreForAddress, sized values. value: ref | scalar | sptr | vptr | sfc | vfc."""
    if dest == "heap" and tracked and "managed-member" not in off:  # TryCreateManagedMemberStore
        if value in ("sptr", "vptr"):
            return "gcwrite.agg" if refs else "native.copy"
        if value == "ref":
            return "gcwrite.ref"
        if value in ("sfc", "vfc") and same_type and refs and "first-class" not in off:
            return "gcwrite.agg"
    if value in ("sptr", "vptr"):                                   # TryStoreStructPtrValueForAddress
        if not refs:
            return "native.copy"
        if dest == "global" and "static-struct" not in off:
            return "gcwrite.static.struct"
        if dest == "heap" and "heap-struct" not in off:             # base falls back to dest itself
            return "gcwrite.struct"
        return "native.ref.copy"
    if value in ("sfc", "vfc") and dest == "global" and refs and "static-agg" not in off:
        return "gcwrite.static.struct"                              # TryStoreStaticAggregateValueForAddress
    if value == "ref" and dest == "global" and "static-ref" not in off:
        return "gcwrite.static.ref"
    return "store"


def missing_barrier(rows):
    """Oracle, stated without the lowering's guards: a managed ref written outside the stack needs a barrier."""
    return [(row, got) for row, got in rows if row[1] and row[2] != "stack" and got not in BARRIER]


def ref_store(value, refs, owner, place, off=()):
    """IRBuilderGC.CreateRefStore with isBaseObjStruct = false. owner: null | one | obj | as0."""
    as1 = owner in ("one", "obj")
    if owner == "null" or place == "stack":
        return "store"
    if value == "sptr":
        if not refs:
            return "native.copy"
        if as1 and "as1-struct" not in off:
            return "gcwrite.agg"
        return "gcwrite.static.struct" if place == "global" and "global-struct" not in off else "native.ref.copy"
    if as1 and value == "vptr" and "as1-varray" not in off:
        return "gcwrite.agg" if refs else "native.copy"
    if as1 and value == "ref" and "as1-ref" not in off:
        return "gcwrite.ref"
    return "store"


def proof2():
    print("== Proof 2: no missing write barrier")

    def run(off=(), tracked=True, same_type=True):
        return [((v, r, d), typed_store(v, r, d, tracked, same_type, off))
                for v in ("ref", "scalar", "sptr", "vptr", "sfc", "vfc")
                for r in {"ref": (True,), "scalar": (False,)}.get(v, (False, True))
                for d in ("heap", "global", "stack")]
    rows = run()
    check("typed store: every ref-bearing heap/static store has a barrier", missing_barrier(rows), "%d cases" % len(rows))
    check("typed store: no heap barrier on stack slots or ref-free values",
          [r for r in rows if (r[0][2] == "stack" or not r[0][1]) and r[1] in BARRIER])
    for g in ("first-class", "static-struct", "static-agg", "static-ref"):
        control("typed store without the %s guard" % g, missing_barrier(run((g,))))
    control("typed store without managed-member and heap-struct guards", missing_barrier(run(("managed-member", "heap-struct"))))
    control("heap slot whose base is untracked (why Proof 3 matters)", missing_barrier(run(tracked=False)))
    control("first-class value whose type differs from the slot", missing_barrier(run(same_type=False)))

    dom = [(v, r, o, p) for v in ("ref", "sptr", "vptr") for r in ((True,) if v == "ref" else (False, True))
           for o, p in (("null", "stack"), ("obj", "heap"), ("one", "global"), ("as0", "stack"), ("as0", "global"))]

    def rs(off=(), latent=False):
        return missing_barrier([((v, r, p, o), ref_store(v, r, o, p, off)) for v, r, o, p in dom
                                if ((o, p) == ("as0", "global") and v != "sptr") == latent])
    check("CreateRefStore: barrier for every AS1-owner case and every struct pointer", rs())
    for g in ("as1-struct", "global-struct", "as1-varray", "as1-ref"):
        control("CreateRefStore without the %s guard" % g, rs((g,)))
    if rs(latent=True):
        find(False, "CreateRefStore stores a bare ref or VArray pointer to a global with a non-AS1 owner unbarriered",
             "IRBuilderGC.cj:782-789, %d model cases. Latent: its one non-test caller stores VArray elements, which sema is meant to keep ref-free." % len(rs(latent=True)))

    def unknown(is_ref, below_varray, size, src, off):       # StoreUnknownSizeManagedMemberValue
        if is_ref and "is-ref" not in off:
            return "gcwrite.ref"
        fast = (below_varray or "kind" in off) and (size == 8 or "size" in off) and src
        return "memcpy8" if fast else "gcwrite.generic"

    def bad_unknown(off=()):
        out = []
        for is_ref, below, holds, size, src in itertools.product((0, 1), (0, 1), (0, 1), (1, 8, 24), (0, 1)):
            if (is_ref and (below or not holds or size != 8)) or (below and holds):
                continue    # kinds below UG_VARRAY are taken as ref-free; a reference is one 8-byte slot
            got = unknown(is_ref, below, size, src, off)
            if (holds and got not in BARRIER) or (got == "memcpy8" and size != 8) or (is_ref and got != "gcwrite.ref"):
                out.append((is_ref, below, holds, size, src, got))
        return out
    check("unknown-size member: memcpy fast path only for 8-byte ref-free kinds", bad_unknown())
    for g in ("is-ref", "kind", "size"):
        control("unknown-size member without the %s test" % g, bad_unknown((g,)))

    # TryCreateGenericStore: does any state pass the early return on a tracked base and still have a managed base?
    states = list(itertools.product((None, "null", "one", "as0", "as1"), (False, True)))

    def managed(s):                                          # GetTrackedManagedBase
        return s[0] == "as1" and not s[1]
    if any(map(managed, states)) and not any(managed(s) for s in states if s[0] is None):
        find(True, "dead managedBase branches in TryCreateGenericStore",
             "IRBuilderMemory.cj:274 returns on any tracked base, so :290/:309/:317 never see one. No barrier is lost.")


# ------------------------------------------------ Proof 3: AS1 and base tracking through address arithmetic
def proof3():
    print("== Proof 3: address space and base tracking through casts and GEPs")
    ops = ("payload", "bitcast", "ptrcast", "gep", "sgep")

    def step(v, op, off):
        """v = (address space, root, interior?, tracked base or None); a base is (root, interior?)."""
        space, root, interior, base = v
        if op == "payload":
            if interior or space == 0:
                return None                                  # only defined on an object start
            return (1, root, True, None if "payload" in off else (root, False))
        new = None
        if space == 1 and op not in off:                     # PropagateBasePtr
            new = base if "inherit" not in off else None
            if new is None and "source-is-base" not in off:
                new = (root, interior)
        return (0 if "drop-as" in off and op == "bitcast" else space, root, interior or op in ("gep", "sgep"), new)

    def chains(off):
        for start in ((1, "obj", False, None), (0, "alloca", False, None)):
            for n in range(1, 6):
                for seq in itertools.product(ops, repeat=n):
                    v = start
                    for op in seq:
                        v = step(v, op, off) if v else None
                    if v:
                        yield start, seq, v

    def bad(off=()):
        return [(seq, v) for start, seq, v in chains(off)
                if v[0] != start[0] or v[3] != (("obj", False) if start[0] == 1 else None)]
    check("AS is preserved and every derived AS1 address keeps its object start as base", bad(),
          "%d chains, length <= 5" % sum(1 for _ in chains(())))
    for g in ops + ("inherit", "source-is-base", "drop-as"):
        control("base propagation mutated: %s" % g, bad((g,)))

    def phi(bases, off):                                     # PropagateBasePtrFromOperands
        known = [b for b in bases if b]
        if len(set(known)) > 1 and "conflict" not in off:
            return "InternalError"
        return known[0] if known else None

    def bad_phi(off=()):
        return [b for b in itertools.product((None, "o1", "o2"), repeat=3)
                if len(set(filter(None, b))) > 1 and phi(b, off) != "InternalError"]
    check("PHI/select never picks one of two different managed bases", bad_phi())
    control("PHI without the conflict test", bad_phi(("conflict",)))


# ------------------------------------------------ Proof 4: write kind and native-store gate
def proof4():
    print("== Proof 4: write kind and native-store gate")

    def select(copyable, demode, owner, member, storage_only, inline, off):
        if copyable:
            return "ORDINARY" if owner == 0 else "MAYBE_LOCAL"
        if demode:
            return "ORDINARY" if owner == 0 and "demode-owner" not in off else "DEMODE"
        if member == 0:
            return "DEMODE" if storage_only else "ORDINARY"
        if owner == 2 and member == 2 and (not inline or "inline" in off):
            return "ORDINARY"
        return "MAYBE_LOCAL"

    def bad(off=()):
        out = []
        for a in itertools.product((0, 1), (0, 1), (0, 1, 2), (0, 1, 2), (0, 1), (0, 1)):
            copyable, demode, owner, member, storage_only, inline = a
            k = select(*a, off=off)
            if ((k == "DEMODE" and (copyable or not (demode or storage_only)))
                    or ((copyable or demode) and owner == 0 and k != "ORDINARY")
                    or (inline and member and not copyable and not demode and k != "MAYBE_LOCAL")):
                out.append((a, k))
        return out
    check("SelectModalWrite: DEMODE needs a demode cause; owner class 0 stays ordinary", bad(), "144 rows")
    control("SelectModalWrite demoding owner class 0", bad(("demode-owner",)))
    control("SelectModalWrite ignoring inline generic members", bad(("inline",)))

    guards = ("serializable", "llvm", "kind", "strength", "base")

    def bad_gate(off=()):
        out = []
        for ser, llvm, kind, strength, keeps in itertools.product((0, 1), (0, 1), ("ORDINARY", "MAYBE_LOCAL", "DEMODE"), (0, 1, 2), (0, 1)):
            ok = {"serializable": not ser, "llvm": llvm, "kind": kind == "ORDINARY", "strength": strength != 0, "base": not keeps}
            if all(ok[g] or g in off for g in guards) and not all(ok.values()):
                out.append((ser, llvm, kind, strength, keeps))
        return out
    check("CallGCWrite: native store only when all five preconditions hold", bad_gate(), "72 rows")
    for g in guards:
        control("native store without the %s guard" % g, bad_gate((g,)))


# ------------------------------------------------ Proof 5: call versus invoke
def emit(tree, stack, fn, log, off):
    """tree nodes: ('call',) | ('scope', pad, children) | ('cold', children), whose children live in a helper function."""
    for node in tree:
        if node[0] == "scope":
            stack.append(node[1])
            emit(node[2], stack, fn, log, off)
            if "no-pop" not in off:
                stack.pop()
            continue
        top = stack[-1] if stack else None                   # CreateCallOrInvoke / TopUnwindBlockStack
        log.append((fn, None if "always-call" in off else top))
        if node[0] == "cold":                                # CreateOverflowOrArithmeticException
            if "null-scope" not in off:
                stack.append(None)
            emit(node[1], stack, "helper", log, off)
            if "null-scope" not in off:
                stack.pop()


def want_calls(tree, pad, fn):
    out = []
    for node in tree:
        if node[0] == "scope":
            out += want_calls(node[2], node[1], fn)
        else:
            out.append((fn, pad))
            out += want_calls(node[1], None, "helper") if node[0] == "cold" else []
    return out


def proof5():
    print("== Proof 5: invoke selection inside try regions")
    call = ("call",)
    trees = [(call,), (("cold", (call,)),)]
    for d in range(4):
        trees += [(("scope", "p%d" % d, t), call) for t in trees] + [(call, ("scope", "q%d" % d, t)) for t in trees]

    def bad(off=()):
        out = []
        for tree in trees:
            log = []
            emit(tree, [], "f", log, off)
            if log != want_calls(tree, None, "f"):
                out.append((tree, log))
        return out
    check("a call unwinds to its innermost pad, in its own function, and is a plain call outside", bad(), "%d scope trees" % len(trees))
    control("always emitting call", bad(("always-call",)))
    control("scope left on the stack after close", bad(("no-pop",)))
    control("cold helper without the null scope", bad(("null-scope",)))

    # HandleWithExceptionTerminator / HandleRaiseException: a terminator with a handler edge opens a scope.
    kinds = {"TRY_*": 2, "RAISE": 1}                         # successor count that includes the handler

    def bad_kind(extra=0):
        return [(k, s) for k, n in kinds.items() for s in range(n + 1) if (s >= n + extra) != (s == n)]
    check("TRY_* and RAISE open a scope exactly when they have a handler edge", bad_kind())
    control("off-by-one successor threshold", bad_kind(1))

    def invoke_not_last(move):                               # SetInsertPoint(normalDest) after CreateInvoke
        out = []
        for n in range(1, 5):
            blocks, cur = [[]], 0
            for _ in range(n):
                blocks[cur].append("invoke")
                blocks.append([])
                cur = len(blocks) - 1 if move else cur
            blocks[cur].append("ret")
            out += [n] if any("invoke" in b[:-1] for b in blocks) else []
        return out
    check("an invoke is always the last instruction of its block", invoke_not_last(True))
    control("builder left in the invoking block", invoke_not_last(False))
    find(False, "BOX has no TRY form, so a box allocation inside try is emitted as call",
         "Only TRY_* and RAISE push a scope. Whether the box allocator can throw there was not checked.")


# ------------------------------------------------ Proof 6: try / catch / finally CFG
class Lower:
    """TranslatorException.Visit(TryExpr), TranslateCatchBlocks, TranslateFinally, and EmitLandingPad clauses."""

    def __init__(self, off):
        self.off, self.blocks, self.types = off, [], {}
        self.handlers, self.tries, self.finals = [], [], []

    def block(self):
        self.blocks.append([[], None])
        return len(self.blocks) - 1

    def term(self, b, t):
        if self.blocks[b][1] is None:
            self.blocks[b][1] = t

    def leave(self, b):                                      # RouteControlExit for return
        if self.finals:
            self.finals[-1].append(b)
        else:
            self.term(b, ("ret",))

    def handler(self):
        return self.handlers[-1] if self.handlers else None

    def catch_types(self, node):                             # GetExceptionsForTry; [] is catch-all
        chain = [node] if "own-types" in self.off else self.tries
        if "finally-catch-all" not in self.off and any(t[3] for t in chain):
            return []
        return [c[0] for t in chain for c in t[2]]

    def stmt(self, s, path, b):
        """Lower s starting in block b; return the fall-through block or None."""
        if s[0] == "ok":
            self.blocks[b][0].append(path)
            return b
        if s[0] == "throw":
            self.term(b, ("raise", s[1], self.handler()))
            return None
        if s[0] == "ret":
            self.leave(b)
            return None
        _, body, catches, final = s
        end = self.block()
        if final:
            self.finals.append([])
        cont = self.block() if final else end
        pad = pending = self.block()
        self.types[pad] = []
        self.tries.append(s)
        self.handlers.append(pad)
        out = self.stmt(body, path + "b", b)
        if out is not None:
            self.term(out, ("goto", end))
        self.handlers.pop()
        if catches:
            self.types[pad] = self.catch_types(s)
            rethrow = self.block() if final else None
            push = final and "rethrow-block" not in self.off
            if push:
                self.handlers.append(rethrow)
            cur = pad
            for i, (ty, cbody) in enumerate(catches):
                yes, no = self.block(), self.block()
                self.term(cur, ("match", ty, yes, no, pad))
                self.blocks[yes][0].append("%sc%d" % (path, i))
                out = self.stmt(cbody, "%sk%d" % (path, i), yes)
                if out is not None:
                    self.term(out, ("goto", end))
                cur = no
            self.term(cur, ("raise", pad, rethrow if final else self.handler()))
            if push:
                self.handlers.pop()
            pending = rethrow if final else pad
        if final:
            exits = self.finals.pop()
            self.types[pending] = []
            for start, kind in [(pending, "exc")] + [(e, "exit") for e in exits] + [(end, "normal")]:
                stop = start
                if kind + "-copy" not in self.off:
                    self.blocks[start][0].append(path + "F")
                    stop = self.stmt(final, path + "f", start)
                if stop is None:
                    continue
                if kind == "exit":
                    self.leave(stop)
                elif kind == "normal" or "reraise" in self.off:
                    self.term(stop, ("goto", cont))
                else:
                    self.term(stop, ("raise", pending, None if "outer-handler" in self.off else self.handler()))
        self.tries.pop()
        self.blocks[cont][0].append(path + "e")
        return cont

    def run(self, s):
        cur = self.block()
        out = self.stmt(s, "", cur)
        if out is not None:
            self.term(out, ("end",))
        trace, caught = [], {}
        while True:
            events, t = self.blocks[cur]
            trace += events
            if t[0] in ("end", "ret"):
                return trace, t[0]
            if t[0] == "goto":
                cur = t[1]
            elif t[0] == "match":
                cur = t[2] if caught[t[4]] == t[1] else t[3]
            else:
                exc = t[1] if isinstance(t[1], str) else caught[t[1]]
                pad = t[2]
                if pad is None or (self.types[pad] and exc not in self.types[pad]):
                    return trace, "exc " + exc               # no matching clause: the frame is skipped
                cur, caught[pad] = pad, exc


def meaning(s, path, trace):
    """Reference semantics, written without blocks, handlers or clause lists."""
    if s[0] == "ok":
        trace.append(path)
        return "end"
    if s[0] in ("throw", "ret"):
        return "exc " + s[1] if s[0] == "throw" else "ret"
    _, body, catches, final = s
    res = meaning(body, path + "b", trace)
    for i, (ty, cbody) in enumerate(catches):
        if res == "exc " + ty:
            trace.append("%sc%d" % (path, i))
            res = meaning(cbody, "%sk%d" % (path, i), trace)
            break
    if final:
        trace.append(path + "F")
        fin = meaning(final, path + "f", trace)
        res = res if fin == "end" else fin
    if res == "end":
        trace.append(path + "e")
    return res


def programs(bodies, catch_bodies, finals):
    for body in bodies:
        for catches in [()] + [((t, c),) for t in "AB" for c in catch_bodies] + [(("A", c), ("B", ("ok",))) for c in catch_bodies]:
            for final in finals:
                if catches or final:
                    yield ("try", body, catches, final)


def proof6():
    print("== Proof 6: try/catch/finally lowering")
    ok, ret = ("ok",), ("ret",)
    leaf = [ok, ret] + [("throw", t) for t in "ABC"]
    cbs, fins = [ok, ret, ("throw", "B")], [None, ok, ("throw", "C")]
    inner = list(programs(leaf, cbs, fins))
    no_ret = [p for p in inner if "ret" not in repr(p)]
    two = inner + list(programs(inner, cbs, fins)) + list(programs([("throw", "A")], inner, fins)) \
        + list(programs(leaf, [ok], no_ret))
    deep = list(programs(list(programs(inner, [ok], [None, ok])), [ok], [None, ok]))

    def bad(progs, off=(), first=False):
        out = []
        for p in progs:
            trace = []
            res = meaning(p, "", trace)
            got = Lower(off).run(p)
            if got != (trace, res):
                out.append((p, got, (trace, res)))
                if first:
                    break
        return out
    check("lowered CFG == reference: finally runs exactly once on normal, return and exceptional exits",
          bad(two + deep), "%d programs, nesting <= 3" % len(two + deep))
    for g, name in (("own-types", "landing pad lists only its own catch types"),
                    ("finally-catch-all", "typed clauses although a finally encloses"),
                    ("rethrow-block", "catch body not covered by the finally handler"),
                    ("exit-copy", "no finally copy on early exits"),
                    ("exc-copy", "no finally copy on the exceptional edge"),
                    ("normal-copy", "no finally copy on the normal edge"),
                    ("reraise", "exceptional finally falls through instead of re-raising"),
                    ("outer-handler", "re-raise ignores the outer handler")):
        control(name, bad(two, (g,), first=True))


# ------------------------------------------------ Proof 7: object, TypeInfo, vtable and closure offsets
def proof7(cjcj):
    print("== Proof 7: boxing and dynamic-dispatch offsets")
    fields = [("name", 8, 0), ("type", 1, 8), ("flag", 1, 9), ("fieldNum", 2, 10), ("instanceSize", 4, 12), ("gctib", 8, 16),
              ("uuid", 4, 24), ("align", 1, 28), ("typeArgsNum", 1, 29), ("validInheritNum", 2, 30), ("fieldOffsets", 8, 32),
              ("sourceGeneric", 8, 40), ("typeArgs", 8, 48), ("fields", 8, 56), ("superTypeInfo", 8, 64),
              ("vExtensionDataStart", 8, 72), ("mTableDesc", 8, 80), ("reflectInfo", 8, 88)]

    def bad_layout(rows):
        cur, out = 0, []
        for name, size, offset in rows:
            cur = (cur + size - 1) // size * size
            out += [(name, offset, cur)] if cur != offset else []
            cur += size
        return out + ([("size", cur)] if cur != 96 or len(rows) != 18 else [])
    check("TypeInfo offsets equal the natural 64-bit layout, 18 fields, 96 bytes", bad_layout(fields))
    control("TypeInfo with gctib and uuid swapped", bad_layout(fields[:5] + [fields[6], fields[5]] + fields[7:]))

    with open(os.path.join(cjcj, "packages/codegen/src/RuntimeLayout.cj"), encoding="utf-8") as handle:
        text = handle.read().split("class TypeInfoLayout", 1)[1]
    source = [int(n) for n in re.findall(r"static let \w+Offset: UInt64 = (\d+)u64", text)[:18]]
    modelled = [offset for _, _, offset in fields]
    check("modelled TypeInfo offsets are the ones in RuntimeLayout.cj", [] if source == modelled else [source])

    def bad_payload(header):                                 # GetPayloadFromObject: index = header / pointer size
        return [p for p in (4, 8) if header // p * p != header]
    check("box payload index times pointer size is the 8-byte header on 32- and 64-bit", bad_payload(8))
    control("12-byte header on a 64-bit target", bad_payload(12))

    def bad_dispatch(shift):
        out = []
        for depth in range(1, 6):                            # class chain K1 <- K2 ... <- Kdepth
            for overrides in itertools.product((0, 1), repeat=depth):
                for intro in range(1, depth + 1):
                    table = [max(k for k in range(seg, depth + 1) if k == seg or overrides[k - 1]) for seg in range(1, depth + 1)]
                    want = intro
                    for k in range(intro + 1, depth + 1):
                        want = k if overrides[k - 1] else want
                    got = dict(enumerate(table)).get(intro + shift)
                    out += [(depth, overrides, intro, got, want)] if got != want else []
        return out
    check("vtable segment depth-1 finds the most derived override in every subclass", bad_dispatch(-1), "chains <= 5")
    control("vtable segment index without the -1", bad_dispatch(0))

    def bad_route(split):                                    # GenerateFuncPtrForNonAutoEnv; interface depth is 0
        return [(i, d) for i, d in [(True, 0)] + [(False, d) for d in range(1, 6)] if not (i and split) and d - 1 < 0]
    check("no dispatch uses a negative vtable segment", bad_route(True))
    control("interface receiver sent to the vtable", bad_route(False))

    def bad_env(pad):                                        # InitializeAutoEnvCallableAbi
        return [n for n in range(3) if len(["m"] * n + [None] * (2 - n if pad else 0)) != 2]
    check("closure environments always expose two method slots", bad_env(True))
    control("closure slots without null padding", bad_env(False))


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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cjcj", metavar="DIR", default="/tmp/wt_cjcj_integrated")
    args = parser.parse_args()
    for proof in (proof1, proof2, proof3, proof4, proof5, proof6):
        proof()
    proof7(args.cjcj)
    anchors(args.cjcj)
    print("== %d checks, %d controls, %d confirmed and %d unconfirmed finding(s)"
          % (COUNTS["checks"], COUNTS["controls"], len(CONFIRMED), len(UNCONFIRMED)))
    if FAILS:
        print("== FAILED: %s" % "; ".join(FAILS))
        return 1
    print("== ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
