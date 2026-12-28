"""Windows WDDM adapter-level sampled dedicated bytes. No per-process summation."""
from __future__ import annotations

import argparse
import ctypes as c
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import sys
import time
import uuid

U32, PTR = c.c_uint32, c.c_void_p
MORE = 0x800007D2  # PDH_MORE_DATA
COUNTER = r"\GPU Adapter Memory(*)\Dedicated Usage"


class Desc(c.Structure):  # DXGI_ADAPTER_DESC1
    _fields_ = [("name", c.c_wchar * 128), ("vendor", U32), ("device", U32),
                ("subsys", U32), ("revision", U32), ("dedicated", c.c_size_t),
                ("system", c.c_size_t), ("shared", c.c_size_t),
                ("low", U32), ("high", U32), ("flags", U32)]


class Info(c.Structure):  # PDH_COUNTER_INFO_W prefix, through szFullPath
    _fields_ = [("fixed", U32 * 6), ("user", c.c_size_t * 2),
                ("path", c.c_wchar_p)]


class Value(c.Structure):  # PDH_FMT_COUNTERVALUE with PDH_FMT_LARGE
    _fields_ = [("status", U32), ("bytes", c.c_int64)]


def check(code, api, expected=0):
    if code != expected:
        raise OSError(f"{api} returned 0x{code:08x}")


