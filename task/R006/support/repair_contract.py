"""Offline R006 repair contract. No inference or score computation.

Use route(primary) only on observable first-pass state. The private judge checks
five cases after capture. See test_repair_contract.py for the complete fixture.
The two externally locked hashes bind a pre-run plan and post-run evidence.
Default: no empty predictions. Optional --empty-proof and --empty-lock require
an independent, post-seal judge directory. See the make_proof test fixture.
This does not authenticate the capture service or certify OCR correctness.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sys
from omni_plan import GT

ACTIONS = {"NO_BOX": "full_page_ocr", "EMPTY_RESPONSE": "expand_crop_once",
           "IGNORED_ONLY": "export_header", "PEG_500": "compat_resume",
           "OK": "identity", "UNKNOWN": "stop"}
HISTORICAL = Counter(NO_BOX=1, EMPTY_RESPONSE=1, IGNORED_ONLY=1, PEG_500=2)
BINDINGS = ("phase", "run_id", "config_sha256", "model_sha256")
COMPONENTS = {"text_block", "display_formula", "table", "reading_order"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(key):
    return isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key) is not None


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key")
    return obj


def load(path, expected):
    require(path.is_file() and not path.is_symlink(), "missing or linked evidence")
    raw = path.read_bytes()
    require(sha(raw) == expected, "unsealed evidence")
    return json.loads(raw, object_pairs_hook=unique)


def route(primary):
    """regions lists ALL recognition obligations after native filtering, including skipped."""
    boxes, terminal, regions = (primary[k] for k in ("boxes", "terminal", "regions"))
    require(type(boxes) is int and boxes >= 0 and isinstance(regions, dict), "bad layout")
    require(all(isinstance(k, str) and k.strip() and k != "@full" for k in regions), "bad region key")
    states = set(regions.values())
    if terminal == "ok" and states <= {"ok", "ignored_header", "empty_text"}:
        return "OK"
    if terminal == "blank":
        if boxes == 0 and not regions:
            return "NO_BOX"
        if boxes > 0 and len(regions) == 1 and states == {"empty_text"}:
            return "EMPTY_RESPONSE"
        if boxes > 0 and states == {"ignored_header"}:
            return "IGNORED_ONLY"
    if terminal == "error" and boxes > 0 and "peg500" in states and states <= {
            "ok", "ignored_header", "peg500", "aborted", "skipped", "empty_text"}:
        return "PEG_500"
    return "UNKNOWN"


def checked_md(path, expected, natural=False):
    require(path.is_file() and not path.is_symlink(), "missing or linked Markdown")
    raw = path.read_bytes()
    if natural:
        require(raw == b"" and expected == sha(b""), "not an exact zero-byte prediction")
        return raw
    require(sha(raw) == expected and b"\x00" not in raw and raw.decode("utf-8-sig").strip(),
            "invalid Markdown bytes or digest")
    return raw


def check_page(plan, uid, ref, folder, row, *, pending_judgment=False):
    require(all(row[k] == plan[k] for k in BINDINGS), "mixed run, phase, configuration or model")
    require(row["uid"] == uid and digest(ref["image_sha256"]) and
            row["image_sha256"] == ref["image_sha256"], "wrong input")
    require(row["origin"] == "live_same_run" and row["arm"] == "P0R"
            and row["terminal"] in ("ok", "natural_empty")
            and digest(row["capture_sha256"]), "missing live trace")
    natural = row["terminal"] == "natural_empty"
    p = row["primary"]
    case = route(p)
    require(case != "UNKNOWN" and row["action"] == ACTIONS[case], "unexpected repair")
    if natural:
        require(pending_judgment and case in ("NO_BOX", "EMPTY_RESPONSE") and row.get("all_regions_accounted") is True
                and row.get("errors") == [] and row.get("omitted_regions") == [],
                "failed, incomplete or ineligible natural empty")
    states, before, after = p["regions"], p["responses"], row["resolved"]
    existing = {r for r, state in states.items() if state in ("ok", "ignored_header", "empty_text")}
    require(set(before) == existing and all(digest(v) for v in before.values()), "original responses")
    expected = {"@full"} if case == "NO_BOX" else set(states)
    require(set(after) == expected, "missing or extra recognition regions")
    for region, new in after.items():
        state = states.get(region)
        method = {"peg500": "compat", "skipped": "resume", "aborted": "resume",
                  None: "full_page_ocr"}.get(state, "reuse")
        if case == "EMPTY_RESPONSE":
            method = "expand_crop_once"
        require(new["method"] == method and new["run_id"] == plan["run_id"] and
                digest(new["response_sha256"]), "wrong or stale region source")
        if method == "reuse":
            require(new["response_sha256"] == before[region], "prior successful response changed")
        elif natural:
            require(new["nonempty"] is False and new.get("request_completed") is True
                    and new.get("http_status") == 200 and new.get("text_sha256") == sha(b""),
                    "missing successful empty response")
            # Preserve the actual request result, not just a declared empty string.
            payload = folder / "recovery.response"
            require(payload.is_file() and not payload.is_symlink(), "missing recovery response")
            raw = payload.read_bytes()
            require(raw and sha(raw) == new["response_sha256"], "recovery response not sealed")
            obj = json.loads(raw, object_pairs_hook=unique)
            choices = obj.get("choices", [])
            require(not obj.get("error") and len(choices) == 1 and choices[0].get("finish_reason") == "stop",
                    "invalid or truncated completion")
            message = choices[0]["message"]
            require(message.get("content") == "" and not message.get("refusal") and not message.get("tool_calls"),
                    "nonempty, refused or tool response")
        else:
            require(new["nonempty"] is True, "recovery returned no evidence")
    actual = checked_md(folder / "P0R.md", row["md_sha256"], natural)
    if case == "OK":
        require(actual == checked_md(folder / "P0.md", p["md_sha256"]), "successful P0 changed")
    else:
        require(p["md_sha256"] is None, "failed first pass presented as a success")
    return case


def check_empty_proof(proof, lock, root, seal, index, natural):
    require(proof is not None and digest(lock) and not proof.resolve().is_relative_to(root.resolve()),
            "external judge proof and lock required")
    record = load(proof, lock)
    require(record["gt_sha256"] == GT and record["index_sha256"] == seal
            and record["scope"] == "postseal_no_evaluable_content"
            and isinstance(record["judge"], str) and record["judge"].strip(), "unbound judge")
    start, end = (datetime.fromisoformat(record[k]) for k in ("sealed_utc", "judged_utc"))
    require(start.utcoffset() == end.utcoffset() == timedelta(0) and end > start,
            "judging must follow sealing in UTC")
    require(set(record["pages"]) == set(natural) and natural, "judge cohort mismatch")
    for uid, row in natural.items():
        item = load(proof.parent / (uid + ".judge.json"), record["pages"][uid])
        require(item["uid"] == uid and item["trace_sha256"] == index[uid]
                and item["capture_sha256"] == row["capture_sha256"]
                and item["image_sha256"] == row["image_sha256"], "wrong judge evidence")
        counts = item["evaluable_counts"]
        require(set(counts) == COMPONENTS and all(type(v) is int and v == 0 for v in counts.values())
                and item["all_categories_checked"] is True and item["ambiguous"] is False,
                "truth has evaluable content or unresolved categories")


def check(plan, root, seal, empty_proof=None, empty_lock=None):
    require(plan["phase"] in ("five", "full") and all(digest(plan[k]) for k in BINDINGS[1:]),
            "invalid lock")
    pages = plan["pages"]
    require(len(pages) == 5 and all(digest(k) for k in pages), "expected five unique UIDs")
    require(Counter(p["issue"] for p in pages.values()) == HISTORICAL, "historical coverage")
    require(not root.is_symlink(), "linked root")
    index = load(root / "index.json", seal)
    require(set(index) == set(pages), "unexpected cohort")
    counts = Counter()
    natural = {}
    for uid, ref in pages.items():
        folder = root / uid
        require(not folder.is_symlink() and folder.resolve().parent == root.resolve(), "linked page")
        row = load(folder / "trace.json", index[uid])
        case = check_page(plan, uid, ref, folder, row, pending_judgment=True)
        require(case in ("OK", ref["issue"]), "different first failure, diagnose separately")
        if row["terminal"] == "natural_empty":
            natural[uid] = row
        counts[case] += 1
    if natural or empty_proof is not None or empty_lock is not None:
        check_empty_proof(empty_proof, empty_lock, root, seal, index, natural)
    return dict(scope="five_cases_only", phase=plan["phase"], checked=5,
                first_pass_ok=counts["OK"], recovered=5-counts["OK"]-len(natural), observed=dict(counts),
                verified_empty=len(natural), empty_proof_sha256=empty_lock,
                config_sha256=plan["config_sha256"], model_sha256=plan["model_sha256"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "root", "out"):
        ap.add_argument("--"+name, type=Path, required=True)
    ap.add_argument("--lock", required=True)
    ap.add_argument("--seal", required=True)
    ap.add_argument("--empty-proof", type=Path)
    ap.add_argument("--empty-lock")
    a = ap.parse_args()
    try:
        result = check(load(a.plan, a.lock), a.root, a.seal, a.empty_proof, a.empty_lock)
        result.update(plan_sha256=a.lock, index_sha256=a.seal)
        with a.out.open("x", encoding="utf-8") as f:
            json.dump(result, f, sort_keys=True, indent=2)
        print("Five-case contract checked. Full-run and source validation still required.")
    except (OSError, ValueError, LookupError, TypeError, AttributeError) as exc:
        print("Rejected five-case evidence:", type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
