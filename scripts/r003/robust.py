"""R003 robustness · same-source variants of public development pages.

Two groups, kept apart (task/R003/TASK.md §2):

  record shift   (offline, no pixel changes): every coordinate of a sealed B1 trajectory is translated
                 by the padding offset (left +10 % white: x += W' − W, page width W' = round(1.1·W);
                 right +10 % white: x unchanged, width W'). The copy is re-sealed like an amendment and
                 must pass V; A and B replayed from it must reproduce the original Markdown byte for
                 byte and a JSON that equals the original JSON with the same translation applied.
  real pixels    (live inference): the padded images are built and run through the full chain (B1
                 capture); each variant is compared with its original on Markdown bytes, layout boxes
                 (inverse-projected, matched by label and IoU ≥ 0.5, greedy by score, ties by centre
                 distance), crop digests and response texts, so the first divergence has a stage.

Nothing here is an accuracy: a pixel change is not a score, and no GT is involved.
"""
import json
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r003 import tamper
from scripts.r003.compare import _strip_volatile
from scripts.r003.trace import canonical, digest

SIDES = ("left", "right")
RATIO = 0.10
IOU_MIN = 0.5
SUFFIX = {"orig": "__orig", "left": "__left", "right": "__right"}


def padded_width(width):
    return int(round(width * (1 + RATIO)))


def offset(side, width):
    """x translation of the original page inside the padded page."""
    return padded_width(width) - width if side == "left" else 0


# ---- geometry -----------------------------------------------------------------------------
def _shift_pts(pts, dx):
    return [[p[0] + dx, p[1]] for p in pts] if pts else pts


def shift_box(box, dx):
    """A layout box dict in place: coordinate [x1,y1,x2,y2] and quad [[x,y]×4]."""
    if box.get("coordinate"):
        x1, y1, x2, y2 = box["coordinate"]
        box["coordinate"] = [x1 + dx, y1, x2 + dx, y2]
    if box.get("quad"):
        box["quad"] = _shift_pts(box["quad"], dx)
    if box.get("polygon_points"):
        box["polygon_points"] = _shift_pts(box["polygon_points"], dx)
    return box


def _shift_block(b, dx, bbox_key, quad_key, poly_key):
    if b.get(bbox_key):
        x1, y1, x2, y2 = b[bbox_key]
        b[bbox_key] = [x1 + dx, y1, x2 + dx, y2]
    if b.get(quad_key):
        b[quad_key] = _shift_pts(b[quad_key], dx)
    if b.get(poly_key):
        b[poly_key] = _shift_pts(b[poly_key], dx)
    return b


def shift_layout(obj, dx, width):
    """Any recorded object that carries page geometry, in place: layout results (boxes / result.boxes /
    image_shape), transforms (pre-/post-merge blocks), the page header (width), parsed blocks and the
    judge's `res` (width, parsing_res_list, layout_det_res). Text, scores, order and warp params stay."""
    if not isinstance(obj, dict):
        return obj
    if "width" in obj and "height" in obj and width:              # page header or input pixel spec
        obj["width"] = width
    if isinstance(obj.get("image_shape"), list) and len(obj["image_shape"]) == 3:
        obj["image_shape"][1] = width
    for key in ("boxes",):
        if isinstance(obj.get(key), list):
            for box in obj[key]:
                shift_box(box, dx)
    for key in ("result", "res", "header", "layout_det_res"):
        if isinstance(obj.get(key), dict):
            shift_layout(obj[key], dx, width)
    for key in ("pre_merge_blocks", "post_merge_blocks"):
        if isinstance(obj.get(key), list):
            for b in obj[key]:
                _shift_block(b, dx, "box", "quad", "polygon_points")
    if isinstance(obj.get("parsing_res_list"), list):
        blocks = obj["parsing_res_list"]
        for b in (blocks[0] if blocks and isinstance(blocks[0], list) else blocks):
            _shift_block(b, dx, "bbox", "quad", "polygon_points")
            _shift_block(b, dx, "block_bbox", "block_quad", "block_polygon_points")
    return obj


