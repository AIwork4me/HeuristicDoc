"""Export sealed P0R Markdown and run statistics from captured per-page evidence."""
import argparse
import json
import shutil
from pathlib import Path

from scripts.r006.core import file_sha, sha, write_json


def encode(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf8')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--evidence', type=Path, required=True)
    ap.add_argument('--manifest', type=Path, required=True)
    ap.add_argument('--sealed', type=Path, required=True)
    ap.add_argument('--stats', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    manifest = json.loads(a.manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, list) or len(manifest) != 1651:
        raise ValueError('full private manifest required')
    if a.sealed.exists():
        raise ValueError('use a fresh sealed directory')
    a.sealed.mkdir(parents=True)
    rows, by_name, stats = [], {}, []
    for ref in manifest:
        uid, name = ref['uid'], ref['name']
        folder = a.evidence / uid
        trace = json.loads((folder / 'trace.json').read_text(encoding='utf8'))
        if trace['uid'] != uid or trace['image_sha256'] != ref['image_sha256'] or trace['name'] != name:
            raise ValueError('trace binding mismatch')
        if trace['terminal'] not in ('ok', 'natural_empty'):
            raise ValueError('unresolved page in full evidence')
        data = (folder / 'P0R.md').read_bytes()
        if trace['terminal'] == 'ok' and not data.decode('utf-8-sig').strip():
            raise ValueError('empty non-natural prediction')
        if trace['terminal'] == 'natural_empty' and data != b'':
            raise ValueError('natural empty is not zero-byte')
        target_name = Path(name).stem + '.md'
        if target_name in by_name:
            raise ValueError('duplicate target name')
        (a.sealed / target_name).write_bytes(data)
        by_name[target_name] = sha(data)
        action = trace.get('action')
        status = 'ok' if action == 'identity' and trace['terminal'] == 'ok' else 'fallback:' + str(action)
        stats.append({'image': name, 'status': status, 'attempts': 1,
                      'seconds': round((trace.get('ms', 0) + trace.get('recovery_ms', 0)) / 1000.0, 6),
                      'uid': uid})
        rows.append({'uid': uid, 'name': name, 'image_sha256': ref['image_sha256'],
                     'terminal': trace['terminal'], 'action': action, 'md_sha256': sha(data),
                     'capture_sha256': trace['capture_sha256'], 'image_sha256_ok': True})
    run_stats = {'schema_version': 1, 'count': len(stats),
                 'ok': sum(1 for s in stats if s['status'] == 'ok'),
                 'fail': 0, 'fallback': sum(1 for s in stats if s['status'] != 'ok'),
                 'limit_pages': None, 'engine': 'windows-hip', 'stats': stats}
    write_json(a.stats, run_stats)
    summary = {'pages': len(rows), 'ok': run_stats['ok'], 'fallback': run_stats['fallback'],
               'empty': sum(1 for r in rows if r['terminal'] == 'natural_empty'),
               'predictions_sha256': sha(encode(by_name)),
               'stats_sha256': file_sha(a.stats), 'rows_sha256': sha(encode(rows))}
    write_json(a.out, summary)
    print(json.dumps(summary, sort_keys=True))


if __name__ == '__main__':
    main()
