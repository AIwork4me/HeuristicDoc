"""Load a frozen self-contained policy source from git for audit replay."""
from __future__ import annotations

import hashlib
import subprocess
import types

from .common import ROOT


def load_policy_text_at_commit(commit, relative_path):
    raw = subprocess.check_output(
        ["git", "-C", str(ROOT), "show", f"{commit}:{relative_path}"],
        stderr=subprocess.DEVNULL,
    )
    return raw.decode("utf-8")


def load_policy_at_commit(commit, relative_path, module_name):
    source = load_policy_text_at_commit(commit, relative_path)
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    module = types.ModuleType(module_name)
    module.__file__ = relative_path
    exec(compile(source, relative_path, "exec"), module.__dict__)
    return module.predict_order, digest, source
