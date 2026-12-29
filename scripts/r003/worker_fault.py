"""R003 offline fault harness · synthetic VLM-service faults through the REAL worker chain.

No model, no GPU, no llama-server. A loopback stub on 127.0.0.1 answers the OpenAI-compatible API
(/health, /v1/models, /v1/chat/completions) with a scripted fault, and the unchanged pipeline runs
on synthetic or public pages: real PaddleOCRVL 3.8.0 (layout on CPU, real crop/merge/collect), the
real DocVLMGenAIClientPredictor, the real OpenAI SDK 3.76.1 with its native retry policy, the real
PaddleX `_worker_vlm` thread and its `RuntimeError("Exception from the 'vlm' worker: …")` wrapping.
B1 adapters record the trajectory; V, A/B replay and the judge then run exactly as for a live run.

    python -m scripts.r003_trace fault --fault none       --images <dir> --assets models/r002 --out runs/r003/fault-none
    python -m scripts.r003_trace fault --fault http500    …   # every chat request answered 500 like llama.cpp
    python -m scripts.r003_trace fault --fault http500    --fail-every 3 …   # only every third request fails
    python -m scripts.r003_trace fault --fault disconnect …   # connection closed without a response

`none` is the control: the stub returns a synthetic completion per request, so the real pipeline
finishes and the trajectory is a fully synthetic but legitimate input for A/B.
"""
import argparse
import hashlib
import json
import os
import platform
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
from pathlib import Path

from scripts import r002_baseline as b0
from scripts.r003.capture import attempt
from scripts.r003.trace import RUN_SCHEMA, load_schema, write

LICENSE = ("Synthetic faults on synthetic or public development pages only; no official pages, no GT, "
           "no scoring, no model or GPU.")
FAULTS = ("none", "http500", "disconnect")
LLAMA_500 = {"error": {"code": 500, "message": "The model produced output that does not match the expected peg-native format",
                       "type": "server_error"}}
SYNTHETIC = "synthetic block {n}: total 15 items, change -3, code 4821"


