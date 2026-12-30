"""R004 · permanent closure of the real-model capture entry (committed; independent of the ledger).

R004 was a one-shot diagnosis. Its 12 ledger-locked page attempts were consumed on 2026-12-30
(run ``b1r4-6c8f3b9800``). The ledger alone cannot make that final: a lost ledger can be
re-initialised, a path switched, an older copy restored or a reconcile pointed at an empty
directory, and each of those shows the full allowance again. So the decision lives in a file
that is committed with the code (``config/r004/seal.json``) and is checked before anything else
in the capture path — before device enumeration, asset verification, model loading, the server
or inference. Un-sealing is a visible, reviewable Git change, never a local file operation.

The validator is fail-closed: a missing, unreadable, malformed or internally inconsistent seal
is refused exactly like a sealed one (``seal_missing`` / ``seal_invalid``).
"""
from __future__ import annotations

from pathlib import Path

from scripts.r004.ledger import LIMIT_DEV, Refused, canonical, sha256_bytes

SCHEMA = "hd.r004.seal.v1"
STATES = ("open", "sealed")
ROOT = Path(__file__).resolve().parents[2]
SEAL_FILE = ROOT / "config" / "r004" / "seal.json"


def validate(spec):
    """Structural check of a seal. Returns the dict; raises Refused on any doubt."""
    if not isinstance(spec, dict):
        raise Refused("seal_invalid", "seal is not an object")
    if spec.get("schema") != SCHEMA:
        raise Refused("seal_invalid", "seal schema")
    if spec.get("capture") not in STATES:
        raise Refused("seal_invalid", f"capture state {spec.get('capture')!r}")
    limit, used = spec.get("limit_dev_attempts"), spec.get("consumed_dev_attempts")
    for name, v in (("limit_dev_attempts", limit), ("consumed_dev_attempts", used), ("remaining", spec.get("remaining"))):
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise Refused("seal_invalid", f"{name} must be a non-negative integer")
    if limit != LIMIT_DEV:
        raise Refused("seal_invalid", "limit_dev_attempts differs from the locked 12")
    if used > limit or spec["remaining"] != limit - used:
        raise Refused("seal_invalid", "consumed / remaining do not add up to the limit")
    if spec["capture"] == "sealed" and (not isinstance(spec.get("reason"), str) or not spec["reason"].strip()):
        raise Refused("seal_invalid", "a sealed capture needs a reason")
    if spec["capture"] == "sealed" and (not isinstance(spec.get("evidence"), dict) or not spec["evidence"]):
        raise Refused("seal_invalid", "a sealed capture needs evidence")
    return spec


def load(path=None):
    """Load and validate the seal file. Any problem refuses (fail-closed)."""
    path = Path(path) if path else SEAL_FILE
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise Refused("seal_missing", "no committed seal; the capture entry cannot be opened without one") from exc
    except OSError as exc:
        raise Refused("seal_invalid", f"seal unreadable ({type(exc).__name__})") from exc
    import json
    try:
        spec = json.loads(raw.decode("utf8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise Refused("seal_invalid", f"seal is not JSON ({type(exc).__name__})") from exc
    return validate(spec)


def digest(spec):
    """Stable digest of the validated seal (for the report and the refusal message)."""
    return sha256_bytes(canonical(spec))


def assert_capture_open(path=None):
    """Call this before anything else in a real-model entry. Returns the seal when open."""
    spec = load(path)
    if spec["capture"] == "sealed":
        raise Refused("capture_sealed", f"{spec['reason']} (seal {digest(spec)[:12]})")
    return spec
