"""Offline tests for R003 recorder resume/append support."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.r003.trace import Recorder, RecorderError, load_schema, write

SCHEMA = load_schema()


def make_run(root, run_id="resume-run"):
    run = {"schema": "hd.trace.run.v1", "run_id": run_id, "stage": "full2", "status": "incomplete"}
    write(Path(root) / "run.json", run)
    return run


def page(rec, pid, pixels=b"pixels"):
    rec.begin_page(pid, 1, "full2", pixels, 2, 2, 3, "uint8")
    rec.event("layout", "ok", objects=[({"boxes": []}, "layout", "json")])
    rec.terminal("ok", final_md=b"m", final_json=b"{}")
    rec.end_page()


class TraceResume(unittest.TestCase):
    def test_resume_reloads_terminals_and_appends(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            run = make_run(root)
            rec = Recorder(root, SCHEMA)
            rec.run_meta = run
            page(rec, "p000")
            before = rec.store.index()
            rec.close()

            rec2 = Recorder(root, SCHEMA, resume=True, expected_run_id=run["run_id"])
            rec2.run_meta = run
            try:
                self.assertEqual(rec2.count, 3)
                self.assertEqual(len(rec2.terminals), 1)
                self.assertEqual(rec2.terminals[0]["page_id"], "p000")
                self.assertEqual(rec2.terminals[0]["source"], "full2")
                self.assertEqual(rec2.terminals[0]["state"], "ok")
                self.assertEqual(rec2.store.index(), before)
                ref = rec2.store.put(b"pixels", "pixels", "binary")
                self.assertEqual(ref["bytes"], 6)
                page(rec2, "p001", b"pixels-2")
                self.assertEqual(rec2.count, 6)
                self.assertEqual(len(rec2.terminals), 2)
                rec2.seal()
            finally:
                rec2.close()
            manifest = json.loads((root / "manifest.json").read_bytes())
            self.assertEqual(manifest["events"]["count"], 6)
            self.assertEqual(len(manifest["terminals"]), 2)
            self.assertEqual(manifest["run_id"], run["run_id"])
            self.assertTrue((root / "seal.json").is_file())

    def test_resume_rejects_run_id_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            run = make_run(root)
            rec = Recorder(root, SCHEMA)
            rec.run_meta = run
            page(rec, "p000")
            rec.close()
            with self.assertRaisesRegex(RecorderError, "run_id mismatch"):
                Recorder(root, SCHEMA, resume=True, expected_run_id="different")

    def test_resume_rejects_partial_or_nonterminal_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            run = make_run(root)
            rec = Recorder(root, SCHEMA)
            rec.run_meta = run
            page(rec, "p000")
            rec.close()
            original = (root / "events.jsonl").read_bytes()
            (root / "events.jsonl").write_bytes(original + b'{"partial":')
            with self.assertRaisesRegex(RecorderError, "partial line"):
                Recorder(root, SCHEMA, resume=True)
            lines = original.splitlines()[:-1]
            (root / "events.jsonl").write_bytes(b"\n".join(lines) + b"\n")
            with self.assertRaisesRegex(RecorderError, "outside a terminal"):
                Recorder(root, SCHEMA, resume=True)

    def test_resume_rejects_unreferenced_and_corrupt_objects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            run = make_run(root)
            rec = Recorder(root, SCHEMA)
            rec.run_meta = run
            page(rec, "p000")
            rec.close()
            objects = root / "objects"
            extra = objects / ("f" * 64)
            extra.write_bytes(b"orphan")
            with self.assertRaisesRegex(RecorderError, "Object store mismatch"):
                Recorder(root, SCHEMA, resume=True)
            extra.unlink()
            victim = next(objects.iterdir())
            raw = bytearray(victim.read_bytes())
            raw[0] ^= 1
            victim.write_bytes(bytes(raw))
            with self.assertRaisesRegex(RecorderError, "Object digest mismatch"):
                Recorder(root, SCHEMA, resume=True)


if __name__ == "__main__":
    unittest.main()
