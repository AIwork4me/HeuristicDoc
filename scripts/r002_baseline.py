"""R002 B0 • native Windows, original PP-DocLayoutV4 and an owned HIP llama-server.

Run from the repository root with python -m scripts.r002_baseline. No label access.
The page logger is reusable by the future one-change adapters.
"""
import argparse
from contextlib import contextmanager
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import socket
import subprocess as sp
import sys
import time
import urllib.request

from scripts.r002_assets import verify, HEADER

ALIAS = HEADER["model"]
ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                    encoding="utf8")


def commit(repo):
    def git(*args):
        return sp.check_output(["git", "-C", str(repo), *args], encoding="utf8").strip()
    if git("status", "--porcelain"):
        raise ValueError("Measure a clean checkout or a separate clean worktree")
    return git("rev-parse", "HEAD")


def images(folder):
    paths = sorted(folder.iterdir(), key=lambda p: p.name)
    if not paths or any(p.is_symlink() or not p.is_file() or
                        p.suffix.lower() not in {".png", ".jpg", ".jpeg"} for p in paths):
        raise ValueError("Use a nonempty flat image-only directory")
    if len({p.stem.casefold() for p in paths}) != len(paths):
        raise ValueError("Image stems collide")
    return [(p, sha(p)) for p in paths]


def protocol(pages, warm, scope, repeats, machine):
    if len(pages) < 3 or len(warm) != 3:
        raise ValueError("At least three pages and exactly three separate warmups required")
    if scope == "official" and len(pages) != 1651:
        raise ValueError("Official scope requires all 1651 images")
    if repeats < (3 if scope == "dev" else 1):
        raise ValueError("Too few passes")
    if len({h for _, h in warm}) != 3 or {h for _, h in warm} & {h for _, h in pages}:
        raise ValueError("Use unique warmups disjoint from measurement")
    return dict(scope=scope, passes=repeats, machine=machine,
                images=[[p.name, h] for p, h in pages], warmup=[h for _, h in warm],
                batch=1, concurrency=1, boundary="path-through-md-and-json-close-v1")


def pipeline_options(assets, port):
    return dict(pipeline_version="v1.8", device="cpu",
                layout_detection_model_name=HEADER["layout"],
                layout_detection_model_dir=str(assets / "layout"),
                vl_rec_backend="llama-cpp-server", vl_rec_max_concurrency=1,
                vl_rec_api_model_name=ALIAS, vl_rec_server_url=f"http://127.0.0.1:{port}/v1",
                use_layout_detection=True, use_layout_deform=True,
                use_doc_orientation_classify=False, use_doc_unwarping=False,
                use_chart_recognition=False, use_seal_recognition=False)


def render(pipe, path, md, trace):
    results = list(pipe.predict(input=str(path)))
    if len(results) != 1:
        raise ValueError("Expected one result")
    result = results[0]
    body = result.markdown["markdown_texts"]
    if not isinstance(body, str) or not body.strip():
        raise ValueError("Blank Markdown")
    write(trace, result.json)
    md.write_bytes(body.encode("utf8"))


def measure(pipe, paths, repeats, out):
    """Wall-clock throughput includes inter-page logging. No log costs in page latency."""
    failures = 0
    begin = time.perf_counter()
    with (out/"pages.jsonl").open("x", encoding="utf8") as log:
        for i in range(repeats):
            dst = out if i == 0 else out / f"pass-{i+1}"
            for sub in ("md", "trace"):
                (dst/sub).mkdir(parents=True)
            for page, digest in paths:
                md = dst/"md"/(page.stem+".md")
                trace = dst/"trace"/(page.stem+".json")
                start = time.perf_counter_ns()
                try:
                    render(pipe, page, md, trace)
                    error = None
                except Exception as exc:
                    error = type(exc).__name__
                    failures += 1
                    with (out/"errors.log").open("a", encoding="utf8") as f:
                        f.write(f"{i+1} {page.name} {exc!r}\n")
                ms = (time.perf_counter_ns()-start) / 1e6
                row = dict(page=page.name, image_sha256=digest, trial=i+1, ms=ms,
                           error=error, md_sha256=None if error else sha(md))
                log.write(json.dumps(row)+"\n")
                log.flush()
    return dict(elapsed_s=time.perf_counter()-begin, failures=failures,
                attempts=len(paths)*repeats, log_sha256=sha(out/"pages.jsonl"))


