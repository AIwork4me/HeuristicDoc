from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from scripts.r002_smoke import generate


class SmokeTests(unittest.TestCase):
    def test_six_distinct_unlabelled_pages_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "r002"
            generate(out)
            paths = {f"{split}/0{i}.png" for split in ("warmup", "smoke") for i in range(1, 4)}
            self.assertEqual({p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}, paths)
            pixels = set()
            for path in paths:
                with Image.open(out / path) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertEqual(image.convert("L").getextrema(), (0, 255))
                    pixels.add(image.tobytes())
            self.assertEqual(len(pixels), 6)
            sentinel = out / "warmup/01.png"
            sentinel.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                generate(out)
            self.assertEqual(sentinel.read_bytes(), b"keep")
