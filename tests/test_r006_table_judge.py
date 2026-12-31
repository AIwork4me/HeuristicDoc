"""Synthetic tests for the R006 evaluator-only table judge (no real data or GT)."""
import unittest

from scripts.r006 import table_judge as tj

HTML = ("<table><thead><tr><th>H1</th><th colspan=\"2\">H2</th></tr></thead>"
        "<tbody><tr><td rowspan=\"2\">A</td><td>B</td><td>C</td></tr>"
        "<tr><td>D</td><td>E</td></tr></tbody></table>")


class TableJudgeTests(unittest.TestCase):
    def test_parse_spans_and_headers(self):
        grid = tj.parse_table_html(HTML)
        self.assertEqual((grid['n_rows'], grid['n_cols']), (3, 3))
        self.assertEqual(sorted(grid['anchors']),
                         [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2), (2, 1), (2, 2)])
        self.assertEqual(grid['anchors'][(1, 0)]['rowspan'], 2)
        self.assertTrue(grid['anchors'][(0, 1)]['colspan'] == 2)
        self.assertTrue(grid['anchors'][(0, 0)]['header_flag'])
        self.assertTrue(grid['header_evidence'])
        self.assertNotIn((2, 0), grid['anchors'])

    def test_compare_exact_wrong_missing_extra(self):
        gt = tj.parse_table_html(HTML)
        pred = tj.parse_table_html(HTML)
        cmp = tj.compare_grid(gt, pred)
        self.assertTrue(cmp['exact'])
        self.assertTrue(all(v == 'C' for v in cmp['states'].values()))
        self.assertTrue(all(v == 'C' for v in cmp['binding'].values()))
        self.assertEqual(cmp['extra_anchors'], 0)
        bad = HTML.replace('>B<', '>B2<')
        cmp = tj.compare_grid(gt, tj.parse_table_html(bad))
        self.assertFalse(cmp['exact'])
        self.assertEqual(cmp['states'][(1, 1)], 'W')
        missing = HTML.replace('<td>D</td>', '')
        cmp = tj.compare_grid(gt, tj.parse_table_html(missing))
        self.assertFalse(cmp['exact'])
        self.assertEqual(cmp['states'][(2, 1)], 'W')
        self.assertEqual(cmp['states'][(2, 2)], 'U')
        extra = HTML.replace('</tbody>', '<tr><td>X</td></tr></tbody>')
        cmp = tj.compare_grid(gt, tj.parse_table_html(extra))
        self.assertGreater(cmp['extra_anchors'], 0)
        self.assertFalse(cmp['exact'])

    def test_missing_prediction_header_marks_binding_insufficient(self):
        gt = tj.parse_table_html(HTML)
        no_headers = (HTML.replace('<thead>', '').replace('</thead>', '')
                      .replace('<th>H1</th>', '<td>H1</td>').replace('<th colspan=\"2\">H2</th>', '<td colspan=\"2\">H2</td>'))
        pred = tj.parse_table_html(no_headers)
        self.assertFalse(pred['header_evidence'])
        cmp = tj.compare_grid(gt, pred)
        self.assertTrue(cmp['exact'])
        self.assertEqual(cmp['evaluable_binding'], 0)
        self.assertTrue(all(v == 'I' for v in cmp['binding'].values()))

    def test_poly_iou_and_exact_matching(self):
        a = [(0, 0), (10, 0), (10, 10), (0, 10)]
        b = [(5, 0), (15, 0), (15, 10), (5, 10)]
        self.assertAlmostEqual(tj.poly_iou(a, b), 50.0 / 150.0)
        gt = [a, [(100, 0), (110, 0), (110, 10), (100, 10)]]
        pred = [b, [(100, 0), (110, 0), (110, 10), (100, 10)], [(200, 0), (210, 0), (210, 10), (200, 10)]]
        matches, ug, up = tj.match_tables(gt, pred, threshold=0.3)
        self.assertEqual([(i, j) for i, j, _ in matches], [(0, 0), (1, 1)])
        self.assertEqual((ug, up), (set(), {2}))

    def test_critical_text(self):
        self.assertTrue(tj.critical_text('1,234.50'))
        self.assertTrue(tj.critical_text('$5'))
        self.assertTrue(tj.critical_text('50%'))
        self.assertFalse(tj.critical_text('plain'))


if __name__ == '__main__':
    unittest.main()
