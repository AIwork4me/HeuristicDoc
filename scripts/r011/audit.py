"""One-time frozen audit on Synthetic-Holdout and Real-Audit (CPU only)."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat

from heuristicdoc.reading_order import evaluator, realdata, regression
from heuristicdoc.reading_order.ledger import BudgetLedger, TrialLedger
from . import common, loop, simulate
from .common import ROOT, freeze_dir, read_json, utc_now, write_json
from .policy_loader import load_policy_at_commit


POLICY_CAP = 400000
SEED = 20270116
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 20270113
WORLD_LOCAL = "W0"


def _write_rows(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _read_rows(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").splitlines()
            if line.strip()]


def _mean(values):
    values = [float(value) for value in values if value is not None]
    return sum(values) / len(values) if values else None


def _check_hash(relative, expected):
    actual = common.sha256_file(ROOT / relative)
    if expected is not None and actual != expected:
        raise RuntimeError(f"current source {relative} does not match frozen audit receipt")
    return actual


def _specs(receipt):
    """Resolve frozen candidate sources into callables, verified against receipt."""
    current = common.policy_map()
    specs = {}
    vsim = receipt["candidates"]["vsim"]
    policy, digest, _ = load_policy_at_commit(
        vsim["commit_sha"], vsim["policy_path"], "r011_audit_vsim")
    if digest != vsim["policy_sha256"]:
        raise RuntimeError("Vsim source digest mismatch at audit")
    specs["vsim"] = {"kind": "frozen_history", "policy": policy,
                     "sha256": vsim["policy_sha256"]}
    vstar = receipt["candidates"]["vstar"]
    if vstar.get("kind") == "same_as_vsim":
        specs["vstar"] = {"kind": "alias_vsim", "policy": policy,
                          "sha256": vsim["policy_sha256"]}
    else:
        commit = vstar.get("commit_sha") or receipt["git_head_sha"]
        policy_vstar, digest_vstar, _ = load_policy_at_commit(
            commit, vstar["policy_path"], "r011_audit_vstar")
        if digest_vstar != vstar["policy_sha256"]:
            raise RuntimeError("V* source digest mismatch at audit")
        specs["vstar"] = {"kind": "current_adopted", "policy": policy_vstar,
                          "sha256": vstar["policy_sha256"]}
    for route, name, policy_name in (("route_a", "candidate_a", "A"),
                                     ("route_b", "candidate_b", "B"),
                                     ("route_c", "candidate_c", "C")):
        item = receipt["candidates"][route]
        info = loop._policy_source_info(policy_name)
        if info["hashes"] != item.get("source_hashes"):
            raise RuntimeError(f"{route} source hashes differ from frozen receipt")
        specs[route] = {"kind": "current_champion", "policy": current[name],
                        "sha256": info["hashes"]}
    for route, name in (("r0_minimal", "r0"), ("r1", "r1"), ("r2_variant", "r2_variant")):
        item = receipt["candidates"][route]
        actual = common.sha256_file(ROOT / "heuristicdoc" / "reading_order" / "baselines.py")
        expected = item.get("source_hashes", {}).get("heuristicdoc/reading_order/baselines.py")
        if expected != actual:
            raise RuntimeError(f"{route} baseline source differs from frozen receipt")
        specs[route] = {"kind": "baseline", "policy": current[name], "sha256": actual}
    return specs


def _eval_synthetic(state, ledger, name, spec, records, world, family_map, destination):
    usable = [record for record in records if world in record.get("world_variants", [])]
    reservation = ledger.reserve(
        "policy_page_eval", len(usable), POLICY_CAP,
        reason=f"D_audit:synthetic_holdout:{world}:{name}",
        metadata={"policy": name, "role": "synthetic_holdout", "world": world,
                  "pages": len(usable), "seed": SEED, "audit": True,
                  "code_sha": common.git("rev-parse", "HEAD")})
    rows = evaluator.score_records(
        spec["policy"], usable, world, seed=SEED, include_predictions=False)
    for row in rows:
        row["policy"] = name
        row["template_family"] = family_map.get(row["page_key"])
    _write_rows(destination / f"{world}.jsonl", rows)
    summary = evaluator.summarize(rows)
    summary.update({
        "policy": name, "world": world, "split": "synthetic_holdout",
        "family_equal_order_edit": loop._family_equal(rows)["macro_order_edit"],
    })
    return rows, summary


def _eval_real_l1(state, ledger, name, spec, cases, destination):
    reservation = ledger.reserve(
        "policy_page_eval", len(cases), POLICY_CAP,
        reason=f"D_audit:real_audit:L1:W0:{name}",
        metadata={"policy": name, "role": "real_audit", "layer": "L1", "world": "W0",
                  "pages": len(cases), "seed": SEED, "audit": True,
                  "code_sha": common.git("rev-parse", "HEAD")})
    rows = evaluator.score_records(
        spec["policy"], cases, "W0", seed=SEED, include_predictions=False)
    for row in rows:
        row["policy"] = name
    _write_rows(destination / "W0.jsonl", rows)
    summary = evaluator.summarize(rows)
    summary.update({"policy": name, "role": "real_audit", "layer": "L1", "world": "W0",
                    "sources": len({case["source"] for case in cases})})
    return rows, summary


def _eval_real_l2(state, ledger, name, spec, cases, world, unavailable, destination, teacher=False):
    reservation = ledger.reserve(
        "policy_page_eval", len(cases), POLICY_CAP,
        reason=f"D_audit:real_audit:L2:{world}:{name}",
        metadata={"policy": name, "role": "real_audit", "layer": "L2", "world": world,
                  "pages": len(cases), "seed": SEED, "audit": True, "teacher": teacher,
                  "code_sha": common.git("rev-parse", "HEAD")})
    if teacher:
        rows = evaluator.score_l2(None, cases, world, seed=SEED, teacher=True)
    else:
        rows = evaluator.score_l2(spec["policy"], cases, world, seed=SEED)
    for row in rows:
        row["policy"] = name
    _write_rows(destination / f"{world}.jsonl", rows)
    summary = evaluator.summarize(rows)
    summary.update({"policy": name, "role": "real_audit", "layer": "L2", "world": world,
                    "unavailable_pages": unavailable})
    return rows, summary


def _annotate(rows, cases_by_key):
    for row in rows:
        case = cases_by_key.get(row["page_key"])
        if case:
            row["source"] = case.get("source")
            attributes = case.get("page_attribute") or {}
            row["data_source"] = attributes.get("data_source")
            row["language"] = attributes.get("language")
            row["layout"] = attributes.get("layout")
    return rows


def _grouped_metrics(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[str(row.get(field) or "UNKNOWN")].append(row)
    return {
        key: {
            "pages": len(items), "em": _mean([row.get("exact_match") for row in items]),
            "order_edit": _mean([row.get("order_edit") for row in items]),
            "valid_pages": sum(bool(row.get("valid")) for row in items),
        } for key, items in sorted(groups.items())
    }


def _paired_delta(rows_a, rows_b, *, cluster_key):
    left = {row["page_key"]: row for row in rows_a}
    right = {row["page_key"]: row for row in rows_b}
    keys = sorted(set(left) & set(right))
    deltas = []
    for key in keys:
        a, b = left[key], right[key]
        if not (a.get("valid") and b.get("valid")):
            continue
        if a.get("order_edit") is None or b.get("order_edit") is None:
            continue
        deltas.append({
            "page_key": key, "source": a.get("source"),
            "template_family": a.get("template_family"),
            "delta": float(a["order_edit"]) - float(b["order_edit"]),
            cluster_key: a.get(cluster_key),
        })
    macro_a = _mean([left[key].get("order_edit") for key in keys
                     if left[key].get("valid") and left[key].get("order_edit") is not None])
    macro_b = _mean([right[key].get("order_edit") for key in keys
                     if right[key].get("valid") and right[key].get("order_edit") is not None])
    bootstrap = regression.cluster_bootstrap(
        deltas, len(keys), draws=BOOTSTRAP_DRAWS, seed=BOOTSTRAP_SEED,
        source_key=cluster_key, value_key="delta")
    return {
        "paired_pages": len(keys), "valid_deltas": len(deltas),
        "macro_order_edit_a": macro_a, "macro_order_edit_b": macro_b,
        "macro_delta_a_minus_b": ((macro_a - macro_b)
                                  if macro_a is not None and macro_b is not None else None),
        "bootstrap": bootstrap,
    }


def _full_em(rows_a, rows_b):
    left = {row["page_key"]: row for row in rows_a}
    right = {row["page_key"]: row for row in rows_b}
    full = [key for key in sorted(set(left) & set(right))
            if left[key].get("full_comparable") and right[key].get("full_comparable")]
    em_a = _mean([left[key].get("exact_match") for key in full])
    em_b = _mean([right[key].get("exact_match") for key in full])
    return {"full_comparable_pages": len(full),
            "em_a": em_a, "em_b": em_b,
            "em_drop_pp": ((em_b - em_a) * 100.0
                           if em_a is not None and em_b is not None else None)}


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    directory = freeze_dir()
    freeze_path = directory / "audit_freeze.json"
    reveal_path = directory / "audit_reveal.json"
    if not freeze_path.is_file():
        raise RuntimeError("audit_freeze.json missing; run freeze --kind audit --write first")
    if reveal_path.is_file():
        raise RuntimeError("audit reveal already exists; one-time audit cannot be repeated")
    started = utc_now()
    receipt = read_json(freeze_path)
    created = datetime.fromisoformat(receipt["created_utc"])
    started_dt = datetime.fromisoformat(started)
    if created > started_dt:
        raise RuntimeError("freeze receipt timestamp is after audit start")
    if receipt.get("kind") != "audit_freeze":
        raise RuntimeError("wrong freeze receipt kind")
    if receipt.get("synthetic_holdout_quality_read") or receipt.get("real_audit_quality_read"):
        raise RuntimeError("audit freeze already claims quality was read")
    if common.git("status", "--porcelain"):
        raise RuntimeError("audit requires a clean committed tree")
    specs = _specs(receipt)
    # Distinct evaluation policies; vstar may alias vsim.
    eval_specs = {name: spec for name, spec in specs.items()
                  if not (name == "vstar" and spec["kind"] == "alias_vsim")}
    ledger = BudgetLedger(state / "budget.jsonl")
    audit_root = state / "audit"
    audit_root.mkdir(parents=True, exist_ok=True)
    # Synthetic-Holdout: W0/W1 full, W2 controlled first 100.
    holdout = list(simulate.load_records(
        "synthetic_holdout", state=state, limit=5000))
    family_map = {record["sample_key"]: record.get("template_family") for record in holdout}
    holdout_results = {}
    holdout_rows = {}
    for name, spec in eval_specs.items():
        holdout_results[name] = {}
        for world in ("W0", "W1"):
            rows, summary = _eval_synthetic(
                state, ledger, name, spec, holdout, world, family_map,
                audit_root / "synthetic_holdout" / name)
            holdout_rows[(name, world)] = rows
            holdout_results[name][world] = summary
        w2_records = holdout[:100]
        w2_rows, w2_summary = _eval_synthetic(
            state, ledger, name, spec, w2_records, "W2", family_map,
            audit_root / "synthetic_holdout" / name)
        holdout_results[name]["W2_controlled_100"] = w2_summary
    if "vstar" not in eval_specs:
        holdout_results["vstar"] = json.loads(json.dumps(holdout_results["vsim"]))
    # Real-Audit metadata and cases.
    l1_cases = realdata.real_cases("real_audit", state_dir=state)
    l2_cases, l2_unavailable = realdata.real_l2_cases("real_audit", state_dir=state)
    l1_by_key = {case["sample_key"]: case for case in l1_cases}
    l2_by_key = {case["sample_key"]: case for case in l2_cases}
    l1_rows_by_name, l1_summaries = {}, {}
    l2_rows_by_world = {}
    l2_summaries = {}
    for name, spec in eval_specs.items():
        rows, summary = _eval_real_l1(
            state, ledger, name, spec, l1_cases, audit_root / "real_audit" / "L1" / name)
        _annotate(rows, l1_by_key)
        # rewrite annotated rows
        _write_rows(audit_root / "real_audit" / "L1" / name / "W0.jsonl", rows)
        l1_rows_by_name[name] = rows
        l1_summaries[name] = summary
        l2_rows_by_world[name] = {}
        l2_summaries[name] = {}
        for world in ("W0", "W1"):
            rows2, summary2 = _eval_real_l2(
                state, ledger, name, spec, l2_cases, world, len(l2_unavailable),
                audit_root / "real_audit" / "L2" / name)
            _annotate(rows2, l2_by_key)
            _write_rows(audit_root / "real_audit" / "L2" / name / f"{world}.jsonl", rows2)
            l2_rows_by_world[name][world] = rows2
            l2_summaries[name][world] = summary2
    # Teacher T for L2.
    l2_rows_by_world["T"] = {}
    l2_summaries["T"] = {}
    for world in ("W0", "W1"):
        rows_t, summary_t = _eval_real_l2(
            state, ledger, "T", None, l2_cases, world, len(l2_unavailable),
            audit_root / "real_audit" / "L2" / "T", teacher=True)
        _annotate(rows_t, l2_by_key)
        _write_rows(audit_root / "real_audit" / "L2" / "T" / f"{world}.jsonl", rows_t)
        l2_rows_by_world["T"][world] = rows_t
        l2_summaries["T"][world] = summary_t
    if "vstar" not in eval_specs:
        l1_rows_by_name["vstar"] = l1_rows_by_name["vsim"]
        l1_summaries["vstar"] = l1_summaries["vsim"]
        l2_rows_by_world["vstar"] = l2_rows_by_world["vsim"]
        l2_summaries["vstar"] = l2_summaries["vsim"]
    primary_hl = "vstar"
    comparisons = {}
    for world in ("W0", "W1"):
        for baseline in ("r1", "r2_variant", "r0_minimal", "T"):
            if baseline not in l2_rows_by_world:
                continue
            for hl in ("vsim", "vstar"):
                key = f"{hl}_vs_{baseline}_L2_{world}"
                comparison = _paired_delta(
                    l2_rows_by_world[hl][world], l2_rows_by_world[baseline][world],
                    cluster_key="source")
                if baseline == "T":
                    comparison["full_comparable_em"] = _full_em(
                        l2_rows_by_world[hl][world], l2_rows_by_world["T"][world])
                comparisons[key] = comparison
    primary_rows = l2_rows_by_world[primary_hl]["W1"]
    primary_t = l2_rows_by_world["T"]["W1"]
    primary_r1 = l2_rows_by_world["r1"]["W1"]
    critical = {}
    for comparison_name in (f"{primary_hl}_vs_r1_L2_W1",
                            f"{primary_hl}_vs_T_L2_W1"):
        item = comparisons[comparison_name]
        bootstrap = item["bootstrap"]
        ci = bootstrap.get("ci95") or [None, None]
        critical[comparison_name] = {
            "macro_delta": item["macro_delta_a_minus_b"],
            "bootstrap_ci95": ci,
            "bootstrap_valid_draws": bootstrap.get("valid"),
            "bootstrap_invalid_draws": bootstrap.get("invalid"),
        }
    r1_comp = comparisons[f"{primary_hl}_vs_r1_L2_W1"]
    t_comp = comparisons[f"{primary_hl}_vs_T_L2_W1"]
    r1_ci = (r1_comp["bootstrap"].get("ci95") or [None, None])[1]
    t_ci = (t_comp["bootstrap"].get("ci95") or [None, None])[1]
    valid_pages = sum(1 for row in primary_rows if row.get("valid"))
    sources = len({row.get("source") for row in primary_rows if row.get("valid")})
    full_em = t_comp.get("full_comparable_em") or {}
    em_drop_pp = full_em.get("em_drop_pp")
    criteria = {
        "HL_LOOP_OBSERVED": "OBSERVED" if (state / "trials.jsonl").is_file()
        and len(TrialLedger(state / "trials.jsonl").entries()) >= 2 else "INSUFFICIENT_EVIDENCE",
        "BEAT_XYCUT": (
            "PASS" if (r1_ci is not None and r1_ci < 0
                       and (r1_comp["macro_delta_a_minus_b"] or 0) < 0) else "FAIL"
        ),
        "MATCH_V4": (
            "INSUFFICIENT_EVIDENCE"
            if valid_pages < 200 or sources < 30 else
            ("PASS" if (t_ci is not None and t_ci <= 0.005
                        and em_drop_pp is not None and em_drop_pp <= 1.0) else "FAIL")
        ),
        "BEAT_V4": (
            "INSUFFICIENT_EVIDENCE"
            if valid_pages < 200 or sources < 30 else
            ("PASS" if (t_ci is not None and t_ci < 0
                        and em_drop_pp is not None and em_drop_pp <= 1.0) else "FAIL")
        ),
        "OFFICIAL_ORDER_IMPROVED": "INSUFFICIENT_EVIDENCE",
        "L3": "INSUFFICIENT_REPLAY / NOT_RUN",
        "CHUNKR": "UNAVAILABLE",
        "primary_hl": primary_hl,
        "real_audit_l2_w1_valid_pages": valid_pages,
        "real_audit_l2_w1_sources": sources,
        "real_audit_l2_available_pages": len(l2_cases),
        "real_audit_l2_unavailable_pages": len(l2_unavailable),
        "full_comparable_pages": full_em.get("full_comparable_pages"),
        "full_comparable_em_drop_pp": em_drop_pp,
        "bootstrap_draws": BOOTSTRAP_DRAWS, "bootstrap_seed": BOOTSTRAP_SEED,
    }
    buckets = {}
    for attribute in ("data_source", "language", "layout"):
        buckets[f"L2_W1_{attribute}"] = {
            "T": _grouped_metrics(primary_t, attribute),
            "r1": _grouped_metrics(primary_r1, attribute),
            primary_hl: _grouped_metrics(primary_rows, attribute),
        }
        buckets[f"L1_W0_{attribute}"] = {
            "r1": _grouped_metrics(l1_rows_by_name["r1"], attribute),
            primary_hl: _grouped_metrics(l1_rows_by_name[primary_hl], attribute),
        }
    results = {
        "schema": "hd.r011.audit.results.v1",
        "freeze_receipt_sha256": common.sha256_file(freeze_path),
        "started_utc": started, "finished_utc": utc_now(),
        "read_scope": {
            "synthetic_holdout_pages": len(holdout),
            "synthetic_holdout_worlds": ["W0", "W1", "W2_controlled_100"],
            "real_audit_l1_pages": len(l1_cases),
            "real_audit_l1_sources": len({case["source"] for case in l1_cases}),
            "real_audit_l2_pages": len(l2_cases),
            "real_audit_l2_sources": len({case["source"] for case in l2_cases}),
            "real_audit_l2_unavailable_pages": len(l2_unavailable),
            "real_audit_l2_primary_world": "W1",
            "real_audit_l2_ablation_worlds": ["W0", "W1"],
        },
        "candidate_specs": {name: {"kind": spec["kind"], "sha256": spec.get("sha256")}
                            for name, spec in specs.items()},
        "synthetic_holdout": holdout_results,
        "real_audit": {"L1": l1_summaries, "L2": l2_summaries},
        "paired_comparisons": comparisons,
        "critical": critical,
        "criteria": criteria,
        "buckets": buckets,
        "budget": ledger.summary(),
        "model_calls_new": 0, "official_scoring_calls_new": 0,
        "replay": {"status": "NOT_RUN / INSUFFICIENT_REPLAY",
                   "reason": "R006 historical outputs do not establish equivalent region identity, crops and OCR request identity for a reorder; no model was called."},
        "chunkr": {"status": "UNAVAILABLE",
                   "reason": "label-bearing metadata/licence download unavailable; no Chunkr score generated."},
    }
    write_json(audit_root / "results.json", results)
    reveal = dict(results)
    reveal.update({"schema": "hd.r011.audit.reveal.v1", "kind": "audit_reveal",
                   "read_once": True, "read_only": True,
                   "synthetic_holdout_quality_read": True,
                   "real_audit_quality_read": True,
                   "completed": True})
    directory.mkdir(parents=True, exist_ok=True)
    with reveal_path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(reveal, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        handle.flush(); os.fsync(handle.fileno())
    os.chmod(reveal_path, stat.S_IREAD)
    print(json.dumps({
        "command": "audit", "reveal_saved": True, "criteria": criteria,
        "critical": critical, "read_scope": results["read_scope"],
        "budget": results["budget"],
    }, ensure_ascii=False, sort_keys=True)[:12000])
    return 0
