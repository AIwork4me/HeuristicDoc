"""R007 synthetic teacher runner: frozen local PP-DocLayoutV4 only, no VLM/OCR."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from scripts.r006.core import file_sha


def load_model(model_dir):
    from paddlex import create_model
    return create_model("PP-DocLayoutV4", model_dir=str(model_dir))


def predict_page(model, image_path):
    t = time.perf_counter()
    results = list(model.predict(str(image_path)))
    ms = (time.perf_counter() - t) * 1000.0
    if len(results) != 1:
        raise ValueError("teacher must return exactly one result")
    result = results[0]
    obj = result.json if hasattr(result, "json") else None
    if isinstance(obj, dict) and isinstance(obj.get("res"), dict):
        obj = obj["res"]
    if obj is None:
        raise ValueError("teacher result has no JSON")
    boxes = []
    for b in obj.get("boxes") or []:
        boxes.append({
            "label": b.get("label"), "score": b.get("score"), "cls_id": b.get("cls_id"),
            "coordinate": b.get("coordinate"), "quad": b.get("quad"), "order": b.get("order"),
        })
    from PIL import Image
    with Image.open(image_path) as im:
        shape = [im.height, im.width, 3]
    return {"ms": ms, "boxes": boxes, "warp_params": obj.get("warp_params"),
            "image_shape": shape}


def run(images_dir, out_path, model_dir, limit=None):
    images_dir = Path(images_dir)
    out_path = Path(out_path)
    if out_path.exists():
        existing = out_path.read_text(encoding="utf-8").splitlines()
    else:
        existing = []
        out_path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    for line in existing:
        if line.strip():
            done.add(json.loads(line)["id"])
    model = load_model(model_dir)
    loaded = time.perf_counter()
    files = sorted(images_dir.glob("*.png")) + sorted(images_dir.glob("*.jpg")) + sorted(images_dir.glob("*.jpeg"))
    if limit is not None:
        files = files[:limit]
    written = 0
    with out_path.open("a", encoding="utf-8") as f:
        for p in files:
            if p.stem in done:
                continue
            rec = predict_page(model, p)
            rec["id"] = p.stem
            rec["image_sha256"] = file_sha(p)
            rec["teacher"] = "PP-DocLayoutV4-layout-only"
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            f.flush()
            written += 1
    print("teacher_wrote", written, "total_done", len(done) + written)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--images-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    for name in ("inference.json", "inference.pdiparams", "inference.yml"):
        p = a.model_dir / name
        if not p.is_file():
            raise ValueError("missing teacher model file " + name)
    run(a.images_dir, a.out, a.model_dir, a.limit)


if __name__ == "__main__":
    main()