def wait_for(proc, check, seconds):
    until = time.monotonic()+seconds
    while time.monotonic() < until:
        if proc.poll() is not None:
            raise RuntimeError("Child exited early. Inspect the local log")
        if check():
            return
        time.sleep(.25)
    raise TimeoutError("Startup timeout. Inspect the local log")


@contextmanager
def sampler(a):
    stop = a.out/"stop.flag"
    dest = a.out/"vram"
    with (a.out/"sampler.log").open("xb") as f:
        proc = sp.Popen([sys.executable, "-m", "scripts.r002_memory", "sample",
                         "--out", str(dest), "--stop", str(stop), "--luid", a.luid],
                        stdout=f, stderr=sp.STDOUT)
        try:
            wait_for(proc, (dest/"ready.json").is_file, 45)
            yield
        finally:
            stop.touch()
            try:
                proc.wait(timeout=20)
            except sp.TimeoutExpired:
                proc.kill()
                proc.wait()
    if proc.returncode:
        raise RuntimeError("Memory capture failed. No promotion")


def managed_server(root):
    """Resolve the existing project runtime without running its 1.6 setup or reading secrets."""
    config = root/"config.json"
    if not config.is_file():
        raise ValueError("Missing managed config. Identify a verified HIP --server explicitly")
    obj = json.loads(config.read_text(encoding="utf-8-sig"))

    def paths(node):
        if isinstance(node, dict):
            for value in node.values():
                yield from paths(value)
        elif isinstance(node, list):
            for value in node:
                yield from paths(value)
        elif isinstance(node, str) and Path(node).name.casefold() == "llama-server.exe":
            yield (root/node).resolve()

    runtime = (root/"runtime").resolve(strict=True)
    existing = {p.resolve() for p in runtime.rglob("llama-server.exe") if p.is_file()
                and p.resolve().is_relative_to(runtime)}
    named = set(paths(obj))
    choices = existing & named if named else existing
    if len(choices) != 1:
        raise ValueError("No unambiguous managed HIP server. Check config and pass --server")
    return choices.pop()


def server_args(a):
    gg = a.assets / "gguf"
    # Level 4 is the lowest verbosity at which llama.cpp b9884 prints the device list,
    # offloaded layer count and the clip/ROCm backend; the default 3 hides them.
    return [str(a.server), "--model", str(gg/"PaddleOCR-VL-1.8-GGUF.gguf"),
            "--mmproj", str(gg/"PaddleOCR-VL-1.8-GGUF-mmproj.gguf"),
            "--alias", ALIAS, "--n-gpu-layers", "99", "--host", "127.0.0.1",
            "--port", str(a.port), "--ctx-size", "16384", "--parallel", "1",
            "--device", a.hip_device, "--log-verbosity", "4"]


