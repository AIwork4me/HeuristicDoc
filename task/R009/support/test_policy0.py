import unittest
from policy0 import segment,decide,Plan
def synth(starts,ys=(8,24),h=40,w=200):
    return dict(w=w,h=h,pixels=bytes(20 if any(y0<=y<y0+8 for y0 in ys)
                        and any(x0<=x<x0+6 for x0 in starts) else 255
                        for y in range(h) for x in range(w)))
def normal():
    return segment(**synth(range(10,130,10)))
class Test(unittest.TestCase):
    def test_rows(self):
        self.assertEqual(normal().boxes,((0,0,200,20),(0,20,200,40)))
        for k in (3,4):
            self.assertEqual(len(segment(**synth(range(10,130,10),range(8,16*k,16),16*k+8)).boxes),k)
    def test_columns(self):
        self.assertEqual(segment(**synth([*range(10,70,10),*range(130,190,10)])).risk,"shared_gutter")
    def test_table(self):
        self.assertEqual(segment(**synth([10,20,30,40,85,95,105,115,157,167,177,187])).risk,"cell_gutters")
    def test_invalid(self):
        self.assertFalse(segment(pixels=b"",w=9,h=9).boxes)
        self.assertFalse(segment(pixels=bytes(100),w=10,h=10).boxes)
        with self.assertRaises(TypeError):
            segment(**synth([1]),gt="hidden")
    def test_text(self):
        self.assertEqual(decide(normal(),[("I",.99),("go",1.)]),("I go","accept"))
        self.assertEqual(decide(normal(),[("开",.99),("源",.98)]),("开源","accept"))
    def test_abstain(self):
        for t,c in [("",1.),("a",False),("z",float("nan")),("a",.96),("a",1.2),("a-",1.),
                    ("x=y",1.),("x",.99),("a\nb",.99),("\ufffd",.99)]:
            self.assertIsNone(decide(normal(),[(t,c),("x",.99)])[0])
        self.assertIsNone(decide(normal(),[("a",.99)])[0])
        self.assertIsNone(decide(Plan((),"decline"),[])[0])
if __name__=="__main__": unittest.main()
