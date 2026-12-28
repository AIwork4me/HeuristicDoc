import random
import unittest
from heuristicdoc.engine import Span,parse
from heuristicdoc.dev import edit,loss,summarize


def word(x,y,s):
    return Span(x,y,80,20,s,.97)


class TestLayout(unittest.TestCase):
    def test_two_columns(self):
        words = [word(x,50*i,t) for x,col in [(20,"abc"),(620,"XYZ")] for i,t in enumerate(col)]
        random.Random(15).shuffle(words)
        self.assertEqual(parse(words,1000,"base")[0],"a X\nb Y\nc Z")
        self.assertEqual(parse(words,1000,"both")[0],"a\nb\nc\nX\nY\nZ")

    def test_table_and_escape(self):
        rows = [["<&","B","C"],["a","12","3"],["b","42","92"]]
        spans = [word(20+350*j,i*50,t) for i,row in enumerate(rows) for j,t in enumerate(row)]
        text,actions=parse(spans,1000)
        self.assertTrue(text.startswith("<table>"))
        self.assertIn("&lt;&amp;",text)
        self.assertEqual(text.count("<tr>"),3)
        self.assertEqual(actions[0]["cols"],3)

    def test_empty_and_ambiguous(self):
        self.assertEqual(parse([],800),("",[]))
        self.assertFalse(parse([word(10,0,"Hi"),word(450,0,"Bye")],800)[1])

    def test_distances(self):
        self.assertEqual(edit("kitten","sitting"),3)
        self.assertEqual(loss("",""),0)
        self.assertEqual(edit("合并单元格","合并元格"),1)
        rng=random.Random(1)
        for _ in range(150):
            a,b=("".join(rng.choices("abc?行",k=rng.randrange(35))) for _ in range(2))
            row=list(range(len(b)+1))
            for i,c in enumerate(a):
                new=[i+1]
                for j,d in enumerate(b):
                    new.append(min(row[j+1]+1,new[j]+1,row[j]+(c!=d)))
                row=new
            self.assertEqual(edit(a,b),row[-1])

    def test_no_duplicates(self):
        with self.assertRaises(ValueError):
            summarize([{"input_sha256":"abc"}]*2)

    def test_offset_columns_and_counterexample(self):
        words = [word(x,i*60+dy,t) for x,dy,col in [(20,0,"abc"),(620,30,"XYZ")] for i,t in enumerate(col)]
        self.assertEqual(parse(words,1000,"stagger")[0],"a\nb\nc\nX\nY\nZ")
        self.assertEqual(parse(words,1000,"both")[0],"a\nX\nb\nY\nc\nZ")
        lower = [word(650,600+i*45,c) for i,c in enumerate("xyz")]
        self.assertFalse(parse(words[:3]+lower,1000,"stagger")[1])
