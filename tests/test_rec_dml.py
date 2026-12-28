"""No model, network or GPU required."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts import rec_dml as rec

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


class RecContractTests(unittest.TestCase):
    def test_onnx_schema(self):
        x = SimpleNamespace(shape=["batch", 3, 48, 320], name="x", type="tensor(float)")
        y = SimpleNamespace(shape=[1, "time", 18385], name="out", type="tensor(float)")
        session = SimpleNamespace(get_inputs=lambda: [x], get_outputs=lambda: [y])
        self.assertEqual(rec.check_contract(session), ("x", 320))
        x.shape[3] = "width"
        self.assertEqual(rec.check_contract(session), ("x", None))
        y.shape[-1] = 18384
        with self.assertRaises(ValueError):
            rec.check_contract(session)
        y.shape[-1] = 18385
        x.shape[2] = 32
        with self.assertRaises(ValueError):
            rec.check_contract(session)

    def test_tokens(self):
        data = ("字\r\n" * 18382 + "行").encode()
        chars = rec.ctc_chars(data)
        self.assertEqual((len(chars), chars[0], chars[1], chars[-2], chars[-1]),
                         (18385, "", "字", "行", " "))
        with self.assertRaises(ValueError):
            rec.ctc_chars(b"wrong\n")

    def test_file_integrity_and_crop_ids(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            crop = root / "page" / "line.png"
            crop.parent.mkdir()
            crop.write_bytes(b"fixed")
            self.assertEqual(rec.crop_files(root), [("page/line", crop)])
            self.assertEqual(rec.checked_bytes(crop, hashlib.sha256(b"fixed").hexdigest()), b"fixed")
            with self.assertRaises(ValueError):
                rec.checked_bytes(crop, "0" * 64)
            crop.with_suffix(".jpg").touch()
            with self.assertRaises(ValueError):
                rec.crop_files(root)

    def test_kernel_audit(self):
        def event(provider, op):
            return {"cat": "Node", "name": op + "_kernel_time",
                    "args": {"provider": provider, "op_name": op}}

        def status(*events):
            return rec.audit_profile(events, rec.DML)["status"]

        dml, cpu = event(rec.DML, "DmlFusedNode"), event(rec.CPU, "Conv")
        self.assertEqual(status(dml, event(rec.CPU, "MemcpyToHost")), "target_only")
        self.assertEqual(status(dml, cpu), "mixed_or_unknown")
        self.assertEqual(status(cpu), "fallback")
        self.assertEqual(status(event(rec.DML, "MemcpyFromHost")), "unverified")
        self.assertEqual(status(event("", "Conv")), "unverified")
        self.assertEqual(status({"cat": "Session", "name": "foo_kernel_time"}), "unverified")


@unittest.skipUnless(np is not None, "Requires optional NumPy + Pillow")
class RecTensorTests(unittest.TestCase):
    def test_bgr_scale_pad(self):
        x = rec.preprocess(Image.new("RGB", (51, 24), (255, 0, 0)))
        self.assertEqual(x.shape, (1, 3, 48, 320))
        self.assertEqual(x.dtype, np.float32)
        np.testing.assert_allclose(x[0, :, 0, 101], [-1, -1, 1])
        self.assertFalse(x[:, :, :, 102:].any())

    def test_width_limit(self):
        image = Image.new("L", (501, 48), 40)
        self.assertEqual(rec.preprocess(image).shape[3], 501)
        with self.assertRaises(ValueError):
            rec.preprocess(image, static_width=320)
        with self.assertRaises(ValueError):
            rec.preprocess(image, max_width=500)

    def test_ctc_collapses_before_removing_blank(self):
        chars = ["", "人", "A", " "]
        x = np.eye(4, dtype=np.float32)[[1, 1, 0, 1, 3, 3, 2, 0]][None]
        self.assertEqual(rec.decode_ctc(x, chars), ("人人 A", 1.0))
        self.assertEqual(rec.decode_ctc(x[:, -1:], chars), ("", 0.0))
        self.assertEqual(rec.decode_ctc(x * 12, chars, logits=True)[0], "人人 A")
        for bad in [x * 3, x * np.nan, x[:, :, :3], x[0]]:
            with self.assertRaises(ValueError):
                rec.decode_ctc(bad, chars)


if __name__ == "__main__":
    unittest.main()
