"""Offline R006 table evidence extraction and page reassembly (no model calls)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from scripts.r006 import assemble, capture, compat


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _obj(triple):
    return triple[2] if triple else None


def _entry_labels(an):
    entries = an.get("entries") or []
    parsed = an.get("parsed_blocks")
    if parsed is not None and len(parsed) == len(entries):
        return [b.get("label") for b in parsed]
    blocks = (_obj(an.get("transform")) or {}).get("post_merge_blocks") or []
    labels = []
    for entry in entries:
        j = entry.get("j")
        labels.append(blocks[j].get("label") if isinstance(j, int) and j < len(blocks) else None)
    return labels


def _content_for_region(root, uid, an, trace, region):
    """Return (content, method, evidence_sha256, source_path) for one P0R region."""
    folder = Path(root) / uid
    resolved = (trace.get("resolved") or {}).get(region) or {}
    method = resolved.get("method")
    if region in (an.get("resp_ok") or {}) and method in (None, "reuse"):
        facts = an["resp_ok"][region]
        content = facts.get("content")
        if isinstance(content, str):
            return content, "reuse", facts.get("raw_sha256"), None
    if method == "reuse":
        p = folder / f"response-{region}.json"
        raw = p.read_bytes()
        payload = json.loads(raw)
        content = payload["choices"][0]["message"]["content"]
        return content, "reuse", sha(raw), str(p)
    if method == "compat":
        p = folder / f"recovery-{region}.response"
        raw = p.read_bytes()
        nl = b"\r\n" if b"\r\n" in raw[:256] else b"\n"
        marker = raw[:raw.index(nl)].decode("ascii")
        ok, reason, content_bytes = compat.parse_cli_stdout(raw, marker)
        if not ok:
            raise ValueError(f"compat stdout frame rejected for {region}: {reason}")
        return content_bytes.decode("utf8", "replace"), "compat", sha(raw), str(p)
    if method == "resume":
        p = folder / f"recovery-{region}.response"
        raw = p.read_bytes()
        payload = json.loads(raw)
        content = payload["choices"][0]["message"]["content"]
        return content, "resume", sha(raw), str(p)
    p = folder / f"recovery-{region}.response"
    if method in ("full_page_ocr", "expand_crop_once") and p.is_file():
        raw = p.read_bytes()
        payload = json.loads(raw)
        content = payload["choices"][0]["message"]["content"]
        return content, method, sha(raw), str(p)
    raise ValueError(f"no P0R content for region {region} (method={method!r})")


def _parse_otsl_metadata(content):
    from scripts.r005 import otsl
    allowed = {"<fcel>", "<ecel>", "<lcel>", "<ucel>", "<xcel>", "<nl>"}
    parsed = otsl.from_otsl(content)
    tags = set((parsed.get("tags") or {}).keys())
    is_otsl = bool(tags & {"<fcel>", "<ecel>"}) and tags <= allowed
    return {
        "format": "otsl" if is_otsl else ("html" if content.lstrip().lower().startswith("<table") else "other"),
        "n_rows": parsed.get("n_rows"),
        "n_cols": parsed.get("n_cols"),
        "tags": sorted(tags),
        "merged": len(parsed.get("merged") or []),
    }


def table_instances(root, uid, trace, an, page_evs):
    """Extract all table-labelled regions with crop bytes and raw response content."""
    root = Path(root)
    labels = _entry_labels(an)
    crops = capture.encoded_images(SimpleNamespace(dir=root), page_evs)
    out = []
    for index, entry in enumerate(an.get("entries") or []):
        if labels[index] != "table":
            continue
        region = f"r{entry['j']}"
        record = {"uid": uid, "region": region, "entry_index": index,
                  "crop_sha256": entry.get("crop_sha256"),
                  "crop_available": entry.get("crop_sha256") in crops}
        record["crop_png"] = crops.get(entry.get("crop_sha256"))
        try:
            content, method, evidence_sha, source = _content_for_region(root, uid, an, trace, region)
            record.update({"content": content, "method": method,
                           "evidence_sha256": evidence_sha, "content_sha256": sha(content.encode("utf8"))})
            record.update(_parse_otsl_metadata(content))
            record["parse_ok"] = True
        except Exception as exc:
            record.update({"content": None, "parse_ok": False, "error": f"{type(exc).__name__}: {exc}"})
        out.append(record)
    return out


def all_page_contents(root, uid, trace, an):
    """Reconstruct every region content used to produce the sealed P0R page."""
    contents = {}
    regions = list((trace.get("primary") or {}).get("regions") or (an.get("state") or {}))
    for region in regions:
        content, _method, _sha, _source = _content_for_region(root, uid, an, trace, region)
        contents[region] = content
    return contents


def page_dimensions(root, page_evs):
    for ev in page_evs:
        if ev.get("stage") != "input" or ev.get("state") != "begin":
            continue
        for ref in ev.get("objects", []):
            if ref.get("format") != "json":
                continue
            obj = json.loads((Path(root) / "objects" / ref["sha256"]).read_bytes())
            if "width" in obj and "height" in obj:
                return obj["width"], obj["height"]
    raise ValueError("page dimensions missing")


def header_template(root, events):
    """Return the uniform pipeline model_settings from a recorded assembly header."""
    for ev in events:
        for ref in ev.get("objects", []):
            if ref.get("format") != "json":
                continue
            try:
                obj = json.loads((Path(root) / "objects" / ref["sha256"]).read_bytes())
            except Exception:
                continue
            if isinstance(obj, dict) and "model_settings" in obj and "header" in obj:
                return obj["model_settings"]
    raise ValueError("no recorded model_settings header")


def reassemble_page(root, uid, trace, an, page_evs, contents, model_settings):
    """Run the production assembler and return (markdown_bytes, json_bytes, parsed_blocks)."""
    settings = _obj(an.get("settings"))
    transform = _obj(an.get("transform"))
    layout = _obj(an.get("layout"))
    header = _obj(an.get("header"))
    if settings is None or transform is None or layout is None:
        raise ValueError("P0R assembly inputs missing")
    if header is None:
        w, h = page_dimensions(root, page_evs)
        header = {"header": {"input_path": "offline-replay", "page_index": None,
                            "page_count": None, "width": w, "height": h},
                  "model_settings": model_settings}
    md, js, parsed = assemble.assemble_from_settings(
        settings, transform, layout["result"], header, contents,
        drop_figures=settings.get("drop_figures") or [])
    return md, js, parsed
