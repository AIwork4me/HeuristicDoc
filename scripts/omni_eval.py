"""Preflight or run the upstream OmniDocBench v1.6_full evaluator, independently of inference."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import unicodedata

DATA_REVISION = "d386947f7fc3bafdcd756c8485845a2f43a19875"
GT_SHA256 = "a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496"
PAGE_COUNT = 1651
IMAGE = "ghcr.io/zeng-weijun/omnidocbench-eval"
CONFIG = """end2end_eval:
  metrics:
    text_block:
      metric: [Edit_dist]
    display_formula:
      metric: [Edit_dist, CDM]
      cdm_workers: 2
    table:
      metric: [TEDS, Edit_dist]
      teds_workers: 2
    reading_order:
      metric: [Edit_dist]
  dataset:
    dataset_name: end2end_dataset
    ground_truth:
      data_path: /workspace/gt_full.json
    prediction:
      data_path: /workspace/data_md/predictions
    match_method: quick_match
    match_workers: 2
    quick_match_truncated_timeout_sec: 300
    match_timeout_sec: 420
    timeout_fallback_max_chunk_span: 10
    timeout_fallback_order_penalty: 0.10
"""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def expected_names(raw: bytes) -> set[str]:
    records = json.loads(raw)
    if not isinstance(records, list) or len(records) != PAGE_COUNT:
        raise ValueError(f"Expected {PAGE_COUNT} pages for v1.6_full")
    names, normalized = set(), set()
    for i, row in enumerate(records):
        try:
            image = row["page_info"]["image_path"]
        except (KeyError, TypeError):
            raise ValueError(f"Missing page_info.image_path at index {i}") from None
        if not isinstance(image, str) or not image.strip():
            raise ValueError(f"Bad image path at index {i}")
        src = PurePosixPath(image.replace("\\", "/"))
        if not src.suffix:
            raise ValueError(f"Image has no extension at index {i}")
        name = src.with_suffix(".md").name
        key = unicodedata.normalize("NFC", name).casefold()
        if key in normalized:
            raise ValueError(f"Ambiguous prediction filename {name}")
        normalized.add(key)
        names.add(name)
    return names


def manifest(gt: Path, pred: Path) -> bytes:
    raw = gt.read_bytes()
    if sha(raw) != GT_SHA256:
        raise ValueError(f"GT bytes do not match pinned v1.6_full ({DATA_REVISION})")
    names = expected_names(raw)
    observed = {p.name for p in pred.iterdir()}
    if observed != names:
        raise ValueError(
            f"Prediction directory mismatch: missing {len(names-observed)} "
            f"{sorted(names-observed)[:3]!r}, extra {len(observed-names)} "
            f"{sorted(observed-names)[:3]!r}"
        )
    hashes = {}
    for name in sorted(names):
        path = pred / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected regular Markdown file: {name}")
        data = path.read_bytes()
        if not data.decode("utf-8-sig").strip() or b"\0" in data:
            raise ValueError(f"Empty or invalid prediction: {name}")
        hashes[name] = sha(data)
    return encode(hashes)


def mount(source: Path, target: str, readonly: bool = True) -> list[str]:
    if any(ch in str(source) for ch in ',\r\n"'):
        raise ValueError("Unsupported character in Docker bind path")
    return ["--mount", f"type=bind,src={source},dst=/workspace/{target}"
            + (",readonly" if readonly else "")]


def execute(command: list[str], log: Path) -> None:
    with log.open("xb") as stream:
        subprocess.run(command, check=True, stdout=stream, stderr=subprocess.STDOUT)


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def evaluate(gt: Path, pred: Path, out: Path, image: str | None = None,
             run: bool = False, expect_predictions: str | None = None) -> dict:
    if run or image is not None:
        if not re.fullmatch(re.escape(IMAGE) + r"@sha256:[0-9a-f]{64}", image or ""):
            raise ValueError("Supply --image with the upstream image and a pinned sha256 digest")
    gt, pred, out = gt.resolve(strict=True), pred.resolve(strict=True), out.resolve()
    if out.is_relative_to(pred):
        raise ValueError("Output must be outside the prediction directory")
    if out.exists():
        raise ValueError("Output already exists. Use a new directory for every invocation")
    inventory = manifest(gt, pred)
    if expect_predictions is not None and sha(inventory) != expect_predictions:
        raise ValueError("Predictions changed since the reviewed manifest")
    config = CONFIG.encode()
    out.mkdir(parents=True, exist_ok=False)
    result = out / "result"
    result.mkdir()
    (out / "config.yaml").write_bytes(config)
    (out / "predictions.json").write_bytes(inventory)
    receipt = {
        "protocol": "OmniDocBench/v1.6_full",
        "dataset_revision": DATA_REVISION,
        "gt_sha256": GT_SHA256,
        "pages": PAGE_COUNT,
        "predictions_sha256": sha(inventory),
        "config_sha256": sha(config),
        "wrapper_sha256": sha(Path(__file__).read_bytes()),
        "image": image,
        "started_utc": stamp(),
        "status": "verifying_runtime" if run else "prepared",
    }
    receipt_file = out / "receipt.json"
    receipt_file.write_bytes(encode(receipt))
    if not run:
        return receipt

    base = ["docker", "run", "--rm", "--pull=never", "--network", "none",
            "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--workdir", "/workspace", "--entrypoint", "bash"]
    try:
        execute(base + [image, "-lc", "bash script/verify_repro_runtime.sh"], out / "verify.log")
        receipt["status"] = "executing"
        receipt_file.write_bytes(encode(receipt))
        binds = (mount(gt, "gt_full.json") + mount(pred, "data_md/predictions")
                 + mount(out / "config.yaml", "configs/locked.yaml")
                 + mount(result, "result", readonly=False))
        execute(base + binds + [image, "-c", "python pdf_validation.py --config configs/locked.yaml"],
                out / "evaluation.log")
        if inventory != manifest(gt, pred) or (out / "config.yaml").read_bytes() != config:
            raise ValueError("Inputs changed during evaluation")
        artifacts = {}
        for item in sorted(result.rglob("*")):
            if item.is_symlink():
                raise ValueError("Unexpected symlink in results")
            if item.is_file():
                artifacts[item.relative_to(out).as_posix()] = sha(item.read_bytes())
        if not any(name.endswith(".json") for name in artifacts):
            raise ValueError("Evaluator produced no JSON output. Inspect evaluation.log")
        receipt.update(status="completed_needs_review", artifacts_sha256=artifacts)
    except (OSError, ValueError, subprocess.CalledProcessError, KeyboardInterrupt):
        receipt["status"] = "failed"
        raise
    finally:
        receipt["finished_utc"] = stamp()
        receipt_file.write_bytes(encode(receipt))
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("gt", "pred", "out"):
        parser.add_argument("--" + path, type=Path, required=True)
    parser.add_argument("--image", help=IMAGE + "@sha256:<64 hex chars>")
    parser.add_argument("--run", action="store_true", help="execute with a previously pulled digest")
    parser.add_argument("--expect-predictions", help="predictions_sha256 from a prior receipt")
    args = parser.parse_args()
    try:
        rec = evaluate(**vars(args))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"omni_eval: {exc}", file=sys.stderr)
        return 1
    print(rec["status"], "predictions_sha256", rec["predictions_sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
