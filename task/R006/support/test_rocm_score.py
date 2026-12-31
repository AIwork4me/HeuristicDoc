"""Entirely synthetic. Never invokes real Git repositories, scoring or inference."""
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest
import rocm_score as s

class Bridge(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.proto=dict(central="mock",upstream="mock")
        self.enterContext(patch.object(s,"environment",return_value=(self.proto,{},Path("test"),b"help")))
        self.mock=self.enterContext(patch.object(s.subprocess,"run",return_value=SimpleNamespace(returncode=0)))
    def sample(self,k):
        out=self.root/k
        args=SimpleNamespace(action="run",arm=k,platform="linux-rocm",out=out,gt=None,pred=None,stats=None,gate=None,lock=None)
        s.execute(args)
        cmd=self.mock.call_args.args[0]
        self.assertEqual(cmd[1],"score")
        self.assertIn("--cdm",cmd)
        self.assertTrue(set(cmd).isdisjoint({"run","infer","publish","all"}))
        return out
    def files(self,k):
        out=self.sample(k)
        good=k!="B"
        x=1 if good else .3
        m={"text_block":{"all":{"Edit_dist":{"ALL_page_avg":1-x}}},
           "reading_order":{"all":{"Edit_dist":{"ALL_page_avg":1-x}}},
           "table":{"page":{"TEDS":{"ALL":x},"TEDS_structure_only":{"ALL":x}}},
           "display_formula":{"page":{"CDM":{"ALL":x}}}}
        c=dict(sample_count=1,timeout_case_count=0,error_case_count=0,exception_case_count=0)
        stage=dict(page_match=dict(page_count=1,fallbacks=dict(quick_match_timeout=dict(count=0))),
                   metrics=dict(display_formula=dict(CDM=c),table=dict(TEDS=c)))
        p,q=out/"probe_metric_result.json",out/"probe_stage_execution.json"
        s.save(p,m)
        s.save(q,stage)
        keys=("fresh_outputs correct_checkout actual_gt_and_pred official_config real_cdm "
              "no_skips counts_reconciled logs_reviewed").split()
        s.save(out/"review.json",dict(reviewed_by="mock",checks=dict.fromkeys(keys,True),
            run_sha256=s.sha(s.read(out/"run.json")),artifacts=dict(metric_result=s.sha(s.read(p)),
                stage_execution=s.sha(s.read(q)))))
        return SimpleNamespace(run=out,review=out/"review.json",metric=p,stage=q,summary=None,out=out/"card.json")
    def test_mock_gate(self):
        cards=[]
        for k in s.CASES:
            args=self.files(k)
            s.proof(args)
            cards.append(args.out)
        dest=self.root/"gate.json"
        s.gate(SimpleNamespace(cards=cards,out=dest))
        self.assertEqual(s.load(dest)["status"],"PASS")
        with self.assertRaises(ValueError):
            s.gate(SimpleNamespace(cards=[cards[1],cards[1],cards[2]],out=self.root/"bad.json"))
    def test_drift(self):
        a=self.files("A1")
        a.metric.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            s.proof(a)
    def test_no_gpu_gate(self):
        with self.assertRaises(ValueError):
            self.sample("P0R")
        self.mock.assert_not_called()
    def test_run_failure(self):
        self.mock.return_value.returncode=2
        with self.assertRaises(ValueError):
            self.sample("B")
        self.assertEqual(s.load(self.root/"B/run.json")["exit_code"],2)
    def test_missing_extra_empty_and_stats(self):
        root=self.sample("A1")
        gt=root/"dataset/OmniDocBench.json"
        md=root/"fixture_A1"
        stats=root/"_run_stats.json"
        data=s.load(stats)
        data["limit_pages"]=None
        stats.write_bytes(s.encode(data))
        with patch.object(s,"N",1),patch.object(s,"GT",s.sha(s.read(gt))):
            def audit():
                return s.inspect_inputs(gt,md,stats,"P0R")
            self.assertEqual(audit()["empty"],0)
            (md/"s0.md").write_bytes(b"")
            self.assertEqual(audit()["empty"],1)
            (md/"s0.md").write_bytes(b" ")
            with self.assertRaises(ValueError):
                audit()
            (md/"s0.md").write_bytes(b"document")
            (md/"extra.md").write_bytes(b"1")
            with self.assertRaises(ValueError):
                audit()
            (md/"extra.md").unlink()
            data["stats"][0]["status"]="failed: error"
            stats.write_bytes(s.encode(data))
            with self.assertRaises(ValueError):
                audit()
            (md/"s0.md").unlink()
            with self.assertRaises(ValueError):
                audit()
if __name__=="__main__":
    unittest.main()
