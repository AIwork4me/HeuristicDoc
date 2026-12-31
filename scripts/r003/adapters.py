"""B1 · thin bypass adapters around the installed PaddleOCR 3.8.0 / PaddleX 3.8.0 pipeline.

Nothing in site-packages is modified. The adapters wrap the *instance* attributes of the live
inner `_PaddleOCRVLPipeline` (paddleocr's PaddleOCRVL keeps it in `paddlex_pipeline._pipeline`; the
AutoParallel wrapper only forwards attribute reads) and of its `DocVLMGenAIClientPredictor`,
call the original and only read what crosses the boundary. Real call chain verified on this host
(paddleocr 3.8.0, paddlex 3.8.0, llama.cpp b9884 server, openai 3.76.1 over httpx2):

    PaddleOCRVL.predict (paddleocr/_pipelines/paddleocr_vl.py)
      └ _PaddleOCRVLPipeline.predict → _process_cv: layout_det_model(...)      [layout]
          └ _is_uniform_image → boxes cleared                                  [select]
          └ _paddleocr_vl_prepare_page_serial_benchmarked
              ├ _paddleocr_vl_filter_overlap_boxes(layout_det_res, mode)       [select]
              ├ crop_by_boxes(image, boxes, mode, page_homography, rot90_k)    [crop]
              ├ _paddleocr_vl_merge_adjacent_blocks(blocks, cfg, correction)   [select]
              └ _paddleocr_vl_collect_block_vlm_inputs → entries (j, img, prompt, pixel_key)
          └ _paddleocr_vl_aggregate_vlm_batches → batch_dict_by_pixel
          └ _paddleocr_vl_run_vl_recognition_batches → vl_rec_model.predict(...)
              └ DocVLMGenAIClientPredictor.process(data, ...)                  [request]
                  ├ _doc_vlm_genai_build_request_specs: PNG base64 data URL + query (once per item)
                  └ GenAIClient.create_chat_completion → AsyncOpenAI (SDK retries ≤2 on 5xx)
                      └ httpx2 AsyncClient event hooks        [request/response per HTTP attempt]
          └ _paddleocr_vl_assemble_parsing_results(blocks, batches, ...)       [parse]
          └ PaddleOCRVLResult(single_img_res).markdown / .json                 [order/assemble/serialize]

Recorder rule: in the normal path a recorder failure propagates (a page cannot succeed on an
unrecorded path). Inside an error path the recorder must never replace the pipeline's own
exception, so recorder errors there are collected in state["recorder_errors"] and attached to
the terminal event instead. Requests are settled at the terminal: state["flush_requests"] runs
right before it and closes every open request (skipped, or aborted in flight with the same
request_id+attempt), so a late dispatch can never leave a begin unanswered.
"""
import base64
import hashlib
import json
import threading

from scripts.r003.trace import RecorderError, canonical

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover - adapters are only installed with the real pipeline
    cv2 = np = None


class Proxy:
    """Transparent stand-in: every attribute and call goes to the wrapped object."""

    def __init__(self, target, call):
        object.__setattr__(self, "_target", target)
        object.__setattr__(self, "_call", call)

    def __call__(self, *args, **kwargs):
        return self._call(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._target, name)


def jsonable(obj, depth=0):
    """Convert numpy scalars/arrays and block dicts to plain JSON data."""
    if depth > 12:
        return "…"
    if isinstance(obj, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in obj.items()
                if k not in ("img", "image", "img_path", "input_path")}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v, depth + 1) for v in obj]
    if np is not None and isinstance(obj, np.ndarray):
        return obj.tolist() if obj.size <= 64 else {"shape": list(obj.shape), "dtype": str(obj.dtype)}
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj if not isinstance(obj, float) else (None if obj != obj else obj)
    if hasattr(obj, "item"):
        return jsonable(obj.item(), depth + 1)
    return f"<{type(obj).__name__}>"


def png_bytes(bgr):
    ok, buf = cv2.imencode(".png", bgr)
    if not ok:
        raise RecorderError("crop PNG encoding failed")
    return buf.tobytes()


