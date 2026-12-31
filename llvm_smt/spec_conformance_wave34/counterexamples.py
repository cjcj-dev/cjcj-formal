#!/usr/bin/env python3
"""Replay the two discrepancies on unmodified production code, outside the pass counts."""

import sys

sys.dont_write_bytecode = True
from run import Slice, solve, require, z, pins, source
from z3 import Bool, BitVec, And, Not, Or, If


def replay(verbose=True):
    for label, model in [("Any", "any_top"), ("CType", "ctype_subtype")]:
        c = Slice(model)
        subtype = c.dep("support_TypeManager_IsSubtype")
        # A non-core interface with the same spelling as the built-in. The
        # representative concrete leaf Int32 has no user implementation.
        core = Bool("std_core")
        implements = Bool("implements_marker")
        met_ctype = Bool("Int32_is_C_compatible")
        name = BitVec("name_tag", 8)
        kind = BitVec("kind_tag", 8)
        target = 1 if label == "Any" else 2
        match = name == target
        if label == "Any":
            require('"Any"' in c.text(610), "special name")
            top = If(
                c(608, kind, 1),
                True,
                If(c(609, kind, 2), False, Or(c(610, match, True), And(c(611, True), core, match))),
            )
            ffi_type = z.BoolVal(False)
        else:
            require('CTYPE_NAME: String = "CType"' in source(pins[model]["file"]), "special name")
            top = z.BoolVal(False)
            ffi_type = And(Not(c(616, kind, 2)), Or(c(617, match, True), And(c(618, True), core, match)))
        ffi = subtype(2061, ffi_type, met_ctype)
        fast = subtype((2062, 2063), ffi, False, False, False, True, False, top, False)
        expected = Or(implements, And(core, match, True if label == "Any" else met_ctype))
        scenario = And(name == target, kind == 2, Not(core), Not(implements), met_ctype)
        witness = solve(And(scenario, fast, Not(expected)), z.sat, label)
        if verbose:
            print(f"probe.{label} SAT {witness} fastCheck=true expected=false")


if __name__ == "__main__":
    replay()
