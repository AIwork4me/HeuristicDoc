"""R003 replay · A (assembly from parsed blocks) and B (from raw recognition responses).

Two phases, two processes:
  prepare()  — runs in the orchestrator, may read everything. Physically prunes the run to the
               roles the mode is allowed to see and writes <out>/input/{trace.json, objects/}.
               judge/, md/, trace/, final outputs and the other mode's roles are never copied.
  execute()  — a NEW interpreter started on the pruned directory only. scripts.r003.guard blocks
               network, GPU/model libraries, weight files, child processes and reads outside the
               granted roots, and counts every interception. The real PaddleX assembly and
               MarkdownConverter code runs unchanged; only the model and the server are absent.

Role grants (task/R003/TASK.md §4):
  A · layout, assembly_settings (page header + pipeline flags), parsed_blocks, order
  B · layout, transform (post-merge block metadata incl. crop shape), assembly_settings,
      raw_response, error.  Crop *pixels* are not granted: B rebuilds image blocks from the
      recorded crop shape, which is all the Markdown text and JSON need.
"""
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r003.trace import canonical, digest, write

MODE_ROLES = {
    "assembly": {"layout", "assembly_settings", "parsed_blocks", "order"},
    "response": {"layout", "transform", "assembly_settings", "raw_response", "error"},
}
INVISIBLE = {"assembly": "final_md, final_json, raw_response, request, encoded_image, crop, pixels",
             "response": "final_md, final_json, parsed_blocks, order, request, encoded_image, crop, pixels"}
REPLAYABLE_FAILURES = {"assembly": {"assemble", "serialize"},          # A starts after parsing
                       "response": {"response", "parse", "assemble", "serialize"}}   # B starts at the response


class ReplayedFailure(Exception):
    """The replayed path failed exactly where the live path failed.

    origin = "replayed_path": the real assembly/serialization code produced the failing output and
    the harness raised the live check's counterpart (e.g. Blank Markdown).
    origin = "error_events": no pipeline code ran; the exception the live VLM worker surfaced is
    rebuilt from the granted response/error events alone (see sdk_status_error_text).
    """

    def __init__(self, stage, reason, origin="replayed_path"):
        super().__init__(reason)
        self.stage, self.reason, self.origin = stage, reason, origin


def sdk_status_error_text(status, body):
    """openai 3.76.1 `_parse_status_error_response`, applied to the recorded error body:
    "Error code: <status>" plus " - <error.message>" when the body is JSON with that field."""
    text = body.decode("utf8", "replace").strip() if isinstance(body, bytes) else str(body).strip()
    msg = f"Error code: {status}"
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        error = data.get("error", data)
        message = error.get("message") if isinstance(error, dict) else None
        if isinstance(message, str) and message:
            msg += f" - {message}"
    return msg


SDK_TRANSPORT_MESSAGES = {"TimeoutException": "Request timed out."}     # openai APITimeoutError
SDK_TRANSPORT_DEFAULT = "Connection error."                              # openai APIConnectionError


def sdk_transport_error_text(exc_name, timeout_names=("Timeout",)):
    """openai wraps httpx2.TimeoutException as APITimeoutError('Request timed out.'), every other
    transport exception as APIConnectionError('Connection error.')."""
    return "Request timed out." if any(n in exc_name for n in timeout_names) else "Connection error."


def _kind(role, obj):
    if not isinstance(obj, dict):
        return None
    if role == "layout" and "result" in obj:
        return "layout_result"                               # the layout_det_res the final result carries
    if role == "transform" and "post_merge_blocks" in obj:
        return "transform"
    if role == "assembly_settings" and "entries" in obj:
        return "settings"
    if role == "assembly_settings" and "header" in obj:
        return "header"
    if role == "order" and "imgs_in_doc" in obj:
        return "imgs"                                  # figure paths: an input to assembly, not an output
    if role == "parsed_blocks" and "parsing_res_list" in obj:
        return "parsed_blocks"
    return None


