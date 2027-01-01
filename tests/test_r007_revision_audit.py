"""Unit checks for the R007 post-review offline revision audit helpers."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.r007 import revision_audit as ra


class RevisionAuditHelperTests(unittest.TestCase):
    def test_refusal_category_uses_first_sealed_gate(self):
        self.assertEqual(ra.classify_refusal("too_few_text_lines", ["too_few_text_lines"], []),
                         "candidate_not_generated")
        self.assertEqual(ra.classify_refusal("no_safe_blocks", ["no_safe_blocks"], []),
                         "candidate_not_generated")
        self.assertEqual(ra.classify_refusal("invalid_geometry", ["invalid_geometry"], []),
                         "geometry_reject")
        self.assertEqual(ra.classify_refusal("vertical_rule_table", ["vertical_rule_table"], []),
                         "risk_reject")
        self.assertEqual(ra.classify_refusal(None, [], []), "unknown")
        self.assertEqual(ra.classify_refusal("clean_single_column_body", [], [{"order": 0}]),
                         "unknown")

    def test_aggregate_prediction_recomputes_counts_without_per_page(self):
        truth = [
            {"id": "p0", "source": "s0", "expected_take": True,
             "objects": [{"category_type": "text_block", "ignore": False,
                          "box": [0, 0, 10, 10]}]},
            {"id": "n0", "source": "s1", "expected_take": False, "kind": "double_column",
             "objects": [{"category_type": "text_block", "ignore": False,
                          "box": [0, 0, 10, 10]}]},
        ]
        pred = [
            {"id": "p0", "take": True, "blocks": [
                {"category": "text_block", "order": 0,
                 "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]]}], "reason": "clean"},
            {"id": "n0", "take": False, "blocks": [], "reason": "column_gutter"},
        ]
        got = ra.aggregate_prediction(truth, pred)
        self.assertEqual(got["pages"], 2)
        self.assertEqual(got["positive_strict_correct"], 1)
        self.assertEqual(got["negative_correct_reject"], 1)
        self.assertNotIn("per_page", got)

    def test_holdout_is_sources_015_to_019_only(self):
        truth = [{"id": "a", "source": "dev-pos-014"}, {"id": "b", "source": "dev-pos-015"},
                 {"id": "c", "source": "dev-neg-019"}, {"id": "d", "source": "S-pos-000"}]
        self.assertEqual([r["id"] for r in ra._holdout(truth)], ["b", "c"])

    def test_generator_audit_flags_source_salted_template_hashes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "scripts/r007").mkdir(parents=True)
            (root / "scripts/r007/synthetic.py").write_text(
                "W, H = 1200, 1700\n"
                "NEGATIVES = ('double_column', 'ruled_table')\n"
                "def render_positive(style, rng):\n    return None\n"
                "def make_negative(kind, style, rng):\n    return None\n"
                "def template_signature(kind, source, style):\n"
                "    payload = {'source_family': 'family:' + kind + ':' + source}\n"
                "    return payload\n", encoding="utf-8")
            def row(source, kind, template, content, style, expected):
                return {"source": source, "kind": kind, "template_sha256": template,
                        "content_sha256": content, "style": style, "expected_take": expected}
            style = {"font": "msyh.ttc", "font_size": 24, "line_gap": 1.45,
                     "paragraph_gap": 2.1, "indent_em": 1.0, "paragraphs": 4,
                     "margin_left": 120, "margin_right": 120}
            dev = [row("dev-pos-000", "positive", "t0", "c0", style, True),
                   row("dev-neg-000", "double_column", "t1", "c1", style, False)]
            s = [row("S-pos-000", "positive", "t2", "c2", style, True),
                 row("S-neg-000", "ruled_table", "t3", "c3", style, False)]
            got = ra.generator_audit(root, dev, s)
            self.assertFalse(got["independent_source_requirement_met"])
            self.assertTrue(got["template_signature_source_salted"])
            self.assertEqual(got["source_overlap"], 0)
            self.assertEqual(got["template_hash_overlap"], 0)
            self.assertTrue(got["fixed_canvas_1200x1700"])
            self.assertEqual(got["fonts"], {"msyh.ttc": 4})
            self.assertTrue(got["one_positive_renderer"])

    def test_file_times_labels_utc(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.json"
            p.write_text("{}", encoding="utf-8")
            got = ra.file_times(p)
            self.assertTrue(got["mtime_utc"].endswith("+00:00"))
            self.assertTrue(got["ctime_utc"].endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
