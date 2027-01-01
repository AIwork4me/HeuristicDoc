"""R007-D0 real layout-only T/H runner (0.9B recognition server is never called)."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from scripts import r002_baseline as b0
from scripts.r006.core import canonical
from scripts.r007 import student

PREP_CFG = {
    "chart_max_pixels": 1003520, "chart_min_pixels": 112896,
    "formula_max_pixels": 1003520, "formula_min_pixels": 112896,
    "image_labels": ["image", "header_image", "footer_image", "chart", "seal"],
    "layout_deform_conf_thresh": 0.9, "layout_deform_min_keystone": 2.0,
    "layout_deform_min_roll": 2.0, "layout_deform_min_shear": 2.0,
    "layout_shape_mode": "auto", "merge_layout_blocks": True,
    "ocr_max_pixels": 1003520, "ocr_min_pixels": 112896,
    "seal_max_pixels": 1003520, "seal_min_pixels": 112896,
    "table_max_pixels": 1003520, "table_min_pixels": 112896,
    "use_chart_recognition": False, "use_layout_deform": True, "use_seal_recognition": False,
}


class LayoutPipeline:
    def __init__(self, assets):
        from paddleocr import PaddleOCRVL
        from paddlex.inference.pipelines.paddleocr_vl import pipeline as PP
        self.PP = PP
        self.assets = Path(assets)
        self.pipe = PaddleOCRVL(**b0.pipeline_options(self.assets, 8118))
        self.px = self.pipe.paddlex_pipeline._pipeline
        self.prep_cfg = dict(PREP_CFG)
        self.settings = self.px.get_model_settings(False, False, True, False, False, False, False, True,
                                                    use_layout_deform=True)
        if self.settings.get("use_doc_preprocessor"):
            raise ValueError("unexpected document preprocessor enabled")
        self.model_info = {
            "pipeline": "PaddleOCR-VL-1.8 configuration with local CPU PP-DocLayoutV4",
            "layout_detection_model_name": "PP-DocLayoutV4",
            "layout_only": True,
            "vlm_server_requested": False,
            "vlm_server_url": "http://127.0.0.1:8118/v1 (not contacted)",
            "use_layout_deform": True,
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_chart_recognition": False,
            "use_seal_recognition": False,
            "batch": 1,
            "concurrency": 1,
            "prep_cfg_sha256": hashlib.sha256(canonical(self.prep_cfg)).hexdigest(),
        }

    def v4_prepare(self, image_path):
        t0 = time.perf_counter()
        arrs = self.px.img_reader([str(image_path)])
        if len(arrs) != 1:
            raise ValueError("expected one image array")
        image = arrs[0]
        t_read = time.perf_counter()
        layout_results = list(self.px.layout_det_model(
            arrs, threshold=None, layout_nms=None, layout_unclip_ratio=None,
            layout_merge_bboxes_mode=None, layout_shape_mode="auto", filter_overlap_boxes=False,
            layout_split_formula=self.px.layout_split_formula))
        if len(layout_results) != 1:
            raise ValueError("layout model must return one result")
        layout_res = layout_results[0]
        t_v4 = time.perf_counter()
        page_images = self.PP.gather_imgs(image, layout_res.get("boxes") or [])
        prep = self.px._paddleocr_vl_prepare_page_serial_benchmarked(
            (0, image, layout_res, page_images, self.prep_cfg))
        _, blocks, entries, _has_spotting, _drop = prep
        t_prep = time.perf_counter()
        raw_boxes = len(layout_res.get("boxes") or [])
        for b in blocks:
            img = b.get("img")
            if img is None or getattr(img, "size", 0) == 0:
                raise ValueError("empty crop block")
        return {"v4_boxes": raw_boxes, "post_merge_blocks": len(blocks), "crop_count": len(entries),
                "read_ms": (t_read - t0) * 1000.0, "v4_ms": (t_v4 - t_read) * 1000.0,
                "prep_ms": (t_prep - t_v4) * 1000.0, "total_ms": (t_prep - t0) * 1000.0,
                "blocks": blocks, "entries": entries}

    def student_prepare(self, image_path, decision):
        t0 = time.perf_counter()
        arrs = self.px.img_reader([str(image_path)])
        image = arrs[0]
        t_read = time.perf_counter()
        boxes = []
        H, W = image.shape[0], image.shape[1]
        for i, block in enumerate(decision.get("blocks") or []):
            xs = [float(p[0]) for p in block["polygon"]]
            ys = [float(p[1]) for p in block["polygon"]]
            x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
                raise ValueError("student block outside image")
            boxes.append({"cls_id": 0, "label": "text", "score": 1.0,
                          "coordinate": [x0, y0, x1, y1], "quad": block["polygon"], "order": i})
        blocks = self.px._paddleocr_vl_crop_layout_regions(image, boxes, "auto", correction=None)
        t_crop = time.perf_counter()
        if len(blocks) != len(boxes):
            raise ValueError("student crop count mismatch")
        for b in blocks:
            img = b.get("img")
            if img is None or getattr(img, "size", 0) == 0:
                raise ValueError("empty student crop block")
        return {"v4_boxes": None, "post_merge_blocks": len(blocks), "crop_count": len(blocks),
                "read_ms": (t_read - t0) * 1000.0, "v4_ms": 0.0,
                "prep_ms": (t_crop - t_read) * 1000.0, "total_ms": (t_crop - t0) * 1000.0,
                "blocks": blocks, "entries": None}


def warmup(pipeline, arm, images):
    rows = []
    for p in images:
        d = student.decide(p)
        if arm == "T":
            r = pipeline.v4_prepare(p)
            takes = False
            v4 = 1
            reason = None
        elif d["take"]:
            r = pipeline.student_prepare(p, d)
            takes, v4, reason = True, 0, d["reason"]
        else:
            r = pipeline.v4_prepare(p)
            takes, v4, reason = False, 1, d["reason"]
        rows.append({"image": Path(p).name, "take": takes, "v4_calls": v4, "reason": reason,
                     "total_ms": r["total_ms"]})
    return rows


def run(arm, plan_path, manifest_path, images_dir, out_path, assets, limit=None, resume=False, warmup_dir=None, warmup_count=3):
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    by_uid = {row["uid"]: row for row in manifest}
    order = plan["order"]
    images_dir = Path(images_dir)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if out_path.exists():
        if not resume:
            raise ValueError("output exists; use --resume or fresh path")
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["uid"]] = r
    pipe = LayoutPipeline(assets)
    if warmup_dir:
        wp = sorted(Path(warmup_dir).glob("*.png"))[:warmup_count]
        wrows = warmup(pipe, arm, wp)
        out_path.with_suffix(".warmup.json").write_text(json.dumps(wrows, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    selected = 0
    with out_path.open("a", encoding="utf-8") as f:
        for index, uid in enumerate(order):
            if limit is not None and index >= limit:
                break
            if uid in done:
                continue
            row = by_uid[uid]
            image_path = images_dir / row["name"]
            if not image_path.is_file():
                raise ValueError("missing real image")
            t0 = time.perf_counter()
            decision = student.decide(image_path)
            t_dec = time.perf_counter()
            status = "ok"
            err = None
            v4_calls = 0
            try:
                if arm == "T":
                    r = pipe.v4_prepare(image_path)
                    v4_calls = 1
                    take = False
                    reason = None
                elif decision["take"]:
                    r = pipe.student_prepare(image_path, decision)
                    take = True
                    reason = decision["reason"]
                else:
                    r = pipe.v4_prepare(image_path)
                    take = False
                    v4_calls = 1
                    reason = decision["reason"]
                if r["crop_count"] <= 0:
                    status = "no_crop"
            except Exception as exc:
                status = "error:" + type(exc).__name__
                err = str(exc)[:200]
                r = {"v4_boxes": None, "post_merge_blocks": None, "crop_count": None,
                     "read_ms": None, "v4_ms": None, "prep_ms": None, "total_ms": None}
                take = False
                reason = decision.get("reason")
            total_ms = (time.perf_counter() - t0) * 1000.0
            rec = {"uid": uid, "order_index": index, "arm": arm, "status": status, "error": err,
                   "take": take, "reason": reason, "v4_calls": v4_calls,
                   "student_ms": (t_dec - t0) * 1000.0, "total_ms": total_ms,
                   "v4_boxes": r.get("v4_boxes"), "post_merge_blocks": r.get("post_merge_blocks"),
                   "crop_count": r.get("crop_count"), "read_ms": r.get("read_ms"),
                   "v4_ms": r.get("v4_ms"), "prep_ms": r.get("prep_ms"),
                   "decision_sha256": hashlib.sha256(canonical(decision)).hexdigest()}
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            f.flush()
            selected += 1
    return selected


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--arm", choices=("T", "H"), required=True)
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--images-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--assets", type=Path, required=True)
    ap.add_argument("--warmup-dir", type=Path)
    ap.add_argument("--warmup-count", type=int, default=3)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()
    n = run(a.arm, a.plan, a.manifest, a.images_dir, a.out, a.assets, a.limit, a.resume, a.warmup_dir, a.warmup_count)
    print("d0_wrote", n)


if __name__ == "__main__":
    main()