def encoded_png(bgr):
    """Exactly what DocVLMGenAIClientPredictor sends: BGR→RGB, PIL, PNG. Used as the request key."""
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).save(buf, format="PNG")
    return buf.getvalue()


def block_meta(block):
    img = block.get("img")
    return {"label": block.get("label"), "box": jsonable(block.get("box")),
            "quad": jsonable(block.get("quad")), "polygon_points": jsonable(block.get("polygon_points")),
            "group_id": block.get("group_id"), "has_crop_matrix": "crop_matrix" in block,
            "crop_shape": None if img is None else list(img.shape)}


def _key_of(body):
    """(encoded image bytes, query text) of an OpenAI chat body; identifies a request unambiguously."""
    payload = json.loads(body)
    content = payload["messages"][0]["content"]
    url = next(c for c in content if c["type"] == "image_url")["image_url"]["url"]
    text = next(c for c in content if c["type"] == "text")["text"]
    return base64.b64decode(url.split(",", 1)[1]), text




def _scope_key(rec):
    ctx = getattr(rec, "ctx", None)
    if not ctx:
        return ("none", 0)
    return (ctx.get("page_id"), ctx.get("trial"))


def _reset_region_queue(state, scope):
    if state.get("queue_scope") == scope:
        return
    state["queue_scope"] = scope
    state["region_queues"] = {}
    state["region_cursors"] = {}
    state["crop_to_region"] = {}


def _region_queue_add(state, key, region):
    state.setdefault("region_queues", {}).setdefault(key, []).append(region)


def _region_queue_take(state, key):
    queues = state.get("region_queues") or {}
    q = queues.get(key)
    if not q:
        return None
    cursors = state.setdefault("region_cursors", {})
    pos = cursors.get(key, 0)
    if pos >= len(q):
        return None
    cursors[key] = pos + 1
    return q[pos]


def _pending_add(pending, key, rid):
    pending.setdefault(key, []).append([rid, 1, "registered"])


def _pending_claim_request(pending, key, request_parent):
    history = pending.get(key)
    if not history:
        return None, False
    for entry in history:
        if entry[2] == "registered":
            entry[2] = "open"
            return entry, False
    for entry in reversed(history):
        if entry[2] == "error" or (entry[2] == "open" and request_parent(entry[0], entry[1]) is not None):
            retry = [entry[0], entry[1] + 1, "open"]
            history.append(retry)
            return retry, True
    return None, False


def _pending_claim_response(pending, key, rid=None, attempt=None):
    history = pending.get(key) or []
    if rid is not None:
        for entry in history:
            if entry[0] == rid and entry[1] == attempt and entry[2] == "open":
                return entry
    for entry in reversed(history):
        if entry[2] == "open":
            return entry
    return None


def _set_request_token(request, token):
    try:
        request.extensions["r006_request"] = token
    except Exception:
        pass
    try:
        setattr(request, "_r006_request", token)
    except Exception:
        pass


def _get_request_token(request):
    token = getattr(request, "_r006_request", None)
    if token is None:
        try:
            token = (request.extensions or {}).get("r006_request")
        except Exception:
            token = None
    return token


def _entry_for_token(token, scope):
    if not isinstance(token, dict):
        return None
    if token.get("scope") != scope:
        return None
    entry = token.get("entry")
    return entry if isinstance(entry, list) and len(entry) == 3 else None


