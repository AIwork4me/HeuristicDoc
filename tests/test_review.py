import unittest
from scripts import pack_review as pack
from scripts.round import safe_rec


class Review(unittest.TestCase):
    def test_whitelist(self):
        self.assertTrue(pack.allowed("reports/r002/REVIEW.md","r002"))
        for bad in ("runs/a.json","reports/r001/trial.json","reports/r002/crops.png",
                    "reports/r002/../dev.json","data/secret.md","scripts/key.pem"):
            self.assertFalse(pack.allowed(bad,"r002"))
        self.assertTrue(pack.SENSITIVE.search(b"C:\\Users\\sample\\local"))
        self.assertTrue(pack.SENSITIVE.search(b"/home/private/local"))
        self.assertTrue(pack.SENSITIVE.search(b"ghp_"+b"p"*28))

    def test_safe_summary(self):
        raw={"providers":{"dml":{"error":"local path"},"cpu":{"lines":["secret"],
             "target":"cpu","audit":{},"p50_run_ms":2,"p95_run_ms":3,"trace_sha256":"a"}}}
        result=str(safe_rec(raw))
        self.assertNotIn("secret",result)
        self.assertNotIn("local path",result)