@contextmanager
def server(a, argv):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", a.port))
    url = f"http://127.0.0.1:{a.port}"
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def ready():
        try:
            with client.open(url+"/health", timeout=2) as response:
                if response.status != 200:
                    return False
            with client.open(url+"/v1/models", timeout=3) as response:
                models = json.load(response)
        except OSError:
            return False
        if ALIAS not in [m["id"] for m in models["data"]]:
            raise RuntimeError("Wrong alias")
        write(a.out/"endpoint.json", dict(models=models, pid=proc.pid))
        return proc.poll() is None

    with (a.out/"server.log").open("xb") as f:
        proc = sp.Popen(argv, stdout=f, stderr=sp.STDOUT)
        try:
            wait_for(proc, ready, 240)
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def main(a):
    if sys.platform != "win32" or Path.cwd().resolve() != ROOT:
        raise SystemExit("Run from the Git repository root on native Windows")
    from scripts.r002_memory import target, dxgi_adapters
    device = target(dxgi_adapters(), a.luid)
    if a.runtime_root:
        a.server = managed_server(a.runtime_root)
    a.server = a.server.resolve(strict=True)
    a.assets = a.assets.resolve(strict=True)
    if not (a.rocm_repo/"eval"/"run_eval.py").is_file():
        raise ValueError("Specify the PaddleOCR-VL-ROCm checkout")
    if a.server.name.lower() != "llama-server.exe":
        raise ValueError("Use the checked llama-server.exe")
    if a.doctor and a.scope != "smoke":
        raise ValueError("Run project diagnostics on smoke only")
    lock = verify(a.assets)
    pages, warm = images(a.images), images(a.warmup_images)
    machine = dict(adapter=device["adapter"], driver=a.driver, os=platform.platform(),
                   python=platform.python_version(), cpu=platform.processor(), bench=a.bench_id)
    repeats = a.repeats if a.repeats is not None else (3 if a.scope == "dev" else 1)
    cfg = pipeline_options(a.assets, a.port)
    argv = server_args(a)
    packages = {k: metadata.version(k) for k in ("paddleocr", "paddlex", "paddlepaddle")}
    if not packages["paddleocr"].startswith("3.8."):
        raise ValueError("Use PaddleOCR 3.8.x for this protocol")
    run = dict(schema="hd.pages.v1", stage="B0", status="incomplete", commit=commit(ROOT),
               rocm_commit=commit(a.rocm_repo), protocol=protocol(pages,warm,a.scope,repeats,machine),
               software=packages, assets=lock, pipeline=cfg, command=argv, server_sha256=sha(a.server),
               runtime_origin="managed" if a.runtime_root else "explicit",
               device=device, offload="needs_log_review")
    a.out.mkdir(parents=True, exist_ok=False)
    write(a.out/"run.json", run)
    for key in ("NO_PROXY", "no_proxy"):
        os.environ[key] = "localhost,127.0.0.1,"+os.environ.get(key,"")
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    with sampler(a):
        start = time.perf_counter()
        with server(a, argv) as proc:
            run["server_ready_s"] = time.perf_counter()-start
            if a.doctor:
                with (a.out/"rocm-doctor.log").open("xb") as f:
                    diag = sp.run([str(a.doctor.resolve(strict=True)), "doctor", "--json",
                                   "--server-url", cfg["vl_rec_server_url"]], cwd=a.rocm_repo,
                                  stdout=f, stderr=sp.STDOUT, timeout=120)
                    run["diagnostic_returncode"] = diag.returncode
            from paddleocr import PaddleOCRVL
            pipe = PaddleOCRVL(**cfg)
            run["pipeline_ready_s"] = time.perf_counter()-start
            warmout = a.out/"warmup"
            warmout.mkdir()
            for i,(p,_) in enumerate(warm):
                render(pipe, p, warmout/(p.stem+".md"), warmout/(p.stem+".json"))
                if i == 0:
                    run["cold_first_output_s"] = time.perf_counter()-start
            time.sleep(1)
            run["warm_ready_ns"] = time.time_ns()
            run["timing"] = measure(pipe, pages, repeats, a.out)
            run["warm_end_ns"] = time.time_ns()
            if proc.poll() is not None:
                raise RuntimeError("Server died")
    if (images(a.images) != pages or images(a.warmup_images) != warm
            or commit(ROOT) != run["commit"] or commit(a.rocm_repo) != run["rocm_commit"]):
        raise ValueError("Inputs or checkout changed during run")
    run["memory"] = json.loads((a.out/"vram"/"summary.json").read_bytes())
    run["status"] = "failed_pages" if run["timing"]["failures"] else "recorded"
    run["server_log_sha256"] = sha(a.out/"server.log")
    write(a.out/"run.json",run)
    print(run["status"], a.out, "Verify HIP execution, V4 config, outputs and metrics separately.")
    if run["status"] != "recorded":
        raise SystemExit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--runtime-root",type=Path,help="PaddleOCR-VL-ROCm managed root")
    group.add_argument("--server",type=Path,help="Verified HIP llama-server.exe")
    ap.add_argument("--doctor",type=Path,help="Existing paddleocr-vl-rocm.exe, smoke only")
    for arg in ("rocm-repo", "images", "warmup-images", "out"):
        ap.add_argument("--"+arg, type=Path, required=True)
    for arg in ("luid", "hip-device", "driver", "bench-id"):
        ap.add_argument("--"+arg, required=True)
    ap.add_argument("--assets", type=Path, default=Path("models/r002"))
    ap.add_argument("--port", type=int, default=8118)
    ap.add_argument("--scope", choices=("smoke","dev","official"), required=True)
    ap.add_argument("--repeats", type=int)
    main(ap.parse_args())
