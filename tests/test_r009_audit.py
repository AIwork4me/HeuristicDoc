"""Offline tests for the R009-REVISE-01 audit layer."""
from __future__ import annotations

import ast
import builtins
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.r009.audit import synthetic, validators
from scripts.r009 import report as old_report

ROOT = Path(__file__).resolve().parents[1]
POLICY, QUALITY = synthetic.load_frozen_modules()


def _fixture():
    manifest = [
        {"slot": "s1", "page": "p1", "source": "src"},
        {"slot": "s2", "page": "p1", "source": "src"},
    ]
    refs = [
        {**manifest[0], "gt": "a\nb"},
        {**manifest[1], "gt": "a b"},
    ]
    arms = {
        name: [{**manifest[0], "state": "accept", "producer": name, "text": "a\nb"},
               {**manifest[1], "state": "accept", "producer": name, "text": "a b"}]
        for name in ("T", "M", "RM")
    }
    arms["R"] = [{**r, "state": "abstain", "producer": None, "text": None}
                 for r in manifest]
    return manifest, refs, arms


class CounterexampleTests(unittest.TestCase):
    def test_ideal_line_recognition_can_still_fail_assembly(self):
        rows = synthetic.minimal_counterexamples(POLICY, QUALITY)
        self.assertFalse(rows[0]["final_exact"])
        self.assertFalse(rows[1]["final_exact"])
        self.assertFalse(rows[2]["final_exact"])

    def test_chinese_line_boundary_drops_newline(self):
        r = synthetic.minimal_counterexamples(POLICY, QUALITY)[0]
        self.assertEqual(r["joined"], "工业设备")
        self.assertEqual(r["decision"], "accept")
        self.assertFalse(r["critical_exact"])

    def test_english_line_boundary_replaces_newline_with_space(self):
        r = synthetic.minimal_counterexamples(POLICY, QUALITY)[1]
        self.assertEqual(r["joined"], "AMD ROCm")
        self.assertFalse(r["join_exact"])
        self.assertFalse(r["final_exact"])

    def test_digit_across_lines_inserts_space(self):
        r = synthetic.minimal_counterexamples(POLICY, QUALITY)[2]
        self.assertEqual(r["joined"], "A1 23")
        self.assertFalse(r["final_exact"])
        self.assertTrue(r["critical_exact"])  # critical ignores spaces

    def test_newline_and_space_differences_are_distinct(self):
        rows = synthetic.minimal_counterexamples(POLICY, QUALITY)
        self.assertTrue(rows[0]["gt_has_newline"])
        self.assertTrue(rows[1]["gt_has_newline"])
        self.assertTrue(rows[3]["final_exact"])  # spaces can match a no-newline GT
        self.assertTrue(rows[4]["final_exact"])

    def test_critical_projection_keeps_numbers_and_newlines(self):
        self.assertEqual(QUALITY.critical("净重 3.0 kg\n温度 25 ℃"),
                         "3.0\n25℃")
        self.assertEqual(QUALITY.critical("A1 23"), "123")
        self.assertNotEqual(QUALITY.critical("A1 23"), QUALITY.critical("A1\n24"))


