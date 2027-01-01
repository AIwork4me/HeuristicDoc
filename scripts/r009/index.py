"""A stage: rebuild the R009 work manifest and the private geometric reference.

The work manifest written for model processes contains no GT, teacher text,
source identity beyond anonymous keys, or routing oracle.  GT and teacher text
are written to separate private judge files.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import sys

from scripts.r008 import config as R8
from scripts.r008 import evidence as E
from scripts.r008.pixels import decode_png_rgb, route_rgb
from .common import sha, read_json, read_jsonl, write_json, write_jsonl

R008_INPUTS_SHA = "38a4deb1806ad6fbe2bf10dfbbe7599bf581f519a2fa631d72c73a5d3cd86fe4"
EXPECTED_GROUPS = {"Z": (382, 298), "Adapt": (47, 34), "H": (739, 397),
                   "L": (419, 200), "X": (64, 4)}
GT_SHA = "a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496"


def polygon(points):
    from shapely.geometry import Polygon
    p = Polygon([(float(x), float(y)) for x, y in points])
    if not p.is_valid:
        p = p.buffer(0)
    return p if not p.is_empty and p.area > 0 else None


def block_points(blk):
    if blk.get("quad"):
        return blk["quad"]
    x0, y0, x1, y1 = blk["box"]
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def reference_binding(uid, gt_row, geo, slots, group, source):
    """Geometric reference for the C5 slots of one page; returns list of records."""
    out = []
    dets = gt_row["layout_dets"]
    prepared = []
    for d in dets:
        if d.get("ignore") or d.get("category_type") != "text_block":
            continue
        if not isinstance(d.get("text"), str) or not d["text"].strip():
            continue
        raw = d.get("poly") or []
        if len(raw) < 6:
            continue
        gp = polygon([(raw[i], raw[i + 1]) for i in range(0, len(raw), 2)])
        if gp is not None:
            prepared.append((d, gp))
    for slot in slots:
        j = int(slot["slot"][1:])
        en = geo["entries"].get(j)
        if en is None or j >= len(geo["blocks"]):
            out.append(dict(page=uid, source=source, group=group, slot=slot["slot"],
                            gt=None, reference_state="reject", reference_reason="missing_block",
                            iou=None, coverage=None, other_overlap=None, narrow=False))
            continue
        blk = geo["blocks"][j]
        bp = polygon(block_points(blk))
        if bp is None:
            out.append(dict(page=uid, source=source, group=group, slot=slot["slot"],
                            gt=None, reference_state="reject", reference_reason="bad_block_poly",
                            iou=None, coverage=None, other_overlap=None, narrow=False))
            continue
        matched, max_iou = [], 0.0
        for d, gp in prepared:
            inter = bp.intersection(gp).area
            union = bp.union(gp).area
            iou = inter / union if union else 0.0
            cov = inter / gp.area
            max_iou = max(max_iou, iou)
            if iou >= 0.85 and cov >= 0.98:
                matched.append((d, gp, iou, cov))
        rec = dict(page=uid, source=source, group=group, slot=slot["slot"], gt=None,
                   reference_state="reject", reference_reason="no_unique_match",
                   iou=round(max_iou, 6), coverage=None, other_overlap=None, narrow=False)
        if len(matched) == 1:
            d, gp, iou, cov = matched[0]
            other = 0.0
            for e, ep in [(e, gp2) for e, gp2 in prepared if e is not d]:
                other = max(other, bp.intersection(ep).area / ep.area)
            rec.update(iou=round(iou, 6), coverage=round(cov, 6), other_overlap=round(other, 6))
            if other >= 0.05:
                rec["reference_reason"] = "other_content_overlap"
            else:
                rec.update(gt=d["text"], reference_state="accept",
                           reference_reason="unique_text_block_iou085_cov098",
                           narrow=bool(iou >= 0.95))
        elif len(matched) > 1:
            rec["reference_reason"] = "multiple_text_blocks"
        out.append(rec)
    return out


def build(r008_private, full2, gt_path, out):
    r008_private, full2, out = Path(r008_private), Path(full2), Path(out)
    gt_path = Path(gt_path)
    if out.exists():
        raise ValueError("R009 private index directory already exists")
    if sha((r008_private / "inputs.json").read_bytes()) != R008_INPUTS_SHA:
        raise ValueError("R008 inputs digest changed")
    if sha(gt_path.read_bytes()) != GT_SHA:
        raise ValueError("GT digest differs from frozen pin")
    groups = {g: read_jsonl(r008_private / (g + ".jsonl")) for g in EXPECTED_GROUPS}
    rows = {}
    for g, items in groups.items():
        counts = (len(items), len({r["source"] for r in items}))
        if counts != EXPECTED_GROUPS[g]:
            raise ValueError("group inventory " + g)
        for r in items:
            if r["group"] != g or r["page"] in rows:
                raise ValueError("duplicate or misgrouped page")
            rows[r["page"]] = r
    if len(rows) != 1651 or sum(len(r["crops"]) for r in rows.values()) != 30577:
        raise ValueError("page/crop inventory")
    page_rows = {r["uid"]: r for r in read_jsonl(full2 / "pages.jsonl")}
    gt_rows = {Path(r["page_info"]["image_path"].replace("\\", "/")).name: r
               for r in json.loads(gt_path.read_text("utf-8"))}
    entries = {}
    for row in read_jsonl(r008_private / "entries_private.jsonl"):
        entries[(row["page"], row["slot"])] = row
    # Geometry objects from the original trial-1 events.
    events = defaultdict(list)
    with (full2 / "events.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            e = json.loads(line)
            if e.get("stage") in ("crop", "select"):
                events[e["page_id"]].append(e)
    out.mkdir(parents=False)
    (out / "crops").mkdir()
    screen_mismatch = 0
    mismatch_examples = []
    screen_counts = Counter()
    c5_work, teacher_rows, ref_rows, manifest_rows = [], [], [], []
    for uid, row in rows.items():
        if uid not in page_rows:
            raise ValueError("page row missing")
        transform = settings = None
        for e in events[uid]:
            if e.get("trial") != 1:
                continue
            for ref in e.get("objects", []):
                if ref.get("role") == "transform" and transform is None:
                    transform = read_json(full2 / "objects" / ref["sha256"])
                if ref.get("role") == "assembly_settings" and e["stage"] == "select" and settings is None:
                    obj = read_json(full2 / "objects" / ref["sha256"])
                    if "entries" in obj:
                        settings = obj
        if transform is None or settings is None:
            raise ValueError("missing transform/assembly for page")
        block_crops = {int(x["j"]): x["crop_sha256"] for x in transform.get("block_crops") or []}
        entry_map = {int(x["j"]): x for x in settings["entries"]}
        geo = {"blocks": transform["post_merge_blocks"], "entries": entry_map}
        gt_row = gt_rows.get(page_rows[uid]["name"])
        if gt_row is None:
            raise ValueError("GT page missing")
        page_c5 = []
        for crop in row["crops"]:
            j = int(crop["slot"][1:])
            ent = entries.get((uid, crop["slot"]))
            if ent is None or j not in block_crops:
                raise ValueError("entry missing")
            raw_png = (full2 / "objects" / block_crops[j]).read_bytes()
            decoded, meta = decode_png_rgb(raw_png)
            if decoded is None:
                screen_counts["decode_fail"] += 1
                code = "UNKNOWN"
            else:
                rgb, w, h = decoded
                coarse = R8.coarse_label(ent["raw_label"])
                route = (coarse if coarse != "unknown" and
                         R8.expected_prompt(ent["raw_label"]) == ent["prompt"] else "unknown")
                result = route_rgb(label=route, scheduled=True, rgb=rgb, w=w, h=h)
                code = result.code
                screen_counts[code] += 1
            if code != crop["code"]:
                screen_mismatch += 1
                if len(mismatch_examples) < 10:
                    mismatch_examples.append({
                        "group": row["group"], "slot": crop["slot"],
                        "expected": crop["code"], "actual": code,
                        "raw_label": ent["raw_label"], "prompt": ent["prompt"],
                        "coarse": ent["coarse"], "size": [w, h] if decoded else None,
                        "reason": (result.reason if decoded else "decode"),
                    })
            if code != "C5":
                continue
            if decoded is None:
                raise ValueError("C5 crop failed decode")
            rgb, w, h = decoded
            key = sha((uid + "|" + crop["slot"]).encode())
            crop_name = key + ".png"
            (out / "crops" / crop_name).write_bytes(raw_png)
            work = dict(slot=key, page=uid, source=row["source"], group=row["group"],
                        part=row["part"], original_slot=crop["slot"], image=crop_name,
                        width=w, height=h,
                        block_box=transform["post_merge_blocks"][j].get("box"),
                        crop_sha256=sha(raw_png))
            c5_work.append(work)
            page_c5.append({"slot": crop["slot"]})
            # Teacher text is private judge material, never read by prediction.
            rp = full2 / uid / ("response-" + crop["slot"] + ".json")
            t_state, t_text = "error", None
            if rp.is_file() and not rp.is_symlink():
                try:
                    payload = json.loads(rp.read_bytes().decode("utf-8"))
                    choices = payload.get("choices") or []
                    if len(choices) == 1:
                        content = (choices[0].get("message") or {}).get("content")
                        if isinstance(content, str) and content.strip():
                            t_state, t_text = "accept", content
                except Exception:
                    pass
            teacher_rows.append(dict(slot=key, page=uid, source=row["source"],
                                     group=row["group"], state=t_state, text=t_text))
        ref_rows.extend(reference_binding(uid, gt_row, geo, page_c5, row["group"], row["source"]))
        manifest_rows.append(dict(page=uid, source=row["source"], group=row["group"],
                                  part=row["part"], crops=len(row["crops"]),
                                  c5=len(page_c5), gt_page=page_rows[uid]["name"]))
    if screen_mismatch:
        raise ValueError("C5 bucket reproduction mismatch: %d %r"
                         % (screen_mismatch, mismatch_examples))
    if len(c5_work) != 4887 or len(ref_rows) != 4887 or len(teacher_rows) != 4887:
        raise ValueError("C5 inventory mismatch")
    # Key C5 reference rows by the anonymous model-visible slot key.
    key_by_page_slot = {(w["page"], w["original_slot"]): w["slot"] for w in c5_work}
    for r in ref_rows:
        r["original_slot"] = r["slot"]
        r["slot"] = key_by_page_slot[(r["page"], r["original_slot"])]
        r.pop("original_slot")
    write_jsonl(out / "c5_work.jsonl", c5_work)
    write_jsonl(out / "c5_teacher_private.jsonl", teacher_rows)
    write_jsonl(out / "c5_reference_private.jsonl", ref_rows)
    write_jsonl(out / "pages_manifest.jsonl", manifest_rows)
    manifest = dict(schema="hd.r009.index.v1", pages=len(rows), sources=933, crops=30577,
                    c5=len(c5_work), obligations=30579, physical_starts=30586,
                    screen_mismatch=screen_mismatch, screen_counts=dict(screen_counts),
                    gt_sha256=GT_SHA, r008_inputs_sha256=R008_INPUTS_SHA)
    write_json(out / "index_manifest.json", manifest)
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--r008-private", type=Path, required=True)
    p.add_argument("--full2", type=Path, required=True)
    p.add_argument("--gt", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        m = build(a.r008_private, a.full2, a.gt, a.out)
        print("R009_INDEX", m)
        return 0
    except Exception as exc:
        print("R009_INDEX_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
