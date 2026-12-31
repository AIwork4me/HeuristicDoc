"""Offline safety tests for authorized offline repair application."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from scripts.r006 import apply_repair


class ApplySafety(unittest.TestCase):
    def test_confirmation_required_before_any_validation(self):
        with mock.patch.object(apply_repair, 'validate_apply',
                               side_effect=AssertionError('must not validate')) as validate:
            with self.assertRaisesRegex(ValueError, 'explicit confirmation token required'):
                apply_repair.apply_repair('e', 'p', 'l', 'u', 'full2', 'pr', 'sha',
                                          confirmation=None, dry_run=False)
            validate.assert_not_called()

    def test_dry_run_is_read_only_and_needs_no_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'page'
            folder.mkdir()
            ctx = {'slot': 'full2-0138', 'writes': {'trace.json': b'{}', 'P0R.md': b'md'},
                   'trace_raw': b'{}', 'folder': folder}
            with mock.patch.object(apply_repair, 'validate_apply', return_value=ctx) as validate:
                result = apply_repair.apply_repair('e', 'p', 'l', 'u', 'full2', 'pr', 'sha',
                                                   confirmation=None, dry_run=True)
            self.assertEqual(result['status'], 'DRY_RUN_VALID')
            self.assertEqual(result['would_write'], ['P0R.md', 'apply-receipt.json', 'trace.json'])
            self.assertEqual(list(folder.iterdir()), [])
            validate.assert_called_once()

    def test_missing_proposal_is_rejected_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'missing or linked repair-receipt.json'):
                apply_repair.validate_apply(root / 'e', root / 'p.json', root / 'l', 'u', 'full2',
                                            root / 'proposal', '0' * 64)

    def test_confirmation_token_constant(self):
        self.assertEqual(apply_repair.CONFIRMATION, 'APPLY_OFFLINE_ATTRIBUTION_REPAIR')


if __name__ == "__main__":
    unittest.main()