class Stub:
    """Scripted OpenAI-compatible endpoint. Counts every request it receives."""

    def __init__(self, fault, fail_every=1):
        self.fault, self.fail_every = fault, fail_every
        self.requests = []
        self.lock = threading.Lock()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _send(self, status, payload):
                body = json.dumps(payload).encode("utf8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                with stub.lock:
                    stub.requests.append({"n": len(stub.requests) + 1, "method": "GET", "path": self.path, "status": 200})
                if self.path == "/health":
                    self._send(200, {"status": "ok"})
                elif self.path == "/v1/models":
                    self._send(200, {"object": "list", "data": [{"id": b0.ALIAS, "object": "model", "owned_by": "stub"}]})
                else:
                    self._send(404, {"error": {"message": "not found"}})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                data = self.rfile.read(length)
                with stub.lock:
                    n = len(stub.requests) + 1
                    chat_n = sum(1 for r in stub.requests if r["method"] == "POST") + 1
                    fail = stub.fault != "none" and (chat_n % stub.fail_every == 0)
                    stub.requests.append({"n": n, "chat_n": chat_n, "method": "POST", "path": self.path,
                                          "body_bytes": length, "fail": fail})
                if not fail:
                    self._send(200, {"id": f"stub-{n}", "object": "chat.completion", "created": 0, "model": b0.ALIAS,
                                     "choices": [{"index": 0, "message": {"role": "assistant", "content": SYNTHETIC.format(n=chat_n)},
                                                  "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})
                elif stub.fault == "http500":
                    self._send(500, LLAMA_500)
                else:                                      # disconnect: drop the connection without a response
                    self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def summary(self):
        posts = [r for r in self.requests if r["method"] == "POST"]
        return {"fault": self.fault, "fail_every": self.fail_every, "port": self.port, "requests": len(self.requests),
                "chat_requests": len(posts), "chat_failed": sum(1 for r in posts if r["fail"]),
                "chat_ok": sum(1 for r in posts if not r["fail"])}


def main(a):
    if Path.cwd().resolve() != b0.ROOT:
        raise SystemExit("Run from the Git repository root")
    pages = b0.images(a.images)
    a.assets = a.assets.resolve(strict=True)
    lock = b0.verify(a.assets)
    stub = Stub(a.fault, a.fail_every).start()
    port = stub.port
    cfg = b0.pipeline_options(a.assets, port)
    cfg["vl_rec_server_url"] = f"http://127.0.0.1:{port}/v1"
    packages = {}
    for name in ("paddleocr", "paddlex", "paddlepaddle", "openai", "httpx2", "Pillow", "numpy"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    if not packages["paddleocr"].startswith("3.8."):
        raise ValueError("Use PaddleOCR 3.8.x for this protocol")
    run_id = f"fault-{a.fault}-{uuid.uuid4().hex[:10]}"
    run = dict(schema=RUN_SCHEMA, run_id=run_id, stage="B1", status="incomplete", commit=b0.commit(b0.ROOT),
               rocm_commit=None, source="fault",
               protocol=dict(scope="fault", passes=a.repeats, machine={"os": platform.platform(), "python": platform.python_version()},
                             images=[[p.name, h] for p, h in pages], warmup=[], batch=1, concurrency=1,
                             boundary="path-through-md-and-json-close-v1 (fault harness; timings not comparable)"),
               software=packages, assets=lock, pipeline=cfg, command=None, server_sha256=None,
               runtime_origin="loopback-stub", device=None,
               timing_boundary="not comparable (offline fault harness)",
               license=LICENSE, instrumentation="bypass-adapters-v1",
               fault={"kind": a.fault, "fail_every": a.fail_every, "stub_port": port,
                      "synthetic_content": SYNTHETIC if a.fault == "none" or a.fault == "http500" else None},
               mode_definition="B1 = B0 + in-process bypass adapters only; VLM service replaced by a loopback stub")
    a.out.mkdir(parents=True, exist_ok=False)
    write(a.out / "run.json", run)
    write(a.out / "endpoint.json", {"stub": True, "port": port, "fault": a.fault})
    for key in ("NO_PROXY", "no_proxy"):
        os.environ[key] = "localhost,127.0.0.1," + os.environ.get(key, "")
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    from scripts.r003.trace import Recorder
    from scripts.r003.adapters import install
    rec = Recorder(a.out, load_schema())
    rec.run_meta = run
    pixels_of = {p: p.read_bytes() for p, _ in pages}
    failures, overhead_ns = 0, 0
    begin = time.perf_counter()
    try:
        from paddleocr import PaddleOCRVL
        pipe = PaddleOCRVL(**cfg)
        run["pipeline_ready_s"] = time.perf_counter() - begin
        uninstall, ad_state = install(pipe, rec)
        try:
            for sub in ("md", "trace", "judge"):
                (a.out / sub).mkdir()
            with (a.out / "pages.jsonl").open("x", encoding="utf8") as log:
                for i in range(a.repeats):
                    for index, (page, digest) in enumerate(pages):
                        md = a.out / "md" / (page.stem + ".md")
                        trace = a.out / "trace" / (page.stem + ".json")
                        page_id = f"p{index:03d}"
                        error, ms, md_bytes, json_bytes = attempt(pipe, page, md, trace, rec, page_id, i + 1, "fault",
                                                                  pixels_of[page], ad_state)
                        if error is None:
                            import shutil
                            shutil.copyfile(md, a.out / "judge" / f"{page_id}-t{i+1}.md")
                            shutil.copyfile(trace, a.out / "judge" / f"{page_id}-t{i+1}.json")
                        else:
                            failures += 1
                            with (a.out / "errors.log").open("a", encoding="utf8") as f:
                                f.write(f"{i+1} {page.name} {error}\n")
                        overhead_ns += rec.page_overhead_ns
                        row = dict(page=page.name, image_sha256=digest, trial=i + 1, ms=ms, error=error,
                                   md_sha256=None if error else b0.sha(md), page_id=page_id,
                                   recorder_overhead_ms=round(rec.page_overhead_ns / 1e6, 3))
                        log.write(json.dumps(row) + "\n")
                        log.flush()
        finally:
            uninstall()
    finally:
        stub.stop()
    run["timing"] = dict(elapsed_s=time.perf_counter() - begin, failures=failures, attempts=len(pages) * a.repeats,
                         log_sha256=b0.sha(a.out / "pages.jsonl"), recorder_overhead_s=overhead_ns / 1e9)
    run["stub"] = stub.summary()
    with (a.out / "stub-requests.jsonl").open("x", encoding="utf8") as f:
        for r in stub.requests:
            f.write(json.dumps(r) + "\n")
    run["status"] = "failed_pages" if failures else "recorded"
    run["events"] = {"count": rec.count, "bytes": rec.bytes}
    run["terminals"] = rec.terminals
    run["recorder_notes"] = {"late_request_hooks": ad_state.get("late_hooks", 0),
                             "recorder_errors": ad_state.get("recorder_errors", [])}
    write(a.out / "run.json", run)
    seal = rec.seal({"timing": run["timing"]})
    classes = {}
    for t in rec.terminals:
        if t["state"] == "error":
            classes[t["reason"].split(":", 1)[0]] = classes.get(t["reason"].split(":", 1)[0], 0) + 1
    print(run["status"], a.out, run_id, "fault", a.fault, "attempts", run["timing"]["attempts"], "failures", failures,
          "error_classes", classes, "stub", run["stub"], "seal", seal, flush=True)
    return 0


def add_arguments(ap):
    ap.add_argument("--fault", choices=FAULTS, required=True)
    ap.add_argument("--fail-every", type=int, default=1, help="every n-th chat request fails (1 = all)")
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--assets", type=Path, default=Path("models/r002"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repeats", type=int, default=1)
    return ap


if __name__ == "__main__":
    main(add_arguments(argparse.ArgumentParser(description=__doc__)).parse_args())
