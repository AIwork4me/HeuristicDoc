"""Persistent cross-process slot ledger. Claiming is atomic and never reusable."""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from scripts.r006.core import sha, write_json


def utc():
    return datetime.now(timezone.utc).isoformat()


class Ledger:
    def __init__(self, root):
        self.root = Path(root)
        self.slots = self.root / 'slots'
        self.results = self.root / 'results'
        self.slots.mkdir(parents=True, exist_ok=True)
        self.results.mkdir(parents=True, exist_ok=True)
        self.events = self.root / 'events.jsonl'

    def _append(self, rec):
        with self.events.open('a', encoding='utf8') as f:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + '\n')
            f.flush()
            os.fsync(f.fileno())

    def claim(self, slot_id, meta):
        path = self.slots / (slot_id + '.json')
        payload = json.dumps({'slot': slot_id, 'status': 'started', 'started_utc': utc(),
                              'meta': meta}, ensure_ascii=False, sort_keys=True).encode('utf8')
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, 'wb') as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        self._append({'event': 'claim', 'slot': slot_id, 'utc': utc(), 'meta': meta,
                      'bytes_sha256': sha(payload)})
        return path

    def claimed(self, slot_id):
        return (self.slots / (slot_id + '.json')).exists()

    def finish(self, slot_id, result):
        path = self.results / (slot_id + '.json')
        payload = json.dumps({'slot': slot_id, 'status': 'finished', 'finished_utc': utc(),
                              'result': result}, ensure_ascii=False, sort_keys=True).encode('utf8')
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        with os.fdopen(fd, 'wb') as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        self._append({'event': 'finish', 'slot': slot_id, 'utc': utc(),
                      'result_sha256': sha(payload)})
        return path
