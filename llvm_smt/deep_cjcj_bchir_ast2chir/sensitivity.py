#!/usr/bin/env python3
"""Independent extraction smoke tests. Change exactly one token sequence in
memory, then demand a concrete SAT violation of the corresponding fixed VC."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
import core, machine, folding, lowering, closure
from core import Body, VM, BC, MA, LO, CL, CO, CE, IV, z
from unittest.mock import patch


class Observed(Exception):
    pass


def replay(module, model, file, fn, old, new):
    source = core.source
    b = Body(file, fn)
    original = source(file)
    fragment = "\n".join(b.lines)
    if fragment.count(old) != 1 or original.count(fragment) != 1:
        raise ValueError((fn, old))
    mutated = original.replace(fragment, fragment.replace(old, new))

    def inspect(body, name, domain, impl, spec, *_):
        if name != model:
            return
        solver = z.Solver()
        solver.set(timeout=5000)
        solver.add(*domain)
        solver.add(
            z.Or(*[x != y for x, y in zip(impl, spec)]) if isinstance(impl, (tuple, list)) else impl != spec
        )
        if check_z3(solver) != z.sat:
            raise RuntimeError("undetected change to " + model)
        raise Observed()

    try:
        # These substitutions preserve the original declaration spans.
        with patch.object(core, "source", lambda f: mutated if f == file else source(f)):
            module.prove(inspect)
    except Observed:
        print(f"{model} caught source substitution {old!r} -> {new!r}")
        return
    raise RuntimeError("missing proof " + model)


if __name__ == "__main__":
    tests = [
        (
            machine,
            "step_bool",
            VM,
            "Run",
            "MakeBool(code.Get(pc + 1) != 0))\n                pc += 2",
            "MakeBool(code.Get(pc + 1) != 0))\n                pc += 1",
        ),
        (machine, "bounds_bchir_getstring_index", BC, "GetString", "index >=", "index >"),
        (machine, "unwind_apply_exc", VM, "UnwindToHandler", "byteCodePtr - 1", "byteCodePtr - 2"),
        (machine, "wide_cell_roundtrip", BC, "Get8Bytes", "<< 32", "<< 31"),
        (folding, "fuel_dispatch", VM, "Run", "steps >= MAX_STEPS", "steps > MAX_STEPS"),
        (
            folding,
            "normalize_int16",
            IV,
            "NormalizeIntegerForKind",
            "NormalizeSignedInteger(value, 16)",
            "NormalizeSignedInteger(value, 15)",
        ),
        (
            folding,
            "fold_evaluateboolbinary_bitand",
            VM,
            "EvaluateBoolBinary",
            "left && right",
            "left || right",
        ),
        (folding, "tuple_arity", CE, "Sequence", "content.size !=", "content.size <"),
        (
            lowering,
            "short_and_trace",
            CO,
            "TransShortCircuitAnd",
            "leftValue, thenBlock, elseBlock",
            "leftValue, elseBlock, thenBlock",
        ),
        (lowering, "match_decision_chain", MA, "TranslateMatchWithSelector", "caseNum - 1", "caseNum - 2"),
        (
            lowering,
            "forin_unwind_step",
            LO,
            "DecreaseDelayExitSignal",
            "GetInt64Ty(), 1,",
            "GetInt64Ty(), 2,",
        ),
        (
            closure,
            "capture_filter_parameter",
            CL,
            "CollectCaptures",
            "> ARENA_PARAMETER",
            ">= ARENA_PARAMETER",
        ),
        (closure, "lift_parameter_order", CL, "AppendArrays", "i < first.size", "i <= first.size"),
    ]
    for args in tests:
        replay(*args)
