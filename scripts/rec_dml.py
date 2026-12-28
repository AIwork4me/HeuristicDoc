"""Batch-one PP-OCRv5_mobile_rec ONNX audit, for pre-segmented line images only."""
import argparse
from collections import Counter
import hashlib
import io
import json
import math
from pathlib import Path
import platform
import statistics
import sys
from time import perf_counter_ns

CPU = "CPUExecutionProvider"
DML = "DmlExecutionProvider"
CLASSES = 18385  # CTC blank, PP-OCRv5 dictionary, space


def checked_bytes(path, expected):
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected.lower():
        raise ValueError(f"SHA-256 mismatch for {path.name}: got {digest}")
    return data


def ctc_chars(data):
    # Explicit LF split preserves tokens such as Unicode line separators.
    tokens = data.decode("utf-8").replace("\r\n", "\n").removesuffix("\n").split("\n")
    if data.startswith(b"\xef\xbb\xbf") or len(tokens) != CLASSES - 2 or "" in tokens:
        raise ValueError("Expected the original 18,383-token UTF-8 ppocrv5_dict.txt")
    return [""] + tokens + [" "]


def check_contract(session):
    inputs, outputs = session.get_inputs(), session.get_outputs()
    if len(inputs) != 1 or len(outputs) != 1:
        raise ValueError("Expected one NCHW input and one NTC CTC output")
    x, y = inputs[0], outputs[0]
    if x.type != "tensor(float)" or y.type != "tensor(float)":
        raise ValueError("Only float32 ONNX inputs and outputs are supported")
    for meta, expected in [(x, (1, 3, 48, None)), (y, (1, None, CLASSES))]:
        if len(meta.shape) != len(expected) or any(
            isinstance(n, int) and (n <= 0 or (e is not None and n != e))
            for n, e in zip(meta.shape, expected)
        ):
            raise ValueError(f"Unexpected {meta.name} shape {meta.shape}, expected {expected}")
    return x.name, x.shape[3] if isinstance(x.shape[3], int) else None


def preprocess(image, static_width=None, max_width=2048):
    import numpy as np
    from PIL import Image

    rgb = image.convert("RGB")
    used = math.ceil(48 * rgb.width / rgb.height)
    width = static_width or max(320, used)
    if used > width or width > max_width:
        raise ValueError(f"Crop needs {used}px, model width {width}, limit {max_width}. "
                         "Split the line or use a validated wider model.")
    scaled = rgb.resize((used, 48), Image.Resampling.BILINEAR)
    bgr = np.asarray(scaled, dtype=np.float32)[:, :, ::-1]
    x = np.zeros((1, 3, 48, width), dtype=np.float32)
    x[0, :, :, :used] = (bgr.transpose(2, 0, 1) / 255.0 - 0.5) / 0.5
    return x


def decode_ctc(output, chars, logits=False):
    import numpy as np
    if (output.ndim != 3 or output.shape[0] != 1 or not output.shape[1]
            or output.shape[2] != len(chars) or not np.isfinite(output).all()):
        raise ValueError("Invalid CTC shape, vocabulary or non-finite values")
    p = output[0]
    if logits:
        p = np.exp(p - p.max(axis=1, keepdims=True))
        p /= p.sum(axis=1, keepdims=True)
    elif p.min() < 0 or p.max() > 1.0001 or not np.allclose(p.sum(axis=1), 1, atol=0.005):
        raise ValueError("Expected probabilities. Use --logits only for a verified logits export.")
    ids = p.argmax(axis=1)
    keep = (ids != 0) & np.r_[True, ids[1:] != ids[:-1]]
    scores = p[np.flatnonzero(keep), ids[keep]]
    return "".join(chars[i] for i in ids[keep]), float(scores.mean()) if len(scores) else 0.0


def audit_profile(events, target):
    """Count ORT node execution events only. One fused node may contain many ops."""
    counts = Counter()
    examples = set()
    for event in events:
        if event.get("cat") != "Node" or not event.get("name", "").endswith("_kernel_time"):
            continue
        args = event.get("args") or {}
        op = args.get("op_name") or "unknown"
        if op.lower().startswith("memcpy") or "memcpy" in event["name"].lower():
            continue
        provider = args.get("provider") or "unknown"
        counts[provider] += 1
        if provider != target:
            examples.add(f"{provider}/{op}")
    if not counts[target]:
        status = "unverified" if not counts or "unknown" in counts else "fallback"
    elif set(counts) == {target}:
        status = "target_only"
    else:
        status = "mixed_or_unknown"
    return {"status": status, "kernel_events": dict(counts),
            "other_ops": sorted(examples), "target_observed": bool(counts[target])}


