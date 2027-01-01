"""Blind grouping for R006: source-family closure plus conservative near-duplicate closure."""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r006.core import sha, write_json

SOURCE_PATTERNS = [
    re.compile(r'^(.*?)_page_\d+$', re.I),
    re.compile(r'^(.*?\.pdf)_\d+$', re.I),
    re.compile(r'^(.*?)_\d+$', re.I),
]


def source_key(name):
    stem = Path(name).stem
    for pattern in SOURCE_PATTERNS:
        m = pattern.match(stem)
        if m:
            return m.group(1).casefold()
    return stem.casefold()


def dhash(path):
    from PIL import Image
    import numpy as np
    with Image.open(path) as im:
        im = im.convert('L').resize((9, 8))
        arr = np.asarray(im, dtype=np.int16)
    bits = (arr[:, 1:] > arr[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bool(bit))
    return value


class UF:
    def __init__(self, items):
        self.p = {x: x for x in items}
    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x
    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[b] = a


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--gt', type=Path, required=True)
    ap.add_argument('--r002', type=Path, required=True)
    ap.add_argument('--images', type=Path, required=True)
    ap.add_argument('--exposed-uids', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--report', type=Path, required=True)
    ap.add_argument('--near-hamming', type=int, default=3)
    a = ap.parse_args()
    rows = json.loads(a.gt.read_text(encoding='utf-8-sig'))
    if len(rows) != 1651:
        raise ValueError('unexpected GT size')
    exposed = set(json.loads(a.exposed_uids.read_text(encoding='utf-8-sig')))
    pages = []
    for row in rows:
        name = Path(row['page_info']['image_path'].replace('\\', '/')).name
        pages.append({'name': name, 'uid': hashlib.sha256(('page\0' + name).encode('utf8')).hexdigest()})
    if exposed - {p['uid'] for p in pages}:
        raise ValueError('exposed uid not in inventory')
    uf = UF([p['uid'] for p in pages])
    by_source = defaultdict(list)
    for p in pages:
        by_source[source_key(p['name'])].append(p['uid'])
    for members in by_source.values():
        for u in members[1:]:
            uf.union(members[0], u)
    hashes, dims = {}, {}
    from PIL import Image
    for p in pages:
        path = a.images / p['name']
        hashes[p['uid']] = dhash(path)
        with Image.open(path) as im:
            dims[p['uid']] = im.size
    uids = [p['uid'] for p in pages]
    near_pairs = 0
    for i, u in enumerate(uids):
        w1, h1 = dims[u]
        r1 = w1 / max(h1, 1)
        for v in uids[i + 1:]:
            w2, h2 = dims[v]
            r2 = w2 / max(h2, 1)
            if abs(r1 - r2) > 0.02 or abs(w1 - w2) > 0.02 * max(w1, w2) or abs(h1 - h2) > 0.02 * max(h1, h2):
                continue
            if (hashes[u] ^ hashes[v]).bit_count() <= a.near_hamming:
                near_pairs += 1
                uf.union(u, v)
    clusters = defaultdict(list)
    for p in pages:
        clusters[uf.find(p['uid'])].append(p)
    groups = {}
    summary = []
    for members in clusters.values():
        member_uids = sorted(p['uid'] for p in members)
        gid = sha(('r006-group\0' + '\0'.join(member_uids)).encode('utf8'))
        status = 'exposed' if any(p['uid'] in exposed for p in members) else 'clean'
        for p in members:
            groups[p['uid']] = {'group': gid, 'status': status}
        summary.append({'group': gid, 'pages': len(members), 'status': status})
    if set(groups) != {p['uid'] for p in pages}:
        raise ValueError('group coverage lost pages')
    write_json(a.out, groups)
    counts = Counter(v['status'] for v in groups.values())
    sizes = [s['pages'] for s in summary]
    report = {'pages': len(groups), 'groups': len(summary), 'exposed_pages': counts['exposed'],
              'clean_pages': counts['clean'], 'exposed_groups': sum(1 for s in summary if s['status'] == 'exposed'),
              'clean_groups': sum(1 for s in summary if s['status'] == 'clean'),
              'source_families': len(by_source), 'near_duplicate_pairs_merged': near_pairs,
              'near_hamming_threshold': a.near_hamming, 'max_group_pages': max(sizes),
              'groups_sha256': sha(a.out.read_bytes())}
    write_json(a.report, report)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
