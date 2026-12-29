"""Content-addressed object store, event recorder and seal for R003 trajectories.

Local contract (task/R003/TASK.md §3): run.json, events.jsonl (one event per line,
task/R003/event.schema.json), objects/<sha256>, manifest.json and an independent seal.json.
judge/ holds finished outputs and is never read by a replay process.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from scripts.r003.schema import validate

EVENT_SCHEMA = "hd.trace.event.v1"
RUN_SCHEMA = "hd.trace.run.v1"
MANIFEST_SCHEMA = "hd.trace.manifest.v1"
FORMATS = {"json", "utf8", "png", "jpeg", "binary"}
ROLES = {"pixels", "layout", "transform", "crop", "encoded_image", "request", "raw_response",
         "parsed_blocks", "order", "assembly_settings", "error", "final_md", "final_json"}
STAGES = ["input", "layout", "select", "crop", "request", "response", "parse", "order",
          "assemble", "serialize", "terminal"]
FAILURES = STAGES[:-1] + ["recorder", "unknown"]


class RecorderError(RuntimeError):
    """The recorder itself failed. Distinct from model or pipeline errors."""


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    """Same JSON formatting as scripts.r002_baseline.write (indent 2, UTF-8, trailing newline)."""
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


class ObjectStore:
    """Write-once content-addressed store. Re-putting the same bytes is a no-op."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=False)
        self._lock = threading.Lock()
        self.roles = {}
        self.sizes = {}

    def put(self, data, role, fmt):
        if role not in ROLES or fmt not in FORMATS:
            raise RecorderError(f"Bad object role/format {role}/{fmt}")
        sha = digest(data)
        with self._lock:
            path = self.root / sha
            if sha not in self.sizes:
                if path.exists():
                    raise RecorderError("Object appeared without registration")
                tmp = self.root / (sha + ".tmp")
                tmp.write_bytes(data)
                os.replace(tmp, path)
                self.sizes[sha] = len(data)
            elif self.sizes[sha] != len(data):
                raise RecorderError("Hash collision or corrupted store")
            self.roles.setdefault(sha, set()).add(role)
        return {"role": role, "sha256": sha, "bytes": len(data), "format": fmt}

    def get(self, sha):
        return (self.root / sha).read_bytes()

    def index(self):
        return [{"sha256": sha, "bytes": self.sizes[sha], "roles": sorted(self.roles[sha])}
                for sha in sorted(self.sizes)]


