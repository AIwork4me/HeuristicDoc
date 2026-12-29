"""Pin and verify the official R002 BF16 GGUF pair and native Paddle layout model."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

HUB = "https://huggingface.co"
GGUF = ("PaddlePaddle/PaddleOCR-VL-1.8-GGUF", "160d75aebaf1c56c6bd3b8b195e14d2a2b9b52a2")
LAYOUT = ("PaddlePaddle/PP-DocLayoutV4", "d77d29861881a39d6ca2585a586c34d8e0caffb1")
# SHA-256 from the official HF file pages. For the two config files, verify
# the Git blob ID (or LFS SHA-256) against the pinned commit on first fetch.
FILES = {
    "gguf/PaddleOCR-VL-1.8-GGUF.gguf":
        (*GGUF, "01583c92c074f87c87b6b79f40097848fdc79c752eb312dd77dfed4af61414ac"),
    "gguf/PaddleOCR-VL-1.8-GGUF-mmproj.gguf":
        (*GGUF, "7562bdda11508e21e988791409a01b2e65a7e7dd97d8ecd5baec475ec76ab567"),
    "layout/inference.json": (*LAYOUT, None),
    "layout/inference.pdiparams":
        (*LAYOUT, "7d05848c1c8639b11c550b3579c46050079489d1dceb236e84c373ba29cbcc8b"),
    "layout/inference.yml": (*LAYOUT, None),
}
HEADER = {"schema": "heuristicdoc.r002.assets.v1", "model": "PaddleOCR-VL-1.8-0.9B",
          "layout": "PP-DocLayoutV4", "precision": "BF16"}


def _record(root, rel, etag):
    repo, revision, pin = FILES[rel]
    path = root / rel
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"Expected regular file: {rel}")
    size = path.stat().st_size
    if size == 0 or not isinstance(etag, str) or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", etag):
        raise ValueError(f"Missing bytes or invalid Hub identifier for {rel}")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if pin and pin != digest:
        raise ValueError(f"Official SHA-256 mismatch for {rel}")
    expected = digest
    if len(etag) == 40:
        # Git hashes the blob header and contents, not the contents alone.
        blob = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)
        with path.open("rb") as source:
            expected = hashlib.file_digest(source, lambda: blob).hexdigest()
    if etag != expected:
        raise ValueError(f"Hub file identifier mismatch for {rel}")
    if rel.endswith(".json") and not isinstance(json.loads(path.read_bytes()), dict):
        raise ValueError(f"Invalid Paddle graph: {rel}")
    if rel.endswith(".yml") and not re.search(
            r"(?m)^\s*model_name:\s*PP-DocLayoutV4\s*$", path.read_text(encoding="utf-8")):
        raise ValueError(f"Unexpected layout model: {rel}")
    return {"repo": repo, "revision": revision, "filename": path.name,
            "etag": etag, "sha256": digest, "bytes": size}


def endpoint() -> str:
    """Hub origin. HF_ENDPOINT may name a mirror where huggingface.co is unreachable.

    Every file is still checked against the pinned revision and the digests above.
    """
    value = os.environ.get("HF_ENDPOINT", HUB).rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.\-]+(?::[0-9]+)?", value):
        raise ValueError("HF_ENDPOINT must be a plain https origin")
    return value


def verify(root: Path) -> dict:
    """Offline replay checks the recorded provenance and all five file contents."""
    root = Path(root)
    lock = root / "lock.json"
    if root.is_symlink() or lock.is_symlink() or not lock.is_file():
        raise ValueError(f"Missing or unsafe asset lock at {root}")
    data = json.loads(lock.read_bytes())
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError("Invalid asset lock")
    records = data["files"]
    hub = data.get("endpoint")
    if not isinstance(hub, str) or not hub.startswith("https://"):
        raise ValueError("Missing or unsafe asset endpoint")
    if data != {**HEADER, "endpoint": hub, "files": records} or records.keys() != FILES.keys():
        raise ValueError("Wrong release or asset set")
    for rel, entry in records.items():
        if not isinstance(entry, dict) or entry != _record(root, rel, entry.get("etag")):
            raise ValueError(f"Asset lock mismatch for {rel}")
    for folder in ("gguf", "layout"):
        for path in (root / folder).iterdir():
            if path.relative_to(root).as_posix() not in FILES:
                raise ValueError(f"Unexpected asset: {path.name}")
    return data


def _download(rel, folder, hub):
    from huggingface_hub import get_hf_file_metadata, hf_hub_download, hf_hub_url

    repo, revision, _ = FILES[rel]
    target = folder / rel
    kwargs = dict(repo_id=repo, filename=target.name, revision=revision, endpoint=hub)
    info = get_hf_file_metadata(hf_hub_url(**kwargs), token=False)
    if info.commit_hash != revision or not info.etag or not info.size:
        raise ValueError(f"Unverifiable pinned Hub metadata for {rel}")
    source = hf_hub_download(**kwargs, token=False)
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(source, target)
    if target.stat().st_size != info.size:
        raise ValueError(f"Wrong file size for {rel}")
    return _record(folder, rel, info.etag)


def fetch(root: Path, *, offline=False) -> dict:
    """Install only into an unused directory. Never refresh a mismatched lock."""
    root = Path(root)
    if offline or root.exists() or root.is_symlink():
        return verify(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    hub = endpoint()
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        folder = Path(temp) / "assets"
        folder.mkdir()
        records = {rel: _download(rel, folder, hub) for rel in FILES}
        data = {**HEADER, "endpoint": hub, "files": records}
        (folder / "lock.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        folder.rename(root)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("models/r002"))
    parser.add_argument("--offline", action="store_true", help="Require and verify a local lock")
    args = parser.parse_args()
    print(json.dumps(fetch(args.out, offline=args.offline), indent=2))
