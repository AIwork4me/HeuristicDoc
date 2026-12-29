"""Offline contracts only. No model, Windows driver or measured hardware required."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from scripts import r002_baseline as b
from scripts.r002_compare import compare, memory
from scripts.r002_memory import summarize


class FakePipeline:
    def __init__(self, suffix="", fail=None):
        self.suffix, self.fail = suffix, fail

    def predict(self, input):
        stem = Path(input).stem
        if stem == self.fail:
            raise ValueError("mocked failure")
        return [SimpleNamespace(markdown={"markdown_texts":stem+self.suffix}, json={"page":stem})]


class BaselineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.r = Path(temp.name)
        for name in ("warm", "images", "gt"):
            (self.r/name).mkdir()
        for i in range(3):
            for name in ("warm","images"):
                (self.r/name/f"abc.{i}.png").write_bytes(f"{name}-{i}".encode())
            (self.r/"gt"/f"abc.{i}.md").write_bytes(f"abc.{i}".encode())
        self.pages, self.warm = [b.images(self.r/k) for k in ("images","warm")]

    def make(self, name="B0", suffix="", machine="same", fail=None):
        out = self.r/name
        out.mkdir()
        cfg=b.protocol(self.pages,self.warm,"dev",3,machine)
        stats=b.measure(FakePipeline(suffix,fail),self.pages,3,out)
        b.write(out/"run.json", dict(schema="hd.pages.v1", stage=name, commit="fixture",
                                     status="recorded",timing=stats,protocol=cfg,cold_first_output_s=1))
        return out

    def test_managed_runtime_with_multiple_installs(self):
        for folder in ("a","b"):
            (self.r/"runtime"/folder).mkdir(parents=True)
            (self.r/"runtime"/folder/"llama-server.exe").touch()
        b.write(self.r/"config.json",{})
        with self.assertRaises(ValueError):
            b.managed_server(self.r)
        b.write(self.r/"config.json",{"runtime":{"server":"runtime/b/llama-server.exe"}})
        self.assertEqual(b.managed_server(self.r), (self.r/"runtime/b/llama-server.exe").resolve())

    def test_binding(self):
        opts=b.pipeline_options(self.r,8118)
        self.assertEqual(opts["pipeline_version"],"v1.8")
        self.assertEqual(opts["layout_detection_model_name"],"PP-DocLayoutV4")
        self.assertTrue(opts["use_layout_deform"])
        self.assertFalse(opts["use_chart_recognition"] or opts["use_seal_recognition"])
        self.assertEqual(opts["vl_rec_max_concurrency"],1)
        args=b.server_args(SimpleNamespace(assets=self.r,port=8118,server="exe",hip_device="device"))
        self.assertEqual(opts["vl_rec_api_model_name"],args[args.index("--alias")+1])
        self.assertIn("1.8-GGUF-mmproj.gguf",args[args.index("--mmproj")+1])
        self.assertEqual(args[args.index("--device")+1],"device")
        self.assertEqual(args[args.index("--n-gpu-layers")+1],"99")
        # The server log must show the device list, offload count and clip backend.
        self.assertEqual(args[args.index("--log-verbosity")+1],"4")

    def test_protocol(self):
        for warm,scope,n in ((self.pages,"dev",3),(self.warm,"official",1),(self.warm,"dev",1)):
            with self.assertRaises(ValueError):
                b.protocol(self.pages,warm,scope,n,"XTX")
        (self.r/"images"/"abc.1.jpg").write_bytes(b"duplicate")
        with self.assertRaises(ValueError):
            b.images(self.r/"images")

    def test_three_way(self):
        base = self.make()
        a = self.make("H1","!!")
        c = self.make("H2","!")
        result=compare(base,a,c,self.r/"gt")
        self.assertEqual(result["baseline"]["metrics"]["dev_md_similarity"],100)
        self.assertEqual(result["vs_B0"]["dev_pages"]["worse"],3)
        self.assertEqual(result["vs_parent"]["dev_pages"]["improved"],3)
        self.assertIsNone(result["vs_parent"]["peak_mib"])
        self.assertGreater(result["candidate"]["metrics"]["p95_ms"],0)

    def test_mismatch(self):
        base = self.make()
        with self.assertRaises(ValueError):
            compare(base,candidate=self.make("X",machine="other"),gt=self.r/"gt")
        with self.assertRaises(ValueError):
            compare(base,candidate=self.make("F",fail="abc.1"),gt=self.r/"gt")
        (base/"pass-2"/"md"/"abc.0.md").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            compare(base,gt=self.r/"gt")

    def test_memory_windows(self):
        mib=2**20
        rows=[dict(wall_ns=i*10**8,mono_ns=i*10**8,luid="X",dedicated_bytes=mib*v,
                   phase="idle" if i<4 else "active")
              for i,v in enumerate([1]*4+[20]+[7]*9+[9,8,6])]
        (self.r/"vram").mkdir()
        source=self.r/"vram"/"samples.jsonl"
        source.write_text("".join(json.dumps(r)+"\n" for r in rows))
        info = dict(**summarize(rows,100),samples_sha256=b.sha(source),scope="adapter_dedicated_sampled",
                    status="completed")
        run=dict(memory=info,device=dict(luid="X"),warm_ready_ns=14*10**8,warm_end_ns=16*10**8)
        m,w=memory(self.r,run)
        self.assertEqual(w,[])
        self.assertEqual([m[k] for k in ("peak_mib","peak_minus_idle_mib","warm_peak_mib","resident_mib")],
                         [20,19,9,7])
        source.write_bytes(b"altered")
        with self.assertRaises(ValueError):
            memory(self.r,run)