def dxgi_adapters():
    if sys.platform != "win32" or c.sizeof(PTR) != 8:
        raise OSError("Use native Windows x64 Python")
    dxgi = c.WinDLL("dxgi.dll")
    factory, adapter = PTR(), PTR()
    iid = c.create_string_buffer(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
    create = dxgi.CreateDXGIFactory1
    create.restype, create.argtypes = U32, [PTR, c.POINTER(PTR)]
    check(create(iid, c.byref(factory)), "CreateDXGIFactory1")

    def call(obj, slot, *args):
        table = c.cast(obj, c.POINTER(c.POINTER(PTR)))[0]
        return c.WINFUNCTYPE(U32, PTR, *args)(table[slot])

    items = []
    try:
        enum = call(factory, 12, U32, c.POINTER(PTR))  # IDXGIFactory1::EnumAdapters1
        for index in range(256):
            hr = enum(factory, index, c.byref(adapter))
            if hr == 0x887A0002:  # DXGI_ERROR_NOT_FOUND
                return items
            check(hr, "EnumAdapters1")
            try:
                d = Desc()
                check(call(adapter, 10, c.POINTER(Desc))(adapter, c.byref(d)), "GetDesc1")
                if not d.flags & 2:  # DXGI_ADAPTER_FLAG_SOFTWARE
                    items.append(dict(dxgi_index=index, adapter=d.name, vendor_id=d.vendor,
                                      luid=f"0x{d.high:08x}_0x{d.low:08x}",
                                      capacity_bytes=d.dedicated))
            finally:
                call(adapter, 2)(adapter)  # IUnknown::Release
    finally:
        call(factory, 2)(factory)
    raise OSError("Too many adapters")


def target(adapters, luid):
    matches = [a for a in adapters if a["luid"] == luid.lower()]
    if len(matches) != 1 or matches[0]["vendor_id"] != 0x1002 or not re.search(
            r"\bRX\s*7900\s*XTX\b", matches[0]["adapter"], re.I):
        raise ValueError("Select exactly one RX 7900 XTX LUID from list")
    return matches[0]


def match_path(paths, luid):
    pattern = re.compile(r"\(luid_" + re.escape(luid) + r"_phys_\d+(?:#\d+)?\)", re.I)
    found = [p for p in paths if pattern.search(p)]
    if len(found) != 1:
        raise ValueError(f"Expected one physical GPU memory counter for LUID, got {len(found)}")
    return found[0]


@contextmanager
def dedicated_counter(luid):
    """Localize via PDH, expand the wildcard, then collect just one explicit path."""
    pdh = c.WinDLL("pdh.dll")
    W, S = c.c_wchar_p, c.c_size_t

    def api(name, *signature):
        f = getattr(pdh, "Pdh" + name)
        f.restype, f.argtypes = U32, list(signature)
        return f

    query, provider, handle, size = PTR(), PTR(), PTR(), U32()
    check(api("OpenQueryW", W, S, PTR)(None, 0, c.byref(query)), "OpenQuery")
    try:
        add = api("AddEnglishCounterW", PTR, W, S, PTR)
        check(add(query, COUNTER, 0, c.byref(provider)), "AddEnglishCounter")
        info = api("GetCounterInfoW", PTR, c.c_int, PTR, PTR)
        check(info(provider, 0, c.byref(size), None), "GetCounterInfo size", MORE)
        buf = c.create_string_buffer(size.value)
        check(info(provider, 0, c.byref(size), buf), "GetCounterInfo")
        wildcard = Info.from_buffer(buf).path
        expand = api("ExpandWildCardPathW", W, W, PTR, PTR, U32)
        size = U32(0)
        check(expand(None, wildcard, None, c.byref(size), 0), "ExpandWildCardPath size", MORE)
        paths = c.create_unicode_buffer(size.value)
        check(expand(None, wildcard, paths, c.byref(size), 0), "ExpandWildCardPath")
        path = match_path(paths[:].split("\0"), luid)
        check(api("RemoveCounter", PTR)(provider), "RemoveCounter")
        check(api("AddCounterW", PTR, W, S, PTR)(query, path, 0, c.byref(handle)), "AddCounter")
        collect = api("CollectQueryData", PTR)
        get = api("GetFormattedCounterValue", PTR, U32, PTR, PTR)

        def read():
            value = Value()
            check(collect(query), "CollectQueryData")
            check(get(handle, 0x400 | 0x1000, None, c.byref(value)), "GetFormattedCounterValue")
            if value.status not in (0, 1) or value.bytes < 0:
                raise ValueError("Missing or invalid adapter memory value")
            return value.bytes

        yield read
    finally:
        check(api("CloseQuery", PTR)(query), "CloseQuery")


def summarize(rows, interval_ms):
    if len({r["luid"] for r in rows}) != 1 or any(
        type(r["dedicated_bytes"]) is not int or r["dedicated_bytes"] < 0 for r in rows
    ):
        raise ValueError("Missing, invalid or mixed-adapter samples")
    idle = [r["dedicated_bytes"] for r in rows if r["phase"] == "idle"]
    active = [r for r in rows if r["phase"] == "active"]
    if (len(idle) < 3 or len(active) < 2 or [r["phase"] for r in rows] !=
            ["idle"] * len(idle) + ["active"] * len(active)):
        raise ValueError("Require an idle period followed by the active window")
    gaps = [(b["mono_ns"]-a["mono_ns"])/1e6 for a,b in zip(rows, rows[1:])]
    drifts = [abs((b["wall_ns"]-a["wall_ns"])/1e6-gap)
              for a,b,gap in zip(rows, rows[1:], gaps)]
    if min(gaps) <= 0:
        raise ValueError("Non-increasing monotonic time")
    peak = max(r["dedicated_bytes"] for r in active)
    baseline = median(idle)
    warnings = []
    if max(gaps) > 2.5 * interval_ms:
        warnings.append("sampling_gap")
    if max(drifts) > 25:
        warnings.append("wall_clock_discontinuity")
    if peak < baseline:
        warnings.append("peak_below_idle")
    if max(idle) - min(idle) > 64 * 1024**2:
        warnings.append("variable_idle")
    if not any(r["dedicated_bytes"] for r in rows):
        warnings.append("all_zero")
    return dict(luid=rows[0]["luid"], interval_ms=interval_ms, active_samples=len(active),
                idle_samples=len(idle), idle_median_bytes=baseline, idle_min_bytes=min(idle),
                idle_max_bytes=max(idle), peak_dedicated_bytes=peak, peak_delta_bytes=peak-baseline,
                median_interval_ms=median(gaps), max_gap_ms=max(gaps),
                active_first_wall_ns=active[0]["wall_ns"], active_last_wall_ns=active[-1]["wall_ns"],
                warnings=warnings)


def write(path, payload):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    tmp.replace(path)


def capture(out, stop, adapter, read, interval_ms, idle_seconds, clock=time):
    rows = []
    step_ns = interval_ms*1_000_000
    start = clock.perf_counter_ns()
    ready = False
    h = hashlib.sha256()
    with (out / "samples.jsonl").open("xb") as f:
        while True:
            now = clock.perf_counter_ns()
            if now - start >= idle_seconds * 1_000_000_000:
                phase = "active"
            else:
                phase = "idle"
            ending = stop.exists()
            if ending and not ready:
                raise ValueError("Stop signal before ready")
            value = read()
            tick = clock.perf_counter_ns()
            row = dict(wall_ns=clock.time_ns(), mono_ns=tick, phase=phase,
                       dedicated_bytes=value, luid=adapter["luid"])
            rows.append(row)
            data = (json.dumps(row)+"\n").encode()
            h.update(data)
            f.write(data)
            f.flush()
            if phase == "active" and not ready:
                if len(rows) < 4:
                    raise ValueError("Insufficient valid idle samples")
                write(out / "ready.json", dict(**adapter, wall_ns=row["wall_ns"]))
                ready = True
            if ending:
                break
            clock.sleep(max(0, (now + step_ns - clock.perf_counter_ns())/1e9))
    return {**adapter, **summarize(rows,interval_ms), "samples_sha256": h.hexdigest(),
            "scope":"adapter_dedicated_sampled", "status":"completed"}


def sample(args):
    if not (10 <= args.interval_ms <= 1000 and 3 <= args.idle_seconds <= 300):
        raise ValueError("Use interval 10..1000 ms and idle 3..300 s")
    if args.stop.exists() or args.stop.resolve().is_relative_to(args.out.resolve()):
        raise ValueError("Provide a fresh stop signal path outside the output directory")
    args.out.mkdir(parents=True, exist_ok=False)
    try:
        adapter = target(dxgi_adapters(), args.luid)
        with dedicated_counter(adapter["luid"]) as read:
            result = capture(args.out, args.stop, adapter, read, args.interval_ms, args.idle_seconds)
    except (Exception, KeyboardInterrupt) as exc:
        write(args.out/"summary.json", {"status":"failed","error":str(exc)})
        raise
    write(args.out/"summary.json", result)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    cli = commands.add_parser("sample")
    cli.add_argument("--luid",required=True)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--stop",type=Path,required=True)
    cli.add_argument("--interval-ms",type=int,default=100)
    cli.add_argument("--idle-seconds",type=int,default=5)
    params = p.parse_args()
    if params.command == "list":
        print(json.dumps(dxgi_adapters(),indent=2))
    else:
        sample(params)