def crop_files(path):
    root = path if path.is_dir() else path.parent
    files = sorted(path.rglob("*")) if path.is_dir() else [path]
    items = [(f.relative_to(root).with_suffix("").as_posix(), f) for f in files
             if f.is_file() and f.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}]
    if not items or len({key for key, _ in items}) != len(items):
        raise ValueError("Need at least one crop and unique relative IDs without extensions")
    return items


def run_provider(ort, mode, model, chars, items, args):
    from PIL import Image
    target = DML if mode == "dml" else CPU
    if target not in ort.get_available_providers():
        raise RuntimeError(f"{target} unavailable in this ORT installation")
    options = ort.SessionOptions()
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.enable_mem_pattern = False
    options.enable_profiling = True
    options.profile_file_prefix = str(args.output.parent / f"{args.output.stem}_{mode}")
    providers = [(DML, {"device_id": str(args.device_id)}), CPU] if mode == "dml" else [CPU]
    session = ort.InferenceSession(model, sess_options=options, providers=providers)
    session.disable_fallback()
    results = []
    times = []
    try:
        key, width = check_contract(session)
        for crop_id, path in items:
            raw = path.read_bytes()
            with Image.open(io.BytesIO(raw)) as image:
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Expected a single frame per crop")
                x = preprocess(image, width, args.max_width)
            feed = {key: x}
            if not results:
                session.run(None, feed)  # warm-up, included in the trace only
            start = perf_counter_ns()
            y = session.run(None, feed)[0]
            elapsed = (perf_counter_ns() - start) / 1e6
            text, conf = decode_ctc(y, chars, args.logits)
            times.append(elapsed)
            results.append({"id": crop_id, "sha256": hashlib.sha256(raw).hexdigest(),
                            "width": x.shape[-1], "text": text, "confidence": conf, "run_ms": elapsed})
    finally:
        trace = Path(session.end_profiling())
    audit = audit_profile(json.loads(trace.read_text(encoding="utf-8")), target)
    return {"target": target, "registered": session.get_providers(), "audit": audit,
            "trace": trace.name, "trace_sha256": hashlib.sha256(trace.read_bytes()).hexdigest(),
            "p50_run_ms": statistics.median(times),
            "p95_run_ms": sorted(times)[math.ceil(0.95 * len(times)) - 1], "lines": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "charset", "input", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("model", "charset"):
        parser.add_argument("--" + name + "-sha256", required=True)
    parser.add_argument("--provider", choices=["cpu", "dml", "both"], default="both")
    parser.add_argument("--device-id", type=int, default=0)
    parser.add_argument("--max-width", type=int, default=2048)
    parser.add_argument("--logits", action="store_true")
    args = parser.parse_args()
    if args.device_id < 0 or args.max_width < 1 or args.output.suffix.lower() != ".json":
        parser.error("Use a nonnegative adapter index, positive width, and a new .json output")
    if args.output.exists():
        parser.error("Refusing to overwrite an existing report")
    model = checked_bytes(args.model, args.model_sha256)
    chars = ctc_chars(checked_bytes(args.charset, args.charset_sha256))
    items = crop_files(args.input)
    import numpy as np
    import PIL
    import onnxruntime as ort

    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {"scope": "line_recognition_only", "device_id_requested": args.device_id,
              "model_sha256": args.model_sha256.lower(), "charset_sha256": args.charset_sha256.lower(),
              "max_width": args.max_width, "logits": args.logits, "crop_count": len(items),
              "versions": {"os": platform.platform(), "python": platform.python_version(),
                           "numpy": np.__version__, "pillow": PIL.__version__, "ort": ort.__version__},
              "providers": {}}
    code = 0
    for mode in (["cpu", "dml"] if args.provider == "both" else [args.provider]):
        try:
            entry = run_provider(ort, mode, model, chars, items, args)
            report["providers"][mode] = entry
            if entry["audit"]["status"] != "target_only":
                code = 2
        except Exception as exc:
            report["providers"][mode] = {"error": f"{type(exc).__name__}: {exc}"}
            code = 2
    if args.provider == "both" and all("lines" in s for s in report["providers"].values()):
        cpu, dml = [report["providers"][m]["lines"] for m in ("cpu", "dml")]
        if any(a["sha256"] != b["sha256"] for a, b in zip(cpu, dml)):
            report["comparison_error"] = "Input changed between provider runs"
            code = 2
        else:
            report["text_disagreements"] = sum(a["text"] != b["text"] for a, b in zip(cpu, dml))
            if report["text_disagreements"] and not code:
                code = 3
    report["exit_code"] = code
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, allow_nan=False, indent=2)
    print(f"Saved {args.output} (exit {code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
