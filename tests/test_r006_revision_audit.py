"""Unit checks for the R006 post-review offline audit helpers."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.r006 import revision_audit as ra


class RevisionAuditHelpers(unittest.TestCase):
    def test_raw_tree_digest_and_directory_equality(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a, b = root / "a", root / "b"
            a.mkdir(); b.mkdir()
            (a / "x.md").write_bytes(b"alpha\n")
            (a / "y.md").write_bytes(b"beta\n")
            (b / "x.md").write_bytes(b"alpha\n")
            (b / "y.md").write_bytes(b"beta\n")
            one = ra.raw_tree_digest(a)
            two = ra.raw_tree_digest(b)
            self.assertEqual(one, two)
            self.assertEqual(one["files"], 2)
            self.assertEqual(one["total_bytes"], 11)
            result = ra.compare_directories(a, b)
            self.assertTrue(result["same_names"])
            self.assertEqual(result["equal_files"], 2)
            self.assertEqual(result["different_files"], 0)

    def test_frame_parts_and_utf8_loss(self):
        marker = "HD_R006_RESPONSE_0123456789abcdef"
        content = b"ab\xffcd"
        stdout = marker.encode() + b"\r\n\r\n" + content + b"\r\n" * 3
        parts = ra.frame_parts(stdout, marker)
        self.assertTrue(parts["ok"])
        self.assertEqual(parts["raw_content"], content)
        self.assertEqual(parts["content"], content)
        u = ra.utf8_facts(content)
        self.assertFalse(u["strict_utf8"])
        self.assertEqual(u["replacement_units_python_replace"], 1)
        self.assertEqual(u["native_efbfbd_bytes"], 0)
        valid_replacement = b"a\xef\xbf\xbdb"
        self.assertEqual(ra.utf8_facts(valid_replacement)["native_efbfbd_bytes"], 1)
        self.assertTrue(ra.utf8_facts(valid_replacement)["strict_utf8"])

    def test_vram_segment_recomputes_peak_from_raw_samples(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            samples = [
                json.dumps({"phase": "idle", "dedicated_bytes": 100}),
                json.dumps({"phase": "active", "dedicated_bytes": 500}),
                json.dumps({"phase": "active", "dedicated_bytes": 900}),
            ]
            raw = ("\n".join(samples) + "\n").encode()
            (root / "samples.jsonl").write_bytes(raw)
            summary = {
                "adapter": "test", "dxgi_index": 0, "scope": "adapter_dedicated_sampled",
                "interval_ms": 100, "active_samples": 2, "idle_samples": 1,
                "peak_dedicated_bytes": 900, "peak_delta_bytes": 800,
                "idle_median_bytes": 100, "median_interval_ms": 100.0, "max_gap_ms": 110.0,
                "warnings": [], "status": "completed", "samples_sha256": ra.sha(raw),
            }
            (root / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
            out = ra.vram_segment(root)
            self.assertEqual(out["raw_peak_dedicated_bytes"], 900)
            self.assertEqual(out["active_samples_from_raw"], 2)
            self.assertTrue(out["peak_bytes_match"])
            self.assertTrue(out["samples_sha256_matches_summary"])
            self.assertEqual(out["peak_MiB"], 900 / 1048576.0)

    def test_table_sets_and_x_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "full2-offline-arms-01").mkdir()
            (root / "plan").mkdir()
            (root / "plan" / "private.json").write_text(json.dumps([
                {"uid": "u1", "split": "H"}, {"uid": "ux", "split": "X"},
            ]))
            rows = []
            for arm in ("P2", "A"):
                rows += [
                    {"arm": arm, "uid": "u1", "region": "r1", "abstain": None,
                     "decision": {"actions": [{"kind": "x"}]}, "changed": True},
                    {"arm": arm, "uid": "u1", "region": "r2", "abstain": "no",
                     "decision": {"actions": [{"kind": "x"}]}, "changed": False},
                    {"arm": arm, "uid": "u1", "region": "r3", "abstain": None,
                     "decision": {"actions": []}, "changed": False},
                    {"arm": arm, "uid": "ux", "region": "r1", "abstain": "no",
                     "decision": {"actions": []}, "changed": False},
                ]
            (root / "full2-offline-arms-01" / "table_records.jsonl").write_text(
                "\n".join(json.dumps(x) for x in rows) + "\n")
            out = ra.table_set_audit(root)
            for arm in ("P2", "A"):
                self.assertEqual(out[arm + "_all771"]["records"], 4)
                self.assertEqual(out[arm + "_research766"]["records"], 3)
                self.assertEqual(out[arm + "_research766"]["executable_tables"], 2)
                self.assertEqual(out[arm + "_research766"]["tables_with_actions"], 2)
                self.assertEqual(out[arm + "_research766"]["intersection_executable_and_actions"], 1)
                self.assertEqual(out[arm + "_research766"]["action_elements"], 2)
                self.assertEqual(out[arm + "_research766"]["changed_tables"], 1)
                self.assertEqual(out[arm + "_research766"]["executable_tables_without_actions"], 1)
                self.assertEqual(out[arm + "_research766"]["action_tables_without_executable"], 1)
            self.assertEqual(out["x_scope_records_per_arm"], 1)
            self.assertEqual(out["x_contribution"], {"executable": 0, "with_actions": 0, "changed": 0})

    def test_historical_cli_transport_commit_ancestry(self):
        repo = Path(__file__).resolve().parents[1]
        self.assertTrue(ra.git_is_ancestor(repo, ra.CLI_TRANSPORT_COMMIT,
                                           "cae48c71857082ed1bd56f24cec976d079d7030c"))
        self.assertFalse(ra.git_is_ancestor(repo, ra.CLI_TRANSPORT_COMMIT,
                                            "ff7b88200b7ab69940210e0a33744ac9c77fb169"))


if __name__ == "__main__":
    unittest.main()