def prepare(run_dir, out_dir, mode, source=None):
    """Build the role-pruned input for `mode`. Returns a summary of what was copied and excluded."""
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_bytes().split(b"\n") if line]
    allowed = MODE_ROLES[mode]
    pruned = out_dir / "input"
    (pruned / "objects").mkdir(parents=True, exist_ok=False)
    sources = {(t["page_id"], t["trial"]): t.get("source", "run") for t in run.get("terminals", [])}
    by_page = defaultdict(list)
    for ev in events:
        by_page[(ev["page_id"], ev["trial"])].append(ev)
    copied, excluded, pages = {}, Counter(), []
    decode_cache = {}

    def data(sha):
        if sha not in decode_cache:
            decode_cache[sha] = (run_dir / "objects" / sha).read_bytes()
        return decode_cache[sha]

    def take(ref):
        sha = ref["sha256"]
        if sha not in copied:
            shutil_copy(run_dir / "objects" / sha, pruned / "objects" / sha)
            copied[sha] = {"role": ref["role"], "bytes": ref["bytes"]}
        return sha

    for (page_id, trial), evs in sorted(by_page.items()):
        page_source = sources.get((page_id, trial), "run")
        if source:
            if page_source != source:
                continue
        elif page_source == "warmup":            # warmup pages are replayed only on explicit request
            continue
        terminal = next(e for e in evs if e["stage"] == "terminal")
        # The live failure text stays with the judge: the replay must rebuild it from the error events.
        bundle = {"page_id": page_id, "trial": trial, "source": page_source,
                  "terminal": {"state": terminal["state"], "failure_stage": terminal.get("failure_stage")},
                  "events": len(evs), "responses": {}, "response_errors": {}}
        for ev in evs:
            for ref in ev["objects"]:
                if ref["role"] not in allowed:
                    excluded[ref["role"]] += 1
                    continue
                raw = data(ref["sha256"])
                obj = json.loads(raw.decode("utf8")) if ref["format"] == "json" else None
                kind = _kind(ref["role"], obj)
                if kind:
                    bundle[kind + "_sha"] = take(ref)
                elif ref["role"] == "raw_response" and ref["format"] == "utf8" and ev["stage"] == "response":
                    for region in ev["regions"]:
                        bundle["responses"][region] = take(ref)
                elif ref["role"] == "error" and ev["stage"] == "response":
                    for region in ev["regions"]:
                        reason = ev.get("reason") or ""
                        entry = {"attempt": ev["attempt"], "reason": reason}
                        if reason.startswith("http "):
                            entry["status"] = int(reason[5:].split(":", 1)[0])
                            entry["body_sha"] = take(ref)               # the full error body the SDK saw
                        bundle["response_errors"].setdefault(region, []).append(entry)
                else:
                    excluded[ref["role"] + "(unused)"] += 1
        pages.append(bundle)
    trace = {"schema": "hd.trace.pruned.v1", "mode": mode, "run_id": run["run_id"], "pages": pages,
             "objects": copied, "excluded_role_refs": dict(excluded), "invisible": INVISIBLE[mode],
             "granted_roles": sorted(allowed)}
    write(pruned / "trace.json", trace)
    return {"mode": mode, "pages": len(pages), "objects": len(copied),
            "object_bytes": sum(o["bytes"] for o in copied.values()), "excluded_role_refs": dict(excluded),
            "trace_sha256": digest((pruned / "trace.json").read_bytes()), "granted_roles": sorted(allowed)}


def shutil_copy(src, dst):
    import shutil
    shutil.copyfile(src, dst)


def _load(objects_dir, sha):
    return json.loads((objects_dir / sha).read_text(encoding="utf8"))


def _self_for_assemble(P):
    """The assemble method is an plain function unless PaddleX benchmarking is enabled."""
    return None


def replay_assembly(bundle, objects_dir, real):
    """A · parsed blocks + header → real PaddleOCRVLResult → markdown + json."""
    P, R = real
    parsed = _load(objects_dir, bundle["parsed_blocks_sha"])["parsing_res_list"]
    if parsed and isinstance(parsed[0], list):
        parsed = parsed[0]                                         # older traces kept a per-page level
    imgs = _load(objects_dir, bundle["imgs_sha"])["imgs_in_doc"]
    header = _load(objects_dir, bundle["header_sha"])
    layout = _load(objects_dir, bundle["layout_result_sha"])["result"]
    blocks = []
    for b in parsed:
        blk = R.PaddleOCRVLBlock(label=b["label"], bbox=b["bbox"], content=b["content"], group_id=b["group_id"],
                                 polygon_points=b["polygon_points"], quad=b["quad"])
        if b.get("image_path"):
            blk.image = {"path": b["image_path"], "img": None}
        blocks.append(blk)
    res = dict(header["header"], doc_preprocessor_res={}, layout_det_res=layout, table_res_list=[],
               parsing_res_list=blocks, spotting_res={},
               imgs_in_doc=[{"path": d["path"], "img": None} for d in imgs],
               model_settings=header["model_settings"])
    return _emit(R, res, blocks)


