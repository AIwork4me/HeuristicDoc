"""Exercise real file hashes for a synthetic full-size cohort. No evaluation or inference."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import baseline_gate as b
from repair_contract import sha,ACTIONS,HISTORICAL
from omni_plan import encode,GT,REV,N

def put(p,x):
    raw=encode(x)
    p.write_bytes(raw)
    return sha(raw)
def h(s):
    return sha(str(s).encode())

class Gate(unittest.TestCase):
    def prepare(self,n):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        base=Path(t.name)
        root=base/"capture"
        root.mkdir()
        a=SimpleNamespace(root=root,manifest=base/"manifest",trial=base/"trial",
              trial_plan=base/"trial_plan",lockfile=base/"lock",card=base/"card",empty_lock=None,empty_proof=None)
        config=dict(config_sha256=h("config"),model_sha256=h("model"))
        plan,index,files,focus=[],{},{},{}
        hd=list(HISTORICAL.elements())
        for i in range(n):
            name="demo_"+str(i)+".png"
            uid=h("page\0"+name)
            folder=root/uid
            folder.mkdir()
            ref=dict(name=name,uid=uid,image_sha256=h(i),split="X" if i<5 else "H")
            plan.append(ref)
            if i<5:
                focus[uid]=dict(issue=hd[i],image_sha256=ref["image_sha256"])
            raw=("fixture "+str(i)).encode()
            (folder/"P0.md").write_bytes(raw)
            (folder/"P0R.md").write_bytes(raw)
            files[Path(name).stem+".md"]=sha(raw)
            p=dict(terminal="ok",boxes=1,regions=dict(r="ok"),responses=dict(r=h("reply")),md_sha256=sha(raw))
            resolved=dict(r=dict(method="reuse",run_id=h("full"),response_sha256=h("reply")))
            row=dict(**config,phase="full",run_id=h("full"),uid=uid,image_sha256=h(i),capture_sha256=h("cap"+str(i)),
                     origin="live_same_run",arm="P0R",primary=p,action=ACTIONS["OK"],terminal="ok",resolved=resolved,
                     md_sha256=sha(raw),attempts=1,errors=[],omitted_regions=[],all_regions_accounted=True)
            index[uid]=put(folder/"trace.json",row)
        a.seal=put(root/"index.json",index)
        trial=dict(**config,phase="five",run_id=h("trial"),pages=focus)
        doc=dict(**config,phase="five",scope="five_cases_only",checked=5,first_pass_ok=0,verified_empty=0,
                 recovered=5,plan_sha256=put(a.trial_plan,trial))
        lock=dict(**config,phase="full",run_id=h("full"),manifest_sha256=put(a.manifest,plan),
                  trial_sha256=put(a.trial,doc),gate_sha256=h("S0"))
        a.lock=put(a.lockfile,lock)
        scores=dict(page_count=n,six_metrics=dict.fromkeys(("text_edit","order_edit","teds","teds_s","cdm","overall"),0))
        inputs=dict(pages=n,gt_sha256=GT,dataset_revision=REV,empty=0,predictions_sha256=sha(encode(files)),fallback=0)
        card=dict(status="REVIEWED",arm="P0R",gate_sha256=h("S0"),inputs=inputs,results=scores)
        a.card_lock=put(a.card,card)
        return a,card,lock,plan
    def test_1651_synthetic(self):
        a,_,_,_=self.prepare(N)
        self.assertEqual(b.check(a)["unchanged_native"],1651)
    def test_reject_mix(self):
        with patch.object(b,"N",6):
            a,card,lock,plan=self.prepare(6)
            for changed in (dict(card,arm="V0"),dict(card,inputs=dict(card["inputs"],predictions_sha256=h("other"))),
                            dict(card,gate_sha256=h("other")),dict(card,inputs=dict(card["inputs"],pages=5))):
                a.card_lock=put(a.card,changed)
                with self.assertRaises(ValueError):
                    b.check(a)
            a.card_lock=put(a.card,card)
            for changed in (dict(lock,config_sha256=h("other")),dict(lock,run_id=h("trial"))):
                a.lock=put(a.lockfile,changed)
                with self.assertRaises(ValueError):
                    b.check(a)
            a.lock=put(a.lockfile,lock)
            (a.root/plan[-1]["uid"]/"P0.md").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                b.check(a)
if __name__=="__main__":
    unittest.main()
