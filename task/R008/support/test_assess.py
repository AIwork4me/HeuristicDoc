"""Exercise all five files with artificial counts. No images or real manifests."""
import json
from pathlib import Path
import tempfile
import unittest
import assess as a
from test_opportunity import view, GROUPS

class SealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data={}
        rows=view(*GROUPS)
        offset=0
        for g,(n,_) in GROUPS.items():
            group=rows[offset:offset+n]
            for j,p in enumerate(group,offset):
                p["part"]="first" if j<138 else "cont"
                target=(8+(j<20)) if j<138 else (19+(j<844))
                p["crops"].extend(dict(slot=str(i),code="OTHER",clean=False) for i in range(1,target))
            offset+=n
            cls.data[g]=b"".join(json.dumps(p).encode()+b"\n" for p in group)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=r=Path(tmp.name)
        for g,b in self.data.items():
            (r/(g+".jsonl")).write_bytes(b)
        self.d=r/"d.json"
        self.meta=dict(schema="r008.1",adapter_sha="b"*64,evidence_sha="c"*64,
                       files={g:a.sha(b) for g,b in self.data.items()},
                       checks=dict(reconciled=True,screen_verified=True,controls_passed=True))
        self.save()

    def save(self):
        b=a.encode(self.meta)
        (self.root/"inputs.json").write_bytes(b)
        self.key=a.sha(b)

    def lock(self):
        data=a.encode(a.compute(self.root,self.key))
        self.d.write_bytes(data)
        return a.sha(data)

    def test_positive(self):
        out=a.compute(self.root,self.key,self.d,self.lock())
        self.assertEqual(out["decision"],"PROPOSE_PILOT")
        self.assertEqual(out["views"]["ALL"]["crops"],30577)
        self.assertNotIn('"slot":',a.encode(out).decode())
    def test_no_leak_before_lock(self):
        (self.root/"H.jsonl").unlink()
        key=self.lock()
        with self.assertRaises(ValueError):
            a.compute(self.root,self.key,self.d,key)
    def test_tamper(self):
        self.lock()
        self.d.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            a.compute(self.root,self.key,self.d,a.sha(b"{}"))
    def test_manifest_mismatch(self):
        with self.assertRaises(ValueError):
            a.compute(self.root,"0"*64)
    def test_reject_bool_as_text(self):
        self.meta["checks"]["controls_passed"]="true"
        self.save()
        with self.assertRaises(ValueError):
            self.lock()
    def test_failed_control(self):
        self.meta["checks"]["controls_passed"]=False
        self.save()
        out=a.compute(self.root,self.key,self.d,self.lock())
        self.assertEqual(out["decision"],"NO_PICK")
    def test_duplicate_key(self):
        with self.assertRaises(ValueError):
            a.decode(b'{"a":1,"a":1}')
    def test_split_corruption(self):
        (self.root/"Z.jsonl").write_bytes(b"")
        with self.assertRaises(ValueError):
            self.lock()

if __name__=="__main__":
    unittest.main()