def shift_final_json(res, side):
    """The expected output of a record-shifted page: the original JSON, translated."""
    obj = json.loads(json.dumps(res))
    w = obj.get("width")
    if not w:
        return obj                                               # no page geometry in this JSON: nothing to translate
    return shift_layout(obj, offset(side, w), padded_width(w))


# ---- images -------------------------------------------------------------------------------
def pad_image(src, dst, side):
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size
        new_w = padded_width(w)
        canvas = Image.new("RGB", (new_w, h), (255, 255, 255))
        canvas.paste(im, (offset(side, w), 0))
        canvas.save(dst, format="PNG")
    return {"width": w, "height": h, "padded_width": new_w, "offset_x": offset(side, w)}


def pad_folder(images, out):
    """<stem>.png → <stem>__orig.png, <stem>__left.png, <stem>__right.png. Returns a size table."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    table = {}
    for src in sorted(Path(images).iterdir()):
        if src.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        stem = src.stem
        shutil.copyfile(src, out / f"{stem}{SUFFIX['orig']}.png")
        if src.suffix.lower() != ".png":
            from PIL import Image
            with Image.open(src) as im:
                im.convert("RGB").save(out / f"{stem}{SUFFIX['orig']}.png", format="PNG")
        sizes = {}
        for side in SIDES:
            sizes[side] = pad_image(src, out / f"{stem}{SUFFIX[side]}.png", side)
        table[stem] = sizes
    # the table goes next to the image folder: capture requires an image-only directory
    (out.parent / (out.name + ".pad-table.json")).write_text(json.dumps(table, indent=1), encoding="utf8")
    return table


# ---- record shift (re-sealed copy) -----------------------------------------------------------
def shift_run(run_dir, out, side):
    """Translate every non-warmup page attempt of a sealed run by the padding offset; re-seal."""
    dst = tamper.copy_run(run_dir, out, keep_outputs=True)
    events = tamper._events(dst)
    sizes = {}
    shifted_events = 0
    for e in events:
        for ref in e["objects"]:
            path = dst / "objects" / ref["sha256"]
            if ref["role"] in ("final_md", "final_json"):
                continue                                           # judge outputs: reference stays the original
            if ref["format"] != "json":
                continue
            obj = json.loads(path.read_bytes().decode("utf8"))
            width = None
            if "width" in obj and "height" in obj:
                width = obj["width"]
            elif isinstance(obj.get("image_shape"), list) and len(obj["image_shape"]) == 3:
                width = obj["image_shape"][1]
            elif isinstance(obj.get("post_merge_blocks"), list) or isinstance(obj.get("pre_merge_blocks"), list)                     or isinstance(obj.get("parsing_res_list"), list) or "header" in obj                     or isinstance(obj.get("boxes"), list) or "result" in obj:
                width = sizes.get((e["page_id"], e["trial"]))
            if width is None:
                continue
            sizes[(e["page_id"], e["trial"])] = width
            dx = offset(side, width)
            data = canonical(shift_layout(obj, dx, padded_width(width)))
            if data != path.read_bytes():
                new_sha = digest(data)
                (dst / "objects" / new_sha).write_bytes(data)
                ref.update(sha256=new_sha, bytes=len(data))
                shifted_events += 1
    tamper._write_events(dst, events)
    note = {"record_shift": side, "ratio": RATIO, "rule": "x += W' − W (left) or x unchanged (right); W' = round(1.1·W)",
            "objects_shifted": shifted_events, "judge_outputs": "unchanged copies of the original run"}
    tamper._reseal(dst, events, note)
    return dst, shifted_events


# ---- per-page facts for the live comparison ---------------------------------------------------
def page_facts(run_dir):
    """Per (page name, trial): state, md digest, layout boxes, crop digests per region, response texts."""
    run_dir = Path(run_dir)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf8"))
    rows = {}
    for l in (run_dir / "pages.jsonl").read_text(encoding="utf8").splitlines():
        if l.strip():
            r = json.loads(l)
            rows[r["page_id"]] = r
    index = {o["sha256"]: o for o in json.loads((run_dir / "manifest.json").read_text(encoding="utf8"))["objects"]}
    facts = {}
    by_page = defaultdict(list)
    for l in (run_dir / "events.jsonl").read_bytes().split(b"\n"):
        if l:
            e = json.loads(l)
            by_page[(e["page_id"], e["trial"])].append(e)
    for (pid, trial), evs in by_page.items():
        row = rows.get(pid)
        if row is None or trial != 1:
            continue
        f = {"page_id": pid, "page": row["page"], "state": "ok" if not row["error"] else "error",
             "error": row["error"], "md_sha256": row["md_sha256"], "ms": row["ms"], "boxes": [], "crops": {},
             "responses": {}, "blocks": 0, "width": None}
        for e in evs:
            for ref in e["objects"]:
                if ref["format"] != "json":
                    continue
                obj = json.loads((run_dir / "objects" / ref["sha256"]).read_bytes().decode("utf8"))
                if ref["role"] == "layout" and e["stage"] == "layout" and e["state"] == "ok":
                    f["boxes"] = obj["boxes"]
                    f["width"] = obj["image_shape"][1]
                elif ref["role"] == "assembly_settings" and "entries" in obj:
                    f["crops"] = {f"r{en['j']}": en["crop_sha256"] for en in obj["entries"]}
                elif ref["role"] == "parsed_blocks":
                    f["blocks"] = len(obj["parsing_res_list"])
                elif ref["role"] == "assembly_settings" and "header" in obj:
                    f["width"] = obj["header"]["width"]
            if e["stage"] == "response" and e["state"] == "ok":
                for o in e["objects"]:
                    if o["role"] == "raw_response" and o["format"] == "utf8":
                        for region in e["regions"]:
                            f["responses"][region] = o["sha256"]
        f["failure_stage"] = next((e.get("failure_stage") for e in evs if e["stage"] == "terminal" and e["state"] == "error"), None)
        facts[pid] = f
    return facts


def _iou(a, b):
    ax1, ay1, ax2, ay2 = a["coordinate"]
    bx1, by1, bx2, by2 = b["coordinate"]
    ix = max(0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0, min(ay2, by2) - max(ay1, by1))
    inter = ix * iy
    union = max(1e-9, (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter)
    return inter / union


def match_boxes(orig, var, dx):
    """One-to-one matching of variant boxes (inverse-projected by dx) to original boxes.
    Pre-declared rule: label equal and IoU ≥ IOU_MIN, greedy by original score, ties by centre distance."""
    pairs, label_changed, used_v = [], 0, set()
    for i in sorted(range(len(orig)), key=lambda k: (-orig[k].get("score", 0), k)):
        ob = orig[i]
        best, best_iou, best_dist = None, 0.0, None
        for j, vb in enumerate(var):
            if j in used_v:
                continue
            x1, y1, x2, y2 = vb["coordinate"]
            proj = {"coordinate": [x1 - dx, y1, x2 - dx, y2]}
            iou = _iou(ob, proj)
            if iou < IOU_MIN:
                continue
            oc = ((ob["coordinate"][0] + ob["coordinate"][2]) / 2, (ob["coordinate"][1] + ob["coordinate"][3]) / 2)
            vc = ((x1 - dx + x2 - dx) / 2, (y1 + y2) / 2)
            dist = (oc[0] - vc[0]) ** 2 + (oc[1] - vc[1]) ** 2
            if iou > best_iou or (iou == best_iou and (best_dist is None or dist < best_dist)):
                best, best_iou, best_dist = j, iou, dist
        if best is None:
            pairs.append({"orig": i, "var": None})
            continue
        used_v.add(best)
        if var[best]["label"] != ob["label"]:
            label_changed += 1
        pairs.append({"orig": i, "var": best, "iou": round(best_iou, 4),
                      "label": ob["label"], "label_equal": var[best]["label"] == ob["label"],
                      "order_orig": ob.get("order"), "order_var": var[best].get("order")})
    missing = [p["orig"] for p in pairs if p["var"] is None]
    extra = [j for j in range(len(var)) if j not in used_v]
    order_changed = sum(1 for p in pairs if p["var"] is not None and p.get("order_orig") != p.get("order_var"))
    return {"matched": len(pairs) - len(missing), "missing": len(missing), "extra": len(extra),
            "label_changed": label_changed, "order_changed": order_changed, "pairs": pairs}


def variants_report(orig_run, var_run):
    """Original vs left/right variant of every stem, from two sealed B1 runs (live inference)."""
    var = page_facts(var_run)
    by_name = {f["page"]: f for f in var.values()}
    # the same pages in the ordinary examples run (if given): natural variation across runs
    examples_md = {}
    if orig_run and Path(orig_run).name != Path(var_run).name:
        rows = [json.loads(l) for l in (Path(orig_run) / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
        for r in rows:
            examples_md.setdefault(r["page"], set()).add(r["md_sha256"])
    groups = []
    for stem in sorted({f["page"][: -len(SUFFIX["orig"]) - 4] for f in var.values() if SUFFIX["orig"] in f["page"]}):
        base_name = stem + SUFFIX["orig"] + ".png"
        o = by_name.get(base_name)
        if o is None:
            continue
        g = {"stem_index": len(groups), "orig": {"page_id": o["page_id"], "state": o["state"], "boxes": len(o["boxes"]), "ms": o["ms"],
                                                 "md_identical_to_examples_run": (o["md_sha256"] in examples_md.get(stem + ".png", set()))
                                                 if examples_md and o["state"] == "ok" else None},
             "variants": {}}
        # the original is the __orig copy in the same run: same process, same warm-up, same pass
        for side in SIDES:
            v = by_name.get(stem + SUFFIX[side] + ".png")
            if v is None:
                continue
            dx = offset(side, o["width"]) if o["width"] else None
            m = match_boxes(o["boxes"], v["boxes"], dx or 0) if (o["state"] == "ok" and v["state"] == "ok") else None
            same_state = o["state"] == v["state"]
            md_same = same_state and o["md_sha256"] == v["md_sha256"]
            crops_same = sum(1 for k, sha in o["crops"].items() if v["crops"].get(k) == sha)
            resp_same = sum(1 for k, sha in o["responses"].items() if v["responses"].get(k) == sha)
            if not same_state:
                first = "state"
            elif m and (m["missing"] or m["extra"] or m["label_changed"]):
                first = "layout"
            elif crops_same != len(o["crops"]) or len(o["crops"]) != len(v["crops"]):
                first = "crop"
            elif resp_same != len(o["responses"]) or len(o["responses"]) != len(v["responses"]):
                first = "response"
            elif not md_same:
                first = "output"
            else:
                first = "none"
            g["variants"][side] = {
                "page_id": v["page_id"], "state": v["state"], "md_identical": md_same, "first_divergence": first,
                "boxes_orig": len(o["boxes"]), "boxes_var": len(v["boxes"]),
                "boxes_matched": None if m is None else m["matched"], "boxes_missing": None if m is None else m["missing"],
                "boxes_extra": None if m is None else m["extra"], "label_changed": None if m is None else m["label_changed"],
                "order_changed": None if m is None else m["order_changed"],
                "crops_identical": crops_same, "crops_orig": len(o["crops"]), "crops_var": len(v["crops"]),
                "responses_identical": resp_same, "responses_orig": len(o["responses"]), "responses_var": len(v["responses"]),
                "ms_orig": o["ms"], "ms_var": v["ms"]}
        groups.append(g)
    summary = {}
    for side in SIDES:
        vs = [g["variants"][side] for g in groups if side in g["variants"]]
        summary[side] = {"pages": len(vs), "md_identical": sum(1 for v in vs if v["md_identical"]),
                         "first_divergence": dict(Counter(v["first_divergence"] for v in vs)),
                         "boxes_matched": sum(v["boxes_matched"] or 0 for v in vs),
                         "boxes_missing": sum(v["boxes_missing"] or 0 for v in vs),
                         "boxes_extra": sum(v["boxes_extra"] or 0 for v in vs),
                         "label_changed": sum(v["label_changed"] or 0 for v in vs),
                         "order_changed": sum(v["order_changed"] or 0 for v in vs),
                         "crops_identical": sum(v["crops_identical"] for v in vs),
                         "crops_orig_total": sum(v["crops_orig"] for v in vs),
                         "responses_identical": sum(v["responses_identical"] for v in vs),
                         "responses_orig_total": sum(v["responses_orig"] for v in vs)}
    summary["orig_md_identical_to_examples_run"] = sum(1 for g in groups if g["orig"]["md_identical_to_examples_run"])
    summary["orig_compared_to_examples_run"] = sum(1 for g in groups if g["orig"]["md_identical_to_examples_run"] is not None)
    return {"schema": "hd.trace.variants.v1", "original_run": Path(orig_run).name, "variant_run": Path(var_run).name,
            "original_definition": "the __orig copy of each page inside the variant run; examples run only for cross-run drift",
            "iou_min": IOU_MIN, "ratio": RATIO,
            "rule": "variant boxes inverse-projected by the padding offset; label equal and IoU ≥ iou_min; "
                    "greedy by original score, ties by centre distance",
            "groups": groups, "summary": summary}


IMG_TAG = re.compile(r'<img [^>]*/>')


def shifted_report(reference, shifted_dir, assembly_out, response_out):
    """Record-shifted copy: the replay must reproduce the original Markdown and the translated original JSON.

    The MarkdownConverter embeds absolute box coordinates in image-block file names
    (imgs/img_in_image_box_x1_y1_x2_y2.jpg) and prints the display width relative to the page width, so
    a page with image blocks legitimately differs inside its <img …/> tag. Three verdicts per page:
    md_identical (bytes), md_identical_modulo_img_tag (tag normalised), json_identical (translated
    original). Anything else is `other` and is a divergence to explain.
    """
    from scripts.r003.compare import reference_terms, _replay_rows
    terms = reference_terms(reference)
    note = json.loads((Path(shifted_dir) / "manifest.json").read_text(encoding="utf8"))["amended"]
    side = note["record_shift"]
    out = {"schema": "hd.trace.shifted.v1", "side": side, "objects_shifted": note["objects_shifted"], "modes": {}}
    for mode, out_dir in (("assembly", assembly_out), ("response", response_out)):
        if not out_dir:
            continue
        _, rows, outs = _replay_rows(out_dir)
        counts = Counter()
        pages = []
        for pid, ref in sorted(terms.items()):
            if ref["state"] != "ok":
                counts["not_ok_reference"] += 1
                continue
            row = rows.get(pid)
            if row is None or row["state"] != "ok" or pid not in outs:
                counts["replay_not_ok"] += 1
                pages.append({"page_id": pid, "verdict": "replay_not_ok"})
                continue
            got_md, ref_md = outs[pid]["md"], ref["md"]
            md_same = got_md == ref_md
            tag_same = IMG_TAG.sub("<img/>", got_md.decode("utf8")) == IMG_TAG.sub("<img/>", ref_md.decode("utf8"))
            expected = _strip_volatile({"res": shift_final_json(json.loads(ref["json"])["res"], side)})
            json_same = _strip_volatile(json.loads(outs[pid]["json"])) == expected
            has_img = bool(IMG_TAG.search(ref_md.decode("utf8")))
            verdict = "identical" if md_same else ("image_tag_only" if tag_same else "other")
            pages.append({"page_id": pid, "verdict": verdict, "md_identical": md_same, "md_identical_modulo_img_tag": tag_same,
                          "json_identical": json_same, "image_blocks": has_img})
            counts[verdict] += 1
            counts["md_identical"] += int(md_same)
            counts["md_identical_modulo_img_tag"] += int(tag_same)
            counts["json_identical"] += int(json_same)
            counts["pages_with_image_blocks"] += int(has_img)
            counts["all_three"] += int(md_same and json_same)
        out["modes"][mode] = {"reference_ok": sum(1 for r in terms.values() if r["state"] == "ok"), **counts, "pages": pages}
    return out
