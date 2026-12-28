from unittest import TestCase, mock
from scripts import publish as p
import json
import tempfile
from pathlib import Path


class Publishing(TestCase):
    def run_fake(self, login="AIwork4me",existing=None,refs="",apply=True):
        self.calls=[]
        def fake(*args,optional=False):
            self.calls.append(args)
            if args[1]=="rev-parse":return "abc"
            if args[1]=="show":return "MIT License" if args[2]=="HEAD:LICENSE" else "R002"
            if args[1]=="branch":return "main"
            if args[1]=="rev-list":return "123"
            if args[1]=="status":return ""
            if args[1]=="remote":return None
            if args[0]=="git" and "initial-check" in args:return p.URL
            if args[0]=="git" and "ls-remote" in args:return refs
            if args[0]=="git" and "push" in args:return ""
            if args[2]=="user":return login
            if args[2]=="repos/"+p.REPO:return existing
            if args[2]=="--method":return json.dumps(dict(full_name=p.REPO,visibility="public",html_url="mock"))
            if "/contents/" in args[2]:return "abc"
            if args[2].endswith("/commits/main"):return "abc"
            raise AssertionError(args)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(p,"ROOT",Path(tmp)), \
                mock.patch.object(p,"call",fake),mock.patch("builtins.print"):
            (Path(tmp)/".git").mkdir()
            p.publish("123","abc",apply)

    def test_dry_run_and_wrong_user(self):
        self.run_fake(apply=False)
        self.assertFalse(any(a[0]=="gh" for a in self.calls))
        with self.assertRaises(SystemExit):
            self.run_fake(login="elsewhere")
        self.assertFalse(any("POST" in a or "push" in a for a in self.calls))

    def test_nonempty_repo_and_wrong_visibility(self):
        for visibility in ["public","private"]:
            with self.assertRaises(SystemExit):
                self.run_fake(existing=json.dumps(dict(full_name=p.REPO,visibility=visibility)),
                              refs="different\trefs/heads/main")
            self.assertFalse(any("push" in a or "POST" in a for a in self.calls))

    def test_initial_creation(self):
        self.run_fake()
        self.assertTrue(any("private=false" in a for a in self.calls))
        self.assertTrue(any("push" in a for a in self.calls))
