import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import gate as g
import paired as p

def enc(header, rows):
    return ("\n".join(",".join(x) for x in [header]+rows)+"\n").encode()
def fixture():
    rows=[]
    for tag,n,groups in [("X",64,4),("Adapt",47,34),("Z",382,220),("H",739,435),("L",419,240)]:
        for i in range(n):
            uid=g.fingerprint(f"{tag}_{i}".encode())
            source=g.fingerprint(f"{tag}:{i%groups}".encode())
            take=tag=="H" and i<40
            rows.append([uid,source,tag,str(int(take)),"1","1","0","100","35" if take else "100"])
    facts={k:True for k in g.FLAGS}
    facts.update({k:0 for k in g.NUM})
    facts.update(S_sources=120,S_positive=60,S_negative=60,S_correct=38,S_taken=40,D0_T_calls=1651,D0_H_calls=1611)
    return rows,facts
def feed(rows,facts):
    manifest=enc(p.KEY,[r[:3] for r in rows])
    content=enc(p.FIELDS,rows)
    facts=dict(facts,manifest_sha256=g.fingerprint(manifest), rows_sha256=g.fingerprint(content))
    return g.check(facts, manifest, content)
class GateTests(unittest.TestCase):
    def setUp(self):
        self.rows,self.f=fixture()
    def test_clean(self):
        a=feed(self.rows,self.f)
        self.assertTrue(a["arithmetic_pass"])
        self.assertEqual(a["HL_taken"]["sources_with_success"],40)
    def test_bad_status(self):
        for key,value in [("lineage_checked",False),("S_sources",119),("S_correct",37),("D0_technical_failures",1),("D0_H_calls",1651),("D0_unresolved_new_risk",1)]:
            self.assertFalse(feed(self.rows,dict(self.f,**{key:value}))["arithmetic_pass"])
    def test_types(self):
        for key,value in [("pr9_verified","true"),("S_taken",True),("S_critical",None),("extra",0)]:
            with self.assertRaises(ValueError):
                feed(self.rows,dict(self.f,**{key:value}))
    def test_harm(self):
        self.rows[500][5:7]=["0","1"]
        self.assertIn("all:critical",feed(self.rows,self.f)["failed"])
    def test_unknown(self):
        self.rows[500][4]="?"
        self.assertIn("HL:unknown",feed(self.rows,self.f)["failed"])
    def test_overhead(self):
        self.rows[1][-1]="3000"
        self.assertIn("paired net savings",feed(self.rows,self.f)["failed"])
    def test_escalating_scope(self):
        for row in self.rows:
            if row[3]=="1":row[3]="0"
        self.assertIn("HL sources",feed(self.rows,self.f)["failed"])
    def test_missing_time(self):
        self.rows[-1][-2:]=["",""]
        self.assertIn("paired net savings",feed(self.rows,self.f)["failed"])
    def test_tampered_manifest(self):
        with self.assertRaises(ValueError):
            feed(self.rows[1:],self.f)
    def test_bad_sources(self):
        for r in self.rows:
            if r[3]=="1":r[1]=self.rows[500][1]
        self.assertIn("HL sources",feed(self.rows,self.f)["failed"])
    def test_duplicate_key(self):
        with self.assertRaises(ValueError):
            g.strict_obj([("a",True),("a",False)])
if __name__=="__main__":
    unittest.main()
