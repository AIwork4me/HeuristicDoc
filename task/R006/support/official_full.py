"""Private R006 judge. Run from the HeuristicDoc root, once per frozen prediction arm.

run --gate PASS --gt GT --pred MD_DIR --out NEW_DIR --arm P0R|V0|Vstar
verify --gate PASS --evaluation NEW_DIR --metrics REVIEWED_MAP --out NEW_CARD.json --arm P0R|V0|Vstar

Use the scored/receipt.json digest in the map described in docs/OMNI_EVAL.md.
No inference, dataset repair, implicit reviewer attestations or publication verdict.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path.cwd().resolve()
if not (ROOT / "scripts/omni_eval.py").is_file():
    ROOT = Path(__file__).resolve().parents[3]
if not all((ROOT / "scripts" / name).is_file() for name in ("omni_eval.py", "scorecard.py")):
    raise ImportError("Run from the HeuristicDoc root")
sys.path.insert(0, str(ROOT))
from scripts import omni_eval as omni, scorecard as card
sys.path.insert(0, str(Path(__file__).resolve().parent))
import official_doctor as doctor
if any(Path(module.__file__).resolve().parent != ROOT / "scripts" for module in (omni, card)):
    raise ImportError("Unexpected evaluator module")

ARMS = ("P0R", "V0", "Vstar")
SIX = {"overall", "text_edit", "cdm", "teds", "teds_s", "order_edit"}
require, read, sha = card.require, card.read, omni.sha


def load(path):
    raw = read(path)
    return json.loads(raw, object_pairs_hook=card.unique), sha(raw)


def gate_info(path):
    gate, digest = load(path)
    require(gate["status"] == "PASS", "gate")
    require(re.fullmatch(re.escape(omni.IMAGE) + r"@sha256:[0-9a-f]{64}", gate["image"]), "image")
    require(gate["wrapper_sha256"] == sha(read(Path(omni.__file__))), "wrapper")
    require(gate["config_sha256"] == sha(omni.CONFIG.encode()), "config")
    require(gate.get("scope") == "synthetic_only" and gate.get("smoke_only") is True, "S0 scope")
    require(gate.get("doctor_sha256") == sha(read(Path(doctor.__file__))), "S0 doctor")
    for key in ("s0_sha256", "review_sha256"):
        require(re.fullmatch(r"[a-f0-9]{64}", gate.get(key, "")), "missing S0 review")
    require(gate.get("docker_endpoint"), "missing local Docker endpoint")
    require(set(gate.get("metrics", {})) == set(doctor.CASES), "missing S0 controls")
    for v in gate["metrics"].values():
        require(set(v) == SIX, "incomplete S0 values")
        for key, value in v.items():
            high = 1 if key.endswith("_edit") else 100
            require(type(value) in (float,int) and 0 <= value <= high, "invalid S0 number")
        require(abs(v["overall"] - ((1-v["text_edit"])*100+v["cdm"]+v["teds"])/3) < 1e-6, "S0 Overall")
    doctor.compare(gate["metrics"])
    return gate, digest


@contextmanager
def local_docker(gate):
    require(not os.environ.get("DOCKER_HOST"), "unexpected DOCKER_HOST")
    endpoint = subprocess.run(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        capture_output=True, text=True, check=True, timeout=30,
    ).stdout.strip()
    require(endpoint.startswith(("npipe:////./pipe/", "unix:///"))
            and "\n" not in endpoint and "\r" not in endpoint, "local endpoint")
    require(gate.get("docker_endpoint", endpoint) == endpoint, "endpoint changed")
    # Pin this process to the checked endpoint while the repository wrapper runs.
    previous = {k: os.environ.pop(k, None) for k in ("DOCKER_CONTEXT", "DOCKER_HOST")}
    try:
        os.environ["DOCKER_HOST"] = endpoint
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def binding(root, arm, gate, digest):
    """Recheck the exact plan and executed artifacts, including logs at completion."""
    plan, scored = root / "preflight", root / "scored"
    require(all(p.is_dir() and not p.is_symlink() for p in (root, plan, scored)), "directories")
    prepared, plan_hash = load(plan / "receipt.json")
    raw = read(scored / "receipt.json")
    executed, logs = card.verify(scored, raw)
    require(prepared["status"] == "prepared", "preflight")
    for key in ("image", "wrapper_sha256", "config_sha256"):
        require(gate[key] == executed[key], "gate mismatch")
    for key in ("image", "wrapper_sha256", "config_sha256", "protocol", "pages",
                "dataset_revision", "gt_sha256", "predictions_sha256"):
        require(prepared[key] == executed[key], "plan mismatch")
    for name in ("config.yaml", "predictions.json"):
        require(read(plan / name) == read(scored / name), "inputs changed")
    return dict(arm=arm, status="completed_needs_review", gate_sha256=digest,
                gt_sha256=executed["gt_sha256"], dataset_revision=executed["dataset_revision"],
                preflight_receipt_sha256=plan_hash, receipt_sha256=sha(raw),
                scorecard_sha256=sha(read(Path(card.__file__))), logs_sha256=logs,
                predictions_sha256=executed["predictions_sha256"], image=executed["image"],
                pages=executed["pages"], config_sha256=executed["config_sha256"],
                wrapper_sha256=executed["wrapper_sha256"])


def run(gate, gt, pred, out, arm):
    require(arm in ARMS, "arm")
    require(not out.resolve().is_relative_to(pred.resolve()), "output inside predictions")
    out.mkdir(parents=True, exist_ok=False)
    stage = "gate"
    status = out / "status.json"
    status.write_bytes(omni.encode(dict(arm=arm, status="started")))
    try:
        spec, digest = gate_info(gate)
        stage = "preflight"
        prepared = omni.evaluate(gt, pred, out / "preflight", image=spec["image"])
        require(prepared["status"] == "prepared", "preflight status")
        signature = prepared["predictions_sha256"]
        stage = "local_runtime"
        with local_docker(spec):
            require(gate_info(gate)[1] == digest, "gate changed")
            stage = "scoring"
            omni.evaluate(gt, pred, out / "scored", image=spec["image"],
                          run=True, expect_predictions=signature)
        stage = "artifact_check"
        require(gate_info(gate)[1] == digest, "gate changed")
        result = binding(out, arm, spec, digest)
        require(result["predictions_sha256"] == signature, "prediction signature")
    except (Exception, KeyboardInterrupt) as exc:
        # Keep wrapper receipts and private logs, even after an interrupted evaluation.
        status.write_bytes(omni.encode(dict(arm=arm, status="failed", stage=stage,
                                            error_type=type(exc).__name__)))
        raise
    status.write_bytes(omni.encode(result))
    return result


def verify(gate, evaluation, metrics, out, arm):
    require(arm in ARMS, "arm")
    require(not out.resolve().is_relative_to(evaluation.resolve()), "keep scorecard separate")
    spec, digest = gate_info(gate)
    status, status_hash = load(evaluation / "status.json")
    require(status == binding(evaluation, arm, spec, digest), "arm or evidence changed")
    reviewed = card.score(evaluation / "scored", metrics)
    require(reviewed["receipt_sha256"] == status["receipt_sha256"]
            and reviewed["logs_sha256_at_review"] == status["logs_sha256"], "review mismatch")
    values = dict(reviewed["values"])
    if reviewed["overall_source"] == "derived":
        values["overall"] = reviewed["computed_overall"]
    require(set(values) == SIX and reviewed["computed_overall"] is not None, "missing component")
    # Preserve original unknown_metrics, conservative flags and requires_review unchanged.
    result = dict(arm=arm, status="requires_review", six_metrics=values,
                  overall_source=reviewed["overall_source"], scorecard=reviewed,
                  status_sha256=status_hash, evidence=status)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as stream:
        stream.write(omni.encode(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for method, fields in ((run, ("gt", "pred")), (verify, ("evaluation", "metrics"))):
        sub = commands.add_parser(method.__name__)
        sub.set_defaults(method=method)
        sub.add_argument("--arm", required=True, choices=ARMS)
        for field in ("gate", "out", *fields):
            sub.add_argument("--" + field, required=True, type=Path)
    args = vars(parser.parse_args(argv))
    method = args.pop("method")
    try:
        result = method(**args)
    except (Exception, KeyboardInterrupt) as exc:
        # Upstream exception messages may include private document names or paths.
        print(args["arm"], method.__name__, "failed", type(exc).__name__, file=sys.stderr)
        return 1
    print(result["arm"], result["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
