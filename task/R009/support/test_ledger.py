import unittest, tempfile, sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import ledger as l
A,B,C,D=(x*64 for x in "abcd")
class LedgerTest(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.p=Path(td.name)/"账 9.sqlite"
        l.initialize(self.p,A,"PILOT")
    def add(self,s=B,n=1,k="probe"):
        l.reserve(self.p,A,[(k,s,n)],C)
    def test_gate(self):
        with self.assertRaises(ValueError):l.initialize(self.p.with_suffix(".old"),A,"HOLD")
        with self.assertRaises(FileExistsError):l.initialize(self.p,A,"PILOT")
        with self.assertRaises(ValueError):l.reserve(self.p,D,[("probe",B,1)],C)
    def test_crash(self):
        self.add()
        with self.assertRaises(sqlite3.IntegrityError):self.add()
        self.assertEqual(l.snapshot(self.p,A),[("probe","inflight",1,1)])
    def test_closed(self):
        self.add(n=256)
        for r in (D,):
            with self.assertRaises(ValueError):l.finish(self.p,A,"probe",B,r,"ok",D)
        l.finish(self.p,A,"probe",B,C,"error",D)
        with self.assertRaises(ValueError):l.finish(self.p,A,"probe",B,C,"ok",D)
        with self.assertRaises(ValueError):self.add(D)
    def test_bad(self):
        for k,n in (("bogus",1),("probe",0),("probe",True),("probe",-1),("teacher_RM",2)):
            with self.assertRaises(ValueError):self.add(n=n,k=k)
    def test_atomic(self):
        with self.assertRaises(ValueError):l.reserve(self.p,A,[("probe",B,5),("probe",D,252)],C)
        self.assertEqual(l.snapshot(self.p,A),[])
    def test_missing(self):
        self.p.unlink()
        with self.assertRaises(ValueError):self.add()
        self.assertFalse(self.p.exists())
    def test_race(self):
        self.add(n=255)
        def attempt(s):
            try:self.add(s);return True
            except ValueError:return False
        with ThreadPoolExecutor(2) as pool:self.assertEqual(sum(pool.map(attempt,[C,D])),1)
        self.assertEqual(l.snapshot(self.p,A),[("probe","inflight",2,256)])
if __name__=="__main__":unittest.main()
