"""Offline tests for R006 capture resume continuity helpers."""
import hashlib
import tempfile
import types
import unittest
from pathlib import Path

from scripts.r006 import capture
from scripts.r006.core import write_json
from scripts.r006.ledger import Ledger


def hx(ch):
    return ch * 64


def make_plan(order):
    return {
        'phase': 'full', 'run_id': hx('a'), 'config_sha256': hx('c'), 'model_sha256': hx('d'),
        'pages': {uid: {'name': uid + '.png', 'image_sha256': hx('b')} for uid in order},
        'order': list(order),
    }


class ResumeHelpers(unittest.TestCase):
    def test_inventory_reuses_finished_and_lists_only_unclaimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            out.mkdir()
            ledger = Ledger(Path(tmp) / 'ledger')
            plan = make_plan(['u1', 'u2', 'u3'])
            ledger.claim('full2-0001', {'uid': 'u1', 'run_id': hx('a'), 'stage': 'full2'})
            (out / 'u1').mkdir()
            row = {'uid': 'u1', 'capture_sha256': hx('1'), 'md_sha256': hx('2'), 'terminal': 'ok'}
            write_json(out / 'u1' / 'trace.json', row)
            ledger.finish('full2-0001', {'uid': 'u1', 'capture_sha256': hx('1'),
                                         'md_sha256': hx('2'), 'terminal': 'ok'})
            claimed, unclaimed = capture.inspect_existing_slots(out, plan, 'full2', ledger)
            self.assertEqual(claimed, ['u1'])
            self.assertEqual(unclaimed, [(1, 'u2'), (2, 'u3')])

    def test_inventory_refuses_claimed_without_trace_or_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            out.mkdir()
            ledger = Ledger(Path(tmp) / 'ledger')
            plan = make_plan(['u1', 'u2'])
            ledger.claim('full2-0002', {'uid': 'u2'})
            with self.assertRaisesRegex(ValueError, "apply an authorized repair first"):
                capture.inspect_existing_slots(out, plan, 'full2', ledger)

    def test_inventory_refuses_result_mismatch_and_unclaimed_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            out.mkdir()
            ledger = Ledger(Path(tmp) / 'ledger')
            plan = make_plan(['u1', 'u2'])
            ledger.claim('full2-0001', {'uid': 'u1'})
            (out / 'u1').mkdir()
            write_json(out / 'u1' / 'trace.json',
                       {'uid': 'u1', 'capture_sha256': hx('1'), 'md_sha256': hx('2')})
            ledger.finish('full2-0001', {'uid': 'u1', 'capture_sha256': hx('1'),
                                         'md_sha256': hx('9')})
            with self.assertRaisesRegex(ValueError, 'ledger result differs'):
                capture.inspect_existing_slots(out, plan, 'full2', ledger)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'out'
            out.mkdir()
            ledger = Ledger(Path(tmp) / 'ledger')
            plan = make_plan(['u1', 'u2'])
            (out / 'u2').mkdir()
            with self.assertRaisesRegex(ValueError, 'unclaimed page evidence'):
                capture.inspect_existing_slots(out, plan, 'full2', ledger)

    def test_resume_run_metadata_binding_and_final_artifact_absence(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            plan = make_plan(['u1', 'u2'])
            run = {'schema': 'hd.r006.capture.v1', 'stage': 'full2', 'status': 'incomplete',
                   'commit': hx('e')[:40], 'run_id': plan['run_id'], 'plan_sha256': hx('f'),
                   'config_sha256': plan['config_sha256'], 'model_sha256': plan['model_sha256'],
                   'assets': {'lock': 1}, 'server_sha256': hx('1'),
                   'compat_cli_sha256': hx('2'), 'rocm_commit': hx('3')[:40],
                   'started_utc': '2026-12-31T04:56:28+00:00', 'protocol': {'pages': 2}}
            args = (run, plan, 'full2', hx('f'), plan['model_sha256'], plan['config_sha256'],
                    {'lock': 1}, hx('1'), hx('2'), hx('3')[:40], out)
            capture.validate_resume_run(*args)
            bad = dict(run, status='recorded')
            with self.assertRaisesRegex(ValueError, 'incomplete run'):
                capture.validate_resume_run(bad, *args[1:])
            bad = dict(run, config_sha256=hx('9'))
            with self.assertRaisesRegex(ValueError, 'config hash'):
                capture.validate_resume_run(bad, *args[1:])
            write_json(out / 'manifest.json', {})
            with self.assertRaisesRegex(ValueError, 'final artifact'):
                capture.validate_resume_run(*args)

    def test_next_continuation_directory_increments_numeric_suffixes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / 'continuation-01').mkdir()
            (out / 'continuation-03').mkdir()
            (out / 'continuation-x').mkdir()
            index, path = capture.next_continuation_dir(out)
            self.assertEqual(index, 4)
            self.assertEqual(path.name, 'continuation-04')

    def test_terminal_coverage_rejects_missing_and_stray_pages(self):
        rec = types.SimpleNamespace(terminals=[{'page_id': 'u1'}])
        capture.validate_terminal_coverage(rec, ['u1'], [(1, 'u2')])
        with self.assertRaisesRegex(ValueError, 'claimed page has no terminal'):
            capture.validate_terminal_coverage(rec, ['u1', 'u2'], [])
        with self.assertRaisesRegex(ValueError, 'unclaimed page already has a terminal'):
            capture.validate_terminal_coverage(rec, [], [(0, 'u1')])

    def test_prefix_hash_checks_only_existing_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'events.jsonl'
            path.write_bytes(b'abc' + b'def')
            self.assertEqual(capture.file_prefix_sha(path, 3),
                             hashlib.sha256(b'abc').hexdigest())


if __name__ == "__main__":
    unittest.main()
