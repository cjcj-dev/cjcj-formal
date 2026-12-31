"""Fast, standalone tests. Run with python3 -B -m unittest in this folder."""
import unittest

from branch_mutator import discover, SWAP


class ScannerTests(unittest.TestCase):
    def test_all_operator_directions(self):
        for op, flipped in SWAP.items():
            with self.subTest(op=op):
                text = f'if (check(a {op} b)) {{ go() }}'
                edits = {e.kind: e.apply(text) for e in discover(text)}
                self.assertEqual(edits[op], f'if (check(a {flipped} b)) {{ go() }}')
                self.assertEqual(edits['negate'], f'if (!(check(a {op} b))) {{ go() }}')
                for constant in ['true', 'false']:
                    self.assertEqual(edits['force '+constant], 'if ('+constant+') { go() }')

    def test_skip_opaque_tokens(self):
        text = '''// if (a <= b) {}
/* outer /* if (x) { return } */ still if (x) {} */
let text = """if (a || b) {}"""
let raw = ##"if (f()) { return }"##
if (foo(")") &&
    (x > 0 /* && */ || flag)) { return false }
'''
        edits = list(discover(text))
        self.assertEqual([e.kind for e in edits],
                         ['negate', 'force true', 'force false', 'remove guard', '&&', '>', '||'])
        self.assertTrue(all(e.line == 5 for e in edits))
        self.assertEqual(edits[-2].describe(text)['edit_line'], 6)
        self.assertEqual(edits[3].apply(text), text[:text.index('if (foo')]+'\n')

    def test_generic_calls_and_shifts(self):
        edits = list(discover('if (ok<Array<Int64>>(value) && (a >> 2) <= 8) { x() }'))
        self.assertEqual([e.kind for e in edits if e.kind in SWAP], ['&&', '<='])

    def test_bindings_and_else_arms(self):
        text = '''if (let Some(a) <- value && a > 1) { consume(a) }
if (flag) { return } else if (other) { return }
if (x) { doWork(); return }
'''
        edits = list(discover(text))
        self.assertEqual(len(edits), 9)
        self.assertFalse(any(e.kind == 'remove guard' for e in edits))

    def test_same_line_different_spans(self):
        text = 'if (a == b) { return }; if (b == c) { return }'
        eq = [e for e in discover(text) if e.kind == '==']
        self.assertEqual(len(eq), 2)
        self.assertNotEqual(eq[0].column, eq[1].column)
        self.assertEqual(eq[1].apply(text), 'if (a == b) { return }; if (b != c) { return }')

    def test_invalid_source_fails_closed(self):
        for text in ['if (x) {', '/* open', 'if ("x) {}', 'if (x] {}']:
            with self.assertRaises(ValueError):
                list(discover(text))


if __name__ == '__main__':
    unittest.main()
