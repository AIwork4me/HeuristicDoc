"""R003 capture · B0 (unchanged R002 code path) or B1 (same path + bypass recording).

Run from the Git repository root on native Windows with the R002 venv. Reuses the verified
R002 server, sampler and pipeline construction from scripts.r002_baseline; nothing in the
inference path is replaced. B0 calls r002_baseline.render/measure unchanged. B1 mirrors those
two functions line for line and only adds recorder calls around the same boundaries.
"""
import argparse
import json
import os
import platform
import shutil
import sys
import time
import uuid
from importlib import metadata
from pathlib import Path

from scripts import r002_baseline as b0
from scripts.r003.trace import Recorder, RecorderError, RUN_SCHEMA, canonical, load_schema, write

ROOT = b0.ROOT
LICENSE = ("Diagnosis only: engineering pass-through of owned or development inputs. No official GT, "
           "no per-page scores, no threshold changes, no scoring.")


def traced_render(pipe, path, md, trace, rec, page_id, trial, source, pixels):
    """Mirror of r002_baseline.render with recorder events around the same calls, same order."""
    from PIL import Image
    with Image.open(path) as im:
        width, height = im.size
    rec.begin_page(page_id, trial, source, pixels, width, height, 3, "uint8")
    rec.set_stage("layout")
    results = list(pipe.predict(input=str(path)))
    if len(results) != 1:
        raise ValueError("Expected one result")
    result = results[0]
    rec.set_stage("assemble")
    body = result.markdown["markdown_texts"]
    if not isinstance(body, str):
        raise ValueError("Markdown is not a string")
    res = result.json["res"]                      # one serialisation per page (the property re-copies)
    # Assembly inputs travel with the assembly itself, so a page that fails the blank check below
    # still carries everything a replay needs to reach the same point.
    header = canonical({"header": {k: result[k] for k in ("input_path", "page_index", "page_count", "width", "height")},
                        "model_settings": res["model_settings"]})
    imgs = canonical({"imgs_in_doc": [{"path": d["path"]} for d in result["imgs_in_doc"]]})
    rec.event("assemble", "ok", objects=[(body.encode("utf8"), "final_md", "utf8"),
                                         (canonical({"markdown_keys": sorted(result.markdown),
                                                     "markdown_images": sorted(result.markdown.get("markdown_images") or {})}),
                                          "order", "json"),
                                         (header, "assembly_settings", "json"), (imgs, "order", "json")])
    if not body.strip():
        raise ValueError("Blank Markdown")
    rec.set_stage("serialize")
    rec.event("order", "ok", objects=[
        (canonical({"blocks": [[b.get("block_id"), b.get("block_order"), b.get("group_id")]
                               for b in res["parsing_res_list"]]}), "order", "json")])
    trace_bytes = (json.dumps({"res": res}, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf8")
    rec.event("serialize", "ok", objects=[(trace_bytes, "final_json", "utf8")])
    b0.write(trace, {"res": res})
    md.write_bytes(body.encode("utf8"))


def attempt(pipe, page, md, trace, rec, page_id, trial, source, pixels, ad_state=None):
    """One page attempt in B1: exactly one terminal event, written in the page-level finally."""
    error, md_bytes, json_bytes = None, None, None
    rec.page_overhead_ns = 0
    started = time.perf_counter_ns()
    try:
        traced_render(pipe, page, md, trace, rec, page_id, trial, source, pixels)
        md_bytes, json_bytes = md.read_bytes(), trace.read_bytes()
    except Exception as exc:
        error = type(exc).__name__
        text = f"{type(exc).__name__}: {exc}"
        recorder_fault = isinstance(exc, RecorderError)
        stage = rec.stage()
        # The VLM worker wraps request failures as "Exception from the 'vlm' worker": the page failed at
        # the response stage regardless of which event the recorder emitted last.
        if "worker:" in text and not recorder_fault:
            stage = "response"
        failure = "recorder" if recorder_fault or stage == "recorder" else (stage or "unknown")
        reason = text[:160]
        payload = (repr(exc).encode("utf8"), "error", "utf8")
        # request/response stages need request_id+attempt; per-attempt errors were already emitted there.
        if stage in ("layout", "select", "crop", "parse", "order", "assemble", "serialize", "input"):
            try:
                rec.event(stage, "error", reason=reason, failure_stage=failure, objects=[payload])
            except RecorderError:
                failure, reason = "recorder", "recorder failed while recording a failure"
        if ad_state is not None and "flush_requests" in ad_state:
            ad_state["flush_requests"](text)     # no begin may stay unanswered past the terminal
        extras = [(f"recorder: {e}".encode("utf8"), "error", "utf8") for e in (ad_state or {}).get("recorder_errors", [])]
        rec.terminal("error", reason=reason, failure_stage=failure, objects=[payload] + extras)
    else:
        if ad_state is not None and "flush_requests" in ad_state:
            ad_state["flush_requests"](None)
        extras = [(f"recorder: {e}".encode("utf8"), "error", "utf8") for e in (ad_state or {}).get("recorder_errors", [])]
        rec.terminal("ok", final_md=md_bytes, final_json=json_bytes, objects=extras)
    finally:
        rec.end_page()
        if ad_state is not None:
            ad_state["recorder_errors"] = []
    ms = (time.perf_counter_ns() - started) / 1e6
    return error, ms, md_bytes, json_bytes


def traced_measure(pipe, paths, repeats, out, rec, source, pixels_of, ad_state=None):
    """Mirror of r002_baseline.measure: same timing boundary, same pages.jsonl rows."""
    failures = 0
    overhead_ns = 0
    begin = time.perf_counter()
    with (out / "pages.jsonl").open("x", encoding="utf8") as log:
        for i in range(repeats):
            dst = out if i == 0 else out / f"pass-{i+1}"
            for sub in ("md", "trace", "judge"):
                (dst / sub).mkdir(parents=True, exist_ok=True)
            for index, (page, digest) in enumerate(paths):
                md = dst / "md" / (page.stem + ".md")
                trace = dst / "trace" / (page.stem + ".json")
                page_id = f"p{index:03d}"
                error, ms, md_bytes, json_bytes = attempt(pipe, page, md, trace, rec, page_id, i + 1,
                                                          source, pixels_of[page], ad_state)
                if error is None:
                    shutil.copyfile(md, dst / "judge" / f"{page_id}-t{i+1}.md")
                    shutil.copyfile(trace, dst / "judge" / f"{page_id}-t{i+1}.json")
                else:
                    failures += 1
                    with (out / "errors.log").open("a", encoding="utf8") as f:
                        f.write(f"{i+1} {page.name} {error}\n")
                overhead_ns += rec.page_overhead_ns
                row = dict(page=page.name, image_sha256=digest, trial=i + 1, ms=ms, error=error,
                           md_sha256=None if error else b0.sha(md), page_id=page_id,
                           recorder_overhead_ms=round(rec.page_overhead_ns / 1e6, 3))
                log.write(json.dumps(row) + "\n")
                log.flush()
    return dict(elapsed_s=time.perf_counter() - begin, failures=failures,
                attempts=len(paths) * repeats, log_sha256=b0.sha(out / "pages.jsonl"),
                recorder_overhead_s=overhead_ns / 1e9)


def main(a):
    if sys.platform != "win32" or Path.cwd().resolve() != ROOT:
        raise SystemExit("Run from the Git repository root on native Windows")
    from scripts.r002_memory import target, dxgi_adapters
    enumeration = json.loads(json.dumps(dxgi_adapters(), default=str))
    device = target(enumeration, a.luid)
    if a.runtime_root:
        a.server = b0.managed_server(a.runtime_root)
    a.server = a.server.resolve(strict=True)
    a.assets = a.assets.resolve(strict=True)
    if not (a.rocm_repo / "eval" / "run_eval.py").is_file():
        raise ValueError("Specify the PaddleOCR-VL-ROCm checkout")
    if a.server.name.lower() != "llama-server.exe":
        raise ValueError("Use the checked llama-server.exe")
    lock = b0.verify(a.assets)
    pages, warm = b0.images(a.images), b0.images(a.warmup_images)
    pixels_of = {p: p.read_bytes() for p, _ in pages + warm} if a.mode == "b1" else {}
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
    run_id = f"{a.mode}-{uuid.uuid4().hex[:10]}"
    run = dict(schema=RUN_SCHEMA, run_id=run_id, stage=a.mode.upper(), status="incomplete",
               commit=b0.commit(ROOT), rocm_commit=b0.commit(a.rocm_repo), source=a.source,
               protocol=b0.protocol(pages, warm, "smoke", a.repeats, machine),
               software=packages, assets=lock, pipeline=cfg, command=argv, server_sha256=b0.sha(a.server),
               runtime_origin="managed" if a.runtime_root else "explicit", device=device,
               dxgi_enumeration=enumeration,
               timing_boundary="path-through-md-and-json-close-v1 (per page; excludes inter-page logging)",
               license=LICENSE, instrumentation="none" if a.mode == "b0" else "bypass-adapters-v1",
               mode_definition="B0 = R002 code path unchanged; B1 = B0 + in-process bypass adapters only")
    a.out.mkdir(parents=True, exist_ok=False)
    write(a.out / "run.json", run)
    for key in ("NO_PROXY", "no_proxy"):
        os.environ[key] = "localhost,127.0.0.1," + os.environ.get(key, "")
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    rec = None
    ad_state = {}
    if a.mode == "b1":
        rec = Recorder(a.out, load_schema())
        rec.run_meta = run
    with b0.sampler(a):
        start = time.perf_counter()
        with b0.server(a, argv) as proc:
            run["server_ready_s"] = time.perf_counter() - start
            from paddleocr import PaddleOCRVL
            pipe = PaddleOCRVL(**cfg)
            uninstall = None
            if rec is not None:
                from scripts.r003.adapters import install
                uninstall, ad_state = install(pipe, rec)
            try:
                run["pipeline_ready_s"] = time.perf_counter() - start
                warmout = a.out / "warmup"
                warmout.mkdir()
                for i, (p, _) in enumerate(warm):
                    if rec is None:
                        b0.render(pipe, p, warmout / (p.stem + ".md"), warmout / (p.stem + ".json"))
                    else:
                        attempt(pipe, p, warmout / (p.stem + ".md"), warmout / (p.stem + ".json"),
                                rec, f"w{i:02d}", 1, "warmup", pixels_of[p], ad_state)
                    if i == 0:
                        run["cold_first_output_s"] = time.perf_counter() - start
                time.sleep(1)
                run["warm_ready_ns"] = time.time_ns()
                if rec is None:
                    run["timing"] = b0.measure(pipe, pages, a.repeats, a.out)
                else:
                    run["timing"] = traced_measure(pipe, pages, a.repeats, a.out, rec, a.source, pixels_of, ad_state)
                run["warm_end_ns"] = time.time_ns()
                if proc.poll() is not None:
                    raise RuntimeError("Server died")
            finally:
                if uninstall is not None:
                    uninstall()
    if (b0.images(a.images) != pages or b0.images(a.warmup_images) != warm
            or b0.commit(ROOT) != run["commit"] or b0.commit(a.rocm_repo) != run["rocm_commit"]):
        raise ValueError("Inputs or checkout changed during run")
    run["memory"] = json.loads((a.out / "vram" / "summary.json").read_bytes())
    run["status"] = "failed_pages" if run["timing"]["failures"] else "recorded"
    run["server_log_sha256"] = b0.sha(a.out / "server.log")
    seal_digest = None
    if rec is not None:
        run["events"] = {"count": rec.count, "bytes": rec.bytes}
        run["terminals"] = rec.terminals
        # HTTP hooks that fired after a page attempt was sealed: counted, not part of any trajectory
        run["recorder_notes"] = {"late_request_hooks": ad_state.get("late_hooks", 0)}
    # The final run.json is written once; the seal then covers it and run.json is never touched again.
    write(a.out / "run.json", run)
    if rec is not None:
        seal_digest = rec.seal({"timing": run["timing"]})
    print(run["status"], a.out, run_id, "failures", run["timing"]["failures"],
          "elapsed_s", round(run["timing"]["elapsed_s"], 2),
          "recorder_s", round(run["timing"].get("recorder_overhead_s", 0), 3),
          "seal", seal_digest, flush=True)
    if run["status"] != "recorded":
        raise SystemExit(1)


def add_arguments(ap):
    ap.add_argument("--mode", choices=("b0", "b1"), required=True)
    ap.add_argument("--source", choices=("smoke", "examples", "failures", "robustness"), required=True)
    ap.add_argument("--repeats", type=int, default=1)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--runtime-root", type=Path)
    group.add_argument("--server", type=Path)
    for arg in ("rocm-repo", "images", "warmup-images", "out"):
        ap.add_argument("--" + arg, type=Path, required=True)
    for arg in ("luid", "hip-device", "driver", "bench-id"):
        ap.add_argument("--" + arg, required=True)
    ap.add_argument("--assets", type=Path, default=Path("models/r002"))
    ap.add_argument("--port", type=int, default=8118)
    return ap


if __name__ == "__main__":
    main(add_arguments(argparse.ArgumentParser(description=__doc__)).parse_args())
