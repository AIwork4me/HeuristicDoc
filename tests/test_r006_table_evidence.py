"""Offline R006 table-evidence tests: synthetic only, no model or real data."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.r006 import table_evidence as te


def sha(data):
    return hashlib.sha256(data).hexdigest()


class TableEvidence(unittest.TestCase):
    def test_entry_labels_dense_or_psr_blocks(self):
        an = {"entries": [{"j": 0}, {"j": 1}],
              "transform": (None, None, {"post_merge_blocks": [{"label": "text"}, {"label": "table"}]}),
              "parsed_blocks": None}
        self.assertEqual(te._entry_labels(an), ["text", "table"])
        an["parsed_blocks"] = [{"label": "table"}, {"label": "text"}]
        self.assertEqual(te._entry_labels(an), ["table", "text"])

    def test_reuse_resume_compat_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            uid = "u" * 64
            folder = root / uid
            folder.mkdir()
            content = "<fcel>1<nl>"
            an = {"resp_ok": {"r0": {"content": content, "raw_sha256": "a" * 64}}}
            trace = {"resolved": {"r0": {"method": "reuse"}, "r1": {"method": "resume"},
                                  "r2": {"method": "compat"}}}
            self.assertEqual(te._content_for_region(root, uid, an, trace, "r0")[0], content)
            resume = {"choices": [{"finish_reason": "stop", "message": {"content": "<fcel>2<nl>"}}]}
            (folder / "recovery-r1.response").write_bytes(json.dumps(resume).encode())
            self.assertEqual(te._content_for_region(root, uid, an, trace, "r1")[0], "<fcel>2<nl>")
            marker = b"HD_R006_RESPONSE_0123456789abcdef"
            stdout = marker + b"\r\n\r\n<fcel>3<nl>\r\n\r\n\r\n"
            (folder / "recovery-r2.response").write_bytes(stdout)
            self.assertEqual(te._content_for_region(root, uid, an, trace, "r2")[0], "<fcel>3<nl>")
            (folder / "recovery-r2.response").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                te._content_for_region(root, uid, an, trace, "r2")

    def test_table_instances_with_synthetic_crop_and_otsl(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "objects").mkdir()
            crop = b"synthetic-png"
            crop_sha = sha(crop)
            (root / "objects" / crop_sha).write_bytes(crop)
            uid = "u" * 64
            page_evs = [{"objects": [{"role": "encoded_image", "format": "png",
                                     "sha256": crop_sha, "bytes": len(crop)}]}]
            an = {"entries": [{"j": 0, "crop_sha256": crop_sha}],
                  "transform": (None, None, {"post_merge_blocks": [{"label": "table"}]}),
                  "parsed_blocks": None,
                  "resp_ok": {"r0": {"content": "<fcel>1<nl>", "raw_sha256": "b" * 64}},
                  "state": {"r0": "ok"}}
            trace = {"resolved": {"r0": {"method": "reuse"}}}
            rows = te.table_instances(root, uid, trace, an, page_evs)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["region"], "r0")
            self.assertTrue(rows[0]["crop_available"])
            self.assertTrue(rows[0]["parse_ok"])
            self.assertEqual(rows[0]["format"], "otsl")
            self.assertEqual((rows[0]["n_rows"], rows[0]["n_cols"]), (1, 1))
            self.assertEqual(rows[0]["content_sha256"], sha("<fcel>1<nl>".encode()))

    def test_page_dimensions_and_header_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "objects").mkdir()
            pixels = json.dumps({"width": 640, "height": 480}).encode()
            psha = sha(pixels)
            (root / "objects" / psha).write_bytes(pixels)
            header = json.dumps({"header": {"width": 1}, "model_settings": {"x": 1}}).encode()
            hsha = sha(header)
            (root / "objects" / hsha).write_bytes(header)
            events = [{"stage": "input", "state": "begin",
                       "objects": [{"format": "json", "sha256": psha}]},
                      {"objects": [{"format": "json", "sha256": hsha}]}]
            self.assertEqual(te.page_dimensions(root, events), (640, 480))
            self.assertEqual(te.header_template(root, events), {"x": 1})


if __name__ == "__main__":
    unittest.main()
