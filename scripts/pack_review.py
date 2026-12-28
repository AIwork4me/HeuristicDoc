"""Export committed code diff and approved summaries, never raw crops, profiles or predictions."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile

ALLOWED={"README.md","AGENTS.md","CONTRIBUTING.md","pyproject.toml",".gitignore",".gitattributes","LICENSE",".gitattributes","task/CURRENT"}
SENSITIVE=re.compile(rb"(?i)(?:gh[pousr]_[0-9A-Za-z]{25,}|github_pat_[0-9a-z_]{20,}|-----BEGIN (?:RSA |OPENSSH )?PRIVATE KEY|hf_[a-z0-9]{25,}|(?:[A-Z]:[\\/]|/)(?:Users|home)[\\/][^/\\ ]+[\\/])")
ROOT=Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)


def allowed(name,tag):
    if name in ALLOWED:
        return True
    if not re.fullmatch(r"[A-Za-z0-9_.\-/]+",name) or ".." in name:
        return False
    if name.startswith(f"reports/{tag}/"):
        return name.split("/")[-1] in {"REVIEW.md","trial.json","machine.json",
                "dev.json","stress.json","dev_profile.json","stress_profile.json",
                "dev_replay.json","stress_replay.json","results.json","gate.json"}
    return (name.split("/")[0] in {"docs","task","scripts","heuristicdoc","tests","prompts","config",".github"}
            and Path(name).suffix in {".py",".md",".toml",".json",".yml",".yaml",".ps1"})


def pack(base,tag):
    if not re.fullmatch("r[0-9]{3,5}[a-z]?",tag) or not re.fullmatch("[0-9a-f]{40}",base):
        raise ValueError("Use a full base commit ID and rNNN identifier")
    if git("status","--porcelain").strip():
        raise ValueError("Commit the reviewed report first")
    git("merge-base","--is-ancestor",base,"HEAD")
    head=git("rev-parse","HEAD").decode().strip()
    names=git("diff","--no-renames","--name-only","-z",base,head).decode().split("\0")[:-1]
    if f"reports/{tag}/REVIEW.md" not in names or not all(allowed(n,tag) for n in names):
        raise ValueError("Missing REVIEW.md or unexpected changed paths: "+str(names))
    patch=git("diff","--no-ext-diff","--no-textconv","--no-renames",base,head)
    files={"changes.patch":patch}
    if b"Binary files " in patch:
        raise ValueError("Binary changes require separate review")
    for name in names:
        if name.startswith(f"reports/{tag}/") and (ROOT/name).exists():
            files[name]=git("show",head+":"+name)
    if any(len(b)>5_000_000 or SENSITIVE.search(b) or b"\0" in b for b in files.values()):
        raise ValueError("Size, binary, credential or personal path check failed. Inspect manually.")
    manifest=dict(round=tag,base=base,head=head,files={s:hashlib.sha256(b).hexdigest()
                                                      for s,b in files.items()})
    out=ROOT/"review"/f"{tag}-{head[:10]}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out,"x",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(manifest,indent=2))
        for name,data in files.items():
            z.writestr(name,data)
    print("Inspect content before sharing:",out)
    return out


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--base",required=True)
    p.add_argument("--round",required=True)
    opts=p.parse_args()
    pack(opts.base,opts.round)
