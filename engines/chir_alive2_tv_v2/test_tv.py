"""Small fail-closed regression checks. Run after generating a live suite."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import z3
import chir
from abi import Inputs, Types
from llvm_ir import LLVM, llvm_execution
from proof import obligation
from wire import Package

ROOT = Path(__file__).resolve().parent


class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.report = json.loads((ROOT/'report.json').read_text())
        for name, digest in cls.report['dumps'].items():
            data = gzip.decompress((ROOT/'artifacts'/(name+'.gz')).read_bytes())
            if hashlib.sha256(data).hexdigest() != digest:
                raise AssertionError(name)
            (Path(cls.temp.name)/name).write_bytes(data)
        cls.pkg = Package(Path(cls.temp.name)/'opt.chir')
        cls.types = Types(cls.pkg)
        cls.module = LLVM((Path(cls.temp.name)/'final.ll').read_text())

    def setup_case(self, name):
        symbol = self.report['functions'][name]['symbol']
        self.fn = self.pkg.function(symbol)
        self.ll = self.module.functions[symbol]
        self.inputs = Inputs(self.types, self.fn.signature, self.module, self.ll)

    def check_sat(self, a, b):
        data = obligation(self.inputs, a, b, self.fn.signature[-1], 'regression', False)
        self.assertEqual(subprocess.check_output(['z3','-in'], input=data, text=True).strip(), 'sat')

    def test_feasible_cutoff_on_both_sides(self):
        self.setup_case('steps')
        with patch.object(chir, 'LIMIT', 2):
            short = chir.execute(self.pkg, self.fn, self.inputs.cargs)
        self.assertTrue(any(reason.endswith('cutoff') for _, reason in short.errors))
        self.check_sat(short, short)

    def test_exception_class(self):
        self.setup_case('checkedQuot')
        orig = chir.execute(self.pkg, self.fn, self.inputs.cargs)
        ret, args, body = self.ll
        mutant = (ret, args, body.replace('CreateOverflowException', 'CreateArithmeticException'))
        self.check_sat(orig, llvm_execution(self.module, mutant, self.inputs))

    def test_finally_during_unwind(self):
        self.setup_case('tryQuot')
        for trace in [chir.execute(self.pkg, self.fn, self.inputs.cargs),
                      llvm_execution(self.module, self.ll, self.inputs)]:
            solver = z3.Solver()
            solver.add(self.inputs.cargs[1] == 0)
            # Catch sets 5 and cleanup adds 7.
            solver.add(z3.Not(z3.Or(*[z3.And(e.pc, e.value == 12)
                                       for e in trace.ends if e.kind == 'return'])))
            self.assertEqual(solver.check(), z3.unsat)

    def test_unsupported_instruction(self):
        self.setup_case('cellRead')
        ret, args, body = self.ll
        with self.assertRaises(ValueError):
            llvm_execution(self.module, (ret, args, body.replace('add i64', 'mystery i64')), self.inputs)

    def test_offline_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            for name in ['run.py','report.json','controls.py','corpus.cj']:
                shutil.copy(ROOT/name, tmp/name)
            shutil.copytree(ROOT/'smt2', tmp/'smt2')
            query = tmp/'smt2/chir/steps.smt2'
            for action, error in [(lambda: query.write_text('(check-sat)\\n'), 'digest mismatch'),
                                  (query.unlink, 'inventory')]:
                action()
                p = subprocess.run(['python3','-S',str(tmp/'run.py'),'--offline'],
                                   text=True, capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(error, p.stderr)


if __name__ == '__main__':
    unittest.main()
