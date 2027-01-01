"""R007-C order-isolated real-image staging and private key restoration."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from scripts.r006.core import file_sha


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stage(plan_path, manifest_path, images_dir, out_dir, map_path):
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    by_uid = {row["uid"]: row for row in manifest}
    out_dir, images_dir = Path(out_dir), Path(images_dir)
    if out_dir.exists():
        raise ValueError("staging directory must be fresh")
    out_dir.mkdir(parents=True)
    pages = []
    seen_names = set()
    for i, uid in enumerate(plan["order"]):
        row = by_uid[uid]
        if row["name"] in seen_names:
            raise ValueError("duplicate image name")
        seen_names.add(row["name"])
        src = images_dir / row["name"]
        if not src.is_file():
            raise ValueError("missing real image " + row["name"])
        if file_sha(src) != row["image_sha256"]:
            raise ValueError("real image digest mismatch")
        dst = out_dir / f"{i:06d}.png"
        os.link(src, dst)
        pages.append({"index": i, "uid": uid, "group": row["group"], "split": row["split"]})
    Path(map_path).write_text(json.dumps({"pages": pages}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("staged", len(pages), "images; anonymous names 000000..1650")


def restore(anon_path, map_path, out_path):
    anon = [json.loads(line) for line in Path(anon_path).read_text(encoding="utf-8").splitlines() if line.strip()]
    mapping = json.loads(Path(map_path).read_text(encoding="utf-8"))["pages"]
    if len(anon) != len(mapping) or [r["id"] for r in anon] != [f"{p['index']:06d}" for p in mapping]:
        raise ValueError("anonymous prediction order or count mismatch")
    rows = []
    for rec, page in zip(anon, mapping):
        r = dict(rec)
        r["id"] = page["uid"]
        r["anonymous_id"] = rec["id"]
        rows.append(r)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows) + "\n"
    out.write_text(payload, encoding="utf-8")
    print("restored", len(rows), "predictions", out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("stage")
    a.add_argument("--plan", type=Path, required=True)
    a.add_argument("--manifest", type=Path, required=True)
    a.add_argument("--images-dir", type=Path, required=True)
    a.add_argument("--out-dir", type=Path, required=True)
    a.add_argument("--map", type=Path, required=True)
    b = sub.add_parser("restore")
    b.add_argument("--anon", type=Path, required=True)
    b.add_argument("--map", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "stage":
        stage(args.plan, args.manifest, args.images_dir, args.out_dir, args.map)
    else:
        restore(args.anon, args.map, args.out)


if __name__ == "__main__":
    main()
