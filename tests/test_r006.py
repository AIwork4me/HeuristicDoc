"""Offline R006 tests: no model, GPU, network or official page content."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.r006 import assemble, capture, compat, groups
from scripts.r006.core import sha, write_json
from scripts.r006.ledger import Ledger


class Core(unittest.TestCase):
    def test_expand_box_clamped_and_neighbor_safe(self):
        box = [100, 100, 300, 300]
        self.assertEqual(capture.expand_box(box, [{'box': box}], 1000, 1000), [80, 80, 320, 320])
        self.assertEqual(capture.expand_box([0, 0, 100, 100], [{'box': [0, 0, 100, 100]}], 90, 90),
                         [0, 0, 90, 90])
        neighbor = {'box': [310, 100, 500, 300]}
        out = capture.expand_box(box, [{'box': box}, neighbor], 1000, 1000)
        self.assertEqual(out, [80, 80, 305, 320])

    def test_ledger_atomic_claim_and_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(tmp)
            led.claim('full-0001', {'uid': 'a'})
            with self.assertRaises(FileExistsError):
                led.claim('full-0001', {'uid': 'a'})
            self.assertTrue(led.claimed('full-0001'))
            self.assertFalse(led.claimed('full-0002'))
            led.finish('full-0001', {'md_sha256': sha(b'x')})
            self.assertTrue((Path(tmp) / 'results' / 'full-0001.json').is_file())

    def test_compat_body_reconstructs_exact_messages(self):
        spec = {'model': 'm', 'messages': [{'role': 'user', 'content': [
            {'type': 'image_url', 'image_url': {'url': 'sha256:abc'}},
            {'type': 'text', 'text': 'OCR:'}]}],
            'request_kwargs': {'temperature': 0, 'max_tokens': 4096,
                               'extra_body': {'skip_special_tokens': True}}}
        body = compat.build_chat_body(spec, b'PNG')
        self.assertEqual(body['model'], 'm')
        self.assertTrue(body['messages'][0]['content'][0]['image_url']['url'].startswith('data:image/png;base64,'))
        self.assertEqual(body['messages'][0]['content'][1]['text'], 'OCR:')
        self.assertEqual(body['temperature'], 0)
        self.assertEqual(body['max_tokens'], 4096)
        self.assertTrue(body['skip_special_tokens'])

    def test_response_facts_requires_one_choice(self):
        raw = json.dumps({'choices': [{'message': {'content': ''}, 'finish_reason': 'stop'}]}).encode()
        facts = capture.response_facts(raw)
        self.assertEqual(facts['content'], '')
        self.assertEqual(facts['finish_reason'], 'stop')
        self.assertEqual(facts['text_sha256'], sha(b''))
        with self.assertRaises(ValueError):
            capture.response_facts(b'{"choices": []}')

    def test_derive_states_historical_shapes(self):
        self.assertEqual(capture.derive_states([], [], {}, 'blank', None, None)[0], {})
        s = capture.derive_states([], ['r0'], {'r0': {'content': ''}}, 'blank', None, None)[0]
        self.assertEqual(s, {'r0': 'empty_text'})
        header = {'model_settings': {'markdown_ignore_labels': ['header']}}
        evs = [{'stage': 'response', 'state': 'ok', 'regions': ['r0']}]
        s = capture.derive_states(evs, ['r0'], {'r0': {'content': 'NO.'}}, 'blank', header,
                                  [{'label': 'header'}])[0]
        self.assertEqual(s, {'r0': 'ignored_header'})
        evs = [{'stage': 'response', 'state': 'error', 'regions': ['r1'],
                'reason': 'http 500: ignored'},
               {'stage': 'request', 'state': 'begin', 'regions': ['r2']},
               {'stage': 'response', 'state': 'error', 'regions': ['r2'],
                'reason': 'aborted_in_flight: x'}]
        s = capture.derive_states(evs, ['r0', 'r1', 'r2'], {'r0': {'content': 'x'}},
                                  'error', None, None)[0]
        self.assertEqual(s, {'r0': 'ok', 'r1': 'peg500', 'r2': 'aborted'})

    def test_s0_fixture_omits_table_reading_order_index_for_known_upstream_bug(self):
        import sys
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root / 'task' / 'R006' / 'support'))
        import official_doctor
        gt, md = official_doctor.fixture()
        blocks = gt[0]['layout_dets']
        self.assertEqual(len(blocks), 5)
        table = [b for b in blocks if b['category_type'] == 'table']
        self.assertEqual(len(table), 1)
        self.assertNotIn('order', table[0])
        self.assertEqual([b.get('order') for b in blocks if b['category_type'] != 'table'],
                         [1, 2, 3, 5])
        self.assertEqual(md['A1'], md['A2'])

    def test_source_key_is_document_family(self):
        self.assertEqual(groups.source_key('book_page_001.png'), 'book')
        self.assertEqual(groups.source_key('book_page_002.png'), 'book')
        self.assertEqual(groups.source_key('paper.pdf_40.jpg'), 'paper.pdf')
        self.assertEqual(groups.source_key('notes_abcdef_5.jpg'), 'notes_abcdef')

    def test_assembler_available_offline(self):
        try:
            import paddlex  # noqa: F401
        except Exception:
            self.skipTest('PaddleX absent in this offline Python')
        with tempfile.TemporaryDirectory() as tmp:
            # Re-export a synthetic parsed header block; no model or weights are loaded.
            header = {'header': {'input_path': 'x', 'page_index': None, 'page_count': None,
                                 'width': 100, 'height': 100},
                      'model_settings': {'format_block_content': False,
                                         'markdown_ignore_labels': ['header'],
                                         'merge_layout_blocks': True,
                                         'return_layout_polygon_points': True,
                                         'use_chart_recognition': False,
                                         'use_doc_preprocessor': False, 'use_layout_deform': True,
                                         'use_layout_detection': True,
                                         'use_ocr_for_image_block': False,
                                         'use_seal_recognition': False}}
            layout = {'input_path': None, 'page_index': None, 'boxes': [], 'warp_params': None}
            parsed = [{'label': 'header', 'bbox': [0, 0, 10, 10], 'content': 'SYNTHETIC HEADER',
                       'group_id': 0, 'quad': None, 'polygon_points': None, 'image_path': None}]
            md, _ = assemble.assemble_from_parsed_blocks(parsed, layout, header, allow_labels={'header'})
            self.assertEqual(md, b'SYNTHETIC HEADER')
            md2, _ = assemble.assemble_from_parsed_blocks(parsed, layout, header)
            self.assertEqual(md2, b'')


if __name__ == '__main__':
    unittest.main()
