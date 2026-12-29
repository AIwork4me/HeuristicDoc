"""Check a HeuristicDoc experiment PR. Only --write can replace its Markdown body."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.pack_review import SENSITIVE

REPO = "AIwork4me/HeuristicDoc"
HEX = r"[0-9a-f]{40}"
MARKER = "\n\n## 提交校验\n"
SECTIONS = ["版本与范围", "上轮意见处理", "配对结果", "本轮验收", "复现与原始证据摘录", "失败与反例", "结论与下一步"]


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=45,
                                   stderr=subprocess.DEVNULL)


def api(endpoint, body=None):
    args = ["gh", "api", "--hostname", "github.com", "--method",
            "GET" if body is None else "PATCH", endpoint]
    data = None
    if body is not None:
        args += ["--input", "-"]
        data = json.dumps({"body": body}).encode("ascii")
    p = subprocess.run(args, cwd=ROOT, input=data, capture_output=True,
                       env=dict(os.environ, GH_HOST="github.com", GH_PROMPT_DISABLED="1"), timeout=90)
    require(p.returncode == 0, "GitHub request failed. Check gh auth status and re-read the PR.")
    return json.loads(p.stdout)


def norm(body):
    return (body or "").replace("\r\n", "\n").rstrip()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(rev, tag):
    prefix = f"{rev}:reports/{tag}/"
    md = git("show", prefix + "REVIEW.md")
    data = git("show", prefix + "results.json")
    for b in (md, data):
        require(len(b) <= 5_000_000 and b"\0" not in b and not SENSITIVE.search(b),
                "Inspect report for sensitive or binary data")
    return norm(md.decode("utf-8-sig")), data


def render(number, rev, tag):
    body, raw = snapshot(rev, tag)
    obj = json.loads(raw)
    base, measured = obj["base_sha"], obj["measured_sha"]
    for sha in (base, measured):
        require(re.fullmatch(HEX, sha) and sha in body, "Missing base or measured SHA")
    require(obj["status"] in ("COMPLETE", "PARTIAL", "BLOCKED", "FAILED") and
            f"\n状态 {obj['status']}\n" in body, "Check status in Markdown and JSON")
    require(body.startswith("# " + tag.upper() + " ") and "〔" not in body and
            MARKER.strip() not in body and rev not in body, "Check task, placeholders or self-reference")
    headings = re.findall(r"^## ([^\n]+)$", body, re.M)
    require(headings == [f"{i}. {s}" for i, s in enumerate(SECTIONS, 1)],
            "Use the seven PR_BODY.md headings and ### for subsections")
    for section in re.split(r"^## [^\n]+\n", body, flags=re.M)[1:]:
        require(section.strip(), "Section is empty")
    git("merge-base", "--is-ancestor", base, measured)
    git("merge-base", "--is-ancestor", measured, rev)
    changed = git("diff", "--name-only", "--no-renames", "-z", measured, rev).decode().split("\0")[:-1]
    require(all(p.startswith(f"reports/{tag}/") for p in changed),
            "Code changed after measurement. Recheck the measured revision.")
    require(git("show", f"{base}:task/CURRENT").decode("utf-8-sig").strip().lower() == tag,
            "The task was not active on this base")
    text = body + MARKER + (
        f"\n- PR https://github.com/{REPO}/pull/{number}\n"
        f"- base {base}\n- measured {measured}\n- head {rev}\n"
        f"- results.json SHA-256 {digest(raw)}\n"
        f"- REVIEW.md SHA-256 (UTF-8 LF, rstrip) {digest(body.encode())}")
    require(len(text.encode("utf-16-le")) // 2 <= 60000, "Shorten PR body before publication")
    return text, base


def check_pr(pr, number, branch, head, base):
    require(pr["number"] == number and pr["state"] == "open" and pr["draft"] is True
            and pr["user"]["login"].lower() == "aiwork4me"
            and pr["head"]["repo"]["full_name"] == pr["base"]["repo"]["full_name"] == REPO
            and pr["head"]["ref"] == branch and pr["head"]["sha"] == head
            and pr["base"]["sha"] == base
            and pr["html_url"] == f"https://github.com/{REPO}/pull/{number}",
            "Unexpected PR author, source, target, state or SHA. Reconcile without overwriting.")
    return norm(pr["body"])


def sync(number, write=False):
    require(number > 1, "Use an experiment draft after #1")
    require(not git("status", "--porcelain").strip(), "Commit reviewed results first")
    head = git("rev-parse", "HEAD").decode().strip()
    tag = git("show", f"{head}:task/CURRENT").decode("utf-8-sig").strip().lower()
    require(re.fullmatch(r"r[0-9]{3,5}[a-z]?", tag), "Invalid task")
    branch = f"experiment/{tag}-xtx"
    require(git("branch", "--show-current").decode().strip() == branch, "Wrong branch")
    text, base = render(number, head, tag)
    require(api("user")["login"].casefold() == "aiwork4me", "Check GitHub identity")
    endpoint = f"repos/{REPO}/pulls/{number}"

    def read():
        return check_pr(api(endpoint), number, branch, head, base)

    previous = read()
    if previous != text:
        if previous != text.split(MARKER)[0]:
            old = re.search(r"(?m)^- head (" + HEX + r")$", previous)
            require(old and MARKER in previous, "Unrecognized PR edits. Preserve and reconcile manually.")
            git("merge-base", "--is-ancestor", old[1], head)
            require(render(number, old[1], tag)[0] == previous, "Manual edits detected. Preserve them.")
        if not write:
            return "READY", text
        require(git("rev-parse", "HEAD").decode().strip() == head
                and not git("status", "--porcelain").strip() and read() == previous,
                "Checkout or PR changed. Recheck.")
        api(endpoint, text)
    require(read() == text, "Remote Markdown or PR SHA changed. Delivery unverified.")
    return "VERIFIED", text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--print-body", action="store_true")
    flags = parser.parse_args()
    try:
        result, markdown = sync(flags.pr, flags.write)
        print(result, f"https://github.com/{REPO}/pull/{flags.pr}")
        if flags.print_body and result == "VERIFIED":
            print(markdown)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit("Delivery unverified. " + str(error)) from None
