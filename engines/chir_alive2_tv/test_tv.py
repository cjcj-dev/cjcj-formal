"""Regression tests using the real dumps left by run.py."""
from pathlib import Path
import unittest
import z3 as z

from chir_tv import Execution, Inputs, Package, branch_checks, solve, symbols, validate
from controls import mutate

ROOT = Path(__file__).resolve().parent


class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p, cls.q = [Package(ROOT/d/'tv.chir') for d in ('pre', 'post')]
        cls.syms = dict(symbols(cls.p))

    def test_unfinished_loop_is_not_a_proof(self):
        s = self.syms['loopTrap']
        f = self.q.function(s)
        i = next(i for i in f.instructions() if i.op == 'Branch')
        i.op, i.args = 'Goto', (f.entry,)
        with self.assertRaisesRegex(ValueError, 'incomplete CFG'):
            validate(self.p, self.q, s, f)

    def test_branch_proof_is_independent_of_return(self):
        s = self.syms['order']
        f, g = self.p.function(s), mutate(self.q, s, 'unsigned_order')
        inputs = Inputs(f.signature, self.p, self.q)
        # Both functions now return x on both arms, but their decisions differ.
        for fn in (f, g):
            for i in fn.instructions():
                if i.op == 'Store':
                    i.args = (fn.params[0], i.args[1])
        a, b = Execution(self.p, f, inputs), Execution(self.q, g, inputs)
        self.assertIsNone(solve(inputs.domain, a.result != b.result))
        with self.assertRaisesRegex(ValueError, 'unmatched reachable branch'):
            branch_checks(inputs, a, b)

    def test_real_bce_fold(self):
        r = validate(self.p, self.q, self.syms['reverseBce'])
        folded = [b['visit'] for b in r['branches'] if b['op'] == 'Apply' and b.get('folded')]
        self.assertEqual(sorted(folded), [1, 2, 3])

    def test_unsupported_instruction_fails_closed(self):
        s = self.syms['incMax']
        f = self.q.function(s)
        next(i for i in f.instructions() if i.op == 'Add').op = 'Unknown'
        with self.assertRaisesRegex(ValueError, 'unsupported opcode'):
            validate(self.p, self.q, s, f)

    def test_edge_semantics(self):
        for name, args, expected in [
                ('divNeg', [-2**63], None), ('remNeg', [-2**63], 0),
                ('wrapDiv', [-128, -1], -128), ('wrapDiv', [1, 0], None),
                ('roll', [255], 0), ('shiftLeft', [1, -1], None),
                ('shiftSigned', [1, 2**32], None), ('shiftSigned', [-4, 1], -2),
                ('shiftUnsigned', [2**32-1, 1], 2**31-1),
                ('shortAnd', [1, 0], False), ('shortOr', [1, 0], True),
                ('liveTrap', [127], None), ('mulEdge', [32767, 2], None)]:
            for pkg in (self.p, self.q):
                with self.subTest(name=name, args=args, phase=pkg.phase):
                    fn = pkg.function(self.syms[name])
                    inputs = Inputs(fn.signature, self.p, self.q)
                    run = Execution(pkg, fn, inputs)
                    at = z.And(*[x == v for x, v in zip(inputs.args, args, strict=True)])
                    bad = z.Not(run.throws) if expected is None else z.Or(run.throws, run.result != expected)
                    self.assertIsNone(solve(at, z.Or(bad, run.unsafe, z.Not(run.coverage))))


if __name__ == '__main__':
    unittest.main()
