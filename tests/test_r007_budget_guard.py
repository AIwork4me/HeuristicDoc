"""Tests for the independent R007 offline budget-guard test entry."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.r007 import budget_guard as bg


class BudgetGuardEntryTests(unittest.TestCase):
    def test_self_test_entry_passes_and_reports_assertions(self):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "scripts.r007.budget_guard", "--self-test"],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["status"], "PASS")
        self.assertGreaterEqual(out["assertions"], 70)
        self.assertIn("no real backend", out["coverage"])

    def test_default_entry_has_no_real_backend(self):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "scripts.r007.budget_guard"],
            capture_output=True, text=True, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("only --self-test is supported", proc.stderr)

    def test_geometry_rejects_bad_inputs_and_retains_no_recognition_block(self):
        got = bg.normalize_ordered_geometry([
            {"category": "text_block", "box": [0, 0, 10, 10], "order": 1},
            {"category": "figure", "box": [20, 20, 40, 40], "order": 0,
             "needs_recognition": False, "ignored": True}], (100, 100))
        self.assertEqual([b["order"] for b in got], [0, 1])
        self.assertEqual(got[0]["category"], "figure")
        self.assertFalse(got[0]["needs_recognition"])
        self.assertTrue(got[0]["ignored"])
        with self.assertRaises(bg.GeometryError):
            bg.normalize_ordered_geometry(
                [{"category": "text_block", "box": [0, 0, 0, 1], "order": 0}], (100, 100))
        with self.assertRaises(bg.GeometryError):
            bg.normalize_ordered_geometry(
                [{"category": "unknown", "box": [0, 0, 1, 1], "order": 0}], (100, 100))
        with self.assertRaises(bg.GeometryError):
            bg.normalize_ordered_geometry(
                [{"category": "text_block", "box": [0, 0, 1, 1], "order": 0}], (100, 100),
                transform=[1, 0, 0, 1, 0, 0])
        with self.assertRaises(bg.GeometryError):
            bg.normalize_ordered_geometry(
                [{"category": "text_block", "box": [0, 0, 1, 1], "order": 0}], (100, 100),
                evidence_complete=False)

    def test_preflight_blocks_two_sources_and_unavailable_guard(self):
        a = bg.preflight_future_entry(2, True)
        self.assertTrue(a["blocked"])
        self.assertIn("insufficient_independent_sources", a["reasons"])
        self.assertEqual(a["model_calls"], 0)
        b = bg.preflight_future_entry(30, False)
        self.assertTrue(b["blocked"])
        self.assertIn("budget_guard_unavailable", b["reasons"])
        c = bg.preflight_future_entry(30, True)
        self.assertTrue(c["ready"])

    def test_offline_source_has_no_network_or_model_imports(self):
        import ast
        tree = ast.parse(Path(bg.__file__).read_text(encoding="utf-8"))
        modules = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
        forbidden = ("paddleocr", "paddlex", "requests", "urllib", "socket", "http")
        for name in modules:
            self.assertFalse(name.startswith(forbidden), name)

    def test_fake_backend_guard_rejects_real_flag(self):
        class Real:
            is_real = True
        with self.assertRaises(bg.GuardError):
            bg.ensure_offline_backend(Real())
        bg.ensure_offline_backend(bg.FakePipeline("take"))
        self.assertEqual(bg.FakePipeline("take").v4_forwards, 0)


if __name__ == "__main__":
    unittest.main()
