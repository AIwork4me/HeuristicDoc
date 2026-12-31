"""Synthetic tests for the independent R006 glyph backend."""
import os
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scripts.r006 import glyph_backend as gb


FONT = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "msyh.ttc"


def _mask(text):
    im = Image.new("L", (160, 64), 255)
    font = ImageFont.truetype(str(FONT), 24)
    ImageDraw.Draw(im).text((8, 8), text, font=font, fill=0)
    return np.asarray(im) < 128


@unittest.skipUnless(FONT.is_file(), "Windows font unavailable")
class GlyphBackend(unittest.TestCase):
    def test_free_and_constrained_digit_decode(self):
        bank = gb.TemplateBank(fonts=["msyh.ttc", "arial.ttf"], sizes=[22, 26],
                               chars="0123456789")
        seg = gb.SegmentSet(_mask("123"))
        free = gb.free_decode(seg, bank)
        self.assertEqual(free["text"], "123")
        self.assertGreater(free["score"], 2.0)
        good = gb.constrained_decode(seg, "123", bank)
        bad = gb.constrained_decode(seg, "456", bank)
        self.assertIsNotNone(good)
        self.assertIsNotNone(bad)
        self.assertGreater(good["score"], bad["score"])
        self.assertIsNone(gb.constrained_decode(seg, "1234", bank))
        self.assertIsNone(gb.constrained_decode(seg, "12中", bank))

    def test_template_bank_metadata(self):
        bank = gb.TemplateBank(fonts=["msyh.ttc"], sizes=[22], chars="01")
        self.assertGreaterEqual(len(bank.font_records), 1)
        self.assertEqual(sorted(bank.by_char), ["0", "1"])
        self.assertIsNotNone(bank.best(bank.by_char["0"][0]))


if __name__ == "__main__":
    unittest.main()