def install(pipe, recorder):
    """Wrap the live pipeline. Returns (uninstall, state); wrappers never alter inputs or outputs."""
    outer = pipe.paddlex_pipeline
    px = getattr(outer, "_pipeline", None) or outer
    rec = recorder
    state = {"raw_layout_count": 0, "crop_to_region": {}, "region_queues": {},
             "region_cursors": {}, "queue_scope": None, "specs": {}, "q": 0,
             "recorder_errors": [], "late_hooks": 0, "transport_errors": 0}
    undo = []
    tl = threading.local()
    pending = {}      # (image bytes, query) → [[request_id, attempt, last_state], …]
    req_region = {}   # request_id → region id

    def patch(obj, name, value):
        original = getattr(obj, name)
        setattr(obj, name, value)
        undo.append(lambda: setattr(obj, name, original))

    def guarded(emit):
        """Recorder call inside an error path: keep the pipeline's exception, log ours."""
        try:
            return emit()
        except RecorderError as exc:
            state["recorder_errors"].append(f"{type(exc).__name__}: {exc}"[:300])

    # ---- layout --------------------------------------------------------------------------
    layout_model = px.layout_det_model

    def layout_call(images, **kwargs):
        rec.set_stage("layout")
        rec.event("layout", "begin")
        results = list(layout_model(images, **kwargs))
        n = len(results[0].get("boxes", []))
        state["raw_layout_count"] = n
        ids = [f"b{i}" for i in range(n)]
        rec.know_regions(ids)
        rec.event("layout", "ok", regions=ids, objects=[(canonical({
            "boxes": [jsonable(b) for b in results[0].get("boxes", [])],
            "warp_params": jsonable(results[0].get("warp_params")),
            "kwargs": {k: jsonable(v) for k, v in kwargs.items() if k != "images"},
            "image_shape": list(images[0].shape)}), "layout", "json")])
        return iter(results)

    patch(px, "layout_det_model", Proxy(layout_model, layout_call))

    # ---- select / crop / merge -------------------------------------------------------------
    def filter_call(original):
        def wrapped(layout_det_res, mode):
            rec.set_stage("select")
            before = len(layout_det_res.get("boxes", []))
            ids = [f"b{i}" for i in range(before)]
            raw = state["raw_layout_count"]
            # filter_overlap_boxes deep-copies its argument, so this dict is the very `layout_det_res`
            # the final result carries (uniform pages were cleared in place before this call).
            carried = {"result": {"input_path": None, "page_index": layout_det_res.get("page_index"),
                                  "boxes": [jsonable(b) for b in layout_det_res.get("boxes", [])],
                                  "warp_params": jsonable(layout_det_res.get("warp_params"))}}
            if before == 0:
                out = original(layout_det_res, mode)
                reason = "layout_model_returned_no_boxes" if raw == 0 else "uniform_page_cleared_boxes"
                rec.event("select", "skipped", reason=reason,
                          objects=[(canonical({"boxes_in": 0, "raw_layout_count": raw}), "layout", "json"),
                                   (canonical(carried), "layout", "json")])
                return out
            rec.event("select", "begin", regions=ids)
            out = original(layout_det_res, mode)
            after = len(out.get("boxes", []))
            summary = {"boxes_in": before, "boxes_kept": after, "dropped_by_overlap": before - after,
                       "raw_layout_count": raw}
            kept = {"input_path": None, "page_index": out.get("page_index"),
                    "boxes": [jsonable(b) for b in out.get("boxes", [])],
                    "warp_params": jsonable(out.get("warp_params"))}
            objects = [(canonical(summary), "layout", "json"), (canonical(carried), "layout", "json"),
                       (canonical(kept), "layout", "json")]
            if after == 0:
                rec.event("select", "skipped", regions=ids, reason="all_boxes_dropped_by_overlap_filter", objects=objects)
            else:
                rec.event("select", "ok", regions=ids, objects=objects)
            return out
        return wrapped

    def crop_call(original):
        def wrapped(image, boxes, mode, **kwargs):
            rec.set_stage("crop")
            out = original(image, boxes, mode, **kwargs)
            rec.event("crop", "ok", regions=[f"b{i}" for i in range(len(boxes))], objects=[(canonical({
                "pre_merge_blocks": [block_meta(b) for b in out],
                "crop_kwargs": {k: jsonable(v) for k, v in kwargs.items()}}), "crop", "json")])
            return out
        return wrapped

    def merge_call(original):
        def wrapped(blocks_for_img, cfg, correction=None):
            out = original(blocks_for_img, cfg, correction)
            ids = [f"r{j}" for j in range(len(out))]
            rec.know_regions(ids)
            objects = [(canonical({
                "post_merge_blocks": [block_meta(b) for b in out],
                "block_crops": [{"j": j, "crop_sha256": hashlib.sha256(png_bytes(b["img"])).hexdigest()}
                                for j, b in enumerate(out) if b.get("img") is not None],
                "page_correction": None if correction is None else {
                    "rot90_k": correction.rot90_k, "homography": jsonable(correction.homography)},
                "merge_layout_blocks": cfg["merge_layout_blocks"],
                "use_layout_deform": cfg["use_layout_deform"]}), "transform", "json")]
            for block in out:
                if block.get("img") is not None:
                    objects.append((png_bytes(block["img"]), "crop", "png"))
            rec.event("crop", "ok", regions=ids, objects=objects)
            return out
        return wrapped

    def collect_call(original):
        def wrapped(i, blocks_for_img, imgs_in_doc, cfg):
            _reset_region_queue(state, _scope_key(rec))
            entries, has_spotting, drop_figures = original(i, blocks_for_img, imgs_in_doc, cfg)
            sent = {e[1] for e in entries}
            entry_crops = []
            objects = []
            for e in entries:
                png = encoded_png(e[2])
                sha = hashlib.sha256(png).hexdigest()
                state["crop_to_region"][sha] = f"r{e[1]}"          # exact request bytes → region
                _region_queue_add(state, (sha, e[3]), f"r{e[1]}")
                entry_crops.append({"j": e[1], "crop_sha256": sha, "prompt": e[3], "pixel_key": list(e[4]),
                                    "figure_token_map": jsonable(e[5])})
                objects.append((png, "encoded_image", "png"))
            objects.append((canonical({
                "entries": entry_crops,
                "skipped": [{"j": j, "label": b.get("label"),
                             "reason": "image_label" if b.get("label") in cfg["image_labels"] else "no_crop"}
                            for j, b in enumerate(blocks_for_img) if j not in sent],
                "has_spotting": has_spotting, "drop_figures": sorted(drop_figures),
                "image_labels": list(cfg["image_labels"]), "layout_prep_cfg": jsonable(cfg)}), "assembly_settings", "json"))
            rec.event("select", "ok", regions=[f"r{j}" for j in range(len(blocks_for_img))], objects=objects)
            return entries, has_spotting, drop_figures
        return wrapped

    for name, maker in (("_paddleocr_vl_filter_overlap_boxes", filter_call),
                        ("_paddleocr_vl_merge_adjacent_blocks", merge_call),
                        ("_paddleocr_vl_collect_block_vlm_inputs", collect_call)):
        patch(px, name, maker(getattr(px, name)))
    cropper = px.crop_by_boxes
    patch(px, "crop_by_boxes", Proxy(cropper, crop_call(lambda image, boxes, mode, **kw: cropper(image, boxes, mode, **kw))))

    # ---- batching, assembly → parsed blocks -----------------------------------------------
    def aggregate_call(original):
        def wrapped(page_results):
            out = original(page_results)
            state["image_owner"] = {}
            for info in out[3].values():
                for (i, j), image in zip(info["vlm_block_ids"], info["images"]):
                    state["image_owner"][id(image)] = j
            return out
        return wrapped

    def assemble_call(original):
        def wrapped(blocks, batch_dict, id2pixel, drop_figures, vis_image_labels):
            rec.set_stage("parse")
            raw = {}
            for info in batch_dict.values():
                for (i, j), res in zip(info["vlm_block_ids"], info.get("vlm_results", [])):
                    raw[f"r{j}"] = None if res is None else (res.get("result") or "")
            out = original(blocks, batch_dict, id2pixel, drop_figures, vis_image_labels)
            parsed = [[{"j": j, "label": b.label, "bbox": list(b.bbox), "content": b.content,
                        "group_id": b.group_id, "quad": jsonable(b.quad),
                        "polygon_points": jsonable(b.polygon_points),
                        "image_path": (b.image or {}).get("path") if isinstance(b.image, dict) else None}
                       for j, b in enumerate(page)] for page in out[0]]
            rec.event("parse", "ok", regions=sorted(raw, key=lambda s: int(s[1:])),
                      objects=[(canonical({"raw_results": raw}), "raw_response", "json"),
                               (canonical({"pages": len(parsed), "parsing_res_list": parsed[0] if parsed else [],
                                           "vis_image_labels": list(vis_image_labels),
                                           "drop_figures": sorted(drop_figures)}), "parsed_blocks", "json")])
            return out
        return wrapped

    for name, maker in (("_paddleocr_vl_aggregate_vlm_batches", aggregate_call),
                        ("_paddleocr_vl_assemble_parsing_results", assemble_call)):
        patch(px, name, maker(getattr(px, name)))

    # ---- VL recognition: process → request specs → every HTTP attempt ----------------------
    pred = px.vl_rec_model
    try:
        http = pred.genai_client._client._client
    except AttributeError as exc:
        raise RecorderError(f"Cannot locate the OpenAI http client: {exc!r}") from exc

    def process_call(data, **kwargs):
        rec.set_stage("request")
        return pred.__dict__["_hd_original_process"](data, **kwargs)

    def specs_call(client, data, image_format, max_new_tokens, skip_special_tokens,
                   repetition_penalty, temperature, top_p, min_pixels, max_pixels):
        scope = _scope_key(rec)
        _reset_region_queue(state, scope)
        specs = pred.__dict__["_hd_original_specs"](client, data, image_format, max_new_tokens, skip_special_tokens,
                                                    repetition_penalty, temperature, top_p, min_pixels, max_pixels)
        for item, (messages, request_kwargs) in zip(data, specs):
            url = messages[0]["content"][0]["image_url"]["url"]
            encoded = base64.b64decode(url.split(",", 1)[1])
            sha = hashlib.sha256(encoded).hexdigest()
            state["q"] += 1
            rid = f"q{state['q']}"
            region = _region_queue_take(state, (sha, item["query"]))
            if region is None:
                region = state["crop_to_region"].get(sha)
            req_region[rid] = region
            _pending_add(pending, (scope, encoded, item["query"]), rid)
            state["specs"][(rid, 1)] = {
                "model": client._model_name, "messages": [
                    {"role": messages[0]["role"], "content": [
                        {"type": "image_url", "image_url": {"url": "sha256:" + sha}},
                        {"type": "text", "text": item["query"]}]}],
                "request_kwargs": jsonable(request_kwargs), "image_format": image_format,
                "region": region, "attempt": 1}
        return specs

    async def on_request(request):
        if rec.closed:                                  # page attempt already sealed by its terminal
            state["late_hooks"] += 1
            return
        encoded, text = _key_of(request.content)
        scope = _scope_key(rec)
        entry, retry = _pending_claim_request(pending, (scope, encoded, text), rec.request_parent)
        if entry is None:
            raise RecorderError("HTTP request without a registered spec")
        rid, attempt = entry[0], entry[1]
        if retry:
            # SDK retry of the same body: after an error response, or after a transport failure
            # that produced no response at all. A new attempt of the same request.
            spec = dict(state["specs"][(rid, 1)])
            spec["attempt"] = attempt
            state["specs"][(rid, attempt)] = spec
        region = req_region.get(rid)
        rec.set_stage("request")
        rec.event("request", "begin", regions=[region] if region else [], request_id=rid, attempt=attempt,
                  objects=[(canonical(state["specs"][(rid, attempt)]), "request", "json"),
                           (encoded, "encoded_image", "png")])
        _set_request_token(request, {"scope": scope, "entry": entry})

    async def on_response(response):
        if rec.closed:
            state["late_hooks"] += 1
            return
        await response.aread()
        request = response.request
        scope = _scope_key(rec)
        token = _get_request_token(request)
        if token is not None:
            entry = _entry_for_token(token, scope)
            if entry is None:
                state["late_hooks"] += 1
                return
        else:
            encoded, text = _key_of(request.content)
            entry = _pending_claim_response(pending, (scope, encoded, text))
        if entry is None:
            raise RecorderError("HTTP response without an open request")
        rid, attempt = entry[0], entry[1]
        region = req_region.get(rid)
        regions = [region] if region else []
        rec.set_stage("response")
        parents = [rec.request_parent(rid, attempt)]
        if response.status_code == 200:
            payload = json.loads(response.content)
            content = payload["choices"][0]["message"]["content"]
            entry[2] = "ok"
            rec.event("response", "ok", regions=regions, request_id=rid, attempt=attempt, parents=parents,
                      objects=[(canonical(payload), "raw_response", "json"),
                               ((content or "").encode("utf8"), "raw_response", "utf8")])
        else:
            entry[2] = "error"
            rec.event("response", "error", regions=regions, request_id=rid, attempt=attempt, parents=parents,
                      reason=f"http {response.status_code}: {response.content[:100].decode('utf8', 'replace')}",
                      failure_stage="response", objects=[(response.content, "error", "utf8")])

    http.event_hooks["request"].append(on_request)
    http.event_hooks["response"].append(on_response)
    undo.append(lambda: http.event_hooks["request"].remove(on_request))
    undo.append(lambda: http.event_hooks["response"].remove(on_response))

    # ---- transport: a request that never got a response (refused, reset, timeout) ---------------
    # httpx has no hook for transport exceptions; the SDK turns them into APIConnectionError /
    # APITimeoutError and the worker wraps that. Wrap the transport so the attempt is answered by a
    # `response/error` carrying the transport exception's class, then re-raise the original exception.
    real_transport = http._transport

    class TransportProxy:
        def __getattr__(self, name):
            return getattr(real_transport, name)

        async def handle_async_request(self, request):
            try:
                return await real_transport.handle_async_request(request)
            except Exception as exc:
                if not rec.closed:
                    scope = _scope_key(rec)
                    token = _get_request_token(request)
                    entry = None
                    if token is not None:
                        entry = _entry_for_token(token, scope)
                    else:
                        encoded, text = _key_of(request.content)
                        entry = _pending_claim_response(pending, (scope, encoded, text))
                    if entry is not None and entry[2] == "open":
                        entry[2] = "error"
                        rid, attempt = entry[0], entry[1]
                        region = req_region.get(rid)
                        parent = rec.request_parent(rid, attempt)
                        guarded(lambda: rec.event(
                            "response", "error", regions=[region] if region else [], request_id=rid, attempt=attempt,
                            parents=[parent] if parent else [], reason=f"transport: {type(exc).__name__}",
                            failure_stage="response", objects=[(repr(exc).encode("utf8"), "error", "utf8")]))
                raise

    http._transport = TransportProxy()
    undo.append(lambda: setattr(http, "_transport", real_transport))

    def flush_requests(error_text):
        """Called right before the terminal: no request may stay open once the attempt is sealed.

        Requests the SDK registered but never dispatched are `request/skipped`; requests that were
        on the wire when the page gave up are `response/error` with the same request_id+attempt as
        their begin, so V still sees every begin answered. Hooks firing after the terminal are only
        counted (state["late_hooks"]).
        """
        rec.set_stage("response")
        error_type = error_text.split(":", 1)[0] if error_text else "page attempt ended"
        payload = ((error_text or "page attempt ended").encode("utf8"), "error", "utf8")
        for history in list(pending.values()):
            for entry in list(history):
                if entry[2] not in ("registered", "open"):
                    continue
                rid, attempt = entry[0], entry[1]
                parent = rec.request_parent(rid, attempt)
                region = req_region.get(rid)
                regions = [region] if region else []
                state_before = entry[2]
                entry[2] = "skipped" if state_before == "registered" else "error"
                if state_before == "registered" or parent is None:  # never dispatched
                    guarded(lambda: rec.event(
                        "request", "skipped", regions=regions, request_id=rid, attempt=attempt,
                        reason="aborted_before_send: " + error_type, objects=[payload]))
                else:                                       # dispatched, no answer before the terminal
                    guarded(lambda: rec.event(
                        "response", "error", regions=regions, request_id=rid, attempt=attempt,
                        parents=[parent], reason="aborted_in_flight: " + error_type,
                        failure_stage="response", objects=[payload]))

    pred.__dict__["_hd_original_process"] = pred.process
    pred.__dict__["_hd_original_specs"] = pred._doc_vlm_genai_build_request_specs
    patch(pred, "process", process_call)
    patch(pred, "_doc_vlm_genai_build_request_specs", specs_call)
    state["flush_requests"] = flush_requests

    def uninstall():
        for step in reversed(undo):
            step()
        pred.__dict__.pop("_hd_original_process", None)
        pred.__dict__.pop("_hd_original_specs", None)

    return uninstall, state