class JudgeContractTests(unittest.TestCase):
    def test_duplicate_slot_rejected(self):
        manifest, refs, arms = _fixture()
        with self.assertRaises(ValueError):
            QUALITY.score(manifest + [manifest[0]], refs + [refs[0]], arms)

    def test_missing_slot_rejected(self):
        manifest, refs, arms = _fixture()
        with self.assertRaises(ValueError):
            QUALITY.score(manifest, refs, {**arms, "RM": arms["RM"][:1]})

    def test_nonempty_takeover_vs_no_takeover_conflict(self):
        with self.assertRaises(validators.AuditInvariantError):
            validators.check_nonempty_vs_no_takeover("NO_TAKEOVER", 167, 319)
        with self.assertRaises(validators.AuditInvariantError):
            validators.report_has_contradiction(
                "# R009 x\n\n状态 PARTIAL\n\nHL A_q=0；决策 NO_TAKEOVER", decision="NO_TAKEOVER",
                a_q=167, status="PARTIAL")

    def test_same_accept_set_with_different_text(self):
        accepted = {
            "M": {"s1": "a\nb"},
            "RM": {"s1": "a\nb"},
            "RM_open": {"s1": "a\nc"},
        }
        with self.assertRaises(validators.AuditInvariantError):
            validators.check_accept_text_identity("RM", "RM_open", accepted)

    def test_rm_open_illegal_text_change_rejected(self):
        accepted = {"RM": {"s1": "a\nb"}, "RM_open": {"s1": "a b"}}
        with self.assertRaises(validators.AuditInvariantError):
            validators.check_accept_text_identity("RM", "RM_open", accepted)
        self.assertEqual(
            validators.check_accept_text_identity(
                "RM", "RM_open", {"RM": {"s1": "x"}, "RM_open": {"s1": "x"}}), [])

    def test_four_arm_slot_inconsistency(self):
        manifest, refs, arms = _fixture()
        broken = {**arms, "R": arms["R"] + [arms["R"][0]]}
        with self.assertRaises(ValueError):
            QUALITY.score(manifest, refs, broken)

    def test_fixed_denominator_paired_conservation(self):
        counts = dict(t_correct=403, lost=33, fixed=6, recovered_failure=0,
                      final_correct=376)
        self.assertTrue(validators.paired_conservation(counts))
        bad = dict(counts, final_correct=377)
        with self.assertRaises(validators.AuditInvariantError):
            validators.paired_conservation(bad)

    def test_critical_lost_and_lost_intersection(self):
        out = validators.critical_accounting(dict(
            t_correct=403, t_critical_correct=582, lost=33, critical_lost=23,
            lost_and_critical_lost=13, lost_with_critical_change=13))
        self.assertEqual(out["intersection"], 13)
        self.assertAlmostEqual(out["lost_rate_independent"], 33 / 403)
        self.assertAlmostEqual(out["critical_lost_rate_independent"], 23 / 582)
        self.assertNotEqual(out["lost_rate_independent"],
                            out["critical_lost_rate_independent"])

    def test_missing_baseline_cer_never_passes(self):
        gate = validators.baseline_cer_gate(None, 0.1)
        self.assertFalse(gate["passed"])
        self.assertIsNone(gate["delta"])

    def test_failed_budget_is_not_refunded(self):
        result = validators.budget_remaining(100, used=46, failed=40, requested=55)
        self.assertEqual(result["remaining"], -1)
        self.assertFalse(result["allowed"])
        self.assertEqual(result["used"], 46)


