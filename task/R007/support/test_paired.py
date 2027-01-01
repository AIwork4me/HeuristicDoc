"""Self-contained synthetic checks. No external inputs."""
import hashlib
import unittest
from pathlib import Path
import importlib.util

spec = importlib.util.spec_from_file_location("paired", Path(__file__).with_name("paired.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def encode(fields, rows):
    return ("\r\n".join(",".join(x) for x in [fields, *rows])+"\r\n").encode("utf-8-sig")


class TestPaired(unittest.TestCase):
    def setUp(self):
        self.keys = [[f"{i:064x}", f"{i//2:064x}", "Z" if i < 4 else "H"] for i in range(p.N)]
        self.rows = [k + ["0","1","1","0","",""] for k in self.keys[:4]]

    def judge(self, stage="C", view="Z", digest=None):
        m = encode(p.KEY,self.keys)
        return p.evaluate(m, digest or hashlib.sha256(m).hexdigest(), encode(p.FIELDS,self.rows),
                          stage,view)

    def test_empty(self):
        a = self.judge()
        self.assertEqual(a["take_rate"],0)
        self.assertIsNone(a["taken"]["regression_rate"])
        self.assertEqual(a["independent_success_per_page"],0)
        self.rows=[]
        self.assertIsNone(self.judge(view="X")["take_rate"])

    def test_source_counts(self):
        for r in self.rows:
            r[3] = "1"
        a = self.judge()["taken"]
        self.assertEqual([a["pages"],a["sources_with_success"]],[4,2])
        self.assertAlmostEqual(a["zero_critical_source_u95"],1-.05**.5)
        self.assertNotIn(self.keys[0][0], str(a))

    def test_unknowns(self):
        self.rows[0][3:7] = ["1","1","?","?"]
        self.rows[1][3:7] = ["1","1","0","1"]
        self.rows[2][3:7] = ["1","0","1","0"]
        a = self.judge()["taken"]
        self.assertIsNone(a["regression_rate"])
        self.assertIsNone(a["zero_critical_source_u95"])
        self.assertEqual([a["rr_min"],a["rr_max"],a["gains"]],[.5,1,1])
        self.assertEqual(a["strict_success_rate"],1/3)

    def test_real_time(self):
        for r in self.rows:
            r[7:]=["20","15"]
        a = self.judge("D")["live_layout"]
        self.assertAlmostEqual(a["speedup"],4/3)
        self.assertEqual(a["net_saved_ms"],20)
        self.assertRaises(ValueError,self.judge)
        self.rows[2][7:]=["",""]
        self.assertIsNone(self.judge("D")["live_layout"]["speedup"])
        for x in ["nan","inf","0","-1","","x"]:
            self.rows[0][7:]=[x,"2"]
            self.assertRaises(ValueError,self.judge,"D")

    def test_mapping(self):
        self.assertRaises(ValueError,self.judge,digest="00")
        self.assertRaises(ValueError,self.judge,view="ALL")
        self.rows.reverse()
        self.assertRaises(ValueError,self.judge)
        self.rows.reverse()
        self.keys[1][2]="L"
        self.assertRaises(ValueError,self.judge)
        self.keys[1]=self.keys[0]
        self.assertRaises(ValueError,self.judge)

    def test_inconsistent(self):
        for cells in [["0","1","0","0"],["1","0","1","1"],["1","1","","0"],["?","1","1","0"]]:
            self.rows[0][3:7]=cells
            self.assertRaises(ValueError,self.judge)

    def test_hl_distinct_successful_sources(self):
        self.keys[6][2]=self.keys[7][2]="L"
        self.rows=[k + ["0","1","1","0","",""] for k in self.keys[4:]]
        for i in (0,1,2):
            self.rows[i][3]="1"
        self.rows[3][3:7]=["1","1","?","?"]
        a=self.judge(view="HL")
        self.assertEqual(a["all_pages"]["pages"],p.N-4)
        self.assertEqual(a["taken"]["sources_with_success"],2)
        self.assertEqual(a["taken"]["strict_success_pages"],3)
        self.assertEqual(a["taken"]["pages"],4)
        self.rows.pop(2)
        self.assertRaises(ValueError,self.judge,view="HL")

    def test_full(self):
        self.rows=[k + ["1","?","1","0","",""] for k in self.keys]
        a=self.judge(view="ALL")
        self.assertEqual(a["taken"]["pages"],1651)
        self.assertIsNone(a["taken"]["rr_min"])


if __name__=="__main__":
    unittest.main()
