"""These numbers are artificial fixtures, not crop data or model runs."""
import copy
import random
import unittest
from opportunity import (NS, GROUPS, credit, union_ns, check_inventory,
                         summarize, select_discovery, evaluate_holdout)
from screen import classify
from resample import paired

def stripe(n=1,w=60,h=40):
    return dict(label="body",w=w,h=h,scheduled=True,
                pixels=bytes(20 if (y//9<n and 2<=y%9<=5 and 3<x<w-4 and x%4!=0)
                             else 250 for y in range(h) for x in range(w)))

def page(i=0, group="Z", source=None, code="C1", ms=40):
    return dict(page=str(i),source=str(i if source is None else source),group=group,
                part="first",scan_ns=NS,wall_ns=(ms+2)*NS,clock_ok=True,quantum_ns=0,
                crops=[dict(slot="k",code=code,clean=True)],
                windows=[dict(attempt="e",slot="k",start_ns=NS,end_ns=(ms+1)*NS)])

def view(*groups):
    rows=[]
    for g in groups:
        size,n=GROUPS[g]
        for i in range(size):
            rows.append(page(g+str(i),g,g+"-"+str(i%n)))
    return rows

def lock(rows):
    check_inventory(rows,"DISC")
    return select_discovery(summarize(rows),reconciled=True,screen_verified=True)

class ScreenTests(unittest.TestCase):
    def test_all_candidates(self):
        for c,changes in [("C1",{}),("C2",{"w":340}),("C3",{"label":"caption"}),
                          ("C4",{"label":"folio"}),("C5",{"n":3}),("C6",{"label":"display_math"})]:
            kwargs=stripe(**{k:v for k,v in changes.items() if k!="label"})
            if "label" in changes:
                kwargs["label"]=changes["label"]
            self.assertEqual(classify(**kwargs).code,c)
    def test_bad_pixels_are_unknown(self):
        for value in [None,b"",bytes(5)]:
            self.assertEqual(classify(**dict(stripe(),pixels=value)).code,"UNKNOWN")
    def test_opaque_and_unknown(self):
        for value,expected in [(False,"OTHER"),(None,"UNKNOWN")]:
            self.assertEqual(classify(**dict(stripe(),scheduled=value)).code,expected)
        self.assertEqual(classify(**stripe(n=0)).code,"OTHER")
    def test_no_side_inputs(self):
        for key in ("filename","teacher","gt","tokens","confidence","request_id","duration_ns"):
            with self.assertRaises(TypeError):
                classify(**stripe(),**{key:1})
    def test_unchanged_geometry(self):
        self.assertEqual(classify(**stripe(w=320)).code,"C1")
        self.assertEqual(classify(**stripe(w=321)).code,"C2")

class CostTests(unittest.TestCase):
    def test_unrelated_page_clock(self):
        q=page()
        q["windows"].append(dict(attempt="z",slot=None,start_ns=10000*NS,end_ns=10001*NS))
        with self.assertRaises(ValueError):
            summarize([q])
        q["clock_ok"]=False
        row=summarize([q])["rows"][0]
        self.assertEqual((row["hits"],row["timed"],row["W_ms"]),(1,0,None))
    def test_all_scenarios_delete_own_largest_source(self):
        r=summarize([page(1,ms=60),page(2,ms=40)])["rows"][0]
        self.assertEqual(len(r["robust_scenarios_ms"]),9)
        self.assertEqual(r["robust_scenarios_ms"]["p75_c10"],19)
        self.assertEqual(r["robust_scenarios_ms"]["p50_c25"],-6)
        self.assertEqual(r["robust_scenarios_ms"]["p100_c5"],34)
        self.assertEqual(r["ideal_break_even_ms"],49)
        self.assertEqual(r["max_screen_per_crop_ms"],27.5)
    def test_intervals(self):
        spans=[("a",0,10),("b",5,15),("c",15,20)]
        self.assertEqual(credit(spans),({"a":5,"b":5,"c":5},20))
        self.assertEqual(credit(spans,1),({"a":3,"b":3,"c":3},20))
    def test_identical_and_zero(self):
        self.assertEqual(credit([("a",1,3),("b",1,3),("c",3,3)])[0],dict(a=0,b=0,c=0))
        self.assertEqual(credit([]),({},0))
    def test_properties(self):
        rng=random.Random(8)
        for _ in range(80):
            ws=[(str(i),rng.randrange(10),rng.randrange(10,21)) for i in range(12)]
            g,u=credit(ws)
            comp,_=credit(ws[::-1],2)
            self.assertEqual((g,u),credit(ws[::-1]))
            self.assertTrue(all(0<=comp[k]<=g[k] for k in g))
            self.assertEqual(u,len({i for _,a,b in ws for i in range(a,b)}))
            for name,a,b in ws:
                self.assertEqual(g[name],sum(all(n==name or not (x<=i<y) for n,x,y in ws)
                                             for i in range(a,b)))
    def test_corrupt_window(self):
        for spans in [[("x",2,1)],[("x",1,2),("x",2,5)],[("k",False,5)]]:
            with self.assertRaises(ValueError):
                credit(spans)
    def test_unowned_overlap(self):
        p=page()
        p["windows"].append(dict(slot=None,attempt="x",start_ns=10*NS,end_ns=20*NS))
        r=summarize([p])["rows"][0]
        self.assertEqual((r["W_ms"],r["net_ms"],r["robust_ms"]),(30,11.5,0))
    def test_retry_not_counted_clean(self):
        p=page()
        p["windows"].append(dict(p["windows"][0],attempt="retry"))
        with self.assertRaises(ValueError):
            summarize([p])
        p["crops"][0]["clean"]=False
        r=summarize([p])["rows"][0]
        self.assertIsNone(r["W_ms"])
        self.assertEqual((r["hits"],r["clean"]),(1,0))
    def test_no_clock(self):
        q=dict(page(),clock_ok=False,quantum_ns=None)
        self.assertIsNone(summarize([q])["rows"][0]["net_ms"])
        self.assertIsNone(summarize([dict(page(),scan_ns=None)])["rows"][0]["net_ms"])
    def test_screen_paid_on_rejection(self):
        rs=summarize([page(1),page(2,code="OTHER")])
        self.assertEqual(rs["rows"][0]["net_ms"],18)
        self.assertEqual(rs["rows"][0]["break_even_ms"],28)
    def test_conflicts(self):
        for rows in [[page(),page()],[page(),page(1,group="L",source=0)],
                     [dict(page(),wall_ns=NS)],[dict(page(),answer="x")]]:
            with self.assertRaises(ValueError):
                summarize(rows)
    def test_no_double_slot(self):
        p=page()
        p["crops"]*=2
        with self.assertRaises(ValueError):
            summarize([p])
    def test_missing_eligibility(self):
        p=page()
        p["windows"][0]["slot"]="wrong"
        with self.assertRaises(ValueError):
            summarize([p])
    def test_counts(self):
        rows=view(*GROUPS)
        for i,p in enumerate(rows):
            p["part"]="first" if i<138 else "cont"
            count=8 if i<138 else 19
            if i==0:
                count+=20
            if i==138:
                count+=706
            p["crops"].extend(dict(slot=str(j),code="OTHER",clean=False) for j in range(1,count))
        self.assertEqual(check_inventory(rows,"ALL"),dict(pages=1651,sources=933,crops=30577))
        rows[0]["crops"].pop()
        with self.assertRaises(ValueError):
            check_inventory(rows,"ALL")

class DecisionTests(unittest.TestCase):
    def test_paired_source_and_stratum(self):
        d=[page(1,source="a"),page(2,source="a",code="C2",ms=20),
           page(3,source="b",group="H",code="OTHER")]
        x=paired(d,["C1","C2"],30)
        self.assertEqual(x["estimates"]["C1"]["interval_ms"],[17,17])
        self.assertEqual(x["difference"],dict(valid=30,invalid=0,interval_ms=[15,15]))
        self.assertEqual(x,paired(d[::-1],["C1","C2"],30))
    def test_unobserved_pair(self):
        x=paired([page(1)],["C1","C2"],20)
        self.assertEqual(x["difference"],dict(valid=0,invalid=20,interval_ms=None))
        self.assertIsNone(paired([page(1)],[]))
        self.assertIsNone(paired([page(1)],["C1"],20)["difference"])
        self.assertEqual(paired([dict(page(),scan_ns=None)],["C1"],10)["estimates"]["C1"]["invalid"],10)
    def test_random_seed_and_missing_source(self):
        d=[page(1),page(2,code="C2")]
        x=paired(d,["C1","C2"],100)
        self.assertTrue(0 < x["difference"]["valid"] < 100)
        self.assertEqual(x,paired(d[::-1],["C1","C2"],100))
        with self.assertRaises(ValueError):
            paired([d[0],d[0]],["C1"],10)
    def test_no_cherry_picking(self):
        d=view("Z","Adapt")
        self.assertEqual(lock(d)["pick"],"C1")
        h=view("H","L")
        for p in h:
            p["crops"][0]["code"]="C2"
        self.assertEqual(evaluate_holdout(lock(d),summarize(h),summarize(d+h),reconciled=True,
                         screen_verified=True,controls_passed=True),"HOLD")
    def test_unknown_does_not_earn(self):
        d=view("Z","Adapt")
        for p in d[:22]:
            p["crops"][0]["code"]="UNKNOWN"
        self.assertIsNone(lock(d)["pick"])
    def test_zero_robust_credit(self):
        d=view("Z","Adapt")
        for p in d:
            p["quantum_ns"]=20*NS
        self.assertEqual(lock(d)["status"],"NO_PICK")
    def test_false_gate(self):
        s=summarize(view("Z","Adapt"))
        self.assertIsNone(select_discovery(s,reconciled=False,screen_verified=True)["pick"])
    def test_missing_rows(self):
        with self.assertRaises(ValueError):
            lock(view("Z","Adapt")[:-1])
    def test_full_scenario(self):
        d,h=view("Z","Adapt"),view("H","L")
        for flag,expected in [(True,"PROPOSE_PILOT"),(False,"HOLD")]:
            self.assertEqual(evaluate_holdout(lock(d),summarize(h),summarize(d+h),
                             reconciled=True,screen_verified=True,controls_passed=flag),expected)

if __name__=="__main__":
    unittest.main()
