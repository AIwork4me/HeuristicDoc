from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from scripts import fetch_rec as f


class FetchCheck(unittest.TestCase):
    def test_pin(self):
        with TemporaryDirectory() as temp, patch.object(f, "download", return_value=b"bad"):
            with self.assertRaises(ValueError):
                f.fetch(Path(temp)/"missing")
            self.assertFalse((Path(temp)/"missing").exists())

    def test_chars(self):
        c = "Global:\n  model_name: PP-OCRv5_mobile_rec\nPostProcess:\n  name: CTCLabelDecode\n  character_dict:\n"
        c += "".join("  - "+x+"\n" for x in "　"+"一乙二十"+"0"*18378)
        chars=f.dictionary(c.encode()).decode()
        self.assertTrue(chars.startswith("　\n一\n乙\n二\n十\n0\n"))
        with self.assertRaises(ValueError):
            f.dictionary(c.replace("一","三").encode())
