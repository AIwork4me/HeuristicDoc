"""R011-B synthetic world, fault injection, ambiguity and budget tests."""
from __future__ import annotations

import math
from pathlib import Path
import tempfile
import unittest

from heuristicdoc.reading_order import observations, schema, simulator, visual
from heuristicdoc.reading_order.ledger import BudgetExceeded, BudgetLedger
from scripts.r011 import simulate as simulate_script


FAULT_EFFECTS = {
    "bbox_jitter": "bbox_jitter",
    "height_variation": "height_variation",
    "missing_box": "missing_box",
    "duplicate_box": "duplicate_box",
    "split_box": "split_box",
    "merge_box": "merge_box",
    "misclassified_type": "misclassified_type",
    "insert_region": "insert_between_caption_and_figure",
    "local_rotation": "local_rotation",
    "narrow_gap": "narrow_column_gap",
    "geometry_conflict": "geometry_conflicts_with_logical_order",
    "title_offset": "title_offset",
}


def _region_signature(record, world):
    signature = []
    for region in record["candidate_regions"]:
        base = (
            round(float(region["x0"]), 6), round(float(region["y0"]), 6),
            round(float(region["x1"]), 6), round(float(region["y1"]), 6),
        )
        if region.get("quad") is not None:
            base += (tuple(tuple(round(float(v), 6) for v in p)
                           for p in region["quad"]),)
        if world in ("W1", "W2"):
            base += (str(region.get("coarse_type")),)
        if world == "W2":
            base += (tuple(sorted((k, round(float(v), 6))
                                  for k, v in region["visual"].items())),)
        signature.append(base)
    return sorted(signature)


