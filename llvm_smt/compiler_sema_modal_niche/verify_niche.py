#!/usr/bin/env python3
"""Option null-niche representation.

Hand transcription of ArenaCGTypeLayouts.cj EnumLayout, IRBuilderAggregate.cj GetEnumTag and
TupleExprImpl.cj. Pointers are 64-bit vectors; a live reference is assumed to be non-null.
For Option, constructor 0 is Some and constructor 1 is None.
"""
import sys

from z3 import (And, BitVec, BitVecVal, Bool, Concat, Const, EnumSort, Extract, If, Implies, Not, Or)

from harness import Suite

NULL = BitVecVal(0, 64)
Payload, (CLASS, RAWARRAY, BOX, COMMON_ENUM, OPT_REF_ENUM, OPT_TAGGED_ENUM, STRUCT, PRIM, GENERIC) = EnumSort(
    "Payload", ["CLASS", "RAWARRAY", "BOX", "COMMON_ENUM", "OPT_REF_ENUM", "OPT_TAGGED_ENUM", "STRUCT", "PRIM",
                "GENERIC"])
Layout, (REF, NONREF, OPT_T) = EnumSort("Layout", ["REF", "NONREF", "OPT_T"])


def layout(p, nested_as_ref=False):
    """EnumLayout for two constructors of which one carries a payload (struct niche apart)."""
    ref = Or(p == CLASS, p == RAWARRAY, p == BOX, p == COMMON_ENUM, And(nested_as_ref, p == OPT_REF_ENUM))
    return If(ref, REF, If(p == GENERIC, OPT_T, NONREF))


def encode(some, payload, junk, tagged):
    """REF: null or the raw payload. Tagged: {i1, payload}, payload undefined for None."""
    if tagged:
        return Concat(If(some, BitVecVal(0, 1), BitVecVal(1, 1)), If(some, payload, junk))
    return If(some, payload, BitVecVal(0, payload.size()))


def is_some(word, tagged):
    if tagged:
        return Extract(word.size() - 1, word.size() - 1, word) == 0
    return word != 0


class Nested:
    """Option^depth<Class>; some[0] is the outermost constructor."""

    def __init__(self, name, depth, collapse=False):
        self.some = [Bool(f"{name}_some{i}") for i in range(depth)]
        self.ptr = BitVec(f"{name}_ptr", 64)
        self.tagged = [i != depth - 1 and not collapse for i in range(depth)]
        self.valid = self.ptr != NULL
        word = self.ptr
        for i in reversed(range(depth)):
            word = encode(self.some[i], word, BitVec(f"{name}_junk{i}", word.size()), self.tagged[i])
        self.word = word

    def same(self, other):
        equal = self.ptr == other.ptr
        for x, y in reversed(list(zip(self.some, other.some))):
            equal = And(x == y, Implies(x, equal))
        return equal

    def decodes(self):
        """Every tag on the live path reads back, and the pointer survives."""
        word, live, facts = self.word, True, []
        for some, tagged in zip(self.some, self.tagged):
            facts.append(Implies(live, is_some(word, tagged) == some))
            live = And(live, some)
            word = Extract(word.size() - 2, 0, word) if tagged else word
        return And(*facts, Implies(live, word == self.ptr))


def run(suite):
    prove, control = suite.prove, suite.control
    p = Const("p", Payload)
    nullable = Or(p == OPT_REF_ENUM, p == PRIM, p == STRUCT)      # may be all-zero when present

    prove("layout.ref-niche-only-for-non-null-payload", [layout(p) == REF], Not(nullable))
    prove("layout.nested-option-is-tagged", [p == OPT_REF_ENUM], layout(p) == NONREF)
    control("layout.nested-option-untagged", [p == OPT_REF_ENUM], layout(p, nested_as_ref=True) == NONREF)
    control("layout.nested-option-gets-null-niche", [layout(p, nested_as_ref=True) == REF], Not(nullable))

    for depth in (1, 2, 3):
        x, y = Nested("x", depth), Nested("y", depth)
        ok = [x.valid, y.valid]
        prove(f"option{depth}.round-trip", ok, x.decodes())
        prove(f"option{depth}.injective", [*ok, x.word == y.word], x.same(y))
        if depth > 1:
            u, v = Nested("u", depth, collapse=True), Nested("v", depth, collapse=True)
            control(f"option{depth}.collapsed-onto-one-null", [u.valid, v.valid, u.word == v.word], u.same(v))
            control(f"option{depth}.collapsed-round-trip", [u.valid], u.decodes())
    x, y = Nested("x", 1), Nested("y", 1)
    control("option1.null-allowed-as-payload", [x.word == y.word], x.same(y))
    control("option1.null-payload-round-trip", [], x.decodes())

    x, y = Nested("x", 2), Nested("y", 2)
    ok = [x.valid, y.valid, Not(x.some[0]), y.some[0]]
    prove("option2.none-differs-from-some-none", [*ok, Not(y.some[1])], x.word != y.word)
    prove("option2.none-differs-from-some-some", [*ok, y.some[1]], x.word != y.word)

    u, v = Nested("u", 2, collapse=True), Nested("v", 2, collapse=True)
    control("option2.collapsed-none-equals-some-none",
            [u.valid, v.valid, Not(u.some[0]), v.some[0], Not(v.some[1])], u.word != v.word)
    control("option2.collapsed-null-pointer-equals-none", [Not(u.some[0]), v.some[0], v.some[1]], u.word != v.word)

    # Anti-option (payload constructor has index 1): the tag is IsNotNull instead of IsNull.
    some, ptr = Bool("some"), BitVec("ptr", 64)
    word = encode(some, ptr, NULL, False)
    prove("anti-option.tag", [ptr != 0], If(word != 0, 1, 0) == If(some, 1, 0))
    control("anti-option.tag-not-flipped", [ptr != 0], If(word == 0, 1, 0) == If(some, 1, 0))

    # Struct niche: None is null in a non-null reference field, the other field is undefined.
    f0, f1, junk = BitVec("f0", 64), BitVec("f1", 64), BitVec("junk", 64)
    word = Concat(If(some, f1, junk), If(some, f0, NULL))
    goal = (Extract(63, 0, word) != 0) == some
    prove("struct-niche.tag", [f0 != 0], goal)
    control("struct-niche.nullable-field", [], goal)
    # Array<T> is a struct whose storage pointer may be null, so ?Array<T> must be tagged.
    prove("option-array.tagged-with-null-storage", [f0 == 0],
          is_some(encode(some, Concat(f1, f0), Concat(junk, junk), True), True) == some)

    control("option-array.null-niche-on-storage", [f0 == 0], is_some(encode(some, f0, junk, False), False) == some)

    # Generic code branches on TypeInfo.IsReference(T); static code uses layout(T).
    runtime_ref = Bool("runtime_is_reference")
    concrete = p != GENERIC
    agree = (layout(p) == REF) == runtime_ref
    writer_ref, reader_ref = layout(p) == REF, runtime_ref
    tag = lambda ref, w: If(ref, Extract(63, 0, w) != 0, Extract(64, 64, w) == 0)
    word = If(writer_ref, Concat(BitVecVal(0, 1), encode(some, ptr, NULL, False)), encode(some, ptr, junk, True))
    live = [concrete, Implies(Not(nullable), ptr != 0)]
    prove("generic.reader-agrees-when-IsReference-matches-layout", [*live, agree], tag(reader_ref, word) == some)
    control("generic.IsReference-disagrees-with-layout", live, tag(reader_ref, word) == some)


if __name__ == "__main__":
    s = Suite()
    run(s)
    sys.exit(1 if s.failures else 0)
