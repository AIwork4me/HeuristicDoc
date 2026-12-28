"""Package a committed experiment locally. Only --publish pushes and opens a draft PR."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from urllib.parse import urlencode
import zipfile

from scripts import pack_review as review
from scripts.publish import REPO, URL


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe(data):
    require(len(data) <= 5_000_000 and not review.SENSITIVE.search(data) and b"\0" not in data,
            "Size, binary, credential or personal path check failed. Inspect locally.")


def history(base, head, tag):
    # A harmless final diff can hide an earlier commit containing data or credentials.
    review.git("merge-base", "--is-ancestor", base, head)
    for rev in review.git("rev-list", f"{base}..{head}").decode().splitlines():
        safe(review.git("cat-file", "commit", rev))
        raw = review.git("diff-tree", "--root", "-m", "-r", "--no-commit-id", "--no-renames",
                         "--raw", "--no-abbrev", "-z", rev).split(b"\0")[:-1]
        for header, path in zip(raw[::2], raw[1::2], strict=True):
            _, mode, _, oid, _ = header.split()
            safe(path)
            require(review.allowed(path.decode(), tag), f"Unexpected path in commit {rev}")
            if mode != b"000000":
                require(mode in (b"100644", b"100755"), "Only regular files can be published")
                oid = oid.decode()
                require(int(review.git("cat-file", "-s", oid)) <= 5_000_000, "Oversized blob")
                safe(review.git("cat-file", "blob", oid))


def archive(base, head, tag, body):
    root = review.ROOT
    names = review.git("diff", "--no-renames", "--name-only", "-z", base, head).decode().split("\0")[:-1]
    results = f"reports/{tag}/results.json"
    require({body, results} <= set(names) and all(review.allowed(n, tag) for n in names),
            "Expected committed REVIEW.md and results.json and only approved changes")
    patch = review.git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", base, head)
    require(b"Binary files " not in patch, "Binary changes need manual review")
    files = {"changes.patch": patch}
    for name in names:
        if name.startswith(f"reports/{tag}/") and (root / name).is_file():
            files[name] = review.git("show", f"{head}:{name}")
    for data in files.values():
        safe(data)
    require(files.get(body, b"").strip() and results in files, "Missing or empty report")
    require(isinstance(json.loads(files[results]), dict), "Expected a JSON object in results.json")
    manifest = dict(round=tag, base=base, head=head,
                    files={k: hashlib.sha256(v).hexdigest() for k, v in files.items()})
    out = root / "review" / f"{tag}-{head[:10]}.zip"
    if not out.exists():
        review.pack(base, tag)
    # Verify both the manifest and actual bytes against Git, including on retries.
    with zipfile.ZipFile(out) as z:
        require(sorted(z.namelist()) == sorted(["manifest.json", *files])
                and z.getinfo("manifest.json").file_size < 1_000_000
                and json.loads(z.read("manifest.json")) == manifest
                and all(z.getinfo(k).file_size == len(v) and z.read(k) == v for k, v in files.items()),
                "Local ZIP does not match this review. Preserved without overwriting.")
    return out, files[body]


def call(*cmd):
    env = dict(os.environ, GH_HOST="github.com", GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(cmd, cwd=review.ROOT, env=env, encoding="utf8", timeout=120).strip()


def publish(base, head, branch, tag, body, content):
    api = f"repos/{REPO}"
    require(call("gh", "api", "user", "--jq", ".login").casefold() == "aiwork4me",
            "Sign in locally as AIwork4me on github.com")
    repo = json.loads(call("gh", "api", api))
    require(repo["full_name"] == REPO and repo["visibility"] == "public"
            and repo["fork"] is False and repo["default_branch"] == "main",
            "Wrong public repository, fork or default branch")
    git = ("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
           "-c", "http.followRedirects=false")
    # Refuse URL rewrites (including pushInsteadOf). No persistent remote changes.
    require(call(*git, "-c", f"remote.hd-check.url={URL}", "remote", "get-url", "--push",
                 "--all", "hd-check") == URL, "Unexpected push target")
    ref = f"refs/heads/{branch}"

    def remote_head():
        lines = call(*git, "ls-remote", "--refs", URL, "refs/heads/main", ref).splitlines()
        refs = {name: oid for oid, name in (line.split() for line in lines)}
        require(refs.get("refs/heads/main") == base, "Remote main differs from the measured base")
        return refs.get(ref)

    def draft(sha):
        query = urlencode(dict(state="open", head=f"AIwork4me:{branch}"))
        pulls = json.loads(call("gh", "api", f"{api}/pulls?{query}"))
        if not pulls:
            return None
        require(len(pulls) == 1, "Ambiguous pull requests")
        pr = pulls[0]
        require(pr["state"] == "open" and pr["draft"] is True and pr["base"]["ref"] == "main"
                and pr["base"]["repo"]["full_name"] == pr["head"]["repo"]["full_name"] == REPO
                and pr["head"]["ref"] == branch and pr["head"]["sha"] == sha
                and pr["html_url"] == f"https://github.com/{REPO}/pull/{int(pr['number'])}",
                "Unexpected PR state, repository, branch or head")
        return pr["html_url"]

    previous = remote_head()
    existing = draft(previous)
    require(not review.git("status", "--porcelain").strip()
            and review.git("rev-parse", "HEAD").decode().strip() == head
            and (review.ROOT / body).read_bytes().replace(b"\r\n", b"\n") == content,
            "Worktree changed during submission")
    if previous != head:
        if previous:
            review.git("merge-base", "--is-ancestor", previous, head)
        call(*git, "push", "--no-follow-tags", "--recurse-submodules=no", URL, f"{head}:{ref}")
        require(remote_head() == head, "Push unverified. Retry with the same base.")
    if not existing:
        call("gh", "pr", "create", "--repo", REPO, "--base", "main", "--head", branch,
             "--draft", "--title", f"{tag.upper()} | Windows RX 7900 XTX review", "--body-file", body)
    url = draft(head)
    require(url and remote_head() == head, "Draft or remote head unverified. Retry with the same base.")
    return url


def submit(base, do_publish=False):
    require(re.fullmatch("[0-9a-f]{40}", base), "Use a full lower-case base SHA")
    require(not review.git("status", "--porcelain").strip(), "Commit reviewed changes first")
    head = review.git("rev-parse", "HEAD").decode().strip()
    tag = review.git("show", f"{head}:task/CURRENT").decode("utf-8-sig").strip().lower()
    require(re.fullmatch(r"r[0-9]{3,5}[a-z]?", tag), "Invalid task/CURRENT")
    branch = f"experiment/{tag}-xtx"
    require(review.git("branch", "--show-current").decode().strip() == branch, f"Expected {branch}")
    body = f"reports/{tag}/REVIEW.md"
    history(base, head, tag)
    out, content = archive(base, head, tag, body)
    print("HEAD", head, "\nZIP", out, flush=True)
    url = publish(base, head, branch, tag, body, content) if do_publish else None
    if url:
        print("Draft", url)
    return head, out, url


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    try:
        submit(args.base, args.publish)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"Submission unverified. {exc}") from exc