class FaultTests(unittest.TestCase):
    def test_all_fault_types_and_effects_are_reachable(self):
        observed = set()
        pages = 0
        for index in range(360):
            fault = simulate_script.FAULT_CYCLE[index % len(simulate_script.FAULT_CYCLE)]
            record = simulator.generate_page(
                index, "synthetic_stress", 20270112, faults=[fault], w2=(index % 7 == 0))
            pages += 1
            observed.update(record["faults"])
            ids = [region["id"] for region in record["candidate_regions"]]
            order = record["gt_order"]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(set(ids), set(order))
            self.assertEqual(len(order), len(set(order)))
            for world in record["world_variants"]:
                observation, mapping = observations.anonymize(
                    record, world, permutation_seed=20270116)
                self.assertEqual(len(observation.regions), len(ids))
                self.assertEqual(len(mapping["original_to_anon"]), len(ids))
            if observed == set(FAULT_EFFECTS.values()):
                break
        self.assertEqual(pages >= 12, True)
        self.assertEqual(observed, set(FAULT_EFFECTS.values()))

    def test_geometry_conflict_keeps_valid_bboxes_and_logical_gt(self):
        applied = []
        for index in range(120):
            record = simulator.generate_page(
                index, "synthetic_stress", 20270112,
                faults=["geometry_conflict"], w2=True)
            if "geometry_conflicts_with_logical_order" not in record["faults"]:
                continue
            applied.append(index)
            for region in record["candidate_regions"]:
                self.assertTrue(0 <= region["x0"] < region["x1"] <= record["page_width"])
                self.assertTrue(0 <= region["y0"] < region["y1"] <= record["page_height"])
                if "quad" in region:
                    for x, y in region["quad"]:
                        self.assertTrue(0 <= x <= record["page_width"])
                        self.assertTrue(0 <= y <= record["page_height"])
            observation, mapping = observations.anonymize(
                record, "W2", permutation_seed=20270116)
            self.assertEqual(len(observation.regions), len(record["gt_order"]))
            self.assertEqual(set(r.id for r in observation.regions),
                             set(mapping["original_to_anon"].values()))
        self.assertGreaterEqual(len(applied), 3)

    def test_split_preserves_column_metadata_and_unique_ids(self):
        applied = []
        for index in range(200):
            record = simulator.generate_page(
                index, "synthetic_stress", 20270112, faults=["split_box"], w2=False)
            if "split_box" not in record["faults"]:
                continue
            applied.append(index)
            split_ids = [rid for rid in record["gt_order"] if rid.endswith(("_a", "_b"))]
            self.assertEqual(len(split_ids) % 2, 0)
            for rid in split_ids:
                self.assertIn(rid, record["column_by_region"])
            for base_id in {rid[:-2] for rid in split_ids}:
                self.assertEqual(record["column_by_region"][base_id + "_a"],
                                 record["column_by_region"][base_id + "_b"])
            self.assertEqual(set(r["id"] for r in record["candidate_regions"]),
                             set(record["gt_order"]))
        self.assertGreaterEqual(len(applied), 5)

    def test_w2_rendering_and_visual_features(self):
        record = simulator.generate_page(
            0, "synthetic_dev", 20270112, w2=True)
        self.assertIn("W2", record["world_variants"])
        image = visual.render_synthetic_page(record)
        self.assertEqual(image.size, (240, 320))
        self.assertEqual(image.mode, "RGB")
        for region in record["candidate_regions"]:
            cues = region["visual"]
            self.assertEqual(set(cues), set(schema.VISUAL_KEYS))
            for value in cues.values():
                self.assertTrue(math.isfinite(float(value)))
            self.assertGreaterEqual(cues["ink_ratio"], 0.0)
            self.assertLessEqual(cues["ink_ratio"], 1.0)
        observation, _ = observations.anonymize(
            record, "W2", permutation_seed=20270116)
        self.assertTrue(all(region.visual for region in observation.regions))

    def test_ambiguity_ten_pairs_share_evidence_and_differ_in_gt(self):
        pages = simulator.ambiguity_pairs(count=10)
        self.assertEqual(len(pages), 20)
        by_pair = {}
        for page in pages:
            by_pair.setdefault(page["pair_id"], []).append(page)
        self.assertEqual(len(by_pair), 10)
        for pair_id, pair_pages in by_pair.items():
            self.assertEqual(len(pair_pages), 2)
            first, second = pair_pages
            self.assertNotEqual(first["gt_order"], second["gt_order"])
            for world in ("W0", "W1", "W2"):
                self.assertEqual(_region_signature(first, world),
                                 _region_signature(second, world))
                observation_a, _ = observations.anonymize(
                    first, world, permutation_seed=20270116)
                observation_b, _ = observations.anonymize(
                    second, world, permutation_seed=20270116)
                self.assertEqual(len(observation_a.regions), len(observation_b.regions))
                self.assertEqual(observation_a.world, observation_b.world)
            self.assertEqual(set(first["gt_order"]),
                             set(r["id"] for r in first["candidate_regions"]))
            self.assertEqual(set(second["gt_order"]),
                             set(r["id"] for r in second["candidate_regions"]))

    def test_holdout_template_families_are_disjoint_from_dev(self):
        self.assertEqual(len(set(simulator.DEV_TEMPLATES) &
                             set(simulator.HOLDOUT_TEMPLATES)), 0)
        dev = simulator.generate_page(0, "synthetic_dev", 20270112)
        holdout = simulator.generate_page(0, "synthetic_holdout", 20270112)
        self.assertTrue(dev["template_family"].startswith("synthetic_dev:"))
        self.assertTrue(holdout["template_family"].startswith("synthetic_holdout:"))
        self.assertNotEqual(dev["template_family"], holdout["template_family"])
        stress = simulator.generate_page(
            0, "synthetic_stress", 20270112, faults=["bbox_jitter"])
        self.assertTrue(stress["template_family"].startswith("synthetic_stress:"))

    def test_total_planned_attempts_is_19020(self):
        total = sum(attempts for attempts, _ in simulate_script.SPLIT_PLAN.values()) + 20
        self.assertEqual(total, 19020)
        self.assertLess(total, simulate_script.GENERATION_CAP)


class BudgetTests(unittest.TestCase):
    def test_generation_attempts_are_reserved_before_generation_and_not_refunded(self):
        original = simulate_script.simulator.generate_page

        def flaky(index, split, seed, **kwargs):
            if index == 0:
                raise RuntimeError("injected generation failure")
            return original(index, split, seed, **kwargs)

        simulate_script.simulator.generate_page = flaky
        try:
            with tempfile.TemporaryDirectory() as temp:
                state = Path(temp)
                summary = simulate_script.generate_split(
                    "synthetic_dev", 2, state=state, w2_count=1)
                self.assertEqual(summary["attempts"], 2)
                self.assertEqual(summary["generated"], 1)
                self.assertEqual(summary["failures"], 1)
                ledger = BudgetLedger(state / "budget.jsonl")
                self.assertEqual(ledger.used("synthetic_generation"), 2)
                entries = ledger.entries()
                self.assertEqual(entries[0]["amount"], 2)
                self.assertEqual(entries[0]["kind"], "synthetic_generation")
        finally:
            simulate_script.simulator.generate_page = original

    def test_failed_reservation_does_not_change_ledger(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger = BudgetLedger(Path(temp) / "budget.jsonl")
            ledger.reserve("synthetic_generation", 9, 10, reason="ok")
            before = ledger.entries()
            with self.assertRaises(BudgetExceeded):
                ledger.reserve("synthetic_generation", 2, 10, reason="too many")
            self.assertEqual(ledger.entries(), before)
            self.assertEqual(ledger.used("synthetic_generation"), 9)


if __name__ == "__main__":
    unittest.main()