def replay_response(bundle, objects_dir, real):
    """B · block metadata + raw responses/errors → real _assemble_parsing_results → markdown + json."""
    import numpy as np
    P, R = real
    terminal = bundle["terminal"]
    if terminal["state"] == "error" and terminal.get("failure_stage") == "response":
        # The batch failed on a recorded HTTP/transport error; the pipeline's VLM worker wraps the
        # SDK exception unchanged ("Exception from the 'vlm' worker: <SDK message>"), which is what
        # the page attempt surfaces. Aborted requests are consequences, not the cause: the cause is
        # the first region whose own attempts failed, rebuilt with the SDK's own message format.
        errors = list(bundle["response_errors"].values())
        failing = [errs for errs in errors if not errs[-1]["reason"].startswith("aborted_")]
        if failing:
            last = failing[0][-1]
            if last["reason"].startswith("transport:"):
                cause = sdk_transport_error_text(last["reason"].split(":", 1)[1].strip())
            elif "body_sha" in last:
                cause = sdk_status_error_text(last["status"], (objects_dir / last["body_sha"]).read_bytes())
            else:
                cause = last["reason"]
        else:
            cause = errors[0][-1]["reason"] if errors else ""
        raise ReplayedFailure("response", f"RuntimeError: Exception from the 'vlm' worker: {cause}", "error_events")
    header = _load(objects_dir, bundle["header_sha"])
    settings = _load(objects_dir, bundle["settings_sha"])
    transform = _load(objects_dir, bundle["transform_sha"])
    layout = _load(objects_dir, bundle["layout_result_sha"])["result"]
    blocks = [{"img": np.zeros(meta["crop_shape"], dtype=np.uint8) if meta.get("crop_shape") else None,
               "box": meta["box"], "label": meta["label"], "group_id": meta.get("group_id"),
               "quad": meta.get("quad"), "polygon_points": meta.get("polygon_points")}
              for meta in transform["post_merge_blocks"]]
    batch, id2pixel = {}, {}
    for e in settings["entries"]:
        key = tuple(e["pixel_key"])
        info = batch.setdefault(key, {"images": [], "queries": [], "figure_token_maps": [], "vlm_block_ids": [],
                                      "curr_vlm_block_idx": 0, "vlm_results": []})
        info["queries"].append(e["prompt"])
        info["figure_token_maps"].append(e.get("figure_token_map") or {})
        info["vlm_block_ids"].append((0, e["j"]))
        id2pixel[(0, e["j"])] = key
        sha = bundle["responses"].get(f"r{e['j']}")
        info["vlm_results"].append({"result": "" if sha is None else (objects_dir / sha).read_bytes().decode("utf8")})
        info["images"].append(None)
    cfg = settings["layout_prep_cfg"]
    vis = ["image", "header_image", "footer_image", "seal"] + ([] if cfg["use_chart_recognition"] else ["chart"])
    parsing, _, _ = P._PaddleOCRVLPipeline._paddleocr_vl_assemble_parsing_results(
        _self_for_assemble(P), [blocks], batch, id2pixel, set(settings.get("drop_figures", [])), vis)
    res = dict(header["header"], doc_preprocessor_res={}, layout_det_res=layout, table_res_list=[],
               parsing_res_list=parsing[0], spotting_res={}, imgs_in_doc=[], model_settings=header["model_settings"])
    return _emit(R, res, parsing[0])