class Recorder:
    """Emits validated events for one page attempt at a time (pages run serially)."""

    def __init__(self, run_dir, schema):
        self.dir = Path(run_dir)
        self.schema = schema
        self.store = ObjectStore(self.dir / "objects")
        self._lock = threading.RLock()
        self._events = (self.dir / "events.jsonl").open("xb")
        self.count = 0
        self.bytes = 0
        self.ctx = None
        self.terminals = []
        self.run_meta = None
        self.page_overhead_ns = 0

    def close(self):
        with self._lock:
            if not self._events.closed:
                self._events.close()

    # ---- page context -------------------------------------------------------------------
    def begin_page(self, page_id, trial, source, pixels, width, height, channels, dtype):
        with self._lock:
            if self.ctx is not None:
                raise RecorderError("Nested page attempt")
            self.ctx = dict(page_id=page_id, trial=trial, seq=0, last=None, stage="input",
                            source=source, regions=set(), requests={})
        ref = self.store.put(pixels, "pixels", "binary")
        self.event("input", "begin", objects=[(canonical({"width": width, "height": height,
                                                          "channels": channels, "dtype": dtype,
                                                          "source": source}), "pixels", "json"), (pixels, "pixels", "binary")])
        return ref

    def end_page(self):
        with self._lock:
            ctx, self.ctx = self.ctx, None
        return ctx

    def set_stage(self, stage):
        if stage not in STAGES:
            raise RecorderError("Bad stage " + stage)
        with self._lock:
            if self.ctx is not None:
                self.ctx["stage"] = stage

    def stage(self):
        with self._lock:
            return None if self.ctx is None else self.ctx["stage"]

    def know_regions(self, ids):
        with self._lock:
            if self.ctx is None:
                raise RecorderError("Event outside a page attempt")
            self.ctx["regions"].update(ids)

    # ---- events -------------------------------------------------------------------------
    def event(self, stage, state, regions=None, request_id=None, attempt=None, reason=None,
              failure_stage=None, objects=(), duration_ns=None, parents=None):
        if self.ctx is None:
            raise RecorderError("Event outside a page attempt")
        started = time.perf_counter_ns()
        with self._lock:
            ctx = self.ctx
            if ctx.get("closed"):
                raise RecorderError("Event after the terminal of this page attempt")
            ctx["seq"] += 1
            event_id = f"{ctx['page_id']}t{ctx['trial']}s{ctx['seq']}"
            if stage == "layout" and state == "ok":
                ctx["regions"].update(regions or [])           # layout introduces the box ids
            unknown = [r for r in (regions or []) if r not in ctx["regions"]]
            if unknown:
                raise RecorderError(f"Unknown region reference {unknown}")
            if parents is None:
                parents = [ctx["last"]] if ctx["last"] else []
            rec = {"schema": EVENT_SCHEMA, "run_id": self.run_id, "page_id": ctx["page_id"],
                   "trial": ctx["trial"], "seq": ctx["seq"], "event_id": event_id,
                   "parents": list(parents), "stage": stage, "state": state,
                   "mono_ns": time.monotonic_ns(), "regions": list(regions or []), "objects": []}
            try:
                for data, role, fmt in objects:
                    if isinstance(data, (dict, list)):
                        data, fmt = canonical(data), "json"
                    rec["objects"].append(self.store.put(data, role, fmt))
            except (OSError, TypeError, ValueError) as exc:
                raise RecorderError(f"Object store failure: {exc!r}") from exc
            if request_id is not None:
                rec["request_id"] = request_id
            if attempt is not None:
                rec["attempt"] = attempt
            if reason is not None:
                rec["reason"] = reason[:160]
            if failure_stage is not None:
                rec["failure_stage"] = failure_stage
            if duration_ns is not None:
                rec["duration_ns"] = int(duration_ns)
            try:
                validate(rec, self.schema)
            except ValueError as exc:
                raise RecorderError(f"Event violates schema: {exc}") from exc
            line = (json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf8")
            try:
                self._events.write(line)
                self._events.flush()
            except OSError as exc:
                raise RecorderError(f"Event log write failed: {exc!r}") from exc
            self.count += 1
            self.bytes += len(line)
            if stage == "response":
                key = (request_id, attempt)
                rec_parents = rec["parents"]
                ctx["requests"][key] = (rec_parents[0] if rec_parents else None, state)
            elif stage == "request":
                ctx["requests"].setdefault((request_id, attempt), (event_id, state))
            ctx["last"] = event_id
            self.page_overhead_ns += time.perf_counter_ns() - started
            return event_id

    def request_parent(self, request_id, attempt):
        with self._lock:
            return self.ctx["requests"].get((request_id, attempt), (None, None))[0]

    @property
    def closed(self):
        """True once the current page attempt wrote its terminal (or outside any attempt)."""
        with self._lock:
            return self.ctx is None or self.ctx.get("closed", False)

    # ---- terminal and seal ----------------------------------------------------------------
    def terminal(self, state, final_md=None, final_json=None, reason=None, failure_stage=None, objects=()):
        objects = list(objects)
        if final_md is not None:
            objects.append((final_md, "final_md", "utf8"))
        if final_json is not None:
            objects.append((final_json, "final_json", "utf8"))
        eid = self.event("terminal", state, reason=reason, failure_stage=failure_stage, objects=objects)
        with self._lock:
            self.ctx["closed"] = True
            self.terminals.append({"page_id": self.ctx["page_id"], "trial": self.ctx["trial"],
                                   "source": self.ctx["source"], "event_id": eid, "state": state,
                                   "failure_stage": failure_stage, "reason": reason})
        return eid

    def seal(self, extra=None):
        """Write manifest.json then seal.json. Returns the seal digest."""
        self.close()
        events = (self.dir / "events.jsonl").read_bytes()
        manifest = {"schema": MANIFEST_SCHEMA, "run_id": self.run_id,
                    "events": {"count": self.count, "bytes": len(events), "sha256": digest(events)},
                    "objects": self.store.index(), "terminals": self.terminals,
                    "config_sha256": digest((self.dir / "run.json").read_bytes()),
                    "event_schema_sha256": digest(canonical(self.schema))}
        if extra:
            manifest["extra"] = extra
        data = json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True).encode("utf8")
        (self.dir / "manifest.json").write_bytes(data)
        seal = {"schema": "hd.trace.seal.v1", "run_id": self.run_id, "manifest_sha256": digest(data),
                "events_sha256": manifest["events"]["sha256"], "objects_sha256": digest(canonical(manifest["objects"])),
                "terminals": len(self.terminals)}
        sdata = json.dumps(seal, sort_keys=True, separators=(",", ":")).encode("utf8")
        (self.dir / "seal.json").write_bytes(sdata)
        return digest(sdata)

    @property
    def run_id(self):
        if self.run_meta is None:
            raise RecorderError("run.json must be written before events")
        return self.run_meta["run_id"]


def load_schema(path=None):
    from pathlib import Path as _P
    path = path or _P(__file__).resolve().parents[2] / "task" / "R003" / "event.schema.json"
    return json.loads(_P(path).read_text(encoding="utf-8-sig"))
