"""Exercise local packaging, retry and draft checks without invoking Git or a network."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import zipfile

from scripts import submit_task as s


BASE, HEAD, OLD = "1" * 40, "2" * 40, "3" * 40
BRANCH = "experiment/r002-xtx"
BODY, RESULTS = "reports/r002/REVIEW.md", "reports/r002/results.json"
URL = f"https://github.com/{s.REPO}/pull/4"


class Submission(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(mock.patch.object(s.review, "ROOT", self.root))
        self.enterContext(mock.patch.object(s.review, "git", self.git))
        self.enterContext(mock.patch.object(s, "call", self.remote))
        self.enterContext(mock.patch("builtins.print"))
        self.enterContext(mock.patch("subprocess.run", side_effect=AssertionError))
        self.enterContext(mock.patch("subprocess.check_output", side_effect=AssertionError))
        self.files = {BODY: b"Experiment review\n", RESULTS: b'{"status":"pending"}'}
        for name, data in self.files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(data)
        self.calls = []
        self.branch, self.status, self.task = BRANCH, b"", b"R002\n"
        self.path, self.data = BODY, b"prior revision"
        self.main, self.pushed, self.pr = BASE, None, None
        self.login, self.public = "AIwork4me", "public"
        self.resolved, self.rules = s.URL, ""

    def git(self, cmd, *args):
        if cmd == "status": return self.status
        if cmd == "branch": return self.branch.encode()
        if cmd == "rev-parse": return HEAD.encode()
        if cmd == "show":
            name = args[0].split(":", 1)[1]
            return self.task if name == "task/CURRENT" else self.files[name]
        if cmd == "merge-base": return b""
        if cmd == "rev-list": return f"{HEAD}\n{OLD}\n".encode()
        if cmd == "cat-file":
            if args[0] == "-s": return str(len(self.data)).encode()
            return self.data if args[0] == "blob" else b"summary"
        if cmd == "diff-tree":
            if args[-1] == HEAD: return b""
            return f":000000 100644 {'0'*40} {OLD} A\0{self.path}\0".encode()
        if cmd == "diff":
            if "--name-only" in args:
                return "".join(n + "\0" for n in self.files).encode()
            return b"review patch"
        raise AssertionError((cmd, args))

    def draft(self):
        return dict(number=4, state="open", draft=True, html_url=URL,
                    base=dict(repo=dict(full_name=s.REPO), ref="main"),
                    head=dict(repo=dict(full_name=s.REPO), ref=BRANCH, sha=self.pushed))

    def remote(self, *args, **kwargs):
        self.calls.append(args)
        if args[:3] == ("gh", "api", "user"): return self.login
        if args[:2] == ("gh", "api"):
            if "/pulls?" in args[2]: return json.dumps([self.pr] if self.pr else [])
            return json.dumps(dict(full_name=s.REPO, visibility=self.public,
                                   default_branch="main", fork=False))
        if "--get-url" in args: return self.resolved
        if "config" in args:
            self.assertEqual(kwargs.get("optional"), True)
            return self.rules
        if "ls-remote" in args:
            refs = f"{self.main}\trefs/heads/main"
            if self.pushed: refs += f"\n{self.pushed}\trefs/heads/{BRANCH}"
            return refs
        if "push" in args:
            self.assertEqual(args[-2:], (s.URL, f"{HEAD}:refs/heads/{BRANCH}"))
            self.assertIn("credential.helper=!gh auth git-credential", args)
            self.assertFalse(any("force" in arg for arg in args))
            self.pushed = HEAD
            if self.pr: self.pr["head"]["sha"] = HEAD
            return ""
        if args[:3] == ("gh", "pr", "create"):
            self.assertIn("--draft", args)
            self.assertEqual(args[-2:], ("--body-file", BODY))
            self.pr = self.draft()
            return URL
        raise AssertionError(args)

    def test_offline_then_publish_and_reuse(self):
        head, out, url = s.submit(BASE)
        self.assertEqual((head, url, self.calls), (HEAD, None, []))
        original = out.read_bytes()
        with mock.patch.object(s.review, "pack", side_effect=AssertionError):
            for _ in range(2):
                self.assertEqual(s.submit(BASE, True), (HEAD, out, URL))
        self.assertEqual(original, out.read_bytes())
        self.assertEqual(sum("push" in c for c in self.calls), 1)
        self.assertEqual(sum("create" in c for c in self.calls), 1)

    def test_existing_archive_must_match_real_files(self):
        _, out, _ = s.submit(BASE)
        with zipfile.ZipFile(out) as z:
            data = {f: z.read(f) for f in z.namelist()}
        data[BODY] = b"tampered"
        with zipfile.ZipFile(out, "w") as z:
            for name, blob in data.items(): z.writestr(name, blob)
        with self.assertRaises(ValueError): s.submit(BASE, True)
        self.assertEqual(self.calls, [])

    def test_bad_local_inputs_including_removed_files(self):
        for attr, value in (("branch", "main"), ("status", b"M file"), ("task", b"../R002"),
                            ("path", "data/old.json"), ("data", b"ghp_" + b"a"*30),
                            ("data", b"binary\0")):
            with self.subTest(attr=attr), mock.patch.object(self, attr, value):
                with self.assertRaises(ValueError): s.submit(BASE, True)
        del self.files[RESULTS]
        with self.assertRaises(ValueError): s.submit(BASE, True)
        self.assertEqual(self.calls, [])

    def test_unexpected_remote_refuses_write_and_preserves_zip(self):
        for attr, value in (("login", "other"), ("public", "private"), ("main", OLD)):
            with self.subTest(attr=attr), mock.patch.object(self, attr, value):
                with self.assertRaises(ValueError): s.submit(BASE, True)
        self.assertEqual(len(list((self.root / "review").glob("*.zip"))), 1)
        self.pushed, self.pr = OLD, self.draft()
        self.pr["head"]["sha"] = OLD
        self.pr["draft"] = False
        with self.assertRaises(ValueError): s.submit(BASE, True)
        self.pr["draft"] = True
        self.pr["head"]["repo"]["full_name"] = "someone/fork"
        with self.assertRaises(ValueError): s.submit(BASE, True)
        self.assertFalse(any("push" in c or "create" in c for c in self.calls))

    def test_retry_when_branch_already_uploaded(self):
        self.pushed = HEAD
        (self.root / BODY).write_bytes(self.files[BODY].replace(b"\n", b"\r\n"))
        self.assertEqual(s.submit(BASE, True)[2], URL)
        self.assertFalse(any("push" in c for c in self.calls))

    def test_url_rewrites_refuse_every_remote_write(self):
        # Unrelated rules leave the destination alone.
        self.rules = "url.https://other.example/.pushinsteadof https://gitlab.com/"
        self.assertEqual(s.submit(BASE, True)[2], URL)
        for resolved, rules in (
            ("https://evil.example/x.git", ""),
            (s.URL, "url.https://evil.example/.pushinsteadof https://github.com/"),
            (s.URL, "url.https://evil.example/.pushinsteadof https://github.com/AIwork4me"),
        ):
            with self.subTest(resolved=resolved, rules=rules):
                self.resolved, self.rules = resolved, rules
                self.pushed = self.pr = None
                self.calls.clear()
                with self.assertRaisesRegex(ValueError, "push target"):
                    s.submit(BASE, True)
        self.assertFalse(any("push" in c or "create" in c or "--refs" in c for c in self.calls))
        self.assertEqual(len(list((self.root / "review").glob("*.zip"))), 1)
