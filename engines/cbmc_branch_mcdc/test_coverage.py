"""Run with python3 -B -m unittest test_coverage."""
import json
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from run_cbmc_branch_coverage import HERE, aggregate, gate, parse_cbmc, score
from suite import DEFAULT, matrix


class CoverageTests(unittest.TestCase):
    def test_gate_uses_exact_ratio(self):
        row = score(2, 3)
        self.assertTrue(gate(row, Fraction(200, 3)))
        self.assertFalse(gate(row, Fraction('66.666666666666666667')))
        self.assertFalse(gate(score(0, 0), Fraction(0)))

    def test_goals(self):
        examples = [('entry point', 'satisfied'), ('block 1 branch true', 'satisfied'),
                    ('block 1 branch false', 'failed')]
        goals = [dict(description=d, status=s, sourceLocation=dict(file='/src/a.c', line='4'),
                      goal=f'main.coverage.{i}') for i, (d, s) in enumerate(examples)]
        block = dict(goals=goals, goalsCovered=2, totalGoals=3)
        roots = {'stdx': Path('/src')}
        branch = parse_cbmc(json.dumps([block]), 'branch', roots)
        self.assertEqual(branch['files'], {'stdx/a.c': [1, 2]})
        goals[0]['description'] = "decision/condition 'x != 0' true"
        mcdc = parse_cbmc(json.dumps([block]), 'mcdc', roots)
        self.assertEqual(mcdc['files'], {'stdx/a.c': [2, 3]})
        for invalid in ([], [dict(block, totalGoals=0)], [dict(block, goalsCovered=1)]):
            with self.assertRaises(ValueError):
                parse_cbmc(json.dumps(invalid), 'branch', roots)

    def test_artifacts(self):
        for name in ('branch_coverage.json', 'cbmc_coverage.json'):
            data = json.loads((HERE / name).read_text())
            self.assertEqual(len(data['harnesses']), 46)
            self.assertEqual(len(data['runs']), 49)
            self.assertTrue(gate(data, Fraction(data['gate']['min_branch_pct'])))
            for key, row in aggregate(data['runs'], 'files').items():
                self.assertEqual(data[key], row)
            if 'baseline' in data:
                for r in data['runs']:
                    for f, row in r['files'].items():
                        base = r['baseline'][f]
                        self.assertEqual(base['total_branches'], row['total_branches'])
                        self.assertGreaterEqual(row['covered_branches'], base['covered_branches'])
            else:
                for r in data['runs']:
                    self.assertEqual({j['criterion'] for j in r['jobs'] if 'files' in j}, {'branch', 'mcdc'})

    def test_matrix_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builds = list(matrix(DEFAULT, root, root, root))
        sources = set((DEFAULT / 'cbmc').glob('*/harness_*.c'))
        self.assertEqual(len(sources), 46)
        self.assertEqual(len(builds), 49)
        self.assertEqual({b.source for b in builds}, sources)
