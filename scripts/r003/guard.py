"""Replay sandbox · blocks network, GPU/model libraries, weight files, child processes and
every read outside the role-pruned input. Counts what it intercepts.

Activated only inside the replay child process (scripts.r003.replay --execute).
Model/network libraries are made *absent*: a meta-path finder raises ModuleNotFoundError for
them (so `import torch` fails as on a machine without it) and importlib.util.find_spec is
wrapped to answer None (so optional-dependency probes such as modelscope's torch check see
"not installed"). Attempts are counted. File, network and process interception uses the
CPython audit hook; `sys.modules` membership is left untouched so libraries that inspect it
(scipy's array-api compat) behave normally.
"""
import builtins
import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
import traceback
from pathlib import Path

BLOCKED_ROOTS = ("paddle", "torch", "openai", "httpx", "httpx2", "llama_cpp", "onnxruntime", "transformers")
WEIGHT_SUFFIXES = (".gguf", ".pdiparams", ".pdmodel", ".onnx", ".safetensors", ".pth", ".pt", ".bin", ".weights")
NETWORK_EVENTS = ("socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto", "socket.sendmsg",
                  "urllib.Request", "http.client.connect", "http.client.send")
PROCESS_EVENTS = ("subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile")
CODE_ROOTS = [Path(__file__).resolve().parents[1]]        # scripts/ only: never runs/, data/, models/


class Blocked(PermissionError):
    """Raised for file/network/process interception. An OSError so library cleanup degrades."""


def _origin():
    frames = [f for f in traceback.extract_stack()[-6:-1] if "guard.py" not in f.filename]
    last = frames[-1] if frames else None
    return f"{Path(last.filename).name}:{last.lineno} {last.name}" if last else "?"


class Guard:
    def __init__(self, read_roots, write_roots):
        self.read_roots = [Path(p).resolve() for p in read_roots] + CODE_ROOTS
        self.write_roots = [Path(p).resolve() for p in write_roots]
        self.counts = dict(network_attempts=0, weight_opens=0, outside_opens=0, judge_opens=0,
                           process_spawns=0, model_lib_import_attempts=0, model_lib_probes=0)
        self.blocked_names = []
        prefix = Path(sys.prefix).resolve()
        base = Path(sys.base_prefix).resolve()
        self.system_roots = [prefix, base, Path(os.environ.get("SystemRoot", r"C:\Windows")).resolve()]
        self.devnull = {os.devnull.lower(), "\\\\.\\nul", "//./nul"}

    def _denied(self, key, exc):
        self.counts[key] += 1
        if len(self.blocked_names) < 40:
            self.blocked_names.append(f"{str(exc)[:90]} @ {_origin()}")
        raise exc

    def _allowed(self, path, writing):
        try:
            p = Path(os.fsdecode(path) if isinstance(path, bytes) else path).resolve()
        except (TypeError, ValueError, OSError):
            return True
        roots = self.write_roots if writing else (self.read_roots + self.write_roots + self.system_roots)
        return any(p == r or r in p.parents for r in roots)

    def hook(self, event, args):
        if event == "open":
            path, mode, flags = args
            if path is None or isinstance(path, int):
                return
            name = str(path)
            if name.lower().rstrip("\\/") in self.devnull or name.lower().endswith("nul"):
                return
            writing = bool((flags or 0) & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT)) or (
                isinstance(mode, str) and any(ch in mode for ch in "wax+"))
            if name.lower().endswith(WEIGHT_SUFFIXES):
                self._denied("weight_opens", Blocked(f"model weight file access blocked: {Path(name).name}"))
            if "judge" in Path(name).parts:
                self._denied("judge_opens", Blocked("judge directory is invisible to replay"))
            if not self._allowed(path, writing):
                self._denied("outside_opens", Blocked(
                    f"{'write' if writing else 'read'} outside granted roots blocked: {Path(name).name}"))
        elif event in NETWORK_EVENTS:
            self._denied("network_attempts", Blocked(f"network blocked in replay: {event}"))
        elif event in PROCESS_EVENTS:
            self._denied("process_spawns", Blocked(f"child process blocked in replay: {event}"))

    def model_libs_loaded(self):
        return sorted({m.split(".")[0] for m, mod in sys.modules.items()
                       if mod is not None and m.split(".")[0] in BLOCKED_ROOTS})


class _Absent(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Answers every blocked root with a spec whose import raises ModuleNotFoundError."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in BLOCKED_ROOTS:
            if GUARD is not None:
                GUARD.counts["model_lib_import_attempts"] += 1
            return importlib.machinery.ModuleSpec(fullname, self, is_package=True)
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raise ModuleNotFoundError(f"No module named '{module.__name__}' (absent in replay sandbox)")


GUARD = None
_ARMED = False
_original_find_spec = importlib.util.find_spec


def _hook(event, args):
    if GUARD is not None:
        GUARD.hook(event, args)


def _find_spec(name, package=None):
    if name.split(".")[0] in BLOCKED_ROOTS:
        if GUARD is not None:
            GUARD.counts["model_lib_probes"] += 1
        return None
    return _original_find_spec(name, package)


def activate(read_roots, write_roots):
    """Hide accelerators, make model/network libraries absent, arm the audit hook. Idempotent."""
    global GUARD, _ARMED
    for var in ("CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "ONEAPI_DEVICE_SELECTOR"):
        os.environ[var] = "-1" if var == "CUDA_VISIBLE_DEVICES" else ""
    if GUARD is not None:
        GUARD.read_roots += [Path(p).resolve() for p in read_roots]
        GUARD.write_roots += [Path(p).resolve() for p in write_roots]
        return GUARD
    GUARD = Guard(read_roots, write_roots)
    loaded = GUARD.model_libs_loaded()
    if loaded:
        raise RuntimeError(f"model/network libraries imported before the sandbox: {loaded}; use a fresh process")
    sys.meta_path.insert(0, _Absent())
    importlib.util.find_spec = _find_spec
    if not _ARMED:
        sys.addaudithook(_hook)
        _ARMED = True
    return GUARD
