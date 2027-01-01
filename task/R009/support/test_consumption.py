import unittest
from consumption import check
class Case(unittest.TestCase):
    def setUp(self):
        self.r=dict(slot="a",c5=True,paired=True,sent_before_accept=False,action="accept",
                    producer="RM",consumed=True,baseline_ok=True,small_inputs=2,truth=True)
        self.t=[dict(slot="a",call="t1")]
        self.m=[dict(slot="a",call="rm1")]
    def runit(self,row=None,t=None,m=None):
        t=self.t if t is None else t
        m=[] if m is None else m
        return check([self.r if row is None else row],t_send=t,t_backend=t,rm_send=m,rm_backend=m)
    def test_direct(self):
        q=self.runit()
        self.assertEqual((q["direct"],q["verified_correct"],q["other_net"]),(1,1,0))
    def test_missing_truth(self):
        q=self.runit(dict(self.r,truth=None))
        self.assertEqual((q["direct"],q["verified_correct"],q["unknown_reference"]),(1,0,1))
    def test_wrong_text(self):
        self.assertEqual(self.runit(dict(self.r,truth=False))["verified_incorrect"],1)
    def test_not_consumed(self):
        for k in ("consumed","paired","baseline_ok"):
            self.assertEqual(self.runit(dict(self.r,**{k:False}))["direct"],0)
    def test_shadow(self):
        with self.assertRaises(ValueError):self.runit(m=self.m)
        with self.assertRaises(ValueError):self.runit(dict(self.r,sent_before_accept=True))
    def test_hidden(self):
        with self.assertRaises(ValueError):
            check([self.r],t_send=self.t,t_backend=self.t,rm_send=[],rm_backend=self.m)
    def test_retry(self):
        q=self.runit(t=self.t+[dict(slot="a",call="t2")])
        self.assertEqual((q["direct"],q["other_net"]),(0,2))
    def test_no_send(self):
        self.assertEqual(self.runit(t=[])["direct"],0)
    def test_invalid(self):
        for r in (dict(self.r,c5=False),dict(self.r,small_inputs=0),dict(self.r,producer="T")):
            with self.assertRaises(ValueError):self.runit(r)
        with self.assertRaises(ValueError):self.runit(t=self.t*2)
    def test_fallback(self):
        row=dict(self.r,action="fallback",producer="T",truth=None)
        with self.assertRaises(ValueError):self.runit(row)
        q=self.runit(row,m=self.m)
        self.assertEqual((q["direct"],q["net_calls"]),(0,0))
if __name__=="__main__":unittest.main()
