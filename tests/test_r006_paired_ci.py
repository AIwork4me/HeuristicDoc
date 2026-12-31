"""Synthetic tests for evaluator-only paired source bootstrap."""
import unittest
from scripts.r006 import paired_ci


class PairCI(unittest.TestCase):
    def rows(self):
        return [
            {'source': 's1', 'table': 't1', 'cell': 'c1', 'a': 'C', 'b': 'C', 'critical': True,
             'exact_a': True, 'exact_b': True, 'changed': False, 'abstain': True, 'same_bytes': True},
            {'source': 's1', 'table': 't1', 'cell': 'c2', 'a': 'W', 'b': 'W', 'critical': False,
             'exact_a': True, 'exact_b': True, 'changed': False, 'abstain': True, 'same_bytes': True},
            {'source': 's2', 'table': 't2', 'cell': 'c1', 'a': 'C', 'b': 'W', 'critical': True,
             'exact_a': False, 'exact_b': False, 'changed': True, 'abstain': False, 'same_bytes': False},
        ]

    def test_identical_pairs_have_zero_delta_and_regression(self):
        rows = [dict(r, b=r['a']) for r in self.rows()]
        for r in rows:
            r['exact_a'] = r['exact_b'] = False
            r['changed'] = False; r['same_bytes'] = True; r['abstain'] = True
        out = paired_ci.bootstrap(rows, resamples=200, seed=20261231)
        self.assertEqual(out['point']['delta_pp'], 0.0)
        self.assertEqual(out['point']['regression_rate'], 0.0)
        self.assertEqual(out['bootstrap']['regression_rate_ci95'], [0.0, 0.0])
        self.assertEqual(out['bootstrap']['delta_pp_invalid_samples'], 0)
        self.assertIsNotNone(out['source_upper_bound_95'])

    def test_harm_and_validity(self):
        out = paired_ci.bootstrap(self.rows(), resamples=200, seed=20261231)
        self.assertEqual(out['point']['n'], 3)
        self.assertEqual(out['point']['harm'], 1)   # C->W on s2
        self.assertEqual(out['independent_sources'], 2)
        self.assertIsNotNone(out['bootstrap']['regression_rate_ci95'][0])


if __name__ == '__main__':
    unittest.main()
