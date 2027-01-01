"""Fit R007 small body-safety discriminator on train-only Dev sources."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.r007 import student


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--truth", type=Path, required=True)
    ap.add_argument("--images-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-pos-source", type=int, default=14)
    ap.add_argument("--max-neg-source", type=int, default=14)
    a = ap.parse_args()
    truth = [json.loads(x) for x in a.truth.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = []
    for r in truth:
        source = r["source"]
        if source.startswith("dev-pos-"):
            idx = int(source.split("-")[-1])
            if idx > a.max_pos_source:
                continue
        elif source.startswith("dev-neg-"):
            idx = int(source.split("-")[-1])
            if idx > a.max_neg_source:
                continue
        else:
            continue
        an = student.analyse(a.images_dir / (r["id"] + ".png"))
        f = dict(an.features)
        f["expected_take"] = bool(r["expected_take"])
        f["id"] = r["id"]
        rows.append(f)
    model = student.fit_m(rows)
    model.update({"threshold": 0.5, "train_pages": len(rows),
                  "train_sources": len({r["source"] for r in truth if r["id"] in {q["id"] for q in rows}}),
                  "train_rule": "dev-pos-000..014 and dev-neg-000..014; selection holdout dev-*-015..019"})
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(model, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print("trained", len(rows), "pages ->", a.out)


if __name__ == "__main__":
    main()
