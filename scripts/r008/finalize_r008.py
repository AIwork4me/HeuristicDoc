"""Compute the R008 revision receipt and r009_entry from real audit outputs.

This posthoc, offline script reads the sealed private evidence, the strict
clock auditor output, the clock-proof adapter audit, Git lock history and
test receipts.  It writes only reports/r008/results.json.  The cumulative
seven-section REVIEW.md is edited separately from these verified numbers.

It never changes a sealed input, never calls a model, never reads GT content
for routing and never signs a positive entry unless every required check is
actually true.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import evidence as E

ROOT = Path(__file__).resolve().parents[2]
SUPPORT = ROOT / "task" / "R008" / "support"
if str(SUPPORT) not in sys.path:
    sys.path.insert(0, str(SUPPORT))

OLD_HEAD = "c9cd44f218aa3ac892f8c5f866c9622e67ad0460"
ORIGINAL_MEASURED = "8c9a22522cb41b82b2f103ff4bda926de3f4bc6d"
BASE = "b380300818cbc4510aa82aea187ae60d78fa517d"
C_COMMIT = "6dea927ab1e1535f8c270296bfc5012baf31b179"
C_MEASURED = "3ec11c21babf4fc5f5034c02ec985baf52e1c410"
DIGESTS = {
    "inputs": "38a4deb1806ad6fbe2bf10dfbbe7599bf581f519a2fa631d72c73a5d3cd86fe4",
    "discovery": "7760f28f226704ef7ad905b50774fb018e3079fc2aa54bc983707c6518ea5bcf",
    "confirmation": "5771c6cc56a3a99a676aecb7a02af959130fa8ab13c05cff5ff5c4c7c7ecfc7b",
    "events": "e5b0c2f64ee00ff71209cccfede6cde710a967dd0c863be525f06389d0789141",
    "pages": "241c3730ff20ccf4c6f414efd6e2cb88e3e78a1c3c45776d3f22fec32be2127d",
    "run": "acbbe92e92e8a3739bd8b56a6faa9a309d760840edc89486537aab78a0211c2c",
    "index": "64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c",
}
CHECKS = ("accounting", "clock_provenance", "lock_before_confirmation",
          "isolation", "zero_new_calls", "control_tests")
FORBIDDEN_IMPORTS = {"paddle", "paddleocr", "torch", "transformers", "llama_cpp",
                     "onnxruntime", "requests", "httpx", "socket", "urllib",
                     "http", "numpy", "PIL"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_bytes().decode("utf-8-sig"))


def read_jsonl(path):
    return [json.loads(line) for line in
            Path(path).read_bytes().decode("utf-8-sig").splitlines() if line.strip()]


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args],
                                   stderr=subprocess.PIPE, timeout=90)


def git_json(repo, rev, path):
    return json.loads(git(repo, "show", rev + ":" + path).decode("utf-8-sig"))


def parse_utc(text):
    value = datetime.fromisoformat(text)
    require(value.tzinfo is not None, "timezone required")
    return value.astimezone(timezone.utc)


def check_lock(repo, private):
    repo = Path(repo)
    private = Path(private)
    git(repo, "merge-base", "--is-ancestor", C_MEASURED, C_COMMIT)
    git(repo, "merge-base", "--is-ancestor", C_COMMIT, "HEAD")
    git(repo, "merge-base", "--is-ancestor", ORIGINAL_MEASURED, "HEAD")
    c_report = git_json(repo, C_COMMIT, "reports/r008/results.json")
    require(c_report.get("stage") == "C" and c_report.get("measured_sha") == C_MEASURED,
            "C checkpoint report identity")
    require(c_report.get("lock", {}).get("status") == "LOCKED"
            and c_report.get("lock", {}).get("pick") == "C5", "C checkpoint lock")
    require(c_report.get("discovery_sha256") == DIGESTS["discovery"],
            "C report discovery digest")
    commit_time = parse_utc(git(repo, "show", "-s", "--format=%cI", C_COMMIT).decode().strip())
    discovery_time = datetime.fromtimestamp((private / "discovery.json").stat().st_mtime,
                                            timezone.utc)
    confirmation_time = datetime.fromtimestamp((private / "confirmation.json").stat().st_mtime,
                                               timezone.utc)
    require(discovery_time < commit_time < confirmation_time,
            "lock commit must precede first confirmatory read")
    source = (SUPPORT / "assess.py").read_text(encoding="utf-8")
    i_lock = source.index("locked=read(lock,lock_sha)")
    i_verify = source.index("need(locked==encode(report)")
    i_hl = source.index('ds.update({g:load(g) for g in ("H","L","X")})')
    require(i_lock < i_verify < i_hl, "assess.py lock-before-H/L order")
    return {
        "c_checkpoint_commit": C_COMMIT,
        "c_checkpoint_commit_utc": commit_time.isoformat(),
        "c_checkpoint_measured_sha": C_MEASURED,
        "c_checkpoint_report_stage": c_report["stage"],
        "c_checkpoint_lock": c_report["lock"],
        "c_checkpoint_discovery_sha256": c_report["discovery_sha256"],
        "discovery_mtime_utc": discovery_time.isoformat(),
        "confirmation_mtime_utc": confirmation_time.isoformat(),
        "lock_file_verified_before_hl_load": True,
        "original_confirmation_sha256": DIGESTS["confirmation"],
        "evidence": ("Git commit 6dea927 is an ancestor of the revision and its report "
                     "contains the verified LOCKED/C5 discovery digest; the discovery file "
                     "mtime precedes the lock commit, which precedes confirmation.json; the "
                     "frozen confirm program checks the lock receipt before loading H/L/X."),
        "gap": ("Original filesystem mtimes and the frozen code order are the surviving "
                "receipts; there is no separate OS syscall trace of the first H/L read."),
    }


def association_class(att, resp):
    if att == 1 and resp == 1:
        return "1:1"
    if att == 1 and resp == 0:
        return "1:0"
    if att > 1 and resp == 1:
        return "N:1"
    if att == 1 and resp > 1:
        return "1:N"
    if att > 1 and resp > 1:
        return "N:M"
    if att == 0:
        return "0:0"
    return "ambiguous"


def compute_accounting(private, full2, build_audit):
    private = Path(private)
    full2 = Path(full2)
    require(sha((private / "inputs.json").read_bytes()) == DIGESTS["inputs"],
            "inputs digest")
    require(build_audit.get("inputs_sha256") == DIGESTS["inputs"], "build audit input binding")
    require(build_audit.get("checks") == {"reconciled": True, "screen_verified": True,
                                          "controls_passed": True}, "build checks")
    groups = {g: read_jsonl(private / (g + ".jsonl")) for g in ("Z", "Adapt", "H", "L", "X")}
    rows = {}
    groups_rows = {}
    for g, items in groups.items():
        for row in items:
            rows[row["page"]] = row
            groups_rows.setdefault(g, []).append(row)
    events_by = {}
    counts = Counter()
    for line in (full2 / "events.jsonl").open(encoding="utf-8"):
        if not line.strip():
            continue
        e = json.loads(line)
        events_by.setdefault(e["page_id"], []).append(e)
        if e["stage"] == "request":
            counts["request_" + e["state"]] += 1
            if e["state"] == "begin":
                counts["request_begin_trial2"] += int(e.get("trial") == 2)
        elif e["stage"] == "response":
            counts["response_" + e["state"]] += 1
    details_methods = Counter()
    details_total = 0
    details_ok = 0
    skipped_regions = {}
    repaired_skipped = 0
    assoc = Counter()
    nm = []
    fallback_entries = 0
    for uid, row in rows.items():
        events = events_by[uid]
        page_dir = full2 / uid
        repair = (E.repair_binding(page_dir)
                  if (page_dir / "apply-receipt.json").exists() else None)
        binding = repair["binding"] if repair else None
        paired = E.pair_attempts(events, repair.get("pairs") if repair else None)
        trace = read_json(page_dir / "trace.json")
        details = ((trace.get("extra") or {}).get("recovery") or {}).get("region_details") or {}
        if not isinstance(details, dict):
            details = {}
        details_total += len(details)
        for detail in details.values():
            details_methods[detail.get("method")] += 1
            details_ok += int(detail.get("ok") is True)
        skipped = [e for e in events if e["stage"] == "request" and e["state"] == "skipped"]
        skipped_regions[uid] = {r for e in skipped for r in (e.get("regions") or [])}
        if repair and skipped:
            repaired_skipped += len(skipped)
        slots = {c["slot"] for c in row["crops"]}
        attempts = []
        for a in paired["attempts"]:
            regions = list(binding.get(a["begin_event"], a["regions"])) if binding else list(a["regions"])
            slot = None
            if a["trial"] == 1 and len(regions) == 1 and regions[0] in slots:
                slot = regions[0]
            attempts.append((a, slot, regions))
        for slot in slots:
            known = [a for a, s, _ in attempts if s == slot]
            rec = 1 if slot in details else 0
            rec_ok = 1 if slot in details and details[slot].get("ok") is True else 0
            att = len(known) + rec
            resp = sum(1 for a in known if a["state"] in ("ok", "error")) + rec_ok
            cls = association_class(att, resp)
            assoc[cls] += 1
            if cls == "N:M":
                nm.append({"page_group": row["group"], "slot": slot,
                           "attempts": att, "responses": resp})
        for e in events:
            if e.get("trial") == 2 and e["stage"] == "select" and e["state"] == "ok":
                for ref in e.get("objects", []):
                    if ref.get("role") == "assembly_settings":
                        obj = E.object_json(full2, ref["sha256"])
                        if "entries" in obj:
                            fallback_entries += len(obj["entries"])
    skipped_total = sum(counts.get("request_skipped", 0) for _ in [0])
    skipped_resumed = 0
    for uid, regions in skipped_regions.items():
        if not regions:
            continue
        trace = read_json(full2 / uid / "trace.json")
        details = ((trace.get("extra") or {}).get("recovery") or {}).get("region_details") or {}
        skipped_resumed += sum(1 for r in regions if r in details)
    pages = len(rows)
    sources = len({r["source"] for r in rows.values()})
    crops = sum(len(r["crops"]) for r in rows.values())
    logical = crops + fallback_entries
    starts = counts.get("request_begin", 0) + details_total
    event_responses = counts.get("response_ok", 0) + counts.get("response_error", 0)
    sdk_retry_attempts = 0
    for uid, events in events_by.items():
        sdk_retry_attempts += sum(1 for e in events if e["stage"] == "request"
                                  and e["state"] == "begin" and (e.get("attempt") or 1) > 1)
    extras = starts - logical
    compat = details_methods.get("compat", 0)
    resume = details_methods.get("resume", 0)
    resume_retry = resume - skipped_resumed
    expected_extras = sdk_retry_attempts + compat + resume_retry
    a = build_audit.get("A", {})
    require(counts.get("request_begin") == a["requests"]["begin"] == 30571, "begin count")
    require(counts.get("response_ok") == a["requests"]["response_ok"] == 30564, "ok count")
    require(counts.get("response_error") == a["requests"]["response_error"] == 7, "error count")
    require(counts.get("request_skipped") == a["requests"]["skipped_events"] == 13,
            "skipped count")
    require(sdk_retry_attempts == a["requests"]["sdk_retry_attempts"] == 4,
            "SDK retry count")
    require(details_total == a["recovery"]["missing_attempts"] == 15, "recovery count")
    require(compat == a["recovery"]["compat_cli"] == 2
            and resume == a["recovery"]["resume_http"] == 13, "recovery method counts")
    require(fallback_entries == a["fallback_obligations"] == 2, "fallback count")
    require(pages == a["pages"] == 1651 and sources == a["sources"] == 933,
            "page/source inventory")
    require(crops == a["crop_entries"]["total"] == a["initial_obligations"] == 30577,
            "crop inventory")
    require(logical == a["logical_obligations"] == 30579, "logical obligations")
    require(starts == a["physical_starts"]["total"] == 30586, "physical starts")
    require(event_responses + details_total == starts, "response conservation")
    require(extras == 7 and expected_extras == extras, "extra-attempt decomposition")
    require(assoc == Counter({"1:1": 30574, "N:M": 3}),
            "association inventory")
    require(sum(x["attempts"] for x in nm) == 10, "N:M attempt inventory")
    require(details_ok == details_total, "all recovery details closed")
    return {
        "pages": pages, "sources": sources, "crops": crops,
        "logical_obligations": logical, "fallback_obligations": fallback_entries,
        "physical_starts": starts, "event_request_begins": counts["request_begin"],
        "event_response_ok": counts["response_ok"],
        "event_response_error": counts["response_error"],
        "event_skipped_events": counts["request_skipped"],
        "sdk_retry_attempts": sdk_retry_attempts,
        "resume_http": resume, "compat_cli": compat,
        "skipped_resumed": skipped_resumed, "repaired_skipped_events": repaired_skipped,
        "association": dict(assoc),
        "nm_obligations": nm, "nm_attempts": sum(x["attempts"] for x in nm),
        "one_to_one_obligations": assoc["1:1"],
        "extra_attempts": extras,
        "extra_decomposition": {"sdk_retries": sdk_retry_attempts,
                                "compat_cli": compat,
                                "resume_after_aborted": resume_retry},
        "physical_attempts_closed": event_responses + details_total,
        "unclosed_physical_attempts": 0,
        "build_audit_reconciled": True,
        "evidence": ("A reopened raw events, traces and sealed slot rows; event begins "
                     "30,571 + 15 unrecorded recovery attempts = 30,586 physical starts; "
                     "30,577 initial crops + 2 fallback obligations = 30,579 obligations; "
                     "30,574 one-to-one and 3 N:M obligations (10 starts) plus 2 fallback "
                     "(2 starts) reproduce 30,586; 30,564 ok + 7 error event responses + "
                     "15 closed recovery responses = 30,586."),
        "limitations": ("Transport-level closure is not output correctness. The 13 skipped "
                        "events comprise 12 unsent X-page obligations later resumed plus one "
                        "page-138 skipped event whose region is covered by sealed "
                        "reattribution of an existing duplicate response; no new call added."),
    }


def compute_teacher_split(private, full2, strict):
    """Posthoc aggregate only: C5 strict W by teacher primary grammar category."""
    from scripts.r008.report import (CATEGORY_PRIORITY, grammar_flags,
                                     primary_category, read_response_content)
    from opportunity import parse
    private = Path(private)
    full2 = Path(full2)
    entries = read_jsonl(private / "entries_private.jsonl")
    groups = {g: read_jsonl(private / (g + ".jsonl")) for g in ("Z", "Adapt", "H", "L", "X")}
    credits = {}
    for g, rows in groups.items():
        for row in rows:
            earns, _union = parse(row)
            for slot, (_plain, robust) in earns.items():
                credits[(row["page"], slot)] = robust
    out = {}
    views = {"DISC": ("Z", "Adapt"), "HL": ("H", "L"),
             "MAIN": ("Z", "Adapt", "H", "L"), "ALL": ("Z", "Adapt", "H", "L", "X")}
    for view, names in views.items():
        cats = {c: {"slots": 0, "W_ms": 0.0} for c in CATEGORY_PRIORITY}
        total_w = 0.0
        total_slots = 0
        for row in entries:
            if row["group"] not in names or row["code"] != "C5" or not row["clean"]:
                continue
            credit = credits.get((row["page"], row["slot"]))
            if credit is None:
                continue
            flags = grammar_flags(read_response_content(full2, row["page"], row["slot"]))
            cat = primary_category(flags)
            cats[cat]["slots"] += 1
            cats[cat]["W_ms"] += credit / 1_000_000
            total_w += credit / 1_000_000
            total_slots += 1
        strict_w = next(r for r in strict["views"][view]["strict"]["rows"]
                        if r["code"] == "C5")["W_ms"]
        require(abs(total_w - strict_w) < 1e-6, "teacher split total != strict W " + view)
        out[view] = {
            "categories": {c: {"slots": v["slots"], "W_ms": round(v["W_ms"], 6)}
                           for c, v in cats.items() if v["slots"]},
            "total_slots": total_slots, "total_W_ms": round(total_w, 6),
            "strict_C5_W_ms": strict_w,
        }
    return {
        "scope": ("posthoc teacher grammar on locked C5; response text never enters routing, "
                  "ranking, screening or acceptance"),
        "rules_priority": list(CATEGORY_PRIORITY),
        "views": out,
    }


def synthetic_confusables():
    """The two published confusable patterns plus the normal synthetic control."""
    from screen import classify
    out = []
    cases = {
        "normal_two_rows": list(range(10, 130, 10)),
        "confusable_two_columns": list(range(10, 70, 10)) + list(range(130, 190, 10)),
        "confusable_three_cells": [10, 20, 30, 40, 85, 95, 105, 115, 157, 167, 177, 187],
    }
    for title, starts in cases.items():
        pixels = bytes(20 if (8 <= y < 16 or 24 <= y < 32)
                       and any(i <= x < i + 6 for i in starts)
                       else 255 for y in range(40) for x in range(200))
        result = classify(label="body", scheduled=True, pixels=pixels, w=200, h=40)
        out.append({"name": title, "code": result.code, "reason": result.reason,
                    "bands": result.bands})
    return out


def strict_summary(strict):
    rows = {}
    for view in ("DISC", "HL", "MAIN", "ALL"):
        v = strict["views"][view]
        old = next(r for r in v["original"]["rows"] if r["code"] == "C5")
        new = next(r for r in v["strict"]["rows"] if r["code"] == "C5")
        old_wall = v["original"]["wall_ms"]
        new_wall = v["strict"]["wall_ms"]
        rows[view] = {
            "original_wall_ms": old_wall, "strict_E_ms": new_wall,
            "container_excess_ms": old_wall - new_wall,
            "C5_W_ms": new["W_ms"], "C5_F_ms": v["strict"]["screen_ms"],
            "C5_c_star_ms": new["break_even_ms"], "C5_G_ms": new["net_ms"],
            "C5_J_ms": new["robust_ms"],
            "C5_W_over_E": v["strict_on_real_E"]["W_over_E"],
            "C5_W_over_original_container": old["W_ms"] / old_wall if old_wall else None,
            "strict_pages": v["strict"]["pages"], "strict_sources": v["strict"]["sources"],
            "effects": v["effects"], "reasons": v["reasons_pages_nonexclusive"],
            "known_windows": v["known_windows"],
            "known_duration_ms": v["known_duration_ms"],
            "known_union_ms": v["known_union_ms"],
            "known_overlap_ms": v["known_overlap_ms"],
        }
    return rows


def import_audit(repo):
    files = ["scripts/r008/clock_audit.py", "scripts/r008/finalize_r008.py",
             "tests/test_r008_clock_audit.py"]
    bad = []
    for rel in files:
        tree = ast.parse((Path(repo) / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name in FORBIDDEN_IMPORTS:
                    bad.append(rel + ":" + name)
    require(not bad, "forbidden model/network import in revision code: " + repr(bad))
    return {"files_checked": files, "forbidden_imports": [], "model_or_network_imports": 0}


def run_tests(repo, audit_dir):
    repo = Path(repo)
    audit_dir = Path(audit_dir)
    suites = {
        "clock_audit": ["-m", "unittest", "tests.test_r008_clock_audit"],
        "adapter_rerun": ["-m", "unittest", "tests.test_r008_adapter"],
        "support_opportunity_rerun": ["task/R008/support/test_opportunity.py"],
        "support_assess_rerun": ["task/R008/support/test_assess.py"],
    }
    receipt = {}
    env = dict(os.environ, PYTHONUTF8="1")
    for name, args in suites.items():
        command = [sys.executable, "-B", "-X", "utf8", *args]
        proc = subprocess.run(command, cwd=repo, capture_output=True, timeout=300, env=env)
        text = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
        (audit_dir / ("revision_test_" + name + ".log")).write_bytes(text.encode("utf-8"))
        match = re.search(r"Ran (\d+) tests? in", text)
        ran = int(match.group(1)) if match else None
        skipped = 0
        mskip = re.search(r"skipped=(\d+)", text)
        if mskip:
            skipped = int(mskip.group(1))
        ok = proc.returncode == 0 and "OK" in text
        receipt[name] = {"run": ran, "passed": (ran - skipped) if ok and ran is not None else 0,
                         "failed": 0 if ok else 1, "skipped": skipped,
                         "exit": proc.returncode, "ok": ok}
        require(ok and ran is not None, "revision test suite failed: " + name)
    return receipt


def build_receipt(args):
    repo = Path(args.repo).resolve()
    private = Path(args.private).resolve()
    full2 = Path(args.full2).resolve()
    audit_dir = Path(args.audit_dir).resolve()
    clock_path = Path(args.clock).resolve()
    proof_audit_path = Path(args.proof_audit).resolve()
    measured = git(repo, "rev-parse", "HEAD").decode().strip()
    require(re.fullmatch("[0-9a-f]{40}", measured) and measured not in (OLD_HEAD, BASE),
            "measured revision")
    require(not git(repo, "status", "--porcelain").strip(),
            "commit revision code before finalizing; worktree must be clean")
    for name, path in (("inputs", private / "inputs.json"),
                       ("discovery", private / "discovery.json"),
                       ("confirmation", private / "confirmation.json"),
                       ("events", full2 / "events.jsonl"),
                       ("pages", full2 / "pages.jsonl"),
                       ("run", full2 / "run.json"),
                       ("index", full2 / "index.json")):
        require(sha(path.read_bytes()) == DIGESTS[name], "evidence digest " + name)
    build_audit = read_json(private / "build_audit.json")
    strict_bytes = clock_path.read_bytes()
    strict = json.loads(strict_bytes.decode("utf-8"))
    require(strict.get("schema") == "strict-clock-v1" and strict.get("pick") == "C5",
            "strict clock schema/pick")
    for key in ("inputs", "discovery", "confirmation"):
        require(strict.get(key + "_sha") == DIGESTS[key], "strict clock binding " + key)
    require(strict.get("decision") in ("PROPOSE_PILOT", "HOLD"), "strict decision")
    proof_audit_bytes = proof_audit_path.read_bytes()
    proof = json.loads(proof_audit_bytes.decode("utf-8"))
    require(proof.get("schema") == "hd.r008.clock-adapter-audit.v1", "proof audit schema")
    require(proof.get("outputs_verified") is True and not proof.get("required_failures"),
            "clock proof adapter failed")
    require(proof.get("pages") == 1651 and proof.get("windows") == 30571,
            "clock proof counts")
    require(proof.get("window_provenance_mismatches") == 0, "window provenance")
    require(proof.get("e", {}).get("reconciled") is True, "historical E reconciliation")
    require(proof.get("concurrency", {}).get("overlap_pairs") == 0,
            "request overlap")
    require(strict.get("e_reconciled") is True, "strict tool E reconciliation")

    accounting = compute_accounting(private, full2, build_audit)
    lock = check_lock(repo, private)
    teacher_split = compute_teacher_split(private, full2, strict)
    confusables = synthetic_confusables()
    imports = import_audit(repo)
    tests = run_tests(repo, audit_dir)
    control_receipt = build_audit.get("synthetic_controls") or {}
    controls_ok = (control_receipt.get("passed") is True
                   and control_receipt.get("passed_count") == 21
                   and build_audit.get("network_guard_attempts") == 0
                   and not build_audit.get("forbidden_modules_before"))
    require(controls_ok, "R008 synthetic controls")
    zero_ledger = read_json(repo / "reports/r008/results.json").get("zero_model_ledger") or {}
    zeros_ok = all(v == 0 for k, v in zero_ledger.items() if k != "cpu_screen_seconds")
    require(zeros_ok, "R008 zero-model ledger")
    side_channel = any(r.get("name") == "side_channel_rejected" and r.get("passed") is True
                       for r in control_receipt.get("receipts", []))
    require(side_channel, "routing side-channel control")

    clock_provenance = (proof.get("outputs_verified") is True
                        and proof.get("e", {}).get("reconciled") is True
                        and proof.get("window_provenance_mismatches") == 0
                        and proof.get("concurrency", {}).get("overlap_pairs") == 0
                        and strict.get("e_reconciled") is True)
    accounting_ok = accounting["build_audit_reconciled"]
    lock_ok = bool(lock["lock_file_verified_before_hl_load"])
    isolation_ok = lock_ok and side_channel and zeros_ok
    zero_new_calls_ok = zeros_ok and not imports["model_or_network_imports"]
    control_tests_ok = controls_ok and all(v["ok"] for v in tests.values())
    checks = {
        "accounting": accounting_ok,
        "clock_provenance": clock_provenance,
        "lock_before_confirmation": lock_ok,
        "isolation": isolation_ok,
        "zero_new_calls": zero_new_calls_ok,
        "control_tests": control_tests_ok,
    }
    require(set(checks) == set(CHECKS), "check set")
    strict_positive = (strict["decision"] == "PROPOSE_PILOT"
                       and strict.get("strict_first_is_c5") is True
                       and strict.get("diagnostic_order", [None])[0] == "C5")
    status = "COMPLETE" if all(checks.values()) else "PARTIAL"
    decision = "PROPOSE_PILOT" if (status == "COMPLETE" and strict_positive) else "HOLD"
    if strict_positive and all(checks.values()) is False:
        decision = "HOLD"
    old = read_json(repo / "reports/r008/results.json")
    require(old.get("base_sha") == BASE and old.get("measured_sha") == ORIGINAL_MEASURED,
            "original report identity")
    old["original_measured_sha"] = ORIGINAL_MEASURED
    old["measured_sha"] = measured
    old["status"] = status
    old["decision"] = decision
    old["strict_clock"] = strict
    old["strict_clock_sha256"] = sha(strict_bytes)
    old["strict_clock_proof_sha256"] = proof.get("proof_sha256")
    old["clock_adapter_audit_sha256"] = sha(proof_audit_bytes)
    old["strict_summary"] = strict_summary(strict)
    old["teacher_credit_split"] = teacher_split
    old["confusable_screen_examples"] = confusables
    old["revision"] = {
        "schema": "hd.r008.revision.v1", "generated_utc": datetime.now(timezone.utc).isoformat(),
        "original_report_head": OLD_HEAD, "original_measured_sha": ORIGINAL_MEASURED,
        "audit_measured_sha": measured, "audit_code_sha256": proof.get("code_sha256"),
        "specialist_finalize_sha256": sha((repo / "scripts/r008/finalize_r008.py").read_bytes()),
        "strict_clock_path_private": True,
        "accounting": accounting, "lock_before_confirmation": lock,
        "teacher_credit_split_scope": teacher_split["scope"],
        "confusables": confusables, "import_audit": imports,
        "tests": tests, "r008_controls": {"passed": control_receipt.get("passed_count"),
                                          "network_guard_attempts":
                                              build_audit.get("network_guard_attempts")},
        "remaining_gaps": [
            "Benchmark already exposed in earlier rounds; not fresh blind generalization.",
            "No independent crop-level GT; teacher composition is diagnostic only, not truth.",
            "Three X diagnostic pages are downgraded (one overrun, two missing recovery timelines); "
            "they carry no C5 W credit; all DISC/HL/MAIN C5 credit unchanged.",
            "File mtimes and code order are the surviving lock-order receipts; no syscall trace.",
        ],
    }
    old["tests_receipt"] = dict(old.get("tests_receipt") or {},
                                revision_clock_audit=tests["clock_audit"],
                                revision_adapter=tests["adapter_rerun"],
                                revision_support_opportunity=tests["support_opportunity_rerun"],
                                revision_support_assess=tests["support_assess_rerun"])
    old["r009_entry"] = {
        "prior_head": OLD_HEAD, "candidate": "C5",
        "clock_sha": sha(strict_bytes), "decision": decision, "checks": checks,
        "check_evidence": {
            "accounting": {k: accounting[k] for k in (
                "pages", "sources", "crops", "logical_obligations", "fallback_obligations",
                "physical_starts", "association", "nm_attempts", "extra_attempts",
                "extra_decomposition", "physical_attempts_closed",
                "unclosed_physical_attempts")} | {
                "evidence": accounting["evidence"], "limitations": accounting["limitations"],
                "inputs_sha256": DIGESTS["inputs"], "events_sha256": DIGESTS["events"]},
            "clock_provenance": {
                "decision": strict["decision"], "strict_first_is_c5":
                    strict.get("strict_first_is_c5"),
                "e_reconciled": strict.get("e_reconciled"),
                "historical_sum_ns": strict.get("historical_sum_ns"),
                "original_E_target_ns": strict.get("original_E_target_ns"),
                "proof_sha256": proof.get("proof_sha256"),
                "bound_evidence_sha256": proof.get("bound_evidence_sha256"),
                "concurrency_evidence_sha256": proof.get("concurrency_evidence_sha256"),
                "clock_adapter_audit_sha256": sha(proof_audit_bytes),
                "strict_clock_sha256": sha(strict_bytes),
                "pages": proof.get("pages"), "windows": proof.get("windows"),
                "window_provenance_mismatches": proof.get("window_provenance_mismatches"),
                "request_overlap_pairs": proof.get("concurrency", {}).get("overlap_pairs"),
                "same_tick_touching_boundaries":
                    proof.get("concurrency", {}).get("same_tick_touching_boundaries"),
                "overrun_pages": proof.get("containment", {}).get("overrun_count"),
                "overrun_by_group": dict(Counter(
                    x["group"] for x in proof.get("containment", {}).get("overrun_pages", []))),
                "missing_attempt_pages": proof.get("containment", {}).get("missing_count"),
                "missing_attempts_total": sum(
                    x.get("missing_attempts", 0)
                    for x in proof.get("containment", {}).get("missing_attempt_pages", [])),
                "missing_by_group": dict(Counter(
                    x["group"] for x in proof.get("containment", {}).get("missing_attempt_pages", []))),
                "all_effects": strict["views"]["ALL"]["effects"],
                "disc_effects": strict["views"]["DISC"]["effects"],
                "hl_effects": strict["views"]["HL"]["effects"],
                "main_effects": strict["views"]["MAIN"]["effects"],
                "tests": tests["clock_audit"],
                "evidence": ("All 1,651 page E values came from original perf_counter trace "
                             "decimals; all 30,571 request windows reproduce sealed windows "
                             "from original paired events; the frozen audit tool recomputed "
                             "the old sealed confirmation and produced the strict views."),
                "gap": ("Three X pages lack complete explicit timelines (one overrun, two "
                        "missing recovery attempts) and are correctly downgraded; none had C5 "
                        "W credit, so DISC/HL/MAIN C5 credit is unchanged."),
            },
            "lock_before_confirmation": lock,
            "isolation": {
                "routing_inputs": ["label", "scheduled", "pixels", "w", "h"],
                "side_channel_control_passed": side_channel,
                "gt_read_scope": ("R008 build only hashed the GT file for identity; it did not "
                                  "parse GT into routing, screening or ranking."),
                "hl_read_order": ("Frozen assess.py verifies the sealed discovery lock before "
                                  "loading H/L/X; teacher grammar was posthoc after the lock."),
                "limit": ("The 1,651-page benchmark was already used in earlier rounds; this "
                          "is not fresh blind data."),
            },
            "zero_new_calls": {
                "r008_new_v4": 0, "r008_new_v09b": 0, "r008_training": 0,
                "r008_small_model_infer": 0, "r008_official_score": 0,
                "revision_new_calls": 0, "forbidden_imports": imports["forbidden_imports"],
                "new_code_files_checked": imports["files_checked"],
                "tests_passed": all(v["ok"] for v in tests.values()),
            },
            "control_tests": {
                "r008_synthetic_controls": build_audit.get("synthetic_controls", {}).get("passed_count"),
                "r008_controls_passed": build_audit.get("synthetic_controls", {}).get("passed"),
                "network_guard_attempts": build_audit.get("network_guard_attempts"),
                "revision_tests": tests,
                "windows_package_offline_checks": "101 ran, 100 passed, 1 directory-link skip; "
                                                  "recorded in the private package_verify.log",
                "note": ("Unit and synthetic controls show implementation integrity, not OCR "
                         "accuracy or real-model performance."),
            },
        },
    }
    output = repo / "reports/r008/results.json"
    output.write_text(json.dumps(old, ensure_ascii=False, sort_keys=True, indent=2,
                                 allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    summary = {
        "measured_sha": measured, "status": status, "decision": decision,
        "checks": checks, "r009_entry": old["r009_entry"],
        "strict_summary": old["strict_summary"],
        "teacher_credit_split": teacher_split, "confusables": confusables,
        "tests": tests, "accounting": accounting, "lock": lock,
    }
    (audit_dir / "r008_final_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8", newline="\n")
    print("R008_FINAL", status, decision, "measured", measured,
          "r009_entry", old["r009_entry"]["decision"], "checks", checks)
    return old


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--full2", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--clock", type=Path, required=True)
    parser.add_argument("--proof-audit", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        build_receipt(args)
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print("R008_FINAL_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
