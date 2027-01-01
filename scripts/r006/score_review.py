"""Private scoring review preparation/inspection for R006 rocm_score runs."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'task' / 'R006' / 'support'))
import rocm_score
import rocm_metrics
import official_doctor


def load(p):
    return rocm_score.load(Path(p))


def prepare(a):
    run = load(a.run / 'run.json')
    if run.get('status') != 'NEEDS_REVIEW' or run.get('exit_code') != 0:
        raise ValueError('run is not ready for review')
    if rocm_score.sha(rocm_score.read(a.run / 'eval.log')) != run.get('log_sha256'):
        raise ValueError('eval log changed')
    files = {'metric_result': a.metric, 'stage_execution': a.stage}
    if a.summary:
        files['run_summary'] = a.summary
    prefixes = set()
    for k, p in files.items():
        suffix = '_' + k + '.json'
        if not p.name.endswith(suffix):
            raise ValueError('wrong artifact suffix')
        prefixes.add((p.resolve().parent, p.name[:-len(suffix)]))
    if len(prefixes) != 1:
        raise ValueError('artifacts from different runs')
    review = {'run_sha256': rocm_score.sha(rocm_score.read(a.run / 'run.json')),
              'reviewed_by': '', 'artifacts': {k: rocm_score.sha(rocm_score.read(p)) for k, p in files.items()},
              'checks': {k: False for k in ('fresh_outputs', 'correct_checkout', 'actual_gt_and_pred',
                                           'official_config', 'real_cdm', 'no_skips',
                                           'counts_reconciled', 'logs_reviewed', 'empty_outputs_traced')}}
    rocm_score.save(a.out, review)
    print('review template', a.out)


def inspect(a):
    run = load(a.run / 'run.json')
    metric = load(a.metric)
    stage = load(a.stage)
    summary = load(a.summary) if a.summary else None
    result = rocm_metrics.evaluate(metric, stage, summary, run['inputs']['pages'])
    log = (a.run / 'eval.log').read_bytes().decode('utf8', 'replace')
    out = {'run_status': run.get('status'), 'exit_code': run.get('exit_code'),
           'arm': run.get('arm'), 'inputs': run.get('inputs'), 'evaluation': result,
           'log_bytes': len(log),
           'log_has_traceback': 'Traceback' in log,
           'log_cdm_mentions': log.lower().count('cdm'),
           'artifact_paths': {'metric': str(a.metric), 'stage': str(a.stage),
                              'summary': str(a.summary) if a.summary else None}}
    print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('prepare', 'inspect'):
        p = sub.add_parser(name)
        p.add_argument('--run', type=Path, required=True)
        p.add_argument('--metric', type=Path, required=True)
        p.add_argument('--stage', type=Path, required=True)
        p.add_argument('--summary', type=Path)
        p.add_argument('--out', type=Path) if name == 'prepare' else p.add_argument('--out', type=Path, required=False)
    a = ap.parse_args()
    {'prepare': prepare, 'inspect': inspect}[a.cmd](a)


if __name__ == '__main__':
    main()
