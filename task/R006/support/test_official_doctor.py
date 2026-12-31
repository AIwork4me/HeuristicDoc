"""Offline tests. No real evaluator results or live daemon."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
import tempfile
import json
import os
from pathlib import Path
from unittest.mock import patch
import official_doctor as d

class Tests(unittest.TestCase):
    def test_input(self):
        gt,md=d.fixture()
        self.assertEqual(md["A1"],md["A2"])
        self.assertNotEqual(md["A1"],md["B"])
        self.assertEqual(len(gt[0]["layout_dets"]),5)
        self.assertIn(b"\\frac",md["A1"])
        self.assertIn(b"<table>",md["A1"])
        self.assertIn("none",d.FLAGS)
        self.assertIn("--pull=never",d.FLAGS)

    def test_local_only(self):
        with patch.dict(os.environ,{"DOCKER_HOST":"tcp://remote.invalid"}):
            with self.assertRaises(ValueError):
                d.endpoint()
        with patch.dict(os.environ,{"DOCKER_HOST":""}),patch.object(d,"cli",return_value="ssh://remote.invalid"):
            with self.assertRaises(ValueError):
                d.endpoint()
        with patch.dict(os.environ,{"DOCKER_HOST":""}),patch.object(d,"cli",side_effect=["unix:///var/run/docker.sock","windows"]):
            with self.assertRaises(ValueError):
                d.endpoint()

    def test_no_digest(self):
        class O:
            IMAGE="local.invalid/image"
        with patch.object(d,"cli",return_value="[]"):
            with self.assertRaises(ValueError):
                d.image_id(O,None,False,Path("."))

    def test_negative_and_repeat(self):
        a=dict(text_edit=0,order_edit=0,cdm=100,teds=100,teds_s=100,overall=100)
        b=dict(text_edit=.1,order_edit=.5,cdm=8,teds=50,teds_s=60,overall=49)
        d.compare(dict(A1=a,A2=a,B=b))
        for k in a:
            with self.assertRaises(ValueError):
                d.compare(dict(A1=a,A2=dict(a,**{k:1}),B=b))
            with self.assertRaises(ValueError):
                d.compare(dict(A1=a,A2=a,B=dict(b,**{k:a[k]})))

    @unittest.skipUnless(Path("scripts/omni_eval.py").is_file(),"run at project root for integration tests")
    def test_receipts_with_mocked_docker(self):
        omni,score=d.load_project()
        img=omni.IMAGE+"@sha256:"+"8"*64
        def execute(command,log):
            log.write_bytes(b"mock log")
            if log.name=="evaluation.log":
                a=log.parent.name!="B"
                data=dict(text_edit=0 if a else .5,order_edit=0 if a else .3,cdm=1 if a else .1,
                          teds=1 if a else .2,teds_s=1 if a else .3)
                (log.parent/"result/raw.json").write_bytes(omni.encode(data))
        with redirect_stdout(StringIO()), tempfile.TemporaryDirectory() as f, patch.object(d,"cli",return_value="mock"), \
             patch.object(d,"endpoint",return_value="unix:///mock"), patch.object(d,"image_id",return_value=img), \
             patch.object(omni,"execute",side_effect=execute):
            work=Path(f)
            root=work/"case"
            d.run(omni,root,None,False)
            spec=dict(reviewed_by="mock",checks={k:True for k in d.CHECKS},
                     s0_sha256=omni.sha((root/"s0.json").read_bytes()),
                     sources={k:dict(file="result/raw.json",pointer="/"+k,
                        unit="distance" if k.endswith("edit") else "fraction") for k in d.KEYS})
            mapping=work/"map.json"
            gate=work/"gate.json"
            mapping.write_bytes(omni.encode(dict(spec,checks={})))
            with self.assertRaises(ValueError):
                d.verify(omni,score,root,mapping,gate)
            mapping.write_bytes(omni.encode(spec))
            d.verify(omni,score,root,mapping,gate)
            self.assertEqual(json.loads(gate.read_bytes())["status"],"PASS")
            (root/"verify.log").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                d.verify(omni,score,root,mapping,work/"bad.json")
            self.assertFalse((work/"bad.json").exists())

if __name__=="__main__":
    unittest.main()
