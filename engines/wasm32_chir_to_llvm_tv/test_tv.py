"""Regression tests against the saved IR. Requires z3py, no SDK."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import z3 as z
from abi import Inputs, Types
from chir import execute
from controls import CLOSURES
from llvm_ir import LLVM, Pointer, llvm_execution, width
from proof import obligation
from run import ROOT, replay
from wire import Package


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            for stage in ('raw', 'opt'):
                p = Path(tmp)/(stage+'.chir')
                p.write_bytes(gzip.decompress((ROOT/'artifacts'/(p.name+'.gz')).read_bytes()))
                setattr(cls, stage, Package(p))
        cls.types = Types(cls.opt)
        cls.text = gzip.decompress((ROOT/'artifacts/final.ll.gz').read_bytes()).decode()
        cls.module = LLVM(cls.text)
        cls.names = json.loads((ROOT/'report.json').read_text())['functions']

    def example(self, name):
        symbol = self.names[name]['symbol']
        f = self.opt.function(symbol)
        fn = self.module.functions[symbol]
        return f, fn, Inputs(self.types, f.signature, self.module, fn)

    def test_wasm_layout(self):
        self.assertEqual(width('IntNative'), 32)
        self.assertEqual(self.module.layout('ptr addrspace(1)').size, 4)
        for t, size, offsets in [('record.std.core:String',12,[0,4,8]),
                                 ('record.corpus:Label',20,[0,4,16]),
                                 ('record.corpus:Ticket',24,[0,8,16])]:
            layout = self.module.layout('%"'+t+'"')
            self.assertEqual((layout.size, [i for i,_ in layout.fields]), (size,offsets))
        with self.assertRaisesRegex(ValueError,'unsupported target'):
            LLVM(self.text.replace('p:32:32', 'p:64:64'))

    def test_pointer_upper_bound(self):
        _, _, inputs = self.example('byteLength')
        s = z.Solver()
        s.add(*inputs.domain)
        self.assertEqual(s.check(inputs.bases[0] == 2**32-12), z.sat)
        self.assertEqual(s.check(inputs.bases[0] == 2**32-8), z.unsat)

    def test_inactive_option_load(self):
        _, fn, inputs = self.example('optTest')
        trace = llvm_execution(self.module, fn, inputs)
        inputs.check_payload(Pointer(0,2), 16, trace, z.BoolVal(True))
        bad, _ = trace.errors[-1]
        s = z.Solver()
        s.add(*inputs.domain, bad)
        self.assertEqual(s.check(inputs.cargs[0].tag == 1), z.sat)
        self.assertEqual(s.check(inputs.cargs[0].tag == 0), z.unsat)

    def test_raw_closure_capture(self):
        for name in CLOSURES:
            f, fn, inputs = self.example(name)
            raw = self.raw.function(f.name)
            self.assertIn('Lambda', [i.op for i in raw.instructions()])
            a = execute(self.raw, raw, inputs.cargs)
            b = llvm_execution(self.module, fn, inputs)
            self.assertEqual(z.Solver().check(a.ends[0].value != b.ends[0].value), z.unsat)

    def test_exception_cleanup(self):
        f, fn, inputs = self.example('tryQuot')
        for trace in (execute(self.opt, f, inputs.cargs), llvm_execution(self.module, fn, inputs)):
            s = z.Solver()
            s.add(inputs.cargs[1] == 0)
            correct = z.Or(*(z.And(e.pc, e.value == 12) for e in trace.ends if e.kind == 'return'))
            self.assertEqual(s.check(z.Not(correct)), z.unsat)

    def test_unsupported_operation(self):
        _, (ret, args, body), inputs = self.example('wordSum')
        with self.assertRaises(ValueError):
            llvm_execution(self.module, (ret, args, body.replace('add i32', 'unknown i32')), inputs)

    def test_cutoff_is_a_failure(self):
        f, fn, inputs = self.example('steps')
        a = execute(self.opt, f, inputs.cargs)
        with patch('llvm_ir.LIMIT', 1):
            b = llvm_execution(self.module, fn, inputs)
        self.assertTrue(any('cutoff' in why for _,why in b.errors))
        s = z.Solver()
        query = obligation(inputs, a, b, 'Int32', 'cutoff', False)
        s.add(z.parse_smt2_string(query))
        self.assertEqual(s.check(), z.sat)

    def test_replay_rejects_bad_manifest(self):
        for field in ('expected','sha256'):
            report = json.loads((ROOT/'report.json').read_text())
            report['queries']['smt2/llvm/steps.smt2'][field] = 'sat'
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                replay(ROOT, report, self.names)
        report['queries'].pop('smt2/llvm/steps.smt2')
        with self.assertRaisesRegex(ValueError, 'inventory'):
            replay(ROOT, report, self.names)


if __name__ == '__main__':
    unittest.main()
