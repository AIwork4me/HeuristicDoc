"""CPU-only PP-OCRv5_mobile_rec ONNX adapter for R009.

Only batch-one, one-line inputs are sent to the model.  Every forward input is
charged to the supplied R009 ledger before it is sent; failures are not
refunded.  The model is the official ONNX export pinned by scripts/fetch_rec.py.
"""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from scripts import rec_dml
from .common import read_json, sha


class Ledger:
    def __init__(self, path, identity, binding):
        support = Path(__file__).resolve().parents[2] / "task" / "R009" / "support"
        if str(support) not in sys.path:
            sys.path.insert(0, str(support))
        import ledger as L
        self.L = L
        self.path, self.identity, self.binding = Path(path), identity, binding
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            L.initialize(self.path, identity, "PILOT")

    def input(self, kind, key):
        token = sha(key.encode("utf-8"))
        self.L.reserve(self.path, self.identity, [(kind, token, 1)], self.binding)
        return token

    def finish(self, kind, token, result, receipt):
        self.L.finish(self.path, self.identity, kind, token, self.binding,
                      result, sha(receipt.encode("utf-8")))


class Recognizer:
    def __init__(self, model_dir, ledger=None, provider="CPUExecutionProvider"):
        import onnxruntime as ort
        model_dir = Path(model_dir)
        info = read_json(model_dir / "model.json")
        model = rec_dml.checked_bytes(model_dir / "inference.onnx", info["model_sha256"])
        charset = rec_dml.checked_bytes(model_dir / "ppocrv5_dict.txt", info["charset_sha256"])
        self.chars = rec_dml.ctc_chars(charset)
        self.info = info
        self.ledger = ledger
        options = ort.SessionOptions()
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.enable_mem_pattern = False
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(model, sess_options=options,
                                            providers=[provider])
        self.session.disable_fallback()
        self.key, self.static_width = rec_dml.check_contract(self.session)
        self.actual_providers = self.session.get_providers()
        if provider not in self.actual_providers or any(
                p != provider for p in self.actual_providers):
            raise RuntimeError("expected CPU-only ONNX session, got %r" % self.actual_providers)

    def recognize(self, image, *, kind, ledger_key, tag="", max_width=2048):
        """Run one real forward for one image; return text, confidence and timing."""
        from PIL import Image
        raw = image if isinstance(image, (bytes, bytearray)) else image.read_bytes()
        with Image.open(BytesIO(raw)) as im:
            if getattr(im, "n_frames", 1) != 1:
                raise ValueError("multiple frames")
            x = rec_dml.preprocess(im, self.static_width, max_width)
        token = None
        if self.ledger is not None:
            token = self.ledger.input(kind, ledger_key + "|" + tag)
        start = perf_counter_ns()
        result_state = "error"
        try:
            y = self.session.run(None, {self.key: x})[0]
            text, conf = rec_dml.decode_ctc(y, self.chars, False)
            result_state = "ok"
        finally:
            elapsed = (perf_counter_ns() - start) / 1e6
            if token is not None:
                self.ledger.finish(kind, token, result_state,
                                   "%s:%s:%s" % (ledger_key, tag, elapsed))
        return {"text": text, "confidence": conf, "width": int(x.shape[-1]),
                "run_ms": elapsed, "provider": self.actual_providers[0]}

    def warmup(self, image_bytes, *, ledger_key="warmup"):
        return self.recognize(image_bytes, kind="probe", ledger_key=ledger_key, tag="warmup")