class EvidenceBoundaryTests(unittest.TestCase):
    def test_unbound_reference_not_in_correct_numerator(self):
        out = validators.unbound_accepts(
            [], accepted_slots={"a", "b", "c"}, q_slots={"a"})
        self.assertEqual(out["A"], 3)
        self.assertEqual(out["A_q"], 1)
        self.assertEqual(out["unbound"], 2)

    def test_missing_history_time_does_not_fabricate_net_saving(self):
        out = validators.net_saving(1000.0, {
            "cpu_screening": None, "candidate_cutting": None,
            "rm_recognition": 200.0, "assembly_validation": None,
            "fallback_switching": None,
        })
        self.assertIsNone(out["net_saving_ms"])
        self.assertIn("cpu_screening", out["missing"])
        self.assertEqual(validators.partial_model_net_upper_bound(1000.0, 1200.0), -200.0)

    def test_missing_native_assembly_evidence_not_replay_pass(self):
        result = validators.replay_status(
            page_total=1651, byte_identical=1646, missing_original_result=5,
            missing_p0=5, can_reassemble_missing=False, credentials_verified=False)
        self.assertEqual(result["status"], "NOT_VERIFIED")
        result2 = validators.replay_status(
            page_total=1651, byte_identical=1646, missing_original_result=5,
            missing_p0=5, can_reassemble_missing=True, credentials_verified=True)
        self.assertEqual(result2["status"], "VERIFIED")

    def test_audit_package_does_not_import_model_or_scorer(self):
        forbidden_roots = ("onnxruntime", "paddle", "paddleocr", "paddlex",
                           "scripts.r009.recog", "scripts.r009.rec_dml",
                           "scripts.r009.predict", "scripts.r009.synthetic_eval")
        for path in (ROOT / "scripts/r009/audit").glob("*.py"):
            tree = ast.parse(path.read_text("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    self.assertFalse(
                        any(name == root or name.startswith(root + ".")
                            for root in forbidden_roots),
                        f"{path.name} imports forbidden {name}")


class OfflineExecutionTests(unittest.TestCase):
    def test_importing_and_running_audit_does_not_load_inference(self):
        code = "\n".join([
            "import builtins",
            "real_import = builtins.__import__",
            "forbidden = ('onnxruntime','paddle','paddleocr','paddlex',",
            "             'scripts.r009.recog','scripts.r009.rec_dml',",
            "             'scripts.r009.predict','scripts.r009.synthetic_eval')",
            "def guarded(name, *a, **k):",
            "    if any(name == f or name.startswith(f + '.') for f in forbidden):",
            "        raise AssertionError('forbidden import: ' + name)",
            "    return real_import(name, *a, **k)",
            "builtins.__import__ = guarded",
            "from scripts.r009.audit import synthetic, validators",
            "p, q = synthetic.load_frozen_modules()",
            "r = synthetic.minimal_counterexamples(p, q)",
            "assert r[0]['decision'] == 'accept'",
            "print('OFFLINE_OK')",
        ])
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OFFLINE_OK", proc.stdout)

    def test_audit_does_not_touch_real_ledger_or_model_bytes(self):
        # Packaging guard: the audit code cannot name the private state/model roots.
        for path in (ROOT / "scripts/r009/audit").glob("*.py"):
            text = path.read_text("utf-8")
            self.assertNotIn("onnxruntime", text.split('"""')[0])
            self.assertNotIn("session.run(", text)
            self.assertNotIn("inference.onnx", text)

    def test_conflict_validator_rejects_stale_negative(self):
        body = "# R009 x\n\n状态 PARTIAL\n\nHL A_q=167；决策 QUALITY_HOLD"
        self.assertTrue(validators.report_has_contradiction(
            body, decision="QUALITY_HOLD", a_q=167, status="PARTIAL"))
        with self.assertRaises(validators.AuditInvariantError):
            validators.report_has_contradiction(
                body + "\n无可靠非空 RM 接管 | HL A_q=0", decision="QUALITY_HOLD",
                a_q=167, status="PARTIAL")

    def test_old_report_generator_never_emits_aq_zero_for_positive_aq(self):
        self.assertNotIn("HL A_q=0", old_report.no_takeover_row(167, "QUALITY_HOLD"))
        self.assertIn("HL A_q=0", old_report.no_takeover_row(0, "NO_TAKEOVER"))
        generated = old_report.no_takeover_row(167, "QUALITY_HOLD")
        self.assertIn("167", generated)

    def test_rm_open_subset_invariant(self):
        self.assertTrue(validators.check_rm_open_subset({"a"}, {"a", "b"})["strict_subset"])
        with self.assertRaises(validators.AuditInvariantError):
            validators.check_rm_open_subset({"a", "b"}, {"a"})

    def test_missing_rm_recognition_cost_is_null(self):
        out = validators.net_saving(5000.0, {
            "cpu_screening": 10.0, "candidate_cutting": 20.0,
            "rm_recognition": None, "assembly_validation": 5.0,
            "fallback_switching": 1.0,
        })
        self.assertIsNone(out["net_saving_ms"])
        self.assertIn("rm_recognition", out["missing"])


if __name__ == "__main__":
    unittest.main()
