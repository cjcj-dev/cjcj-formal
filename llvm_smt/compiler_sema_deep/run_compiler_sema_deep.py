#!/usr/bin/env python3
"""Bounded exhaustive checks for four cjcj sema algorithms (packages/sema/src).

  Proof 1  TypeManager.IsSubtype: invariant containers, function variance
  Proof 2  StructInheritanceChecker: diamond / extend default-member resolution
  Proof 3  InitializationChecker: definite-assignment flow states
  Proof 4  PatternUsefulness: match exhaustiveness and reachability

The models below are hand transcriptions of the functions named in anchors.json.
anchors.json pins the source text, so an edit to a pinned line fails the run.
Each model is compared with an oracle that does not share its algorithm (value
sets, override sets, concrete path execution, value enumeration). A pass covers
the stated finite domains, not the Cangjie code itself and not larger inputs.

Every negative control changes one rule and must produce a counterexample.
[FIND] lines report soundness gaps in the real source; they do not fail the run.
z3 is optional: without it only the pure Python enumeration runs.
"""
import argparse
import functools
import itertools
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
FINDS = []


def check(name, bad, detail=""):
    print(f"[{'PASS' if bad is None else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    if bad is not None:
        FAILS.append(name)
        print(f"       counterexample: {bad}")


def control(name, bad):
    print(f"[{'PASS' if bad is not None else 'FAIL'}] negative control: {name}: "
          + (f"counterexample {bad}" if bad is not None else "NO counterexample found"))
    if bad is None:
        FAILS.append("control " + name)


def find(title, lines):
    FINDS.append(title)
    print(f"[FIND] {title}")
    for line in lines:
        print(f"       {line}")


# ---------------------------------------------------------------- Proof 1
# Types: "Any", interface "I", classes "A" <: I and "B" <: "A", unrelated class "D",
# struct "S" <: I, "Nothing"; ("arr",T) Array; ("va",T) VArray of one fixed size;
# ("g",T) a user class G<T> <: J<T>; ("j",T) the interface J<T>;
# ("opt",T) Option; ("tup",T,U); ("fn",P,R).
# Not modelled: placeholders, generic parameters, noCast/CFunc functions, local modes.
# RefEnumTy is not modelled either: isEnumCompatibleForSubtype accepts subtype-related arguments
# for it. Two compiled probes (Option<B> to Option<A>, a recursive enum) were rejected.

NOMINAL = {"B": ("A", "I"), "A": ("I",), "S": ("I",), "D": (), "I": (), "Any": (), "Nothing": ()}


def is_class_like(t):
    return t in ("Any", "I", "A", "B", "D") or t[0] in ("g", "j")


def opt_depth(t):
    return 1 + opt_depth(t[1]) if t[0] == "opt" else 0


class Subtype:
    """IsSubtype / ComputeSubtype and the helpers it calls, for the types above."""

    def __init__(self, bug=None):
        self.bug = bug
        self.memo = {}

    def sub(self, leaf, root, boxed=True, opt_box=True):
        key = (leaf, root, boxed, opt_box)
        if key not in self.memo:
            self.memo[key] = self.compute(leaf, root, boxed, opt_box)
        return self.memo[key]

    def equal(self, a, b):  # IsTyEqual
        return self.sub(a, b, False, False) and self.sub(b, a, False, False)

    def compute(self, leaf, root, boxed, opt_box):
        if leaf == root or leaf == "Nothing":
            return True
        if root == "Nothing":
            return False
        if root == "Any" and (boxed or is_class_like(leaf)):
            return True
        if isinstance(leaf, str) and isinstance(root, str):
            return root in NOMINAL[leaf] and (leaf != "S" or boxed)
        if leaf[0] == "g" and root[0] == "j":          # isClassTyEqual: SameTy on arguments
            return leaf[1] == root[1]
        if boxed and opt_box and root[0] == "opt" and opt_depth(leaf) < opt_depth(root):
            return self.sub(leaf, root[1], boxed)
        if isinstance(leaf, str) or isinstance(root, str) or leaf[0] != root[0]:
            return False
        if leaf[0] == "fn":
            param = self.sub(leaf[1], root[1], False) if self.bug == "param" else self.sub(root[1], leaf[1], False)
            ret = self.sub(root[2], leaf[2], False) if self.bug == "ret" else self.sub(leaf[2], root[2], False)
            return param and ret
        if leaf[0] == "tup":
            return self.sub(leaf[1], root[1], False) and self.sub(leaf[2], root[2], False)
        if leaf[0] in ("arr", "va"):
            if self.bug == "array":
                return self.sub(leaf[1], root[1], False)
            return self.equal(leaf[1], root[1])
        return False                                   # g, j, opt need identical arguments


class Values:
    """Oracle: a type is the set of runtime values that may sit in a slot of that type.

    An array created for element type X may be used at Array<T> iff every read yields
    a T (X's values are T values) and every write is legal (T's values are X values).
    A function P -> R may be used at P' -> R' iff it accepts all P' and returns only R'.
    Structs are unboxed: a raw struct value is not a value of its interface.
    """
    BASE = {"Nothing": frozenset(), "S": frozenset({"raw s"}), "D": frozenset({"obj d"}),
            "B": frozenset({"obj b"}), "A": frozenset({"obj a", "obj b"}),
            "I": frozenset({"obj a", "obj b", "box s"}),
            "Any": frozenset({"obj a", "obj b", "obj d", "box s", "box other"})}

    def __init__(self, args):
        self.args = args
        self.memo = {}

    def rank(self, t):
        return 0 if isinstance(t, str) else 1 + max(self.rank(u) for u in t[1:])

    def values(self, t):
        """Values of t whose creation types are at most as deep as the arguments of t."""
        if isinstance(t, str):
            return self.BASE[t]
        pool = [x for x in self.args if self.rank(x) < self.rank(t)]
        if t[0] == "opt":
            return ["none"] + [("some", v) for v in self.values(t[1])]
        if t[0] == "tup":
            return [("tup", v, w) for v in self.values(t[1]) for w in self.values(t[2])]
        if t[0] == "fn":
            made = [("fn", p, r) for p in pool for r in pool]
        else:
            made = [("g" if t[0] == "j" else t[0], x) for x in pool]
        return [v for v in made if self.member(v, t)]

    def member(self, v, t):
        if t == "Any":                                 # any reference: objects and boxes
            return v[:3] in ("obj", "box") if isinstance(v, str) else v[0] == "g"
        if isinstance(t, str):
            return v in self.BASE[t]
        if t[0] == "opt":
            return v == "none" or (v[0] == "some" and self.member(v[1], t[1]))
        if isinstance(v, str) or v[0] != ("g" if t[0] == "j" else t[0]):
            return False
        if v[0] == "tup":
            return self.member(v[1], t[1]) and self.member(v[2], t[2])
        if v[0] == "fn":
            return self.incl(t[1], v[1]) and self.incl(v[2], t[2])
        return self.incl(v[1], t[1]) and self.incl(t[1], v[1])

    def incl(self, a, b):
        if (a, b) not in self.memo:
            self.memo[a, b] = all(self.member(v, b) for v in self.values(a))
        return self.memo[a, b]

    def coerces(self, a, b):
        """Top-level conversion: as is, boxed into an interface, or wrapped in Some."""
        if self.incl(a, b) or b == "Any" or (a == "S" and b == "I"):
            return True
        return not isinstance(b, str) and b[0] == "opt" and self.coerces(a, b[1])


def proof1():
    print("-- Proof 1: generic variance and invariant mutable containers")
    base = ["Any", "I", "A", "B", "D", "S", "Nothing"]
    unary = [(k, t) for k in ("arr", "va", "g", "j", "opt") for t in base]
    small = ["I", "A", "B", "S"]
    level1 = unary + [("tup", a, b) for a in small for b in small] + [("fn", a, b) for a in base for b in base]
    args = base + [("arr", "A"), ("arr", "B"), ("g", "A"), ("g", "B"), ("opt", "A"),
                   ("fn", "A", "B"), ("fn", "B", "A"), ("fn", "A", "A"), ("tup", "A", "B")]
    types = list(dict.fromkeys(base + level1 + [(k, t) for k in ("arr", "va", "g", "j") for t in args]
                               + [("fn", a, b) for a in args for b in args]))
    values = Values(args)

    def scan(model, boxed):
        ok = values.coerces if boxed else values.incl
        for a in types:
            for b in types:
                if model.sub(a, b, boxed) and not ok(a, b):
                    return f"{a} <: {b} accepted (implicitBoxed={boxed})"
        return None

    def invariance(model):
        for k in ("arr", "va"):
            for x in args:
                for y in args:
                    if model.sub((k, x), (k, y), False) != (x == y):
                        return f"{k}<{x}> <: {k}<{y}>"
        return None

    def variance(model):
        for p, r, q, s in itertools.product(args, repeat=4):
            want = model.sub(q, p, False) and model.sub(r, s, False)
            if model.sub(("fn", p, r), ("fn", q, s), False) != want:
                return f"({p})->{r} <: ({q})->{s}, expected {want}"
        return None

    real = Subtype()
    n = f"{len(types)} types, {len(types) ** 2} pairs"
    check("accepted subtyping without boxing is value-set inclusion", scan(real, False), n)
    check("accepted subtyping with boxing has a sound coercion", scan(real, True), n)
    check("Array<X> <: Array<Y> and VArray likewise only for X == Y", invariance(real), f"{len(args)} arguments")
    check("functions: contravariant parameter, covariant result", variance(real), f"{len(args) ** 4} quadruples")
    trans = None
    for a, b, c in itertools.product(base + unary, repeat=3):
        if real.sub(a, b, False) and real.sub(b, c, False) and not real.sub(a, c, False):
            trans = (a, b, c)
            break
    check("subtyping without boxing is transitive on base and unary types", trans)
    control("covariant Array<T>", scan(Subtype("array"), False))
    control("covariant function parameter", scan(Subtype("param"), False))
    control("contravariant function result", scan(Subtype("ret"), False))


# ---------------------------------------------------------------- Proof 2
# One non-generic instance function f(): Int64 without receiver modes. An interface
# declares f as "d" (default body), "a" (abstract) or "n" (not at all).
# A signature is (decl, kind, shouldBeImplemented, hasInheritedDefault); kind "c" is
# a member of the class itself.

def merge_sig(parent, child, inherited, bug=None):
    """UpdateInheritedMemberIfNeeded, non-modal function with equal types."""
    if parent is None:
        return child
    pdef = parent[3] or parent[1] == "d"
    cdef = child[3] or child[1] == "d"
    if inherited:
        conflict = parent[2] or child[2] or (pdef and cdef and bug != "noconflict")
    elif child[1] == "a":
        conflict = parent[2]
    else:
        conflict = False
    base = child if parent[1] == "a" or child[1] != "a" else parent
    return (base[0], base[1], conflict, inherited and (pdef or cdef))


def member_of(supers, stored, own, bug=None):
    acc = None
    for s in supers:
        if stored[s] is not None:
            acc = merge_sig(acc, stored[s], True, bug)
    # DiagnoseForOverriddenMember: an abstract redeclaration of an implemented member
    bad = acc is not None and own is not None and own[1] == "a" and acc[1] != "a"
    if own is not None:
        acc = merge_sig(acc, own, False, bug)
    return acc, bad or (acc is not None and acc[2])


def class_verdict(supers, stored, own_impl, bug=None):
    """DiagnoseForUnimplementedInterfaces for a non-abstract class: (accepted, chosen decl)."""
    sig, bad = member_of(supers, stored, ("own", "c", False, False) if own_impl else None, bug)
    if sig is None:
        return True, None
    return not bad and sig[1] != "a", sig[0]


def visible_defaults(supers, parents, kinds):
    """Oracle: defaults reachable from the class that no reachable sub-interface redeclares."""
    reach, todo = set(), list(supers)
    while todo:
        i = todo.pop()
        if i not in reach:
            reach.add(i)
            todo += parents[i]

    def below(i, j):                                   # i is a proper sub-interface of j
        return any(p == j or below(p, j) for p in parents[i])
    return {i for i in reach if kinds[i] == "d"
            and not any(kinds[j] != "n" and below(j, i) for j in reach)}


def hierarchies(n):
    edge_sets = [[c for r in range(i + 1) for c in itertools.combinations(range(i), r)] for i in range(n)]
    for parents in itertools.product(*edge_sets):
        for kinds in itertools.product("dan", repeat=n):
            yield parents, kinds


def build(parents, kinds, bug=None):
    stored, bad = [], False
    for i, k in enumerate(kinds):
        sig, b = member_of(parents[i], stored, None if k == "n" else (i, k, False, False), bug)
        stored.append(sig)
        bad = bad or b
    return stored, bad


# Verdicts of a cjcj 0.0.9 binary, recorded once by compiling these classes ("1" = rejected):
# interfaces L <: I and R <: I, then class C <: <supers> {} without its own f.
# Rows: kinds of I, L, R; columns: L&R, R&L, I&L, L&I, L.
RECORDED = """
ddd 11110
dda 11110
ddn 11110
dad 11110
daa 11110
dan 11110
dnd 11110
dna 11110
dnn 11110
add 11000
ada 00000
adn 00000
aad 00111
aaa 11111
aan 11111
and 00111
ana 11111
ann 11111
"""


def proof2():
    print("-- Proof 2: interface / extend coherence and diamond resolution")

    def scan(bug=None, n=4):
        total = accepted = over = 0
        for parents, kinds in hierarchies(n):
            stored, bad = build(parents, kinds, bug)
            if bad:
                continue                               # an interface is already diagnosed
            for r in range(1, n + 1):
                for supers in itertools.combinations(range(n), r):
                    best = visible_defaults(supers, parents, kinds)
                    for own in (False, True):
                        seen = {class_verdict(p, stored, own, bug) for p in itertools.permutations(supers)}
                        total += 1
                        where = f"parents={parents} kinds={kinds} class C <: {supers} own={own}"
                        if len({s[0] for s in seen}) > 1:
                            return f"{where}: verdict depends on order", total, accepted, over
                        if not next(iter(seen))[0]:
                            over += len(best) == 1 and not own
                            continue
                        accepted += 1
                        if len(seen) > 1:
                            return f"{where}: target depends on order {sorted(map(str, seen))}", total, accepted, over
                        target = next(iter(seen))[1]
                        if own:
                            if target != "own":
                                return f"{where}: own implementation not selected", total, accepted, over
                        elif target is not None and best != {target}:
                            return f"{where}: selects {target}, visible defaults {sorted(best)}", total, accepted, over
        return None, total, accepted, over

    bad, total, accepted, over = scan()
    check("accepted class has one dispatch target, independent of parent order", bad,
          f"all 4-interface DAGs, {total} classes, {accepted} accepted")
    print(f"       note: {over} classes with one most specific default are still rejected; "
          "this is conservative, not unsound")

    rows, bad = [r.split() for r in RECORDED.strip().splitlines()], None
    for kinds, bits in rows:
        stored, _ = build(((), (0,), (0,)), kinds)
        for sup, bit in zip(((1, 2), (2, 1), (0, 1), (1, 0), (1,)), bits):
            if class_verdict(sup, stored, False)[0] == (bit == "1"):
                bad = bad or f"kinds I,L,R={kinds} class C <: {sup}: compiler rejected={bit}"
    check("model agrees with recorded cjcj 0.0.9 verdicts", bad, f"{len(rows) * 5} classes")

    def closure(i, parents):
        return {i}.union(*(closure(p, parents) for p in parents[i]))

    def merge_ext(parent, child, bug):
        """The same merge outside inherited-interface mode, for unrelated extends."""
        if parent is None:
            return child
        pdef = parent[3] or parent[1] == "d"
        conflict = parent[2] if child[1] == "a" else (pdef and child[1] == "d" and not bug)
        base = child if parent[1] == "a" or child[1] != "a" else parent
        return (base[0], base[1], conflict, False)

    def extends_rejected(order, stored, bug):
        for cur in order:                              # CheckMembersWithInheritedDecls(extend cur)
            others = None
            for other in order:
                if other != cur and stored[other] is not None:
                    others = merge_ext(others, stored[other], bug)
            if stored[cur] is None or others is None or others[1] == "a":
                continue                               # RemoveAbstractMembers
            if merge_ext(stored[cur], others, bug)[2]:
                return True
        return False

    def extends(bug=False):
        """extend X <: i {} for each i; X itself has no f."""
        for parents, kinds in hierarchies(4):
            stored, bad = build(parents, kinds)
            if bad:
                continue
            for r in (2, 3):
                for group in itertools.combinations(range(4), r):
                    if any(p in closure(q, parents) for p, q in itertools.permutations(group, 2)):
                        continue
                    supply = [i for i in group if stored[i] is not None and stored[i][1] == "d"]
                    for order in itertools.permutations(group):
                        if len(supply) > 1 and not extends_rejected(order, stored, bug):
                            return f"parents={parents} kinds={kinds}: extends of X with {order} all accepted, {supply} supply f"
        return None

    check("two or three unrelated extends never supply two defaults silently", extends(), "all 4-interface DAGs")
    control("no conflict when two defaults meet", scan("noconflict", 3)[0])
    control("no conflict between unrelated extends", extends(True))


# ---------------------------------------------------------------- Proof 3
# Blocks are tuples of statements over one variable x (the flow facts are per variable):
#   ("A",) x = v   ("U",) read x   ("T",) operation that can throw   ("R",) a..b : step
#   ("RET",) ("THROW",) ("BRK",) ("CNT",)
#   ("IF",b,b) ("WHILE",b) ("DO",b) ("FOR",b) with unknown conditions; FOR calls an iterator
#   ("TRY",body,kind,catch,finally); kind "all" catches everything, "some" may miss, "" no catch
# InitFlowState is (reachable, definite). Not modelled: captures, constructors, member
# initialisation, let reassignment, constant conditions, resources, effect handlers.

DEAD = (False, False)


class Flow:
    def __init__(self, bug=None, range_throws=True):
        self.bug, self.range_throws, self.memo = bug, range_throws, {}

    def merge(self, a, b):                             # MergeFlow
        if not a[0]:
            return b
        if not b[0]:
            return a
        return (True, (a[1] or b[1]) if self.bug == "union" else (a[1] and b[1]))

    def merge_exits(self, state, exits, kind):
        for k, d in exits:
            if k == kind:
                state = self.merge(state, (True, d))
        return state

    def block(self, stmts, st, in_try):
        """(state after, exits {(kind, definite)}, read-before-initialization reported)."""
        key = (stmts, st, in_try)
        if key not in self.memo:
            exits, err = frozenset(), False
            for s in stmts:
                if not st[0]:
                    break                              # unreachable code is not checked
                st, e, bad = self.stmt(s, st, in_try)
                exits, err = exits | e, err or bad
            self.memo[key] = (st, exits, err)
        return self.memo[key]

    def throws(self, st, in_try):                      # RecordFlowExit(exceptional: true)
        return frozenset({("exc", st[1])}) if in_try and st[0] else frozenset()

    def stmt(self, s, st, in_try):
        op, none = s[0], frozenset()
        if op == "A":
            return (True, True), none, False
        if op == "U":
            return st, none, not st[1]
        if op == "T":
            return st, none if self.bug == "nothrow" else self.throws(st, in_try), False
        if op == "R":
            return st, self.throws(st, in_try) if self.range_throws else none, False
        if op == "RET":
            return DEAD, frozenset({("ret", st[1])}), False
        if op == "THROW":
            return DEAD, self.throws(st, in_try), False
        if op in ("BRK", "CNT"):
            return DEAD, frozenset({(op, st[1])}), False
        if op == "IF":
            a, ea, ba = self.block(s[1], st, in_try)
            b, eb, bb = self.block(s[2], st, in_try)
            return self.merge(a, b), ea | eb, ba or bb
        if op == "TRY":
            return self.try_stmt(s, st)
        end, exits, bad = self.block(s[1], st, in_try)
        rest = frozenset(e for e in exits if e[0] not in ("BRK", "CNT"))
        backedge = self.merge_exits(end, exits, "CNT")
        if op == "DO":
            return self.merge(self.merge_exits(DEAD, exits, "BRK"), backedge), rest, bad
        out = self.merge_exits(st, exits, "BRK")
        if op == "FOR":
            rest |= self.throws(st, in_try) | self.throws(self.merge(backedge, st), in_try)
            return self.merge(self.merge(out, backedge), st), rest, bad
        if self.bug == "onetrip":
            return self.merge_exits(backedge, exits, "BRK"), rest, bad
        return self.merge(out, backedge), rest, bad

    def try_stmt(self, s, st):
        _, body, kind, handler, final = s
        normal, exits, bad = self.block(body, st, True)
        exceptions = {e for e in exits if e[0] == "exc"}
        pending = set(exits) - exceptions
        if kind:
            entry = self.merge_exits(DEAD, exceptions, "exc")
            if kind == "all":                          # CatchCoversExit
                exceptions = set()
            after, e, b = self.block(handler, entry, True)
            normal, pending, bad = self.merge(normal, after), pending | e, bad or b
        pending |= exceptions
        if final is None:
            return normal, frozenset(pending), bad
        entry = normal
        for _, d in pending:
            entry = self.merge(entry, (True, d))
        out, e, b = self.block(final, entry, True)

        def apply(state):                              # ApplyFinallyState
            return (state[0] and out[0], state[1] or (out[1] and not entry[1]))
        result = set(e)
        for k, d in pending:
            reach, definite = apply((True, d))
            if reach:
                result.add((k, definite))
        return apply(normal), frozenset(result), bad or b


class Paths:
    """Oracle: every concrete execution. x is initialised or not; no merging of facts."""

    def __init__(self):
        self.memo = {}

    def block(self, stmts, init):
        """({(how it ended, x initialised)}, some path reads x uninitialised)."""
        key = (stmts, init)
        if key not in self.memo:
            live, ends, bad = {init}, set(), False
            for s in stmts:
                nxt = set()
                for v in live:
                    outs, b = self.stmt(s, v)
                    bad = bad or b
                    nxt |= {w for k, w in outs if k == "next"}
                    ends |= {o for o in outs if o[0] != "next"}
                live = nxt
            self.memo[key] = (frozenset(ends | {("next", v) for v in live}), bad)
        return self.memo[key]

    def stmt(self, s, v):
        op = s[0]
        if op == "A":
            return {("next", True)}, False
        if op == "U":
            return {("next", v)}, not v
        if op in ("T", "R"):
            return {("next", v), ("exc", v)}, False
        if op in ("RET", "THROW", "BRK", "CNT"):
            return {({"RET": "ret", "THROW": "exc"}.get(op, op), v)}, False
        if op == "IF":
            a, b = self.block(s[1], v), self.block(s[2], v)
            return a[0] | b[0], a[1] or b[1]
        if op == "TRY":
            _, body, kind, handler, final = s
            outs, bad = self.block(body, v)
            if kind:
                caught = {w for k, w in outs if k == "exc"}
                outs = {o for o in outs if o[0] != "exc" or kind == "some"}
                for w in caught:
                    o, b = self.block(handler, w)
                    outs, bad = outs | o, bad or b
            if final is not None:
                result = set()
                for k, w in outs:
                    o, b = self.block(final, w)
                    bad = bad or b
                    result |= {(k if k2 == "next" else k2, w2) for k2, w2 in o}
                outs = result
            return set(outs), bad
        outs, bad, seen, todo = set(), False, set(), [v]
        first = True
        while todo:                                    # loop head reached with x == w
            w = todo.pop()
            if w in seen and not first:
                continue
            seen.add(w)
            if op != "DO" or not first:
                outs.add(("next", w))
            first = False
            if op == "FOR":
                outs.add(("exc", w))
            o, b = self.block(s[1], w)
            bad = bad or b
            for k, w2 in o:
                if k in ("next", "CNT"):
                    if op == "DO":
                        outs.add(("next", w2))
                    todo.append(w2)
                elif k == "BRK":
                    outs.add(("next", w2))
                else:
                    outs.add((k, w2))
        return outs, bad


def make_programs(atoms):
    """blocks(n, loop): all blocks of n nodes; nothing follows a jump inside a block."""
    @functools.lru_cache(None)
    def stmts(n, loop):
        if n == 1:
            return tuple((a,) for a in atoms + (("BRK", "CNT") if loop else ()))
        out = []
        for i in range(1, n):                          # first sub-block has i nodes
            for a in blocks(i, loop):
                out += [("IF", a, b) for b in blocks(n - 1 - i, loop)]
                for j in range(n - i):                 # j nodes in catch, the rest in finally
                    k = n - 1 - i - j
                    for c in blocks(j, loop):
                        for kind in ("all", "some"):
                            if k:
                                out += [("TRY", a, kind, c, f) for f in blocks(k, loop)]
                            else:
                                out.append(("TRY", a, kind, c, None))
                    if j == 0 and k:
                        out += [("TRY", a, "", (), f) for f in blocks(k, loop)]
        for b in blocks(n - 1, True):
            out += [("WHILE", b), ("DO", b), ("FOR", b)]
        return tuple(out)

    @functools.lru_cache(None)
    def blocks(n, loop):
        if n == 0:
            return ((),)
        out = []
        for i in range(1, n + 1):
            for s in stmts(i, loop):
                if i < n and s[0] in ("RET", "THROW", "BRK", "CNT"):
                    continue
                out += [(s,) + rest for rest in blocks(n - i, loop)]
        return tuple(out)
    return blocks


def show(block):
    text = {"A": "x = 1", "U": "use(x)", "T": "mayThrow()", "R": "let r = 0..10 : step", "RET": "return",
            "THROW": "throw e", "BRK": "break", "CNT": "continue"}
    out = []
    for s in block:
        if s[0] in text:
            out.append(text[s[0]])
        elif s[0] == "IF":
            out.append(f"if (?) {{ {show(s[1])} }} else {{ {show(s[2])} }}")
        elif s[0] == "TRY":
            out.append(f"try {{ {show(s[1])} }}"
                       + (f" catch ({'e: Exception' if s[2] == 'all' else 'e: SomeException'}) {{ {show(s[3])} }}"
                          if s[2] else "")
                       + (f" finally {{ {show(s[4])} }}" if s[4] is not None else ""))
        else:
            out.append({"WHILE": "while (?)", "DO": "do", "FOR": "for (i in it)"}[s[0]] + f" {{ {show(s[1])} }}")
    return "; ".join(out)


def flow_scan(blocks, size, flow):
    paths, stats = Paths(), [0, 0, 0]
    for n in range(1, size + 1):
        for prog in blocks(n, False):
            reported = flow.block(prog, (True, False), False)[2]
            wrong = paths.block(prog, False)[1]
            stats[0] += 1
            stats[1] += wrong
            stats[2] += reported and not wrong
            if wrong and not reported:
                return "var x: Int64; " + show(prog), stats
    return None, stats


def proof3(cjcj):
    print("-- Proof 3: definite assignment data flow")
    blocks = make_programs(("A", "U", "T", "RET", "THROW"))
    bad, stats = flow_scan(blocks, 5, Flow())
    check("no program with a read of uninitialised x is accepted", bad,
          f"all {stats[0]} programs up to 5 nodes, {stats[1]} with a bad read")
    print(f"       note: {stats[2]} programs without a bad path are rejected (conservative merges)")
    control("union instead of intersection at joins", flow_scan(blocks, 5, Flow("union"))[0])
    control("loop body assumed to run at least once", flow_scan(blocks, 5, Flow("onetrip"))[0])
    control("exception edge of a call not recorded", flow_scan(blocks, 5, Flow("nothrow"))[0])

    # RANGE_EXPR: the constructor call that rejects step 0 is created after this pass.
    rel = "packages/sema/src/LegalityOfUsage/InitializationChecker.cj"
    with open(os.path.join(cjcj, rel), encoding="utf-8") as f:
        text = f.read()
    start = text.index("private func CheckReachableInitInExpr(")
    body = text[start:text.index("private func CheckInitInExprImpl(", start)]
    recorded = "RANGE_EXPR" in body or "RangeExpr" in body
    bad, _ = flow_scan(make_programs(("A", "U", "R")), 5, Flow(range_throws=recorded))
    if bad is None:
        print("[INFO] range expressions with a runtime step record an exception edge; no gap")
        return
    line = text[:start].count("\n") + 1
    find("a range expression that throws leaves no exception edge, so a catch reads uninitialised memory", [
        f"where: {rel}:{line} CheckReachableInitInExpr; the mayThrow list has no RANGE_EXPR",
        "cause: DesugarRangeExpr (Desugar/AfterTypeCheck/RangeExpr.cj) adds the Range constructor call after",
        "       this pass. With no recorded exit, CheckInitInTryExpr treats the catch as unreachable and skips it.",
        f"model counterexample (step == 0): {bad}",
        "compiled program: func z(s: String): Int64 { s.size - 1 }",
        "  main() { let st = z(\"a\"); var x: Int64",
        "    try { let r = 0..10 : st; x = 1 } catch (e: Exception) { println(\"caught x=${x}\") } }",
        "recorded once with a cjcj 0.0.9 binary built before the audited HEAD (not re-run by this script):",
        "  compiles without error and prints a garbage x; same for let x and for a read after an empty catch;",
        "  with class P, let p0 = P(), var x: P, x = p0 in the try and x.v in the catch: segmentation fault;",
        "  rejected with 1 / st instead of the range, or with x = P(), since that call records its own exit.",
        "fix: record an exceptional exit for RANGE_EXPR unless the step is absent or a nonzero constant.",
    ])


# ---------------------------------------------------------------- Proof 4
# Types: "bool", "int" (literals 0 and 1, all other values are "other"), ("tup", t...),
# ("enum", ((constructor, (argument types)), ...), open) where open means it ends in "...".
# A pattern is (ctor, sub-patterns, type). A stack is a tuple of patterns, head last.
# Type patterns and sealed class hierarchies are not modelled.

WILD, MISSING, NONEXH = ("wild",), ("missing",), ("nonexh",)


def wild(ty):
    return (WILD, (), ty)


def all_wild(p):                                       # DestructedPattern.AllWildcard
    return p[0] == WILD or (p[0][0] == "tup" and all(map(all_wild, p[1])))


def covered_by(c, other):                              # PatternCtor.IsCoveredBy
    if other in (WILD, MISSING):
        return True
    if c in (WILD, MISSING):
        return False
    return c == other


def spec_pattern(p, ctor):                             # DestructedPattern.Specialize
    if ctor == WILD:
        return ()
    if p[0] == WILD:
        if ctor[0] == "tup":
            return tuple(wild(t) for t in p[2][1:])
        return tuple(wild(t) for t in ctor[2]) if ctor[0] == "enum" else ()
    return p[1]


def spec_stack(stack, ctor):
    return stack[:-1] + tuple(reversed(spec_pattern(stack[-1], ctor)))


def arity(ctor):
    return ctor[1] if ctor[0] == "tup" else len(ctor[2]) if ctor[0] == "enum" else 0


def apply_ctor(stack, ctor, ty):                       # PatternStack.Apply
    n = arity(ctor)
    keep = len(stack) - n
    return stack[:keep] + ((ctor, tuple(reversed(stack[keep:])), ty),)


def split_wildcard(ty, matrix):
    if not any(matrix):                                # MissingAll
        return [WILD]
    if ty == "bool":
        return [("bool", False), ("bool", True)]
    if ty[0] == "tup":
        return [("tup", len(ty) - 1)]
    if ty[0] == "enum":
        return [("enum", name, args) for name, args in ty[1]] + ([NONEXH] if ty[2] else [])
    return [MISSING]


class Usefulness:
    def __init__(self, bug=None):
        self.bug, self.memo = bug, {}

    def find(self, matrix, vec):                       # FindWitnesses; matrix is a tuple of stacks
        key = (matrix, vec)
        if key not in self.memo:
            self.memo[key] = self.compute(matrix, vec)
        return self.memo[key]

    def compute(self, matrix, vec):
        if not vec:
            return () if matrix else ((),)
        if len(matrix) == 1 and all(map(all_wild, matrix[0])):
            return ()
        head = vec[-1]
        if head[0] == WILD:
            return self.wildcard(matrix, vec)
        if head[0] == ("or",):
            rows, out = matrix, ()
            for alt in head[1]:
                found = self.find(rows, vec[:-1] + (alt,))
                out, rows = out + found, rows + found
            return out
        return self.by_ctor(matrix, vec, head[0])

    def wildcard(self, matrix, vec):                   # FindWitnessesForWildcard
        ty = vec[-1][2]
        if matrix and all(row and all_wild(row[-1]) for row in matrix):
            return self.by_ctor(matrix, vec, WILD)
        if ty[0] == "tup":
            ctor = ("tup", len(ty) - 1)
            return self.find(matrix, apply_ctor(spec_stack(vec, ctor), ctor, ty))
        ctors = split_wildcard(ty, matrix)
        if self.bug == "openenum":
            ctors = [c for c in ctors if c != NONEXH]
        out = ()
        for ctor in ctors:
            out += self.by_ctor(matrix, vec, ctor)
        return out

    def by_ctor(self, matrix, vec, ctor):              # FindWitnessesBySpecialization
        rows = tuple(spec_stack(row, ctor) for row in matrix
                     if covered_by(ctor, row[-1][0]) or (ctor == WILD and all_wild(row[-1])))
        return tuple(apply_ctor(w, ctor, vec[-1][2]) for w in self.find(rows, spec_stack(vec, ctor)))

    def check(self, ty, arms):
        """(accepted as exhaustive, indexes of arms marked unreachable)."""
        matrix, dead = (), []
        for i, (pattern, guarded) in enumerate(arms):
            found = self.find(matrix, (pattern,))
            if not found:
                dead.append(i)
            elif not guarded or self.bug == "guard":
                matrix += found
        return not self.find(matrix, (wild(ty),)), dead


def values_of(ty):
    """Oracle: every value, with one representative for unnamed integers and constructors."""
    if ty == "bool":
        return [False, True]
    if ty == "int":
        return [0, 1, "other"]
    if ty[0] == "tup":
        return [("tup",) + v for v in itertools.product(*map(values_of, ty[1:]))]
    out = [(name,) + v for name, args in ty[1] for v in itertools.product(*map(values_of, args))]
    return out + ([("unknown constructor",)] if ty[2] else [])


def matches(p, v):
    kind = p[0][0]
    if kind == "wild":
        return True
    if kind == "or":
        return any(matches(q, v) for q in p[1])
    if kind in ("bool", "lit"):
        return p[0][1] == v
    name = "tup" if kind == "tup" else p[0][1]
    return v[0] == name and len(p[1]) == len(v) - 1 and all(map(matches, p[1], v[1:]))


def patterns(ty, ors=True):
    out = [wild(ty)]
    if ty == "bool":
        out += [(("bool", b), (), ty) for b in (False, True)]
    elif ty == "int":
        out += [(("lit", n), (), ty) for n in (0, 1)]
    elif ty[0] == "tup":
        out += [(("tup", len(ty) - 1), sub, ty) for sub in itertools.product(*(patterns(t, False) for t in ty[1:]))]
    else:
        for name, args in ty[1]:
            out += [(("enum", name, args), sub, ty) for sub in itertools.product(*(patterns(t, False) for t in args))]
    if ors:
        out += [(("or",), pair, ty) for pair in itertools.permutations(out[1:], 2)][:12]
    return out


def show_pattern(p):
    kind = p[0][0]
    if kind == "wild":
        return "_"
    if kind == "or":
        return " | ".join(map(show_pattern, p[1]))
    if kind in ("bool", "lit"):
        return str(p[0][1]).lower()
    inner = ", ".join(map(show_pattern, p[1]))
    return f"({inner})" if kind == "tup" else p[0][1] + (f"({inner})" if inner else "")


def match_scan(types, checker):
    total = accepted = 0
    for name, ty, depth in types:
        vals = values_of(ty)
        arms = [((p, g), 0 if g else sum(1 << i for i, v in enumerate(vals) if matches(p, v)),
                 sum(1 << i for i, v in enumerate(vals) if matches(p, v)))
                for p in patterns(ty) for g in (False, True)]
        full = (1 << len(vals)) - 1
        for n in range(1, depth + 1):
            for combo in itertools.product(arms, repeat=n):
                ok, dead = checker.check(ty, [a[0] for a in combo])
                total += 1
                accepted += ok
                before, covered = [], 0
                for _, sure, _ in combo:               # a guard may be false at run time
                    before.append(covered)
                    covered |= sure
                text = f"{name}: " + "; ".join(
                    "case " + show_pattern(p) + (" where g" if g else "") for (p, g), _, _ in combo)
                if ok != (covered == full):
                    lost = [v for i, v in enumerate(vals) if not covered >> i & 1]
                    return f"{text} -> accepted={ok}, uncovered values {lost}", total, accepted
                for i, (_, _, hit) in enumerate(combo):
                    if (i in dead) != (hit & ~before[i] == 0):
                        return f"{text} -> arm {i} unreachable={i in dead}", total, accepted
    return None, total, accepted


def proof4():
    print("-- Proof 4: pattern matching exhaustiveness")
    enum = ("enum", (("A", ()), ("B", ("bool",)), ("B", ("bool", "bool"))), False)
    open_enum = ("enum", (("A", ()), ("B", ("bool",))), True)
    small = ("enum", (("N", ()), ("S", ("bool",))), False)
    types = [("Bool", "bool", 4), ("Int64", "int", 4), ("(Bool, Bool)", ("tup", "bool", "bool"), 3),
             ("enum A | B(Bool) | B(Bool, Bool)", enum, 3), ("open enum A | B(Bool) | ...", open_enum, 3),
             ("(Bool, enum N | S(Bool))", ("tup", "bool", small), 3),
             ("enum C(enum N | S(Bool)) | D", ("enum", (("C", (small,)), ("D", ())), False), 3)]
    # Overloaded constructors share a name, so the oracle tells them apart by argument count.
    bad, total, accepted = match_scan(types, Usefulness())
    check("a match is accepted iff unguarded arms cover every value; an arm is unreachable iff "
          "earlier unguarded arms cover it", bad, f"{total} matches over {len(types)} types, {accepted} accepted")
    few = [(n, t, 2) for n, t, _ in types]
    control("guarded arm counted as coverage", match_scan(few, Usefulness("guard"))[0])
    control("open enum treated as closed", match_scan(few, Usefulness("openenum"))[0])


# ---------------------------------------------------------------- anchors, z3, main

def check_anchors(cjcj):
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
        anchors = json.load(f)["anchors"]
    missing, count = [], 0
    for a in anchors:
        path = os.path.join(cjcj, a["file"])
        text = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                text = f.read()
        for symbol in a["symbols"]:
            count += 1
            if symbol not in text:
                missing.append(f"{a['file']}: {symbol}")
    check("modelled source text is present", missing or None, f"{count} symbols in {len(anchors)} anchors")


def z3_checks():
    try:
        import z3
    except ImportError:
        print("[INFO] z3 not installed: only the pure Python enumeration was run")
        return
    p, q, r = z3.Bools("p q r")

    def valid(formula):
        s = z3.Solver()
        s.add(z3.Not(formula))
        return None if s.check() == z3.unsat else str(s.model())
    check("z3: definite sets merge by intersection, order does not matter",
          valid(z3.And(z3.Implies(z3.And(p, q), p), z3.And(p, z3.And(q, r)) == z3.And(z3.And(r, q), p))))
    check("z3: ApplyFinallyState equals input or assigned by finally",
          valid(z3.Implies(z3.Implies(q, p), z3.Or(p, z3.And(z3.Or(q, r), z3.Not(q))) == z3.Or(p, z3.And(r, z3.Not(q))))))
    control("z3: union at joins", valid(z3.Implies(z3.Or(p, q), p)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated", metavar="DIR", help="cjcj source tree")
    cjcj = ap.parse_args().cjcj
    check_anchors(cjcj)
    if FAILS:
        print("RESULT: FAIL (source differs from the modelled text)")
        return 1
    proof1()
    proof2()
    proof3(cjcj)
    proof4()
    z3_checks()
    print(f"RESULT: {'FAIL ' + str(FAILS) if FAILS else 'PASS'}; findings: {len(FINDS)}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
