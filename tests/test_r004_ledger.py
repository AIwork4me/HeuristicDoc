"""R004 budget ledger · rejection matrix with a fake entry point. No real ledger or model is touched.

Every test proves two things: the refusal code, and that the underlying entry point was NOT
called (``calls`` unchanged) — a refusal must never reach the model.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.r004 import ledger

ROOT = Path(__file__).resolve().parents[1]
CATS = ["single_column", "twocol_span_title", "dialogue", "table_bordered_merged_header",
        "numeric_right_aligned", "text_image_formula"]
VARIANTS = ["orig", "pad_left_10pct"]


def make_slots(tmp, digest_of=None, roles=None):
    """A valid 12-slot manifest: 6 categories × {orig, pad_left_10pct}, source D1."""
    slots = []
    for c in CATS:
        for v in VARIANTS:
            key = f"{c}/D1/{v}"
            img = tmp / (key.replace("/", "_") + ".png")
            img.write_bytes(f"pixels:{c}:{v}".encode())
            d = ledger.sha256_file(img) if digest_of is None else digest_of(c, v)
            slots.append({"slot_key": key, "category": c, "source": "D1", "variant": v,
                          "role": (roles or {}).get((c, v), "dev_check"), "image_sha256": d})
    spec = {"schema": ledger.SLOTS_SCHEMA, "limit_dev_attempts": 12, "slots": slots}
    path = tmp / "slots.json"
    path.write_text(json.dumps(spec, indent=1), encoding="utf8")
    return path, spec


class Entry:
    """The fake model entry point: counts calls, optionally 'fails'."""

    def __init__(self):
        self.calls = []

    def __call__(self, slot_key, fail=False):
        self.calls.append(slot_key)
        if fail:
            raise RuntimeError("simulated model failure")
        return "ok"


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.slots, self.spec = make_slots(self.tmp)
        self.scan = self.tmp / "runs-root"
        self.scan.mkdir()
        self.led = self.tmp / "exp-root" / "ledger" / "r004-budget.sqlite3"
        ledger.init(self.led, self.slots, [self.scan])
        ledger.reconcile(self.led, [self.scan])                  # inventory first, then spend
        self.entry = Entry()

    def fresh_ledger(self, roots, name="fresh.sqlite3", **kw):
        """A second ledger bound to other inventory roots (for the reconcile / loss scenarios)."""
        led = self.tmp / "exp-root" / "ledger" / name
        ledger.init(led, self.slots, roots, **kw)
        return led

    def conn(self):
        return ledger.open_ledger(self.led)

    def status(self):
        c = self.conn()
        try:
            return ledger.status(c)
        finally:
            c.close()

    def img(self, key):
        return self.tmp / (key.replace("/", "_") + ".png")

    def attempt(self, key, fail=False, out_dir=""):
        """The only sanctioned call pattern: reserve → entry → settle."""
        c = self.conn()
        try:
            token = ledger.reserve(c, key, self.img(key), "commit-sha", out_dir)
        finally:
            c.close()
        try:
            self.entry(key, fail=fail)
        except RuntimeError:
            c = self.conn()
            ledger.settle(c, token, "failed", note="exception")
            c.close()
            raise
        c = self.conn()
        ledger.settle(c, token, "ok", run_id="b1-test")
        c.close()
        return token

    def refused(self, key, kind, img=None, ensure=True):
        img = img or self.img(key)
        if ensure and not img.exists():
            img.write_bytes(f"pixels:{key}".encode())
        c = self.conn()
        try:
            with self.assertRaises(ledger.Refused) as cm:
                ledger.reserve(c, key, img, "commit-sha", "")
        finally:
            c.close()
        self.assertEqual(cm.exception.kind, kind)

    # ---- init / open -------------------------------------------------------------------------

    def test_init_refuses_existing_and_open_refuses_missing(self):
        with self.assertRaises(ledger.Refused) as cm:
            ledger.init(self.led, self.slots, [self.scan])
        self.assertEqual(cm.exception.kind, "ledger_exists")
        with self.assertRaises(ledger.Refused) as cm:
            ledger.open_ledger(self.tmp / "nowhere.sqlite3")
        self.assertEqual(cm.exception.kind, "ledger_missing")
        self.assertEqual(self.entry.calls, [])

    def test_init_requires_inventory_roots(self):
        with self.assertRaises(ledger.Refused) as cm:
            ledger.init(self.tmp / "unbound.sqlite3", self.slots, [])
        self.assertEqual(cm.exception.kind, "init_requires_scan_roots")
        self.assertFalse((self.tmp / "unbound.sqlite3").exists())   # refused before the file was created
        self.assertEqual(self.entry.calls, [])

    def test_manifest_with_descriptive_extra_fields_still_verifies(self):
        """The real config/r004/slots.json carries note / gt_sha256 / size / image; the seal must
        cover exactly the six sealed columns so open_ledger rebuilds the same projection."""
        other = self.tmp / "extra"
        other.mkdir()
        slots, spec = make_slots(other)
        spec["note"] = "descriptive only"
        for s_, extra in zip(spec["slots"], range(12)):
            s_.update(gt_sha256="0" * 64, size=[1000, 1400], image=f"locked/dev/D1/images/{extra}.png")
        slots.write_text(json.dumps(spec), encoding="utf8")
        ledger.init(other / "l.sqlite3", slots, [other])
        c = ledger.open_ledger(other / "l.sqlite3")           # must not raise ledger_tampered
        try:
            self.assertEqual(ledger.status(c)["remaining"], 12)
        finally:
            c.close()

    def test_manifest_with_forbidden_role_is_refused_at_init(self):
        other = self.tmp / "other"
        other.mkdir()
        slots, _ = make_slots(other, roles={("dialogue", "orig"): "reserve"})
        with self.assertRaises(ledger.Refused) as cm:
            ledger.init(other / "l.sqlite3", slots, [other])
        self.assertEqual(cm.exception.kind, "tampered_manifest")

    def test_status_reports_locked_budget(self):
        s = self.status()
        self.assertEqual((s["prior_dev_attempts"], s["new_dev_attempts"], s["remaining"]), (0, 0, 12))
        for k in ("official_attempts", "reserve_attempts", "extra_warmup_attempts", "smoke_attempts"):
            self.assertEqual(s[k], 0)

    # ---- normal flow ---------------------------------------------------------------------------

    def test_reserve_persists_before_entry_and_settle_closes(self):
        key = "dialogue/D1/orig"
        c = self.conn()
        token = ledger.reserve(c, key, self.img(key), "commit-sha", "runs/x")
        c.close()
        c = self.conn()
        row = c.execute("SELECT state FROM attempts WHERE token=?", (token,)).fetchone()
        c.close()
        self.assertEqual(row[0], "reserved")                  # durable before the entry point ran
        self.assertEqual(self.entry.calls, [])
        self.entry(key)
        c = self.conn(); ledger.settle(c, token, "ok", run_id="r"); c.close()
        self.assertEqual(len(self.entry.calls), 1)
        s = self.status()
        self.assertEqual((s["new_dev_attempts"], s["remaining"]), (1, 11))

    # ---- the 13th, duplicates, different directories --------------------------------------------

    def test_thirteenth_attempt_refused_and_underlying_calls_equal_12(self):
        for s in self.spec["slots"]:
            self.attempt(s["slot_key"])
        self.assertEqual(len(self.entry.calls), 12)
        self.refused("dialogue/D1/orig", "duplicate")          # all 12 used; any key is either duplicate or exhausted
        self.assertEqual(len(self.entry.calls), 12)
        s = self.status()
        self.assertEqual((s["new_dev_attempts"], s["remaining"]), (12, 0))
        self.assertEqual(s["refused"].get("duplicate"), 1)

    def test_exhausted_when_twelve_distinct_and_a_thirteenth_slot_is_injected(self):
        for s in self.spec["slots"]:
            self.attempt(s["slot_key"])
        # Inject a 13th slot directly (simulates a tampered/extended manifest): reserve must still
        # refuse because the cumulative count is already 12, and the injected slot breaks the seal.
        c = sqlite3.connect(str(self.led))
        c.execute("INSERT INTO slots(ord, slot_key, category, source, variant, role, image_sha256) VALUES(99,'x/D1/orig','x','D1','orig','dev_check','0'*64)")
        c.commit(); c.close()
        with self.assertRaises(ledger.Refused) as cm:
            self.conn()
        self.assertEqual(cm.exception.kind, "ledger_tampered")  # the seal catches it before any reserve
        self.assertEqual(len(self.entry.calls), 12)

    def test_duplicate_refused_across_output_directories_and_commits(self):
        self.attempt("dialogue/D1/orig")
        n = len(self.entry.calls)
        c = self.conn()
        try:
            for out in ("runs/a", "runs/b", "C:/elsewhere/entirely"):
                with self.assertRaises(ledger.Refused) as cm:
                    ledger.reserve(c, "dialogue/D1/orig", self.img("dialogue/D1/orig"), "another-commit", out)
                self.assertEqual(cm.exception.kind, "duplicate")
        finally:
            c.close()
        self.assertEqual(len(self.entry.calls), n)

    def test_unknown_slot_refused(self):
        self.refused("dialogue/D2/orig", "unknown_slot")
        self.refused("dialogue/D1/pad_right_10pct", "unknown_slot")
        self.refused("official/page1", "unknown_slot")
        self.assertEqual(self.entry.calls, [])

    def test_content_drift_refused_and_does_not_swap_sample(self):
        drifted = self.tmp / "drifted.png"
        drifted.write_bytes(b"different pixels")
        self.refused("dialogue/D1/orig", "content_drift", img=drifted)
        self.assertEqual(self.entry.calls, [])
        s = self.status()
        self.assertEqual((s["new_dev_attempts"], s["remaining"]), (0, 12))

    def test_image_missing_refused(self):
        self.refused("dialogue/D1/orig", "image_missing", img=self.tmp / "nope.png", ensure=False)
        self.assertEqual(self.entry.calls, [])

    # ---- failures never refund --------------------------------------------------------------------

    def test_failed_attempt_consumes_and_rerun_is_refused(self):
        with self.assertRaises(RuntimeError):
            self.attempt("table_bordered_merged_header/D1/orig", fail=True)
        self.assertEqual(len(self.entry.calls), 1)
        self.refused("table_bordered_merged_header/D1/orig", "duplicate")     # failure re-run refused
        s = self.status()
        self.assertEqual((s["failed"], s["new_dev_attempts"], s["remaining"]), (1, 1, 11))

    def test_crash_leaves_reservation_consumed_after_restart(self):
        key = "numeric_right_aligned/D1/pad_left_10pct"
        c = self.conn()
        ledger.reserve(c, key, self.img(key), "sha", "runs/crash")
        c.close()                                                   # process "dies" before settle
        s = self.status()                              # a fresh connection after restart
        self.assertEqual(s["reserved_unsettled"], [key])
        self.assertEqual((s["new_dev_attempts"], s["remaining"]), (1, 11))
        self.refused(key, "duplicate")
        self.assertEqual(self.entry.calls, [])

    # ---- unknown spending disables ----------------------------------------------------------------

    def test_unknown_prior_spending_disables_every_new_call(self):
        c = sqlite3.connect(str(self.led))
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('prior_unknown','1')")
        c.commit(); c.close()
        with self.assertRaises(ledger.Refused) as cm:
            self.conn()
        self.assertEqual(cm.exception.kind, "unknown_spending")
        self.assertEqual(self.entry.calls, [])

    # ---- tampering -------------------------------------------------------------------------------

    def test_tampered_slots_table_refused(self):
        c = sqlite3.connect(str(self.led))
        c.execute("UPDATE slots SET image_sha256=? WHERE slot_key='dialogue/D1/orig'", ("f" * 64,))
        c.commit(); c.close()
        with self.assertRaises(ledger.Refused) as cm:
            self.conn()
        self.assertEqual(cm.exception.kind, "ledger_tampered")
        self.assertEqual(self.entry.calls, [])

    def test_tampered_manifest_file_refused(self):
        spec = json.loads(self.slots.read_text(encoding="utf8"))
        spec["slots"][0]["role"] = "reserve"
        self.slots.write_text(json.dumps(spec), encoding="utf8")
        with self.assertRaises(ledger.Refused) as cm:
            ledger.load_slots(self.slots)
        self.assertEqual(cm.exception.kind, "tampered_manifest")

    def test_attempt_outside_locked_slots_refused_on_open(self):
        c = sqlite3.connect(str(self.led))
        c.execute("INSERT INTO attempts(token, slot_key, origin, state, image_sha256, started_ns) VALUES('t','not_a_slot','r004','ok','x',1)")
        c.commit(); c.close()
        with self.assertRaises(ledger.Refused) as cm:
            self.conn()
        self.assertEqual(cm.exception.kind, "ledger_tampered")

    # ---- runner lock --------------------------------------------------------------------------------

    def test_runner_lock_refuses_second_runner_and_reports_dead_lock(self):
        c = self.conn()
        ledger.acquire_runner(c, pid=os.getpid())
        c.close()
        c = self.conn()
        with self.assertRaises(ledger.Refused) as cm:
            ledger.acquire_runner(c, pid=os.getpid() + 4000000)
        self.assertEqual(cm.exception.kind, "runner_busy")
        ledger.release_runner(c, pid=os.getpid())                  # only the holder releases
        c.close()
        # A lock left by a dead process is an anomaly that is recorded, then cleared.
        c = self.conn()
        c.execute("INSERT INTO runner(slot, pid, ns) VALUES(1, 99999999, 1)")
        c.commit()
        ledger.acquire_runner(c, pid=os.getpid())
        ledger.release_runner(c)
        c.close()
        s = self.status()
        self.assertGreaterEqual(s["anomalies"]["stale_runner_locks"], 1)
        self.assertFalse(s["anomalies"]["runner_active"])

    # ---- concurrency: two processes race for the last slot --------------------------------------

    def test_concurrent_race_for_last_slot_exactly_one_wins(self):
        for s in self.spec["slots"][:-1]:
            self.attempt(s["slot_key"])
        last = self.spec["slots"][-1]["slot_key"]
        self.assertEqual(len(self.entry.calls), 11)
        script = self.tmp / "race.py"
        script.write_text(
            "import sys, os\n"
            "sys.path.insert(0, %r)\n"
            "from scripts.r004 import ledger\n"
            "c = ledger.open_ledger(sys.argv[1])\n"
            "try:\n"
            "    t = ledger.reserve(c, sys.argv[2], sys.argv[3], 'sha', 'runs/race-' + sys.argv[4])\n"
            "    print('WON', t)\n"
            "except ledger.Refused as e:\n"
            "    print('REFUSED', e.kind)\n"
            "finally:\n"
            "    c.close()\n" % str(ROOT))
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        procs = [subprocess.Popen([sys.executable, "-B", str(script), str(self.led), last, str(self.img(last)), str(i)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True) for i in range(2)]
        outs = [p.communicate(timeout=60)[0].strip() for p in procs]
        for p in procs:
            self.assertEqual(p.returncode, 0, outs)
        self.assertEqual(sorted(o.split()[0] for o in outs), ["REFUSED", "WON"], outs)
        s = self.status()
        self.assertEqual((s["new_dev_attempts"], s["remaining"]), (12, 0))
        self.assertIn("duplicate", s["refused"])

    # ---- reconcile ----------------------------------------------------------------------------------

    def _tagged_run(self, run_dir, run_id, rows, schema="hd.r004.capture.v1"):
        run_dir.mkdir(parents=True)
        (run_dir / "run.json").write_text(json.dumps({"schema": schema, "run_id": run_id, "source": "dev"}))
        (run_dir / "pages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")

    def test_reconcile_imports_prior_attempts_as_consumed(self):
        root = self.tmp / "scan"
        key = "dialogue/D1/orig"
        digest = next(s["image_sha256"] for s in self.spec["slots"] if s["slot_key"] == key)
        self._tagged_run(root / "old-r004-run", "b1-old", [{"page": "a.png", "trial": 1, "image_sha256": digest, "error": None}])
        led = self.fresh_ledger([root], "recon.sqlite3")
        out = ledger.reconcile(led, [root])
        self.assertEqual((out["found"], out["imported"], out["unknown"]), (1, 1, []))
        c = ledger.open_ledger(led)
        try:
            s = ledger.status(c)
        finally:
            c.close()
        self.assertEqual((s["prior_dev_attempts"], s["remaining"]), (1, 11))
        c = ledger.open_ledger(led)
        try:
            with self.assertRaises(ledger.Refused) as cm:
                ledger.reserve(c, key, self.img(key), "sha", "")
        finally:
            c.close()
        self.assertEqual(cm.exception.kind, "duplicate")           # the prior attempt owns that slot
        self.assertEqual(self.entry.calls, [])
        out2 = ledger.reconcile(led, [root])                       # idempotent: a second reconcile imports nothing new
        self.assertEqual((out2["found"], out2["imported"]), (1, 0))

    def test_reconcile_unmapped_prior_attempt_still_consumes_the_limit(self):
        root = self.tmp / "scan3"
        root.mkdir()
        # An image that is not one of the locked slots: it was still a real-model call on a dev page.
        self._tagged_run(root / "old-elsewhere", "b1-y", [{"page": "z.png", "trial": 1, "image_sha256": "0" * 64, "error": None}])
        led = self.fresh_ledger([root], "unmapped.sqlite3")
        ledger.reconcile(led, [root])
        for s in self.spec["slots"][:-1]:
            c = ledger.open_ledger(led)
            try:
                token = ledger.reserve(c, s["slot_key"], self.img(s["slot_key"]), "sha", "")
            finally:
                c.close()
            self.entry(s["slot_key"])
            c = ledger.open_ledger(led)
            ledger.settle(c, token, "ok", run_id="t")
            c.close()
        self.assertEqual(len(self.entry.calls), 11)
        last = self.spec["slots"][-1]["slot_key"]
        c = ledger.open_ledger(led)
        try:
            with self.assertRaises(ledger.Refused) as cm:
                ledger.reserve(c, last, self.img(last), "sha", "")
        finally:
            c.close()
        self.assertEqual(cm.exception.kind, "exhausted")            # 1 prior + 11 new = 12
        self.assertEqual(len(self.entry.calls), 11)
        c = ledger.open_ledger(led)
        try:
            s = ledger.status(c)
        finally:
            c.close()
        self.assertEqual((s["prior_dev_attempts"], s["new_dev_attempts"], s["remaining"]), (1, 11, 0))

    def test_reconcile_unknown_spending_disables_new_calls(self):
        root = self.tmp / "scan2"
        (root / "broken-run").mkdir(parents=True)
        (root / "broken-run" / "run.json").write_text(json.dumps({"schema": "hd.r004.capture.v1", "run_id": "b1-x", "source": "dev"}))
        led = self.fresh_ledger([root], "unknown.sqlite3")
        out = ledger.reconcile(led, [root])
        self.assertTrue(out["unknown"])
        with self.assertRaises(ledger.Refused) as cm:
            ledger.open_ledger(led)
        self.assertEqual(cm.exception.kind, "unknown_spending")
        self.assertEqual(self.entry.calls, [])

    def test_reconcile_refuses_roots_other_than_the_pinned_ones(self):
        """Pointing reconcile at a different (e.g. empty) directory cannot clean a ledger."""
        empty = self.tmp / "empty-elsewhere"
        empty.mkdir()
        with self.assertRaises(ledger.Refused) as cm:
            ledger.reconcile(self.led, [empty])
        self.assertEqual(cm.exception.kind, "scan_roots_mismatch")
        c = ledger.open_ledger(self.led)
        try:
            self.assertEqual(len(ledger.scan_prior([self.scan])[0]), 0)
        finally:
            c.close()
        self.assertEqual(self.entry.calls, [])

    def test_r003_history_is_recorded_separately_not_counted(self):
        res = self.tmp / "r003.json"
        res.write_text(json.dumps({"failure_budget": {"attempts": 25, "over": 20}}))
        led2 = self.tmp / "h.sqlite3"
        ledger.init(led2, self.slots, [self.scan], r003_history={"official_page_attempts": 25, "over_authorisation": 20})
        c = ledger.open_ledger(led2)
        try:
            s = ledger.status(c)
        finally:
            c.close()
        self.assertEqual(s["r003_history"]["official_page_attempts"], 25)
        self.assertEqual((s["prior_dev_attempts"], s["official_attempts"]), (0, 0))

    # ---- third-review hardening: the allowance is never the ledger's word alone ----------------------

    def _reserve_on(self, led, key, out_dir=""):
        c = ledger.open_ledger(led)
        try:
            return ledger.reserve(c, key, self.img(key), "sha", out_dir)
        finally:
            c.close()

    def test_reserve_refuses_a_ledger_that_was_never_reconciled(self):
        led = self.fresh_ledger([self.scan], "never-reconciled.sqlite3")
        with self.assertRaises(ledger.Refused) as cm:
            self._reserve_on(led, "dialogue/D1/orig")
        self.assertEqual(cm.exception.kind, "unreconciled_ledger")
        self.assertEqual(self.entry.calls, [])

    def test_reserve_refuses_a_legacy_ledger_without_pinned_roots(self):
        """A ledger created before the binding existed (a restored old copy) can never reserve."""
        led = self.fresh_ledger([self.scan], "legacy.sqlite3")
        ledger.reconcile(led, [self.scan])
        c = ledger.open_ledger(led)
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM meta WHERE key IN ('scan_roots_json', 'scan_roots_sha256')")
            c.execute("COMMIT")
            self.assertIsNone(ledger.in_sync(c))
        finally:
            c.close()
        with self.assertRaises(ledger.Refused) as cm:
            self._reserve_on(led, "dialogue/D1/orig")
        self.assertEqual(cm.exception.kind, "ledger_unbound")
        with self.assertRaises(ledger.Refused) as cm2:
            ledger.reconcile(led, [self.scan])
        self.assertEqual(cm2.exception.kind, "ledger_unbound")
        self.assertEqual(self.entry.calls, [])

    def test_restored_copy_before_the_spending_is_caught_by_the_disk_evidence(self):
        """Backup taken after init+reconcile, before any attempt; spending happens; the backup is
        restored. The copy shows 12 remaining, the sealed run directory shows the truth."""
        root = self.tmp / "runs-root"
        backup = self.tmp / "backup.sqlite3"
        shutil.copyfile(self.led, backup)
        keys = ["dialogue/D1/orig", "dialogue/D1/pad_left_10pct", "single_column/D1/orig"]
        rows = []
        for k in keys:
            self.attempt(k)
            rows.append({"page": k.replace("/", "_") + ".png", "trial": 1, "image_sha256": ledger.sha256_file(self.img(k)), "error": None})
        self._tagged_run(root / "b1-run", "b1-run", rows)
        shutil.copyfile(backup, self.led)                          # the old copy is restored over the ledger
        c = ledger.open_ledger(self.led)
        try:
            self.assertEqual(ledger.status(c)["remaining"], 12)    # what the restored copy claims
            self.assertEqual(ledger.in_sync(c), {"on_disk": 3, "in_ledger": 0, "unknown": [], "ok": False})
        finally:
            c.close()
        for k in ("twocol_span_title/D1/orig", "dialogue/D1/orig"):
            with self.assertRaises(ledger.Refused) as cm:
                self._reserve_on(self.led, k)
            self.assertEqual(cm.exception.kind, "ledger_out_of_sync", k)
        self.assertEqual(len(self.entry.calls), 3)
        ledger.reconcile(self.led, [root])                         # the sanctioned way back: inventory, then spend
        c = ledger.open_ledger(self.led)
        try:
            self.assertEqual((ledger.status(c)["prior_dev_attempts"], ledger.status(c)["remaining"]), (3, 9))
        finally:
            c.close()
        with self.assertRaises(ledger.Refused) as cm:
            self._reserve_on(self.led, "dialogue/D1/orig")
        self.assertEqual(cm.exception.kind, "duplicate")
        self.assertEqual(len(self.entry.calls), 3)

    def test_replay_copies_of_one_sealed_run_count_once(self):
        rows = [{"page": "a.png", "trial": 1, "image_sha256": "0" * 64, "error": None},
                {"page": "b.png", "trial": 1, "image_sha256": "0" * 64, "error": None}]
        for name in ("b1-check", "check/shift-left", "check-r2/shift-left", "revise/check-dry/shift-left"):
            self._tagged_run(self.tmp / "runs-root" / name, "b1r4-same", rows)
        self._tagged_run(self.tmp / "runs-root" / "b1-second", "b1r4-other", rows[:1])
        found, unknown = ledger.scan_prior([self.tmp / "runs-root"])
        self.assertEqual((len(found), unknown), (3, []))          # 2 distinct attempts of one run_id + 1 of another
        c = ledger.open_ledger(self.led)
        try:
            self.assertEqual(ledger.in_sync(c)["on_disk"], 3)
            with self.assertRaises(ledger.Refused) as cm:          # 3 on disk, 0 in the ledger
                ledger.reserve(c, "dialogue/D1/orig", self.img("dialogue/D1/orig"), "sha", "")
            self.assertEqual(cm.exception.kind, "ledger_out_of_sync")
        finally:
            c.close()
        self.assertEqual(self.entry.calls, [])

    def test_run_being_written_is_excluded_and_disk_below_ledger_is_normal(self):
        """Inside a capture the current run directory has run.json but no pages.jsonl yet: its
        attempts are the ledger's own reservations, so it is excluded from the evidence scan."""
        run_dir = self.tmp / "runs-root" / "b1-live"
        run_dir.mkdir()
        (run_dir / "run.json").write_text(json.dumps({"schema": "hd.r004.capture.v1", "run_id": "live", "source": "dev_check"}))
        c = ledger.open_ledger(self.led)
        try:
            self.assertFalse(ledger.in_sync(c)["ok"])               # without the exclusion it would be unreadable evidence
            token = ledger.reserve(c, "dialogue/D1/orig", self.img("dialogue/D1/orig"), "sha", str(run_dir))
            self.entry("dialogue/D1/orig")
            ledger.settle(c, token, "ok", run_id="live")
            self.assertEqual(ledger.in_sync(c, exclude_dir=run_dir), {"on_disk": 0, "in_ledger": 1, "unknown": [], "ok": True})
            with self.assertRaises(ledger.Refused) as cm:          # without the exclusion: unreadable evidence, refused
                ledger.reserve(c, "single_column/D1/orig", self.img("single_column/D1/orig"), "sha", "")
            self.assertEqual(cm.exception.kind, "evidence_unreadable")
        finally:
            c.close()
        self.assertEqual(self.entry.calls, ["dialogue/D1/orig"])


if __name__ == "__main__":
    unittest.main()
