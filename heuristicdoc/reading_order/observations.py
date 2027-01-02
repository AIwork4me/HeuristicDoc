"""Deterministic observation construction, anonymous remapping and invariance."""
from __future__ import annotations

import hashlib
import random
from typing import Any, Mapping

from .schema import (
    COARSE_TYPES, PageObservation, RegionObservation, validate_policy_input,
    validate_policy_output,
)


def stable_seed(*parts: Any) -> int:
    text = "|".join(str(part) for part in parts)
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


def anonymize(record: Mapping[str, Any], world: str, *, permutation_seed: int) -> tuple[PageObservation, dict]:
    """Map private candidate ids to shuffled anonymous ids; map stays judge-side."""
    if world not in ("W0", "W1", "W2"):
        raise ValueError("unknown world")
    regions = list(record["candidate_regions"])
    rng = random.Random(permutation_seed)
    rng.shuffle(regions)
    anonymous = []
    original_to_anon = {}
    anon_to_original = {}
    for index, region in enumerate(regions):
        anon = f"a{index:04d}"
        original_to_anon[str(region["id"])] = anon
        anon_to_original[anon] = str(region["id"])
        item = {
            "id": anon, "x0": float(region["x0"]), "y0": float(region["y0"]),
            "x1": float(region["x1"]), "y1": float(region["y1"]),
        }
        if region.get("quad") is not None:
            item["quad"] = region["quad"]
        if world in ("W1", "W2"):
            item["coarse_type"] = region.get("coarse_type", "other")
        if world == "W2":
            item["visual"] = {
                key: float(value) for key, value in (region.get("visual") or {}).items()
            }
        anonymous.append(item)
    raw = {
        "schema": "hd.r011.page.v1",
        "page_width": float(record["page_width"]),
        "page_height": float(record["page_height"]),
        "world": world,
        "regions": anonymous,
        "meta": {"n_regions": len(anonymous)},
    }
    observation = validate_policy_input(raw)
    return observation, {
        "original_to_anon": original_to_anon,
        "anon_to_original": anon_to_original,
    }


def map_truth(gt_order: list[str], mapping: Mapping[str, str]) -> list[str]:
    return [mapping[str(rid)] for rid in gt_order]


def evaluate_output_for_record(policy, record: Mapping[str, Any], world: str,
                               *, permutation_seed: int) -> dict:
    """Construct observation, run policy and return mapping plus output validity."""
    observation, judge = anonymize(record, world, permutation_seed=permutation_seed)
    try:
        raw_output = policy(observation)
        output = validate_policy_output(raw_output, observation)
        valid = True
        error = None
    except Exception as exc:  # invalid output is a scored failure, never dropped
        output, valid, error = [], False, type(exc).__name__ + ": " + str(exc)[:200]
    truth = map_truth(list(record["gt_order"]), judge["original_to_anon"])
    reverse = {value: key for key, value in judge["original_to_anon"].items()}
    original_output = [reverse[token] for token in output] if valid else []
    return {
        "observation": observation,
        "output": output,
        "original_output": original_output,
        "truth": truth,
        "valid": valid,
        "error": error,
        "mapping": judge,
    }


def transform_observation(observation: PageObservation, *, rename: Mapping[str, str] | None = None,
                          permutation: list[int] | None = None,
                          meta_patch: Mapping[str, Any] | None = None) -> PageObservation:
    """Public test helper for ID rename/input permutation invariance."""
    rename = rename or {}
    indices = permutation if permutation is not None else list(range(len(observation.regions)))
    regions = []
    for idx in indices:
        region = observation.regions[idx].as_dict()
        region["id"] = rename.get(region["id"], region["id"])
        regions.append(region)
    raw = {
        "schema": observation.schema, "page_width": observation.page_width,
        "page_height": observation.page_height, "world": observation.world,
        "regions": regions, "meta": {"n_regions": len(regions)},
    }
    return validate_policy_input(raw)


def remap_permutation(output: list[str], rename: Mapping[str, str]) -> list[str]:
    return [rename[token] for token in output]
