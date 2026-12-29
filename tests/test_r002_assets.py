"""Exercise acquisition and offline integrity checks without any real model assets."""
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import r002_assets as assets


class AssetTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "models" / "r002"
        self.lock = self.out / "lock.json"
        self.endpoints = []
        self.enterContext(patch.dict(os.environ)).pop("HF_ENDPOINT", None)
        cache = Path(tmp.name) / "cache"
        cache.mkdir()
        self.refs = {}
        pins = {}
        for rel, (repo, revision, pin) in assets.FILES.items():
            path = cache / Path(rel).name
            if pin:
                data = b"fake " + path.name.encode()
                pin = etag = hashlib.sha256(data).hexdigest()
            else:
                data = b'{"program":{}}' if rel.endswith(".json") else b"Global:\n  model_name: PP-DocLayoutV4\n"
                etag = hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()
            pins[rel] = repo, revision, pin
            path.write_bytes(data)
            self.refs[rel] = SimpleNamespace(commit_hash=revision, etag=etag, size=len(data))

        def url(repo_id, filename, revision, endpoint):
            rel = next(key for key in pins if Path(key).name == filename)
            self.assertEqual((repo_id, revision), pins[rel][:2])
            self.endpoints.append(endpoint)
            return rel

        hub = SimpleNamespace(hf_hub_url=url,
                              get_hf_file_metadata=lambda rel, token: self.refs[rel],
                              hf_hub_download=lambda filename, **kw: cache / filename)
        self.enterContext(patch.object(assets, "FILES", pins))
        self.enterContext(patch.dict(sys.modules, {"huggingface_hub": hub}))

    def test_download_then_offline(self):
        data = assets.fetch(self.out)
        self.assertEqual(data["precision"], "BF16")
        self.assertEqual(data["endpoint"], "https://huggingface.co")
        self.assertEqual(set(self.endpoints), {"https://huggingface.co"})
        self.assertEqual(len(data["files"]), 5)
        with patch.dict(sys.modules, {"huggingface_hub": None}):
            self.assertEqual(data, assets.fetch(self.out, offline=True))
            self.assertEqual(data, assets.fetch(self.out))
            with self.assertRaises(ValueError):
                assets.fetch(self.out.parent / "absent", offline=True)

    def test_mirror_endpoint_is_recorded_and_still_verified(self):
        mirror = "https://hf-mirror.com/"
        with patch.dict(os.environ, {"HF_ENDPOINT": mirror}):
            data = assets.fetch(self.out)
            self.assertEqual(set(self.endpoints), {"https://hf-mirror.com"})
            self.assertEqual(data["endpoint"], "https://hf-mirror.com")
            self.assertEqual(data, assets.fetch(self.out, offline=True))
        self.assertEqual(data, assets.fetch(self.out, offline=True))
        # A mirror still cannot pass a substituted model through the pinned digest.
        rel = next(name for name in data["files"] if "1.8-GGUF.gguf" in name)
        (self.out / rel).write_bytes(b"substituted model")
        with self.assertRaisesRegex(ValueError, "Official SHA-256"):
            assets.fetch(self.out)
        for value in ("http://plain.example", "https://", "https://hub.example/path", "file:///tmp"):
            with self.subTest(value=value), patch.dict(os.environ, {"HF_ENDPOINT": value}):
                target = self.out.parent / "rejected"
                with self.assertRaises(ValueError):
                    assets.fetch(target)
                self.assertFalse(target.exists())

    def test_unverifiable_commit_or_blob_never_installs(self):
        ref = self.refs["layout/inference.yml"]
        for field, value in (("commit_hash", "main"), ("etag", "0" * 40), ("size", 1)):
            with self.subTest(field=field), patch.object(ref, field, value):
                with self.assertRaises(ValueError):
                    assets.fetch(self.out)
                self.assertFalse(self.out.exists())

    def test_substituted_model_rejected_even_with_modified_lock(self):
        data = assets.fetch(self.out)
        rel = next(name for name in data["files"] if "mmproj" in name)
        bad = b"other model"
        (self.out / rel).write_bytes(bad)
        digest = hashlib.sha256(bad).hexdigest()
        data["files"][rel].update(sha256=digest, etag=digest, bytes=len(bad))
        self.lock.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Official SHA-256"):
            assets.verify(self.out)

    def test_reject_unlocked_or_altered_configs(self):
        data = assets.fetch(self.out)
        graph = self.out / "layout/inference.json"
        graph.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            assets.fetch(self.out)
        self.assertEqual(graph.read_bytes(), b"{}")
        self.assertEqual(json.loads(self.lock.read_bytes()), data)
        self.lock.unlink()
        with self.assertRaises(ValueError):
            assets.fetch(self.out)

    def test_wrong_release_or_extra_layout_assets(self):
        data = assets.fetch(self.out)
        extra = self.out / "layout/inference.onnx"
        extra.write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            assets.verify(self.out)
        extra.unlink()
        data["files"]["layout/inference.yml"]["revision"] = "main"
        self.lock.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            assets.verify(self.out)
