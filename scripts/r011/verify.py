"""Same-source and publication verification for the R011 final package."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import stat
import subprocess

from . import common
from .common import ROOT, freeze_dir, read_json


TEXT_SUFFIXES = {".md", ".json", ".txt", ".html", ".py"}
PRIVATE_MARKERS = ("C:\\", "AppData", "LOCALAPPDATA", "Rocm", "ghp_", "github_pat_")
README_SECTIONS = (
    "The problem", "Why reading order matters", "What the policy can observe",
    "What the coding agent can change", "Minimal document simulator",
    "Heuristic learning loop", "Baselines", "Learning history", "Zero-shot transfer",
    "Real-world feedback updates", "Regression analysis", "What failed",
    "What the policy actually learned", "Limitations", "Reproduction", "Credits and references",
)


def _strip_volatile(value):
    if isinstance(value, dict):
        return {key: _strip_volatile(item) for key, item in value.items()
                if key != "generated_utc"}
    if isinstance(value, list):
        return [_strip_volatile(item) for item in value]
    return value


def _sha_text(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _check(name, passed, detail):
    return {"name": name, "passed": bool(passed), "detail": detail}


def run(args):
    from . import report
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    checks = []
    report_dir = ROOT / "reports" / "r011"
    results_path = report_dir / "results.json"
    review_path = report_dir / "REVIEW.md"
    if not results_path.is_file() or not review_path.is_file():
        raise RuntimeError("final report files missing")
    existing = read_json(results_path)
    review = review_path.read_text("utf-8")
    recomputed, body = report.build_aggregate(
        "final", state, measured_sha_override=existing.get("measured_sha"))
    checks.append(_check("review_same_source", _sha_text(body) == _sha_text(review),
                         _sha_text(review)))
    left, right = _strip_volatile(existing), _strip_volatile(recomputed)
    if left != right:
        differing = sorted(key for key in set(left) | set(right)
                           if left.get(key) != right.get(key))
    else:
        differing = []
    checks.append(_check("results_same_source", not differing, differing))
    headings = [line[3:] for line in review.splitlines() if line.startswith("## ")]
    expected_headings = report.SECTION_TITLES
    checks.append(_check("seven_sections", headings == expected_headings, headings))
    checks.append(_check("utf16_units", len(review.encode("utf-16-le")) // 2,
                         len(review.encode("utf-16-le")) // 2))
    checks.append(_check("decision_not_accept", existing.get("decision") == "RESEARCH_HOLD",
                         existing.get("decision")))
    checks.append(_check("engineering_status", existing.get("status") == "COMPLETE",
                         existing.get("status")))
    required_reports = ["LEARNING_HISTORY.md", "REPRODUCE.md", "POLICY_EXPLAINER.md"]
    for name in required_reports:
        path = report_dir / name
        checks.append(_check("report_file_" + name, path.is_file() and path.stat().st_size > 200,
                             path.stat().st_size if path.is_file() else None))
    docs_dir = ROOT / "docs" / "reading-order"
    required_docs = ["README.md", "REPRODUCE.md", "POLICY_EXPLAINER.md",
                     "LEARNING_HISTORY.md", "COMMUNITY_DRAFT.md"]
    for name in required_docs:
        path = docs_dir / name
        checks.append(_check("doc_file_" + name, path.is_file() and path.stat().st_size > 200,
                             path.stat().st_size if path.is_file() else None))
    readme = (docs_dir / "README.md").read_text("utf-8") if (docs_dir / "README.md").is_file() else ""
    checks.append(_check("readme_title",
                         readme.startswith("# HeuristicDoc — Learning to Read Without Reading"),
                         readme.splitlines()[0] if readme else None))
    missing_sections = [section for section in README_SECTIONS if section not in readme]
    checks.append(_check("readme_required_sections", not missing_sections, missing_sections))
    manifest_path = report_dir / "assets" / "manifest.json"
    asset_ok = manifest_path.is_file()
    asset_detail = {}
    if asset_ok:
        manifest = read_json(manifest_path)
        for name, digest in (manifest.get("files") or {}).items():
            path = manifest_path.parent / name
            actual = common.sha256_file(path) if path.is_file() else None
            asset_detail[name] = {"exists": path.is_file(), "hash_matches": actual == digest}
            asset_ok = asset_ok and path.is_file() and actual == digest
        for required in ("comparison.png", "comparison.svg", "learning_curve.png",
                         "sample_efficiency.png", "complexity_quality.png",
                         "quality_vs_size.png", "failure_distribution.png", "interactive.html"):
            asset_detail.setdefault(required, {"listed": False})
            if required not in (manifest.get("files") or {}):
                asset_ok = False
                asset_detail[required]["listed"] = False
    checks.append(_check("asset_manifest_hashes", asset_ok, asset_detail))
    receipts = {}
    for name in ("vsim.json", "audit_freeze.json", "audit_reveal.json"):
        path = freeze_dir() / name
        if path.is_file():
            mode = path.stat().st_mode
            receipts[name] = {
                "exists": True, "read_only": not bool(mode & stat.S_IWRITE),
                "sha256": common.sha256_file(path),
            }
        else:
            receipts[name] = {"exists": False}
    checks.append(_check("freeze_receipts_present_readonly",
                         all(item.get("exists") and item.get("read_only")
                             for item in receipts.values()), receipts))
    audit = existing.get("audit") or {}
    reveal_path = freeze_dir() / "audit_reveal.json"
    reveal = read_json(reveal_path) if reveal_path.is_file() else {}
    checks.append(_check("audit_once_criteria_match",
                         audit.get("criteria") == reveal.get("criteria") and
                         reveal.get("read_once") is True, audit.get("criteria")))
    freeze = read_json(freeze_dir() / "audit_freeze.json") if (
        freeze_dir() / "audit_freeze.json").is_file() else {}
    checks.append(_check("freeze_before_reveal",
                         freeze.get("created_utc") and reveal.get("started_utc") and
                         freeze.get("created_utc") <= reveal.get("started_utc"),
                         {"freeze": freeze.get("created_utc"), "reveal_started": reveal.get("started_utc")}))
    budget = (recomputed.get("budget") or {})
    checks.append(_check("policy_page_budget_cap",
                         (budget.get("policy_page_eval") or {}).get("used", 0) <= 400000,
                         budget))
    checks.append(_check("generation_budget_cap",
                         (budget.get("synthetic_generation") or {}).get("used", 0) <= 30000,
                         budget))
    checks.append(_check("zero_new_model_and_official_calls",
                         all(existing.get(key) == 0 for key in (
                             "new_model_calls", "new_ocr_calls", "new_training_runs",
                             "new_gpu_inference", "new_npu_inference",
                             "new_external_model_calls", "new_official_scores")),
                         {key: existing.get(key) for key in (
                             "new_model_calls", "new_ocr_calls", "new_training_runs",
                             "new_gpu_inference", "new_npu_inference",
                             "new_external_model_calls", "new_official_scores")}))
    # Public-text privacy scan.
    scan_paths = list(report_dir.glob("*.md")) + [results_path]
    scan_paths += [path for path in docs_dir.glob("*.md") if path.is_file()]
    scan_paths += [path for path in (report_dir / "assets").glob("*")
                   if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES]
    hits = {}
    for path in scan_paths:
        try:
            text = path.read_text("utf-8")
        except UnicodeDecodeError:
            continue
        found = [marker for marker in PRIVATE_MARKERS if marker in text]
        if found:
            hits[str(path.relative_to(ROOT)).replace("\\", "/")] = found
    checks.append(_check("public_text_privacy_scan", not hits, hits))
    if getattr(args, "remote", False):
        completed = subprocess.run(
            ["gh", "pr", "view", "19", "--repo", "AIwork4me/HeuristicDoc",
             "--json", "number,url,body,headRefOid,baseRefName,isDraft,state,title"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if completed.returncode != 0:
            checks.append(_check("remote_pr_readback", False, completed.stderr[:500]))
        else:
            remote = json.loads(completed.stdout)
            remote_body = (remote.get("body") or "").replace("\r\n", "\n")
            local_body = review.replace("\r\n", "\n").rstrip()
            synced_body_ok = (
                remote_body.rstrip() == local_body
                or remote_body.split("\n\n## 提交校验\n")[0].rstrip() == local_body
            )
            remote_ok = (
                synced_body_ok and
                remote.get("baseRefName") == "docs/r011" and
                remote.get("isDraft") is True and remote.get("state") == "OPEN" and
                remote.get("headRefOid") == common.git("rev-parse", "HEAD")
            )
            checks.append(_check("remote_pr_readback", remote_ok, {
                "number": remote.get("number"), "url": remote.get("url"),
                "head": remote.get("headRefOid"), "base": remote.get("baseRefName"),
                "isDraft": remote.get("isDraft"), "state": remote.get("state"),
                "body_equals_local_or_synced": synced_body_ok,
                "body_sha256": _sha_text(remote.get("body") or ""),
            }))
    payload = {
        "schema": "hd.r011.verify.v1", "checks": checks,
        "all_passed": all(item["passed"] for item in checks),
        "failed_checks": [item["name"] for item in checks if not item["passed"]],
        "measured_sha": existing.get("measured_sha"),
        "review_sha256": _sha_text(review),
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True)[:15000])
    return 0 if payload["all_passed"] else 2
