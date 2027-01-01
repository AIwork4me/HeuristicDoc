"""Apply an explicitly authorized offline attribution repair proposal to one page.

No model, GPU, network or score. This is the only tool that adds the repaired trace/P0R.md
and closes the claimed ledger slot. It never edits events.jsonl, objects or model outputs.
Dry-run validation is read-only; real apply requires the exact --confirm token.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.r006 import capture
from scripts.r006.core import canonical, file_sha, sha, write_json
from scripts.r006.ledger import Ledger

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'task' / 'R006' / 'support'))
import repair_contract as rc

CONFIRMATION = 'APPLY_OFFLINE_ATTRIBUTION_REPAIR'


def _read(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError('missing or linked ' + path.name)
    return path.read_bytes()


def validate_apply(evidence, plan_path, ledger_root, uid, stage, proposal, proposal_sha):
    evidence, plan_path, proposal = Path(evidence), Path(plan_path), Path(proposal)
    receipt_raw = _read(proposal / 'repair-receipt.json')
    if sha(receipt_raw) != proposal_sha:
        raise ValueError('proposal receipt sha mismatch')
    receipt = json.loads(receipt_raw)
    if receipt.get('status') != 'PROPOSAL_ONLY_NOT_APPLIED':
        raise ValueError('proposal status mismatch')
    if receipt.get('no_model_calls') is not True or receipt.get('evidence_modified') is not False:
        raise ValueError('proposal flags mismatch')
    if (receipt.get('contract') or {}).get('check_page') != 'PASS':
        raise ValueError('proposal contract flag missing')
    plan_sha = file_sha(plan_path)
    plan = json.loads(plan_path.read_text(encoding='utf8'))
    if plan.get('phase') != 'full' or uid not in plan.get('pages', {}) or uid not in plan.get('order', []):
        raise ValueError('plan binding mismatch')
    ref = plan['pages'][uid]
    slot = capture.stage_slot(stage, plan['order'].index(uid))
    if (receipt.get('uid') != uid or receipt.get('slot') != slot or receipt.get('stage') != stage
            or receipt.get('plan_sha256') != plan_sha or receipt.get('run_id') != plan['run_id']
            or receipt.get('config_sha256') != plan['config_sha256']
            or receipt.get('model_sha256') != plan['model_sha256']):
        raise ValueError('proposal binding mismatch')
    run = json.loads(_read(evidence / 'run.json'))
    if (run.get('status') != 'incomplete' or run.get('stage') != stage
            or run.get('run_id') != plan['run_id'] or run.get('plan_sha256') != plan_sha):
        raise ValueError('capture run binding mismatch')
    run_evidence = receipt.get('evidence') or {}
    original_events = evidence / 'events.jsonl'
    if file_sha(original_events) != run_evidence.get('events_file_sha256'):
        raise ValueError('original events changed since proposal')
    folder = evidence / uid
    p0 = _read(folder / 'P0.md')
    result_bytes = _read(folder / 'result.json')
    if sha(p0) != run_evidence.get('P0_md_sha256') or sha(result_bytes) != run_evidence.get('result_json_sha256'):
        raise ValueError('original page outputs changed since proposal')
    for name in ('trace.json', 'P0R.md', 'repair-receipt.json', 'repaired-events.jsonl',
                 'apply-receipt.json'):
        if (folder / name).exists():
            raise ValueError('page already has ' + name)
    if any(folder.glob('response-*.json')):
        raise ValueError('page already has response files')
    ledger = Ledger(ledger_root)
    slot_path = Path(ledger_root) / 'slots' / (slot + '.json')
    result_path = Path(ledger_root) / 'results' / (slot + '.json')
    if not slot_path.is_file() or slot_path.is_symlink():
        raise ValueError('slot is not claimed')
    if result_path.exists():
        raise ValueError('slot already finished')
    slot_meta = (json.loads(_read(slot_path)).get('meta') or {})
    if (slot_meta.get('uid') != uid or slot_meta.get('run_id') != plan['run_id']
            or slot_meta.get('stage') != stage or slot_meta.get('name') != ref['name']
            or slot_meta.get('image_sha256') != ref['image_sha256']
            or slot_meta.get('plan_sha256') != plan_sha):
        raise ValueError('slot metadata mismatch')
    trace_raw = _read(proposal / 'trace.json')
    row = json.loads(trace_raw)
    if sha(trace_raw) != (receipt.get('corrected') or {}).get('trace_sha256'):
        raise ValueError('proposal trace sha mismatch')
    if row.get('uid') != uid or row.get('terminal') != 'ok' or row.get('action') != 'identity':
        raise ValueError('proposal trace target mismatch')
    proposal_p0 = _read(proposal / 'P0.md')
    proposal_p0r = _read(proposal / 'P0R.md')
    if proposal_p0 != p0 or proposal_p0r != p0 or row.get('md_sha256') != sha(p0):
        raise ValueError('proposal Markdown differs from original P0')
    repaired_events_raw = _read(proposal / 'repaired-events.jsonl')
    repaired_events = [json.loads(line) for line in repaired_events_raw.splitlines() if line.strip()]
    corrected_sha = sha(canonical(repaired_events))
    if (corrected_sha != (receipt.get('corrected') or {}).get('events_canonical_sha256')
            or corrected_sha != (row.get('primary') or {}).get('events_sha256')):
        raise ValueError('repaired event view mismatch')
    responses = (row.get('primary') or {}).get('responses') or {}
    response_files = {}
    for region, expected in responses.items():
        raw = _read(proposal / ('response-' + region + '.json'))
        if sha(raw) != expected:
            raise ValueError('proposal response file mismatch ' + region)
        response_files['response-' + region + '.json'] = raw
    if rc.check_page(plan, uid, ref, proposal, row, pending_judgment=True) != 'OK':
        raise ValueError('proposal page contract failed')
    writes = {'P0R.md': proposal_p0r, 'trace.json': trace_raw,
              'repair-receipt.json': receipt_raw, 'repaired-events.jsonl': repaired_events_raw}
    writes.update(response_files)
    return {'plan': plan, 'plan_sha': plan_sha, 'ref': ref, 'slot': slot, 'ledger': ledger,
            'receipt': receipt, 'receipt_raw': receipt_raw, 'row': row, 'trace_raw': trace_raw,
            'writes': writes, 'folder': folder, 'slot_path': slot_path, 'result_path': result_path}


def apply_repair(evidence, plan_path, ledger_root, uid, stage, proposal, proposal_sha,
                 confirmation=None, dry_run=False):
    if not dry_run and confirmation != CONFIRMATION:
        raise ValueError('explicit confirmation token required')
    ctx = validate_apply(evidence, plan_path, ledger_root, uid, stage, proposal, proposal_sha)
    if dry_run:
        return {'status': 'DRY_RUN_VALID', 'slot': ctx['slot'], 'uid': uid,
                'would_write': sorted(list(ctx['writes']) + ['apply-receipt.json']),
                'ledger_finish': ctx['slot'], 'proposal_receipt_sha256': proposal_sha,
                'trace_sha256': sha(ctx['trace_raw'])}
    folder = ctx['folder']
    apply_receipt = {
        'schema': 'hd.r006.repair-apply.v1', 'status': 'APPLIED',
        'applied_utc': capture.utc(), 'confirmation': confirmation,
        'uid': uid, 'slot': ctx['slot'], 'stage': stage, 'plan_sha256': ctx['plan_sha'],
        'run_id': ctx['plan']['run_id'], 'proposal_receipt_sha256': proposal_sha,
        'proposal_trace_sha256': sha(ctx['trace_raw']),
        'original_events_sha256': ctx['receipt']['evidence']['events_file_sha256'],
        'original_P0_md_sha256': sha(ctx['writes']['P0R.md']),
        'events_jsonl_modified': False, 'model_calls': 0,
        'written_files': {name: sha(data) for name, data in sorted(ctx['writes'].items())}
    }
    for name, data in sorted(ctx['writes'].items()):
        with (folder / name).open('xb') as stream:
            stream.write(data)
    write_json(folder / 'apply-receipt.json', apply_receipt)
    if rc.check_page(ctx['plan'], uid, ctx['ref'], folder, ctx['row'], pending_judgment=True) != 'OK':
        raise ValueError('applied page contract failed')
    ctx['ledger'].finish(ctx['slot'], {
        'uid': uid, 'name': ctx['ref']['name'], 'case': ctx['row']['case'],
        'terminal': ctx['row']['terminal'], 'action': ctx['row']['action'],
        'md_sha256': ctx['row']['md_sha256'], 'capture_sha256': ctx['row']['capture_sha256'],
        'attempts': 1, 'offline_repair': {
            'proposal_receipt_sha256': proposal_sha,
            'trace_sha256': sha(ctx['trace_raw']),
            'apply_receipt_sha256': file_sha(folder / 'apply-receipt.json')}})
    return {'status': 'APPLIED', 'slot': ctx['slot'], 'uid': uid,
            'apply_receipt_sha256': file_sha(folder / 'apply-receipt.json'),
            'trace_sha256': sha(ctx['trace_raw'])}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--evidence', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--ledger', type=Path, required=True)
    ap.add_argument('--uid', required=True)
    ap.add_argument('--stage', choices=('full', 'full2'), required=True)
    ap.add_argument('--proposal', type=Path, required=True)
    ap.add_argument('--proposal-sha', required=True)
    ap.add_argument('--confirm', default=None)
    ap.add_argument('--check-only', action='store_true')
    args = ap.parse_args()
    try:
        result = apply_repair(args.evidence, args.plan, args.ledger, args.uid, args.stage,
                              args.proposal, args.proposal_sha, args.confirm, args.check_only)
    except (OSError, ValueError, LookupError, TypeError, KeyError, AttributeError) as exc:
        print('Repair apply rejected:', type(exc).__name__, str(exc)[:300], file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
