"""Replay the current policies on synthetic pages with frozen Tesseract geometry."""
from argparse import ArgumentParser
from dataclasses import replace
import io
import json
import math
from pathlib import Path
import re
from statistics import mean

from PIL import Image

from .dev import digest, loss, save
from .engine import POLICIES, Span, group_words, parse, rows_for


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pages_and_crops(dev, summary):
    require(summary["scope"] == "synthetic_development_only", "Only synthetic dev is allowed")
    pages = summary["pages"]
    ids = {p["id"] for p in pages}
    require(len(ids) == len(pages) == summary["all"]["n"] > 0, "Missing or duplicate page")
    require(all(re.fullmatch(r"[A-Za-z0-9_-]+", uid) for uid in ids), "Invalid page ID")
    require(len({p["input_sha256"] for p in pages}) == len(ids), "Duplicate page image")
    for folder, suffix in [("cases", ".json"), ("images", ".png")]:
        require({p.stem for p in (dev / folder).glob("*" + suffix)} == ids, "Page set mismatch")
    data, hashes = [], {}
    for record in pages:
        uid = record["id"]
        case = json.loads((dev / "cases" / f"{uid}.json").read_bytes())
        raw = (dev / "images" / f"{uid}.png").read_bytes()
        require(case["id"] == uid and case["input_sha256"] == record["input_sha256"] == digest(raw),
                f"Image hash or ID mismatch for {uid}")
        require(case["target_sha256"] == record["target_sha256"] == digest(case["target"].encode()),
                f"Target hash mismatch for {uid}")
        words = [Span(**word) for word in case["words"]]
        with Image.open(io.BytesIO(raw)) as page:
            # Use original unpadded boxes for every model. Padding is only for recognition.
            cells = {f"{uid}_{i:03}_{j:03}": span for i, row in enumerate(rows_for(words))
                     for j, span in enumerate(group_words(row, page.width))}
            require(len(cells) == len(case["crops"]), f"Crop count mismatch for {uid}")
            for ref in case["crops"]:
                cid = ref["id"]
                require(cid in cells and cid not in hashes, f"Unexpected or duplicate crop in {uid}")
                s = cells[cid]
                box = [max(0, s.x-7), max(0, s.y-5), min(page.width, s.right+7),
                       min(page.height, s.y+s.h+5)]
                require(ref["box"] == box, f"Crop box mismatch for {cid}")
                b = (dev / "crops" / (cid + ".png")).read_bytes()
                require(digest(b) == ref["sha256"], f"Crop hash mismatch for {cid}")
                with Image.open(io.BytesIO(b)) as crop:
                    expected = page.crop(box)
                    require(crop.size == expected.size and crop.mode == expected.mode
                            and crop.tobytes() == expected.tobytes(), f"Crop pixels differ for {cid}")
                hashes[cid] = ref["sha256"]
            data.append((uid, page.width, words, cells, case["target"]))
    require(hashes and set(hashes) == {p.stem for p in (dev / "crops").glob("*.png")},
            "Crop file set mismatch")
    return data, hashes


def line_index(lines, hashes):
    result = {}
    for line in lines:
        cid = line["id"]
        require(cid in hashes and cid not in result, "Unexpected or duplicate recognition ID")
        require(line["sha256"] == hashes[cid], f"Recognition hash mismatch for {cid}")
        score = line["confidence"]
        require(isinstance(line["text"], str) and isinstance(score, (int, float))
                and math.isfinite(score) and 0 <= score <= 1.0001, f"Invalid recognition for {cid}")
        result[cid] = line
    require(len(result) == len(hashes), "Missing recognition IDs")
    return result


def audit(folder, name, entry):
    # Re-read the trace if retained. This verifies provider events, not the physical GPU.
    from scripts.rec_dml import audit_profile, CPU, DML
    t = entry.get("trace")
    if not t or Path(t).name != t or not (folder / t).is_file():
        return "unverified"
    raw = (folder / t).read_bytes()
    if digest(raw) != entry.get("trace_sha256"):
        return "unverified"
    target = CPU if name == "cpu" else DML
    events = audit_profile(json.loads(raw), target)
    if entry.get("target") != target or events != entry.get("audit"):
        return "unverified"
    return events["status"]


def replay(dev, rec, out):
    dev_raw = (dev / "summary.json").read_bytes()
    rec_raw = rec.read_bytes()
    dev_summary = json.loads(dev_raw)
    pages, hashes = pages_and_crops(dev, dev_summary)
    report = json.loads(rec_raw)
    require(report["scope"] == "line_recognition_only" and report["crop_count"] == len(hashes),
            "Wrong recognition scope or count")
    for field in ["model_sha256", "charset_sha256"]:
        require(re.fullmatch(r"[0-9a-f]{64}", report[field]), f"Invalid {field}")
    indexes, statuses = {}, {}
    for name, entry in report["providers"].items():
        require(name in {"cpu", "dml"}, "Invalid provider")
        if "error" in entry:
            statuses[name] = "failed"
            continue
        indexes[name] = line_index(entry["lines"], hashes)
        statuses[name] = audit(rec.parent, name, entry)
    require(indexes, "No provider completed inference")
    records = []
    for uid, width, words, cells, target in pages:
        sources = {"tesseract": words, "tesseract_grouped": list(cells.values())}
        for name, lines in indexes.items():
            sources[name] = [replace(box, text=lines[cid]["text"], score=lines[cid]["confidence"])
                             for cid, box in cells.items()]
        # Targets are unavailable to the recognition and layout policies.
        losses = {name: {p: loss(target, parse(spans, width, p)[0]) for p in POLICIES}
                  for name, spans in sources.items()}
        records.append({"id": uid, "loss": losses})
    averages = {s: {p: mean(row["loss"][s][p] for row in records) for p in POLICIES}
                for s in records[0]["loss"]}
    paired = {}
    for name in indexes:
        paired[name] = {}
        for policy in POLICIES:
            diffs = [r["loss"][name][policy] - r["loss"]["tesseract_grouped"][policy]
                     for r in records]
            paired[name][policy] = {"delta": mean(diffs), "better": sum(d < 0 for d in diffs),
                                    "worse": sum(d > 0 for d in diffs), "same": diffs.count(0)}
    summary = dict(scope="synthetic_development_only", metric="normalized Markdown Levenshtein (lower)",
                   challenge=dev_summary.get("challenge", False), n=len(pages), crops=len(hashes),
                   dev_sha256=digest(dev_raw), rec_sha256=digest(rec_raw),
                   model_sha256=report["model_sha256"], charset_sha256=report["charset_sha256"],
                   source_sha256={p: digest(Path(__file__).with_name(p).read_bytes())
                                  for p in ("dev.py", "engine.py", "replay.py")},
                   profile_status=statuses, recognition_exit_code=report.get("exit_code"),
                   mean_loss=averages, vs_tesseract_grouped=paired, pages=records)
    out.mkdir(parents=True, exist_ok=False)
    save(out / "summary.json", summary)
    return summary


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for arg in ("dev", "rec", "out"):
        cli.add_argument("--" + arg, type=Path, required=True)
    args = cli.parse_args()
    result = replay(args.dev, args.rec, args.out)
    print("Synthetic dev only. Profile status:", result["profile_status"])
    print("Mean loss (lower):", result["mean_loss"])
    print("Review", args.out / "summary.json")
    if any(s != "target_only" for s in result["profile_status"].values()):
        raise SystemExit(2)
    if result["recognition_exit_code"]:
        raise SystemExit(result["recognition_exit_code"])