def _emit(R, res, blocks):
    result = R.PaddleOCRVLResult(res)
    md = result.markdown["markdown_texts"].encode("utf8")
    js = (json.dumps(result.json, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf8")
    parsed = [[b.label, list(b.bbox), b.content] for b in blocks]
    return md, js, parsed


def execute(pruned_dir, out_dir, mode, real=None, sandbox=True):
    """Child process entry. Guard first, imports second, replay third."""
    from scripts.r003 import guard
    pruned_dir, out_dir = Path(pruned_dir).resolve(), Path(out_dir).resolve()
    g = guard.activate([pruned_dir], [out_dir]) if sandbox else guard.Guard([], [])
    started = time.perf_counter()
    import_failed = None
    import_ran = real is None
    if real is None:
        try:
            from paddlex.inference.pipelines.paddleocr_vl import pipeline as P, result as R
            real = (P, R)
        except Exception as exc:
            import_failed = f"{type(exc).__name__}: {exc}"[:300]
    # Library imports may probe the environment (IPv6 bind, git subprocess); when this process
    # performed them, count them separately from anything the replay itself attempts.
    guard_import, guard_import_names = dict(g.counts), list(g.blocked_names)
    if import_ran:
        for key in g.counts:
            g.counts[key] = 0
        g.blocked_names = []
    trace = json.loads((pruned_dir / "trace.json").read_text(encoding="utf8"))
    (out_dir / "out").mkdir(parents=True, exist_ok=True)
    results = []
    for bundle in trace["pages"]:
        pid = f"{bundle['page_id']}-t{bundle['trial']}"
        t0 = time.perf_counter()
        row = {"page_id": pid, "source": bundle["source"], "reference": bundle["terminal"]}
        needed = ("parsed_blocks_sha", "imgs_sha", "header_sha", "layout_result_sha") if mode == "assembly" else \
                 ("settings_sha", "transform_sha", "header_sha", "layout_result_sha")
        failed_at = bundle["terminal"].get("failure_stage") if bundle["terminal"]["state"] == "error" else None
        if mode == "response" and failed_at == "response":
            needed = ()                          # B fails from the error events alone, before any assembly input
        missing = [k for k in needed if k not in bundle]
        if import_failed:
            row.update(state="unresolved", reason="import failed: " + import_failed)
        elif bundle["terminal"]["state"] == "error" and bundle["terminal"].get("failure_stage") not in REPLAYABLE_FAILURES[mode]:
            row.update(state="not_applicable", reason="reference failed before this mode's boundary: "
                       + str(bundle["terminal"].get("failure_stage")))
        elif missing:
            row.update(state="unresolved", reason="missing granted inputs: " + ",".join(missing))
        else:
            try:
                fn = replay_assembly if mode == "assembly" else replay_response
                md, js, parsed = fn(bundle, pruned_dir / "objects", real)
                if not md.strip():                                  # the live check in r002_baseline.render
                    raise ReplayedFailure("assemble", "ValueError: Blank Markdown", "replayed_path")
                (out_dir / "out" / f"{pid}.md").write_bytes(md)
                (out_dir / "out" / f"{pid}.json").write_bytes(js)
                row.update(state="ok", md_sha256=digest(md), json_sha256=digest(js), md_bytes=len(md),
                           parsed_sha256=digest(canonical(parsed)))
            except ReplayedFailure as exc:
                row.update(state="failed", failure_stage=exc.stage, reason=exc.reason, failure_origin=exc.origin)
                (out_dir / "out" / f"{pid}.error").write_text(f"{exc.stage}\t{exc.reason}\n", encoding="utf8")
            except guard.Blocked as exc:
                row.update(state="blocked", reason=f"sandbox blocked: {exc}"[:300])
            except Exception as exc:
                row.update(state="unresolved", reason=f"{type(exc).__name__}: {exc}"[:300])
        row["ms"] = round((time.perf_counter() - t0) * 1000, 3)
        results.append(row)
    summary = {"schema": "hd.trace.replay.v1", "mode": mode, "run_id": trace["run_id"], "pid": os.getpid(),
               "elapsed_s": round(time.perf_counter() - started, 3), "rows": results,
               "model_calls": 0, "network_calls": g.counts["network_attempts"], "guard": dict(g.counts),
               "guard_blocked_names": g.blocked_names, "guard_import": guard_import,
               "guard_import_names": guard_import_names, "import_failed": import_failed,
               "model_libs_loaded": g.model_libs_loaded() if sandbox else None, "invisible": trace["invisible"],
               "accelerator_env": {k: os.environ.get(k) for k in ("CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES",
                                                                  "ROCR_VISIBLE_DEVICES")},
               "trace_sha256": digest((pruned_dir / "trace.json").read_bytes())}
    write(out_dir / f"replay-{os.getpid()}.json", summary)
    return summary


def spawn(pruned_dir, out_dir, mode):
    """Run execute() in a fresh interpreter; returns (summary, returncode, stderr tail)."""
    pruned_dir, out_dir = Path(pruned_dir).resolve(), Path(out_dir).resolve()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.r003.replay", "--execute", str(pruned_dir), str(out_dir), mode]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=Path(__file__).resolve().parents[2])
    written = sorted(out_dir.glob("replay-*.json"), key=lambda p: p.stat().st_mtime)
    if proc.returncode != 0 or not written:
        raise RuntimeError(f"replay child failed rc={proc.returncode}: {proc.stderr[-1500:]}")
    return json.loads(written[-1].read_text(encoding="utf8")), proc.returncode, proc.stderr[-800:]


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "--execute":
        execute(sys.argv[2], sys.argv[3], sys.argv[4])
