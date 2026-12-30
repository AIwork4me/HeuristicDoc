"""R004 · no-warm-up restricted B1 capture driver (R004 only; B0/B1 interfaces untouched).

The R003 ``capture`` command always runs a warm-up folder first, which would spend model calls
outside R004's allowance. This driver reuses the verified R002 server, VRAM sampler and pipeline
construction (``scripts.r002_baseline``) and the R003 B1 recorder and bypass adapters
(``scripts.r003.trace`` / ``scripts.r003.adapters`` / ``scripts.r003.capture.attempt``) unchanged,
and only changes what runs: exactly the ledger-locked check pages, one attempt each, no warm-up,
the first page explicitly recorded as a cold start.

Every page attempt is ledger-reserved and durably written BEFORE the pipeline is invoked. A
refused reservation never reaches the model. Failures, exceptions, interrupts and blank output
all consume their slot; nothing is refunded and nothing is retried.

Order of gates (each refuses before the next does any work): the committed seal
(``scripts.r004.seal``; R004 is sealed), the platform, the ledger (opened and verified against
the sealed runs on disk BEFORE the device is enumerated), the assets, the slots, the tree. Only
then are the device enumerated, the server started and the model loaded.

    python -m scripts.r004 capture --rocm-repo … --server … --assets … --luid … --hip-device ROCm0 \\
        --driver … --bench-id xtx-01 --images runs/r004/check-images --out runs/r004/b1-check
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
import uuid
from importlib import metadata
from pathlib import Path

from scripts import r002_baseline as b0
from scripts.r003.capture import attempt
from scripts.r003.trace import Recorder, load_schema, write
from scripts.r004 import ledger, seal

ROOT = b0.ROOT
LICENSE = ("R004 one-shot diagnosis: six check pairs (original + left +10 % white) of the simulator's first "
           "development source, one B1 attempt each, no warm-up, ledger-reserved. No official GT, no scoring.")
RUN_SCHEMA = "hd.r004.capture.v1"


def add_arguments(ap):
    ap.add_argument("--rocm-repo", type=Path, required=True)
    ap.add_argument("--server", type=Path, required=True)
    ap.add_argument("--assets", type=Path, required=True)
    ap.add_argument("--images", type=Path, required=True, help="flat directory holding the 12 locked check images")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--slots", type=Path, default=ROOT / "config" / "r004" / "slots.json")
    ap.add_argument("--ledger", default=None, help=f"ledger path (default: ${ledger.ENV})")
    for arg in ("luid", "hip-device", "driver", "bench-id"):
        ap.add_argument("--" + arg, required=True)
    ap.add_argument("--port", type=int, default=8118)
    ap.add_argument("--i-confirm-no-warmup", action="store_true", required=True,
                    help="explicit acknowledgement: no warm-up pages will be sent to the model")
    return ap


def refuse(kind, detail=""):
    return SystemExit(f"Refused: {kind}: {detail}" if detail else f"Refused: {kind}")


def main(a):
    # ---- gate 1: the committed seal. Nothing below runs for a sealed round: no device
    # enumeration, no asset verification, no model import, no server, no inference.
    try:
        sealed = seal.assert_capture_open()
    except ledger.Refused as exc:
        raise refuse(exc.kind, exc.detail) from None
    if sys.platform != "win32" or Path.cwd().resolve() != ROOT:
        raise SystemExit("Run from the Git repository root on native Windows")
    ledger_path = a.ledger or os.environ.get(ledger.ENV)
    if not ledger_path:
        raise refuse("ledger_unbound_path", f"bind the ledger through ${ledger.ENV} or --ledger")
    # ---- gate 2: the ledger, before any device work. open_ledger refuses a lost, tampered,
    # corrupt or unknown-spending ledger; the reservation itself re-checks reconcile, binding
    # and agreement with the sealed runs on disk.
    try:
        conn = ledger.open_ledger(ledger_path)
    except ledger.Refused as exc:
        raise refuse(exc.kind, exc.detail) from None
    try:
        return _capture(a, sealed, conn, ledger_path)
    finally:
        conn.close()


def _capture(a, sealed, conn, ledger_path):
    from scripts.r002_memory import dxgi_adapters, target
    enumeration = json.loads(json.dumps(dxgi_adapters(), default=str))
    device = target(enumeration, a.luid)
    a.server = a.server.resolve(strict=True)
    a.assets = a.assets.resolve(strict=True)
    if not (a.rocm_repo / "eval" / "run_eval.py").is_file():
        raise ValueError("Specify the PaddleOCR-VL-ROCm checkout")
    if a.server.name.lower() != "llama-server.exe":
        raise ValueError("Use the checked llama-server.exe")
    lock = b0.verify(a.assets)
    spec, slots_digest = ledger.load_slots(a.slots)
    images = a.images.resolve(strict=True)
    # bind every slot to a concrete file by its locked pixel digest BEFORE anything starts
    bound = []
    for s in spec["slots"]:
        cand = sorted(images.glob(f"{s['category']}__{s['variant']}.png"))
        if len(cand) != 1:
            raise SystemExit(f"Refused: slot {s['slot_key']} has {len(cand)} candidate images")
        bound.append((s, cand[0]))
    commit = b0.commit(ROOT)                                   # refuses a dirty tracked tree
    machine = dict(adapter=device["adapter"], driver=a.driver, os=platform.platform(),
                   python=platform.python_version(), cpu=platform.processor(), bench=a.bench_id)
    cfg = b0.pipeline_options(a.assets, a.port)
    argv = b0.server_args(a)
    packages = {}
    for name in ("paddleocr", "paddlex", "paddlepaddle", "openai", "httpx2", "Pillow", "numpy", "pydantic"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    import cv2
    packages["opencv"] = cv2.__version__
    if not packages["paddleocr"].startswith("3.8."):
        raise ValueError("Use PaddleOCR 3.8.x for this protocol")
    run_id = f"b1r4-{uuid.uuid4().hex[:10]}"
    a.out.mkdir(parents=True, exist_ok=False)
    run = dict(schema=RUN_SCHEMA, run_id=run_id, stage="B1-R004", status="incomplete", commit=commit,
               rocm_commit=b0.commit(a.rocm_repo), source="dev_check", warmup=[], cold_start=True,
               slots_sha256=slots_digest, ledger_basename=Path(ledger_path).name,
               ledger_id=(ledger.status(conn) or {}).get("protection", {}).get("ledger_id"),
               seal_sha256=seal.digest(sealed),
               protocol={"scope": "r004-check", "pages": [[p.name, ledger.sha256_file(p)] for _, p in bound],
                         "warmup": [], "batch": 1, "concurrency": 1, "repeats": 1, "machine": machine},
               software=packages, assets=lock, pipeline=cfg, command=argv, server_sha256=b0.sha(a.server),
               runtime_origin="explicit", device=device, dxgi_enumeration=enumeration,
               timing_boundary="path-through-md-and-json-close-v1 (per page; excludes inter-page logging)",
               license=LICENSE, instrumentation="bypass-adapters-v1",
               mode_definition="B1 = B0 + in-process bypass adapters only; R004 driver: no warm-up, ledger-gated, one attempt per locked slot")
    write(a.out / "run.json", run)
    for key in ("NO_PROXY", "no_proxy"):
        os.environ[key] = "localhost,127.0.0.1," + os.environ.get(key, "")
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    rows, refused = [], []
    rec = None
    ledger.acquire_runner(conn)                              # held from here to the finally below, no gap
    try:
        rec = Recorder(a.out, load_schema())
        rec.run_meta = run
        with b0.sampler(a):
            start = time.perf_counter()
            with b0.server(a, argv) as proc:
                run["server_ready_s"] = time.perf_counter() - start
                from paddleocr import PaddleOCRVL
                pipe = PaddleOCRVL(**cfg)
                from scripts.r003.adapters import install
                uninstall, ad_state = install(pipe, rec)
                try:
                    run["pipeline_ready_s"] = time.perf_counter() - start
                    (a.out / "md").mkdir()
                    (a.out / "trace").mkdir()
                    pixels_of = {p: p.read_bytes() for _, p in bound}
                    for index, (s, path) in enumerate(bound):
                        page_id = f"p{index:03d}"
                        # ---- ledger first: the slot is consumed before the model is called
                        try:
                            token = ledger.reserve(conn, s["slot_key"], path, commit, str(a.out))
                        except ledger.Refused as exc:
                            refused.append({"slot": s["slot_key"], "kind": exc.kind, "detail": exc.detail})
                            with (a.out / "refused.log").open("a", encoding="utf8") as f:
                                f.write(f"{page_id} {path.name} {exc.kind}: {exc.detail}\n")
                            continue
                        md = a.out / "md" / (path.stem + ".md")
                        trace = a.out / "trace" / (path.stem + ".json")
                        error, ms, md_bytes, json_bytes = attempt(pipe, path, md, trace, rec, page_id, 1, "dev_check",
                                                                  pixels_of[path], ad_state)
                        ledger.settle(conn, token, "failed" if error else "ok", run_id,
                                      "cold start" if index == 0 and not rows else "")
                        if not rows:
                            run["cold_first_output_s"] = time.perf_counter() - start
                        rows.append(dict(page=path.name, image_sha256=s["image_sha256"], slot=s["slot_key"], trial=1, ms=ms,
                                         error=error, md_sha256=None if error else b0.sha(md), page_id=page_id,
                                         cold=(len(rows) == 0)))
                    if proc.poll() is not None:
                        raise RuntimeError("Server died")
                finally:
                    uninstall()
    finally:
        ledger.release_runner(conn)
        if rec is not None:
            rec.close()
    if b0.commit(ROOT) != commit or b0.commit(a.rocm_repo) != run["rocm_commit"]:
        raise ValueError("Checkout changed during run")
    with (a.out / "pages.jsonl").open("x", encoding="utf8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    run["memory"] = json.loads((a.out / "vram" / "summary.json").read_bytes())
    run["timing"] = dict(elapsed_s=sum(r["ms"] for r in rows) / 1000, attempts=len(rows), failures=sum(1 for r in rows if r["error"]),
                         refused=len(refused), warmup_attempts=0, log_sha256=b0.sha(a.out / "pages.jsonl"))
    run["status"] = "failed_pages" if run["timing"]["failures"] else ("partial" if refused else "recorded")
    run["server_log_sha256"] = b0.sha(a.out / "server.log")
    run["events"] = {"count": rec.count, "bytes": rec.bytes}
    run["terminals"] = rec.terminals
    run["refused"] = refused
    write(a.out / "run.json", run)
    seal_digest = rec.seal({"timing": run["timing"]})
    print(run["status"], a.out, run_id, "attempts", run["timing"]["attempts"], "failures", run["timing"]["failures"],
          "refused", len(refused), "warmup", 0, "seal", seal_digest, flush=True)
    if run["status"] != "recorded":
        raise SystemExit(1)
