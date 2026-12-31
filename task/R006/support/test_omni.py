"""No real labels or model calls. Tests run from this directory."""
import unittest, tempfile,json
from pathlib import Path
from unittest.mock import patch
import omni_plan as plan
from omni_plan import sha,split,report,encode
from omni_check import check

class Checks(unittest.TestCase):
    def setUp(self):
        self.pages=[dict(uid=sha(f"p{i}".encode()),image_sha256=sha(f"im{i}".encode()),
                         table_count=1,ignored=0,ignore_missing=0,html_present=1) for i in range(502)]
        self.group={x["uid"]:dict(group=sha(f"g{i}".encode()),status="clean") for i,x in enumerate(self.pages)}
        self.a,self.b=self.pages[:2]

    def test_cap_and_conservation(self):
        parts=report(split(self.pages,self.group))
        self.assertEqual(parts["splits"]["Adapt"]["groups"],40)
        self.assertEqual(sum(x["pages"] for x in parts["splits"].values()),502)
        self.assertEqual(split(self.pages,self.group),split(self.pages[::-1],self.group)[::-1])

    def test_group_exposure(self):
        self.group[self.a["uid"]]["group"]=self.group[self.b["uid"]]["group"]
        self.group[self.b["uid"]]["status"]="exposed"
        self.assertEqual([p["split"] for p in split(self.pages,self.group)[:2]],["X","X"])
        self.group[self.b["uid"]]["status"]="unknown"
        self.assertEqual([p["split"] for p in split(self.pages,self.group)[:2]],["X","X"])

    def test_overlap(self):
        self.a["image_sha256"]=self.b["image_sha256"]
        with self.assertRaises(ValueError):
            split(self.pages,self.group)

    def test_inventory_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            page_dir=root/"images"
            page_dir.mkdir()
            image=page_dir/"f.png"
            image.write_bytes(b"test")
            gt=root/"ann.json"
            b=root/"run.json"
            gt.write_bytes(encode([{"page_info":{"image_path":"images/f.png"},"layout_dets":[
                dict(category_type="table",html="<table/>",ignore=False),
                dict(category_type="table",ignore=True),dict(category_type="table_caption")]}]))
            b.write_bytes(encode({"protocol":{"images":[["f.png",sha(b"test")]]}}))
            with self.assertRaises(ValueError):
                plan.index(gt,page_dir,b)
            with patch.object(plan,"GT",sha(gt.read_bytes())), patch.object(plan,"N",1):
                out=plan.index(gt,page_dir,b)
                self.assertEqual((out[0]["table_count"],out[0]["ignored"]),(1,1))
                image.write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    plan.index(gt,page_dir,b)

    def test_replay(self):
        base=[dict(arm="P0R",uid=p["uid"],image_sha256=p["image_sha256"],attempts=1,
                   terminal="ok" if i==0 else "error",http=3,md_sha256=sha(b"answer") if i==0 else None,
                   evidence_sha256=sha(b"e"),config_sha256=sha(b"b"),non_table_sha256=sha(b"n"))
              for i,p in enumerate(self.pages[:2])]
        c=[dict(p,arm="V0",http=0,attempts=0,changed=False,partial_returns=0,errors=0) for p in base]
        totals=check(self.pages[:2],base,c,"V0")
        self.assertEqual(totals["failed_page_gt_tables"],1)
        for bad in (c[:1],c+[c[0]],[c[0],dict(c[1],md_sha256=sha(b"filler"))],
                    [dict(c[0],http=1),c[1]],[dict(c[0],evidence_sha256=sha(b"new")),c[1]],
                    [dict(c[0],non_table_sha256=sha(b"lost")),c[1]]):
            with self.assertRaises(ValueError):
                check(self.pages[:2],base,bad,"V0")

if __name__=="__main__":
    unittest.main()
