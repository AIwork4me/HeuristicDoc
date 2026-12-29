import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest import TestCase, mock, skipUnless

from scripts import publish as p


class Publishing(TestCase):
    def run_fake(self, login="AIwork4me",existing=None,refs="",apply=True,
                 resolved=None, rules=None):
        self.calls=[]
        resolved = p.URL if resolved is None else resolved
        def fake(*args,optional=False):
            self.calls.append(args)
            if args[1]=="rev-parse":return "abc"
            if args[1]=="show":return "MIT License" if args[2]=="HEAD:LICENSE" else "R002"
            if args[1]=="branch":return "main"
            if args[1]=="rev-list":return "123"
            if args[1]=="status":return ""
            if args[1]=="remote":return None
            if args[0]=="git" and "initial-check" in args:return resolved
            if args[0]=="git" and "config" in args:
                assert optional
                return rules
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
        check = next(a for a in self.calls if "initial-check" in a)
        self.assertEqual((check[-3], check[-2], check[-1]), ("ls-remote", "--get-url", "initial-check"))
        self.assertLess(self.calls.index(check), next(i for i, a in enumerate(self.calls) if "--method" in a))

    def test_url_rewrites_stop_before_any_remote_write(self):
        for resolved, rules in (("https://evil.example/x.git", None),
                               (p.URL, "url.https://evil.example/.pushinsteadof https://github.com/"),
                               (p.URL, "url.https://github.com/.pushinsteadof https://")):
            with self.subTest(resolved=resolved, rules=rules):
                with self.assertRaises(SystemExit):
                    self.run_fake(resolved=resolved, rules=rules)
                self.assertEqual([a for a in self.calls if a[0] == "gh"],
                                 [("gh", "api", "user", "--jq", ".login")])
                self.assertFalse(any("push" in a for a in self.calls))
        # Rules for other hosts do not touch this destination.
        self.run_fake(rules="url.https://other.example/.pushinsteadof https://gitlab.com/")
        self.assertTrue(any("push" in a for a in self.calls))


@skipUnless(shutil.which("git"), "needs Git")
class RealGitPushTarget(TestCase):
    """Exercise the installed Git, including 2.56 where `remote get-url` skips -c remotes."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(p, "ROOT", self.root))
        env = self.enterContext(mock.patch.dict(os.environ))
        env.pop("GIT_CONFIG_COUNT", None)
        for key in list(env):
            if key.startswith("GIT_CONFIG_KEY_") or key.startswith("GIT_CONFIG_VALUE_"):
                env.pop(key)
        self.config = self.root / "gitconfig"
        env.update(GIT_CONFIG_GLOBAL=str(self.config), GIT_CONFIG_SYSTEM=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def rules(self, text):
        self.config.write_text(text, encoding="utf-8")

    def test_plain_destination_resolves_to_itself(self):
        self.assertEqual(p.push_target(p.URL, "initial-check", p.call), p.URL)
        self.rules('[url "https://gitlab.com/"]\n\tpushInsteadOf = https://other.example/\n')
        self.assertEqual(p.push_target(p.URL, "initial-check", p.call), p.URL)

    def test_insteadof_and_pushinsteadof_are_detected(self):
        # `git remote get-url` cannot be used here: Git 2.56 no longer sees -c remotes.
        for section, key in (("https://evil.example/", "insteadOf"),
                             ("https://evil.example/", "pushInsteadOf"),
                             (p.URL, "pushInsteadOf")):
            with self.subTest(key=key, prefix=section):
                self.rules(f'[url "{section}"]\n\t{key} = https://github.com/\n')
                self.assertNotEqual(p.push_target(p.URL, "initial-check", p.call), p.URL)
