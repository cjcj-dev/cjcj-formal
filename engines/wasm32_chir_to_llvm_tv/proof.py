"""Build self-contained counterexample queries from independent executions."""
import re
import z3 as z
from llvm_ir import require, width


def obligation(inputs, src, dst, result, description, control):
    s = z.Solver()
    s.add(*inputs.domain)

    def encode(name, trace):
        # Class 0 = normal, 1 = ArithmeticException, 2 = OverflowException.
        classes = {'return':0, 'Arithmetic':1, 'Overflow':2}
        kind = z.BitVec(name+'.class', 2)
        value = z.BitVec(name+'.value', width(result))
        unsafe = z.Bool(name+'.invalid')
        # Define outputs even on incomplete paths. No constraint is allowed to
        # prune a witness to an unsafe source, a poison operation or a cutoff.
        tag, bits = z.BitVecVal(3, 2), z.BitVecVal(0, value.size())
        for e in trace.ends:
            tag = z.If(e.pc, z.BitVecVal(classes[e.kind], 2), tag)
            if e.kind == 'return':
                require(e.value.size() == value.size(), (description, e.value))
                bits = z.If(e.pc, e.value, bits)
        s.add(kind == tag, value == bits)
        s.add(unsafe == z.Or(kind == 3, *[p for p, _ in trace.errors]))
        return kind, value, unsafe

    a, x, bad_a = encode('src', src)
    b, y, bad_b = encode('dst', dst)
    s.add(z.Or(bad_a, bad_b, a != b, z.And(a == 0, b == 0, x != y)))
    if control:
        # A control must have a completed, safe reference execution. A cutoff
        # or missing target exit is not a mutation witness. LLVM poison is.
        s.add(z.Not(bad_a), b != 3)
        s.add(*inputs.witness())
    text = ('; Wasm translation wasm32-js ' + description + '\n'
            '; class 0 return, 1 arithmetic, 2 overflow, 3 incomplete\n'
            '(set-logic QF_UFBV)\n' + s.to_smt2())
    # Older Z3 printers expose internal nonzero-divisor operator names.
    text = re.sub(r"\b(bv[su](?:div|rem))_i\b", r"\1", text)
    return text + ('(get-model)\n' if control else '')
