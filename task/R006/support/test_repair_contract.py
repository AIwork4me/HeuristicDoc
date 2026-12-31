"""Synthetic fixtures only. No original images, OCR, or server."""
from copy import deepcopy
import json
import tempfile
import unittest
from pathlib import Path

import repair_contract as rc


def h(v):
    return rc.sha(str(v).encode())


def write(p, data):
    raw = json.dumps(data).encode()
    p.write_bytes(raw)
    return rc.sha(raw)


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = dict(phase="five", run_id=h("run"), config_sha256=h("config"),
                         model_sha256=h("model"), pages={})
        self.rows = {}
        cases = [
            ("NO_BOX", 0, {}),
            ("EMPTY_RESPONSE", 1, {"a": "empty_text"}),
            ("IGNORED_ONLY", 1, {"b": "ignored_header"}),
            ("PEG_500", 16, dict({"r0": "ok", "r1": "peg500", "r2": "aborted"},
                                 **{"r"+str(i): "skipped" for i in range(3, 15)})),
            ("PEG_500", 86, dict({str(i): "ok" for i in range(21)}, last="peg500"))]
        for i, (issue, boxes, regions) in enumerate(cases):
            uid = h(i)
            folder = self.root / uid
            folder.mkdir()
            path = folder / "P0R.md"
            path.write_bytes(("synthetic result "+str(i)).encode())
            self.plan["pages"][uid] = dict(image_sha256=h("img"+uid), issue=issue)
            orig = {r:h(r) for r,s in regions.items() if s in {"empty_text","ignored_header","ok"}}
            primary = dict(boxes=boxes,terminal="error" if issue=="PEG_500" else "blank",
                           regions=regions,responses=orig,md_sha256=None)
            methods = {"ok":"reuse","ignored_header":"reuse","empty_text":"expand_crop_once",
                       "aborted":"resume","skipped":"resume","peg500":"compat","none":"full_page_ocr"}
            after = {r:dict(method=methods[s], response_sha256=orig[r] if methods[s]=="reuse" else h("new"+r),
                            run_id=h("run"), nonempty=True) for r,s in (regions or {"@full":"none"}).items()}
            self.rows[uid] = dict({k:self.plan[k] for k in rc.BINDINGS},uid=uid,image_sha256=h("img"+uid),
                arm="P0R",origin="live_same_run",capture_sha256=h("trace"+uid),action=rc.ACTIONS[issue],
                primary=primary,terminal="ok",resolved=after,md_sha256=rc.sha(path.read_bytes()))

    def seal(self):
        return write(self.root/"index.json",
                     {uid:write(self.root/uid/"trace.json",r) for uid,r in self.rows.items()})

    def natural(self, i):
        uid=h(i)
        row=self.rows[uid]
        row.update(terminal="natural_empty",md_sha256=rc.sha(b""),errors=[],omitted_regions=[],
                   all_regions_accounted=True)
        folder=self.root/uid
        (folder/"P0R.md").write_bytes(b"")
        response=write(folder/"recovery.response",dict(choices=[dict(message={"content":""},finish_reason="stop")]))
        for region in row["resolved"].values():
            region.update(nonempty=False,request_completed=True,http_status=200,
                          text_sha256=rc.sha(b""),response_sha256=response)
        return row

    def make_proof(self, seal, meta=None, verdict=None):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        proof=Path(tmp.name)/"proof.json"
        docs={}
        for uid,row in self.rows.items():
            if row["terminal"]=="natural_empty":
                item=dict(uid=uid,trace_sha256=rc.sha((self.root/uid/"trace.json").read_bytes()),
                          image_sha256=row["image_sha256"],capture_sha256=row["capture_sha256"],
                          all_categories_checked=True,ambiguous=False,
                          evaluable_counts={k:0 for k in rc.COMPONENTS})
                docs[uid]=write(proof.parent/(uid+".judge.json"),item | (verdict or {}))
        record=dict(scope="postseal_no_evaluable_content",gt_sha256=rc.GT,index_sha256=seal,
                    judge="synthetic isolated judge",sealed_utc="2026-12-31T01:00:00Z",
                    judged_utc="2026-12-31T01:10:00Z",pages=docs)
        return proof,write(proof,record | (meta or {}))

    def test_verified_empty_requires_independent_postseal_judge(self):
        self.natural(0)
        self.natural(1)
        seal=self.seal()
        with self.assertRaises(ValueError):
            rc.check(self.plan,self.root,seal)
        proof,lock=self.make_proof(seal)
        summary=rc.check(self.plan,self.root,seal,proof,lock)
        self.assertEqual((summary["verified_empty"],summary["recovered"]),(2,3))
        (proof.parent/(h(0)+".judge.json")).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            rc.check(self.plan,self.root,seal,proof,lock)

    def test_no_hiding_nonempty_gt_or_stale_judgment(self):
        self.natural(0)
        seal=self.seal()
        for meta,verdict in [
            ({"gt_sha256":h("other")},{}),({"index_sha256":h("other")},{}),
            ({"judged_utc":"2026-12-31T00:00:00Z"},{}),({"pages":{}},{}),
            ({},{"capture_sha256":h("another")}),({},{"trace_sha256":h("another")}),
            ({},{"ambiguous":True}),({},{"all_categories_checked":False}),
            ({},{"evaluable_counts":{}}),
            ({},{"evaluable_counts":{k:int(k=="table") for k in rc.COMPONENTS}})]:
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,seal,*self.make_proof(seal,meta,verdict))

    def test_no_empty_for_peg_or_ignored_header(self):
        original=deepcopy(self.rows)
        for i in (4,3,2):
            self.rows=deepcopy(original)
            self.natural(i)
            seal=self.seal()
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,seal,*self.make_proof(seal))
            (self.root/h(i)/"P0R.md").write_bytes(("synthetic result "+str(i)).encode())

    def test_no_empty_for_timeout_dropped_region_or_nonempty_response(self):
        row=self.natural(1)
        original=deepcopy(row)
        for change in (lambda r:r.update(omitted_regions=["unexpected"]),
                       lambda r:r.update(errors=["timeout"]),
                       lambda r:r["resolved"]["a"].update(request_completed=False),
                       lambda r:r["resolved"]["a"].update(http_status=500),
                       lambda r:r["resolved"].clear()):
            self.rows[h(1)]=deepcopy(original)
            change(self.rows[h(1)])
            seal=self.seal()
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,seal,*self.make_proof(seal))
        self.rows[h(1)]=original
        for content,finish in (("visible","stop"),("","length")):
            d=write(self.root/h(1)/"recovery.response",dict(choices=[dict(message={"content":content},finish_reason=finish)]))
            original["resolved"]["a"]["response_sha256"]=d
            seal=self.seal()
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,seal,*self.make_proof(seal))

    def test_natural_empty_forbids_whitespace_or_bom(self):
        row=self.natural(0)
        for data in (b" ",b"\xef\xbb\xbf",b"placeholder"):
            (self.root/h(0)/"P0R.md").write_bytes(data)
            row["md_sha256"]=rc.sha(data)
            seal=self.seal()
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,seal,*self.make_proof(seal))

    def test_five(self):
        summary = rc.check(self.plan, self.root, self.seal())
        self.assertEqual(summary["observed"], rc.HISTORICAL)
        self.assertEqual(summary["recovered"],5)

    def test_unknown(self):
        for state in ("http500","timeout","empty_text","skipped"):
            self.assertEqual(rc.route(dict(terminal="error",boxes=2,regions={"a":state})),"UNKNOWN")
        self.assertEqual(rc.route(dict(terminal="blank",boxes=1,regions={})),"UNKNOWN")

    def test_complete_peg_and_same_run(self):
        original = deepcopy(self.rows)
        for change in (lambda r:r["resolved"].pop("r2"),lambda r:r["resolved"].pop("r6"),
                       lambda r:r["resolved"]["r0"].update(response_sha256=h("replacement")),
                       lambda r:r["resolved"]["r1"].update(run_id=h("previous")),
                       lambda r:r["resolved"]["r1"].update(nonempty=False),
                       lambda r:r.update(model_sha256=h("changed")),
                       lambda r:r.update(config_sha256=h("changed")),
                       lambda r:r.update(origin="historical"),lambda r:r.update(action="guess")):
            self.rows = deepcopy(original)
            change(self.rows[h(3)])
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,self.seal())

    def test_unchanged_success(self):
        r=self.rows[h(2)]
        r["action"]="identity"
        p=r["primary"]
        p.update(terminal="ok",regions={"b":"ok"},md_sha256=r["md_sha256"])
        folder=self.root/h(2)
        (folder/"P0.md").write_bytes((folder/"P0R.md").read_bytes())
        self.assertEqual(rc.check(self.plan,self.root,self.seal())["first_pass_ok"],1)
        (folder/"P0R.md").write_bytes(b"edited")
        r["md_sha256"]=rc.sha(b"edited")
        with self.assertRaises(ValueError):
            rc.check(self.plan,self.root,self.seal())

    def test_empty_invalid_or_edited_file(self):
        for data in (b"", b"\xef\xbb\xbf \n",b"\xff",b"a\x00b",b"unsealed"):
            (self.root/h(1)/"P0R.md").write_bytes(data)
            if data != b"unsealed":
                self.rows[h(1)]["md_sha256"]=rc.sha(data)
            with self.assertRaises(ValueError):
                rc.check(self.plan,self.root,self.seal())

    def test_scope_and_old_receipt(self):
        old=self.seal()
        self.rows[h(1)]["capture_sha256"]=h("different")
        self.seal()
        with self.assertRaises(ValueError):
            rc.check(self.plan,self.root,old)
        self.plan["pages"][h(1)]["issue"]="NO_BOX"
        with self.assertRaises(ValueError):
            rc.check(self.plan,self.root,self.seal())
        self.plan["pages"].pop(h(2))
        with self.assertRaises(ValueError):
            rc.check(self.plan,self.root,self.seal())


if __name__=="__main__":
    unittest.main()
