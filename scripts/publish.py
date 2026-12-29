"""Publish the reviewed initial history to one explicitly authorized public repository."""
from pathlib import Path
import json
import subprocess
import argparse
import os

REPO = "AIwork4me/HeuristicDoc"
URL = "https://github.com/" + REPO + ".git"
ROOT = Path(__file__).resolve().parents[1]
GIT = ("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
       "-c", "http.followRedirects=false")


def call(*cmd, optional=False):
    proc = subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True,encoding="utf8",
                          env=dict(os.environ, GH_HOST="github.com", GH_PROMPT_DISABLED="1"))
    if proc.returncode:
        if optional:
            return None
        raise SystemExit(proc.stderr or "External command failed")
    return proc.stdout.strip()


def push_target(url, name, call):
    """What `git push <url>` would contact, or None when a url.* rewrite applies.

    Git 2.56 ignores `-c remote.<name>.url` in `git remote get-url`, so fetch rewrites are
    resolved the way ls-remote does and url.*.pushInsteadOf is read from the configuration.
    """
    resolved = call(*GIT, "-c", f"remote.{name}.url={url}", "ls-remote", "--get-url", name)
    rules = call(*GIT, "config", "--get-regexp", r"^url\..*\.pushinsteadof$", optional=True)
    if any(url.startswith(rule.split(" ", 1)[1]) for rule in (rules or "").splitlines()
           if " " in rule):
        return None
    return resolved


def publish(root_commit, expected_head, apply=False):
    head=call("git","rev-parse","HEAD")
    if (call("git","branch","--show-current")!="main" or head!=expected_head
            or call("git","rev-list","--max-parents=0","HEAD")!=root_commit
            or call("git","status","--porcelain")):
        raise SystemExit("Use the unmodified main branch from the starter bundle.")
    if call("git","remote","get-url","origin",optional=True) not in (None,URL):
        raise SystemExit("Origin exists with a different target. Nothing changed.")
    if call("git","show","HEAD:LICENSE").splitlines()[0] != "MIT License":
        raise SystemExit("Expected the reviewed MIT license")
    if call("git","show","HEAD:task/CURRENT") != "R002":
        raise SystemExit("Expected initial task R002")
    if not apply:
        print("Dry run only. Public destination:",REPO,"commit",head)
        return
    if call("gh","api","user","--jq",".login").casefold()!="aiwork4me":
        raise SystemExit("This publication requires gh signed in as AIwork4me on github.com.")
    # Refuse URL rewrites before anything is created remotely.
    if push_target(URL,"initial-check",call)!=URL:
        raise SystemExit("Unexpected Git push destination")
    # A creation attempt cannot modify an existing repo. Never edit its visibility or contents.
    existing=call("gh","api","repos/"+REPO,optional=True)
    if existing is None:
        answer=call("gh","api","--method","POST","user/repos","-f","name=HeuristicDoc",
                    "-F","private=false","-F","auto_init=false","-f",
                    "description=Document parsing with small specialists, explicit rules and replayable experiments.")
    else:
        answer=existing
    meta=json.loads(answer)
    if meta["full_name"].casefold()!=REPO.casefold() or meta["visibility"]!="public":
        raise SystemExit("Unexpected repository or visibility. No push.")
    refs=call(*GIT,"ls-remote","--refs",URL)
    if refs and not any(r.split()==[head,"refs/heads/main"] for r in refs.splitlines()):
        raise SystemExit("Remote is not empty. No overwrite attempted.")
    if existing is not None and not refs:
        if not (ROOT/".git"/"heuristicdoc-pending").exists():
            raise SystemExit("Pre-existing empty repository. Inspect ownership and purpose before any manual push.")
    if not refs:
        (ROOT/".git"/"heuristicdoc-pending").write_text(head,encoding="ascii")
    if call("git","remote","get-url","origin",optional=True) is None:
        call("git","remote","add","origin",URL)
    if not refs:
        call(*GIT,"push","--no-follow-tags","--recurse-submodules=no",URL,"main:refs/heads/main")
    if call("gh","api","repos/"+REPO+"/commits/main","--jq",".sha")!=head:
        raise SystemExit("Remote needs verification. Do not repeat a write until verified.")
    for name in ("LICENSE","task/CURRENT","task/R002.md"):
        blob = call("gh","api",f"repos/{REPO}/contents/{name}?ref={head}","--jq",".sha")
        if blob != call("git","rev-parse","HEAD:"+name):
            raise SystemExit("Remote file verification pending for "+name+". Do not repeat writes.")
    (ROOT/".git"/"heuristicdoc-pending").unlink(missing_ok=True)
    print("Verified public repo, MIT file and task R002:",meta["html_url"],head)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish",action="store_true")
    parser.add_argument("--head",required=True)
    parser.add_argument("--root",required=True)
    args=parser.parse_args()
    publish(args.root,args.head,args.publish)
