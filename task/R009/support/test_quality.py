"""Synthetic-only tests of the private judge. No OCR models or corpus needed."""
import json
import random
import unittest
import quality as q


def fixture():
    manifest = [{"slot":f"k{i}", "page":f"p{i}", "source":f"src{i//2}"} for i in range(6)]
    refs = [dict(r,gt=g) for r,g in zip(manifest,("甲\n12.0","ABC","1-2","ab","汉","é"))]
    outputs = {"T":["甲\r\n12.0","ABC","1-3","ac",None,"e\u0301"],
               "R":[None]*6, "M":["甲\n12.0","AAA","1-2","ab","汉","e"],
               "RM":["甲\n120.",None,"1-2",None,"汉","é"]}
    arms = {}
    for a,values in outputs.items():
        arms[a] = [dict(r,text=v,producer=a if v else None,
                        state="accept" if v else "error" if a=="T" else "abstain")
                   for r,v in zip(manifest,values)]
    return manifest,refs,arms


def run(*args,**kw):
    return q.score(*args,draws=100,**kw)


class JudgeTests(unittest.TestCase):
    def test_canonical(self):
        self.assertEqual(q.canonical(" e\u0301\r\n1！ \r")," é\n1！ \r")
        self.assertNotEqual(q.canonical(" a"), q.canonical("a"))
        self.assertNotEqual(q.canonical("１２"), q.canonical("12"))

    def test_distance(self):
        self.assertEqual(q.distance("kitten","sitting"),3)
        self.assertEqual(q.distance("a b","ab"),1)
        self.assertEqual(q.distance("","abc"),3)
        rng=random.Random(9)
        for _ in range(100):
            a,b=("".join(rng.choices("ab", k=rng.randrange(10))) for _ in range(2))
            matrix=[[0]*(len(b)+1) for _ in range(len(a)+1)]
            for i in range(len(a)+1):
                for j in range(len(b)+1):
                    if not i or not j:
                        matrix[i][j]=i+j
                    else:
                        matrix[i][j]=min(matrix[i-1][j]+1,matrix[i][j-1]+1,
                                         matrix[i-1][j-1]+(a[i-1]!=b[j-1]))
            self.assertEqual(q.distance(a,b),matrix[-1][-1])

    def test_preserve_critical_order_and_multiplicity(self):
        self.assertNotEqual(q.critical("2-1"),q.critical("1-2"))
        self.assertNotEqual(q.critical("1.00"),q.critical("1.0"))
        self.assertNotEqual(q.critical("a\nb"),q.critical("ab"))
        self.assertNotEqual(q.critical("−5"),q.critical("-5"))
        self.assertEqual(q.critical("123%＋²"),"123%＋²")

    def test_paired_counts(self):
        report=run(*fixture())
        self.assertEqual((report["slots"],report["sources"]),(6,3))
        s=report["arms"]["RM"]
        self.assertEqual((s["takeover"],s["effective_takeover"],s["fallback"]),(4/6,3/6,2/6))
        self.assertEqual((s["regression"],s["accepted_regression"],s["repair"]),(1/3,1/2,1/2))
        self.assertEqual((s["accepted_em"],s["own_em"],s["replay_em"]),(3/4,3/6,4/6))
        self.assertEqual(s["counts"]["critical_lost"],1)
        self.assertEqual(s["counts"]["fixed"],1)
        self.assertEqual(s["counts"]["recovered_failure"],1)
        self.assertEqual(report["arms"]["T"]["counts"]["final_missing"],1)
        self.assertEqual(s["replay_cer"],3/16)
        self.assertNotIn("src0",json.dumps(report,allow_nan=False))
        self.assertNotIn("ABC",json.dumps(report,allow_nan=False))

    def test_rejections_not_successes(self):
        report=run(*fixture())
        s=report["arms"]["R"]
        self.assertEqual((s["own_em"],s["effective_takeover"],s["takeover"],s["own_cer"]),(0,0,0,1))
        self.assertEqual(s["replay_em"],report["arms"]["T"]["own_em"])
        self.assertIsNone(s["accepted_em"])
        self.assertIsNone(s["accepted_cer"])
        self.assertIsNone(s["accepted_regression"])

    def test_zero_events(self):
        m,r,arms=fixture()
        arms["RM"][0]["text"]=r[0]["gt"]
        out=run(m,r,arms)
        a=out["arms"]["RM"]
        self.assertEqual(a["regression"],0)
        self.assertEqual(a["accepted_lost_eligible_sources"],2)
        self.assertAlmostEqual(a["accepted_lost_zero_event_source_upper95_iid"],1-.05**.5)
        self.assertIsNone(out["paired"]["RM_regression"]["ci95"])
        self.assertIsNone(out["arms"]["R"]["accepted_lost_zero_event_source_upper95_iid"])

    def test_missing_or_extra(self):
        for arm in q.ARMS:
            m,r,arms=fixture()
            arms[arm].pop()
            with self.assertRaises(ValueError):
                run(m,r,arms)
        for i in [0,1,2]:
            m,r,arms=fixture()
            x=[m,r,arms["M"]][i]
            x.append(x[0])
            with self.assertRaises(ValueError):
                run(m,r,arms)

    def test_slot_or_page_mismatch(self):
        for field in ("page","source","slot"):
            m,r,arms=fixture()
            arms["M"][0][field]="different"
            with self.assertRaises(ValueError):
                run(m,r,arms)
        m,r,arms=fixture()
        for x in [m,r,*arms.values()]:
            x[2]["page"]=x[0]["page"]
        with self.assertRaises(ValueError):
            run(m,r,arms)

    def test_empty_or_malformed_text(self):
        for value in [""," ","\t\n","\ufffd","a\x00","\ud800",None,False,9]:
            m,r,arms=fixture()
            r[0]["gt"]=value
            with self.assertRaises(ValueError):
                run(m,r,arms)
            m,r,arms=fixture()
            arms["M"][0]["text"]=value
            with self.assertRaises(ValueError):
                run(m,r,arms)

    def test_wrong_producer_or_hidden_fallback(self):
        for change in [dict(producer="T"),dict(fallback="T"),dict(text=None),
                       dict(state="abstain"),dict(state="error"),dict(state="fallback")]:
            m,r,arms=fixture()
            arms["RM"][0].update(change)
            with self.assertRaises(ValueError):
                run(m,r,arms)
        m,r,arms=fixture()
        arms["T"][4]["state"]="abstain"
        with self.assertRaises(ValueError):
            run(m,r,arms)

    def test_schema(self):
        for args in [([],[],{}),([],[],{a:[] for a in q.ARMS})]:
            with self.assertRaises(ValueError):
                run(*args)
        m,r,arms=fixture()
        r[1]["label"]=5
        with self.assertRaises(ValueError):
            run(m,r,arms)
        with self.assertRaises(ValueError):
            run(*fixture(),strata={"a":"g"})

    def test_no_teacher_correct(self):
        m,r,arms=fixture()
        for x in arms["T"]:
            x.update(text=None,state="error",producer=None)
        out=run(m,r,arms)
        self.assertIsNone(out["arms"]["M"]["regression"])
        self.assertIsNone(out["arms"]["M"]["repair"])
        self.assertEqual(out["paired"]["M_regression"]["invalid"],100)

    def test_source_resampling_and_shuffle(self):
        m,r,arms=fixture()
        out=run(m,r,arms)
        self.assertEqual(out,run(m[::-1],r,{k:v[::-1] for k,v in arms.items()}))
        stats=q.score(m,r,arms)["paired"]
        self.assertEqual(stats["RM_minus_T_replay_em"]["valid"],2000)
        self.assertEqual(stats["RM_minus_T_replay_em"]["ci95"],[-.5,.5])
        self.assertGreater(stats["M_regression"]["invalid"],0)
        self.assertEqual(stats["RM_minus_M_replay_em"]["ci95"],[-.5,.5])
        strat={x["source"]:x["source"] for x in m}
        self.assertIsNone(run(m,r,arms,strata=strat)["paired"]["RM_minus_T_replay_em"]["ci95"])

    def test_single_source(self):
        m,r,arms=fixture()
        for rows in (m,r,*arms.values()):
            for k in rows:
                k["source"]="one"
        x=run(m,r,arms)
        self.assertEqual(x["paired"]["M_regression"]["reason"],"single_source")

    def test_unclipped_cer(self):
        m,r,arms=fixture()
        arms["M"][1]["text"]="x"*50
        x=run(m,r,arms)
        self.assertGreater(x["arms"]["M"]["own_cer"],1)

if __name__ == "__main__":
    unittest.main()
