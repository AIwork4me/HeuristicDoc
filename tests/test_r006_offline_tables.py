"""Synthetic tests for the offline R006 table-arm runner (no real data, GT or model)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.r006 import offline_tables, table_evidence as te


class OfflineTables(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'evidence'
        self.uid = 'u' * 64
        (self.root / self.uid).mkdir(parents=True)
        (self.root / self.uid / 'P0R.md').write_bytes(b'base')

    def tearDown(self):
        self.tmp.cleanup()

    def _patch(self, tables, contents, reassemble, run_arm):
        return [
            mock.patch.object(te, 'table_instances', return_value=tables),
            mock.patch.object(te, 'all_page_contents', return_value=contents),
            mock.patch.object(te, 'reassemble_page', side_effect=reassemble),
            mock.patch.object(te, 'header_template', return_value={'x': 1}),
            mock.patch.object(offline_tables.table_arms, 'run_arm', side_effect=run_arm)]

    def test_arm_changes_region_and_keeps_p0_identity(self):
        table = {'region': 'r0', 'content': 'IN', 'crop_png': b'png',
                 'format': 'otsl', 'parse_ok': True, 'crop_available': True}

        def reassemble(root, uid, trace, an, events, contents, settings):
            md = b'base' if contents['r0'] == 'IN' else b'CHANGED'
            return md, b'{}', []

        def run_arm(arm, text, png, params=None):
            out = text if arm == 'P0' else 'OUT'
            return {'arm': arm, 'input_otsl': text, 'output_otsl': out, 'changed': out != text}

        patches = self._patch([table], {'r0': 'IN'}, reassemble, run_arm)
        with mock.patch.object(te, 'table_instances', return_value=[table]), \
                mock.patch.object(te, 'all_page_contents', return_value={'r0': 'IN'}), \
                mock.patch.object(te, 'reassemble_page', side_effect=reassemble), \
                mock.patch.object(te, 'header_template', return_value={'x': 1}), \
                mock.patch.object(offline_tables.table_arms, 'run_arm', side_effect=run_arm):
            result = offline_tables.run_page(self.root, self.uid, {'uid': self.uid}, {}, [{'x': 1}],
                                             ['P0', 'P2'])
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['arms']['P0'], {'md': b'base', 'changed_tables': 0})
        self.assertEqual(result['arms']['P2'], {'md': b'CHANGED', 'changed_tables': 1})
        self.assertEqual(len(result['tables']), 2)
        self.assertEqual([r['arm'] for r in result['tables']], ['P0', 'P2'])

    def test_reassembly_mismatch_leaves_all_arms_original(self):
        table = {'region': 'r0', 'content': 'IN', 'crop_png': b'png',
                 'format': 'otsl', 'parse_ok': True, 'crop_available': True}

        def reassemble(*args, **kwargs):
            return b'different', b'{}', []

        with mock.patch.object(te, 'table_instances', return_value=[table]), \
                mock.patch.object(te, 'all_page_contents', return_value={'r0': 'IN'}), \
                mock.patch.object(te, 'reassemble_page', side_effect=reassemble), \
                mock.patch.object(te, 'header_template', return_value={'x': 1}), \
                mock.patch.object(offline_tables.table_arms, 'run_arm', side_effect=AssertionError('no arms')):
            result = offline_tables.run_page(self.root, self.uid, {'uid': self.uid}, {}, [{'x': 1}],
                                             ['P0', 'P2'])
        self.assertIn('reassembly_mismatch', result['errors'])
        for arm in ('P0', 'P2'):
            self.assertEqual(result['arms'][arm], {'md': b'base', 'changed_tables': 0})
        self.assertEqual(result['tables'], [])

    def test_no_tables_returns_sealed_bytes(self):
        with mock.patch.object(te, 'table_instances', return_value=[]):
            result = offline_tables.run_page(self.root, self.uid, {'uid': self.uid}, {}, [], ['D', 'V0'])
        self.assertEqual(result['errors'], [])
        for arm in ('D', 'V0'):
            self.assertEqual(result['arms'][arm], {'md': b'base', 'changed_tables': 0})

    def test_primary_events_prefers_repaired_view_and_filters_trial1(self):
        root = Path(self.tmp.name) / 'ev'
        root.mkdir()
        page = {'page_id': self.uid, 'trial': 1, 'seq': 1}
        other_trial = {'page_id': self.uid, 'trial': 2, 'seq': 2}
        other_page = {'page_id': 'x' * 64, 'trial': 1, 'seq': 3}
        with (root / 'events.jsonl').open('x', encoding='utf8') as stream:
            for event in (page, other_trial, other_page):
                stream.write(json.dumps(event) + '\n')
        index = offline_tables.load_event_index(root)
        events, source = offline_tables.primary_events(root, self.uid, index)
        self.assertEqual(source, 'events.jsonl:trial1')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['trial'], 1)
        repaired = Path(root / self.uid)
        repaired.mkdir()
        (repaired / 'repaired-events.jsonl').write_text(json.dumps(page) + '\n', encoding='utf8')
        events, source = offline_tables.primary_events(root, self.uid, index)
        self.assertEqual(source, 'repaired-events.jsonl')
        self.assertEqual(events, [page])

    def test_arm_slug_is_filesystem_friendly(self):
        self.assertEqual(offline_tables.arm_slug('F+recheck'), 'F_recheck')


if __name__ == '__main__':
    unittest.main()
