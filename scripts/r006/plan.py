"""Private R006 plan/lock builders. Public code only; never emits labels or page content."""
import argparse
import json
import os
from pathlib import Path

from scripts import r002_baseline as b0
from scripts.r006.core import (ROOT, config_sha256, file_sha, model_sha256, packages, sha,
                               uid_for_name, write_json)


def encode(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf8')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def fingerprint(args):
    assets = args.assets.resolve(strict=True)
    server = args.server.resolve(strict=True)
    rocm = args.rocm_repo.resolve(strict=True)
    cfg = b0.pipeline_options(assets, args.port)
    argv = b0.server_args(argparse.Namespace(server=server, assets=assets, port=args.port,
                                              hip_device=args.hip_device))
    pkgs = packages()
    compat_cli = server.parent / 'llama-mtmd-cli.exe'
    if not compat_cli.is_file():
        raise ValueError('llama-mtmd-cli.exe missing next to llama-server.exe')
    model_sha, model_desc = model_sha256(assets, server, rocm)
    config_sha, config_desc = config_sha256(cfg, argv, pkgs, args.port, compat_cli=compat_cli)
    out = {'config_sha256': config_sha, 'model_sha256': model_sha,
           'config_description': config_desc, 'model_description': model_desc,
           'assets_lock': b0.verify(assets), 'rocm_commit': b0.commit(rocm),
           'compat_cli_sha256': file_sha(compat_cli),
           'code_commit': b0.commit(ROOT)}
    write_json(args.out, out)
    print(json.dumps({k: out[k] for k in ('config_sha256', 'model_sha256')}))


def build_plan(args):
    manifest = read_json(args.manifest)
    if not isinstance(manifest, list):
        raise ValueError('manifest must be the private omni_plan list')
    issues = read_json(args.issue_map) if args.issue_map else {}
    allowed = set(issues) if issues else {p['uid'] for p in manifest}
    pages = []
    for row in manifest:
        if row['uid'] not in allowed:
            continue
        pages.append({'uid': row['uid'], 'name': row['name'], 'image_sha256': row['image_sha256'],
                      'issue': issues.get(row['uid'], 'NORMAL')})
    if args.phase == 'five' and len(pages) != 5:
        raise ValueError('five plan needs 5 pages')
    if args.phase == 'full' and len(pages) != 1651:
        raise ValueError('full plan needs 1651 pages')
    plan = {'phase': args.phase, 'run_id': args.run_id, 'config_sha256': args.config_sha256,
            'model_sha256': args.model_sha256,
            'pages': {p['uid']: {'name': p['name'], 'image_sha256': p['image_sha256'],
                                  'issue': p['issue']} for p in pages},
            'order': [p['uid'] for p in pages]}
    for key in ('run_id', 'config_sha256', 'model_sha256'):
        if len(plan[key]) != 64 or any(c not in '0123456789abcdef' for c in plan[key]):
            raise ValueError(key + ' must be 64 lowercase hex')
    write_json(args.out, plan)
    print('plan', args.phase, len(pages), 'sha256', file_sha(args.out))


def build_full_lock(args):
    plan = read_json(args.plan)
    if plan.get('phase') != 'full' or len(plan.get('pages', {})) != 1651:
        raise ValueError('full plan required')
    manifest_sha = file_sha(args.manifest)
    trial_sha = file_sha(args.trial)
    gate_sha = file_sha(args.gate)
    lock = {'phase': 'full', 'run_id': plan['run_id'],
            'config_sha256': plan['config_sha256'], 'model_sha256': plan['model_sha256'],
            'manifest_sha256': manifest_sha, 'trial_sha256': trial_sha,
            'gate_sha256': gate_sha, 'full_plan_sha256': file_sha(args.plan)}
    write_json(args.out, lock)
    print('full lock sha256', file_sha(args.out))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    fp = sub.add_parser('fingerprint')
    fp.add_argument('--assets', type=Path, required=True)
    fp.add_argument('--server', type=Path, required=True)
    fp.add_argument('--rocm-repo', type=Path, required=True)
    fp.add_argument('--hip-device', default='ROCm0')
    fp.add_argument('--port', type=int, default=8118)
    fp.add_argument('--out', type=Path, required=True)
    bp = sub.add_parser('build-plan')
    bp.add_argument('--manifest', type=Path, required=True)
    bp.add_argument('--issue-map', type=Path)
    bp.add_argument('--phase', choices=('five', 'full'), required=True)
    for name in ('run-id', 'config-sha256', 'model-sha256'):
        bp.add_argument('--' + name, required=True)
    bp.add_argument('--out', type=Path, required=True)
    bl = sub.add_parser('build-full-lock')
    bl.add_argument('--plan', type=Path, required=True)
    bl.add_argument('--manifest', type=Path, required=True)
    bl.add_argument('--trial', type=Path, required=True)
    bl.add_argument('--gate', type=Path, required=True)
    bl.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    {'fingerprint': fingerprint, 'build-plan': build_plan, 'build-full-lock': build_full_lock}[a.cmd](a)


if __name__ == '__main__':
    main()
