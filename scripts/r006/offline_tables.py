"""Offline R006 table-arm runner over sealed evidence (no model, no GT, no scoring)."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from scripts.r006 import capture, table_arms, table_evidence as te
from scripts.r006.core import file_sha, sha, write_json

DEFAULT_ARMS = ('P0', 'P2', 'A', 'B', 'F', 'V', 'F+recheck', 'V0', 'D')


def arm_slug(arm):
    return arm.replace('+', '_')


def load_event_index(root):
    by_uid = defaultdict(list)
    path = Path(root) / 'events.jsonl'
    with path.open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            by_uid[event.get('page_id')].append(event)
    return by_uid


def primary_events(root, uid, index):
    folder = Path(root) / uid
    repaired = folder / 'repaired-events.jsonl'
    if repaired.is_file() and not repaired.is_symlink():
        events = [json.loads(line) for line in repaired.read_bytes().splitlines() if line.strip()]
        if not events or any(event.get('page_id') != uid for event in events):
            raise ValueError('repaired event view does not match uid')
        return events, 'repaired-events.jsonl'
    events = [event for event in index.get(uid, []) if event.get('trial') == 1]
    if not events:
        raise ValueError('no primary events for uid')
    return events, 'events.jsonl:trial1'


def analyse_primary(root, uid, events):
    terminals = [event for event in events if event.get('stage') == 'terminal']
    if len(terminals) != 1:
        raise ValueError('primary terminal count mismatch')
    terminal_event = terminals[0]
    reason = terminal_event.get('reason')
    if terminal_event.get('state') == 'ok':
        terminal, error_text = 'ok', None
    elif terminal_event.get('state') == 'error':
        error_text = reason or 'terminal error'
        terminal = 'blank' if 'Blank Markdown' in error_text else 'error'
    else:
        raise ValueError('unexpected primary terminal state')
    result_json = Path(root) / uid / 'result.json'
    result_sha = sha(result_json.read_bytes()) if result_json.is_file() else None
    return capture.analyse(SimpleNamespace(dir=Path(root)), events, terminal, error_text,
                           None, None, 0, 0, result_sha)


def run_page(root, uid, trace, an, page_evs, arms, params_by_arm=None, model_settings=None):
    params_by_arm = params_by_arm or {}
    root = Path(root)
    sealed = (root / uid / 'P0R.md').read_bytes()
    result = {'uid': uid, 'arms': {}, 'tables': [], 'errors': []}
    try:
        tables = te.table_instances(root, uid, trace, an, page_evs)
    except Exception as exc:
        tables = []
        result['errors'].append(f'table_instances:{type(exc).__name__}: {exc}')
    if not tables:
        for arm in arms:
            result['arms'][arm] = {'md': sealed, 'changed_tables': 0}
        return result
    try:
        contents = te.all_page_contents(root, uid, trace, an)
        if model_settings is None:
            try:
                model_settings = te.header_template(root, page_evs)
            except Exception:
                model_settings = None
        base_md, _, _ = te.reassemble_page(root, uid, trace, an, page_evs, contents, model_settings)
    except Exception as exc:
        result['errors'].append(f'reassembly:{type(exc).__name__}: {exc}')
        for arm in arms:
            result['arms'][arm] = {'md': sealed, 'changed_tables': 0}
        return result
    if base_md != sealed:
        result['errors'].append('reassembly_mismatch')
        for arm in arms:
            result['arms'][arm] = {'md': sealed, 'changed_tables': 0}
        return result
    for arm in arms:
        arm_contents = dict(contents)
        changed = 0
        for table in tables:
            region = table['region']
            content = table.get('content')
            base = {'uid': uid, 'region': region, 'arm': arm,
                    'format': table.get('format'), 'parse_ok': table.get('parse_ok'),
                    'crop_available': table.get('crop_available'),
                    'input_sha256': sha(content.encode('utf8')) if isinstance(content, str) else None}
            if (not table.get('parse_ok') or not isinstance(content, str)
                    or table.get('crop_png') is None or region not in contents):
                base['skipped'] = 'unavailable_or_unparseable'
                result['tables'].append(base)
                continue
            record = dict(table_arms.run_arm(arm, content, table['crop_png'],
                                             params=params_by_arm.get(arm)))
            record.update({'uid': uid, 'region': region})
            result['tables'].append(record)
            output = record.get('output_otsl')
            if isinstance(output, str) and output != content:
                arm_contents[region] = output
                changed += 1
        try:
            md, _, _ = te.reassemble_page(root, uid, trace, an, page_evs, arm_contents, model_settings)
        except Exception as exc:
            result['errors'].append(f'reassemble_{arm}:{type(exc).__name__}: {exc}')
            md = sealed
        if arm == 'P0' and md != sealed:
            result['errors'].append('P0_mismatch')
        result['arms'][arm] = {'md': md, 'changed_tables': changed}
    return result


def run_all(evidence, plan_path, out, arms=DEFAULT_ARMS, params_by_arm=None):
    evidence, plan_path, out = Path(evidence), Path(plan_path), Path(out)
    if out.exists():
        raise ValueError('use a fresh output directory')
    plan = json.loads(plan_path.read_text(encoding='utf8'))
    if plan.get('phase') != 'full' or len(plan.get('pages', {})) != 1651:
        raise ValueError('full plan required')
    order = plan.get('order') or sorted(plan['pages'])
    arms = tuple(arms)
    for arm in arms:
        if arm not in table_arms.ARMS:
            raise ValueError('unknown arm ' + arm)
    out.mkdir(parents=True)
    for arm in arms:
        (out / 'arms' / arm_slug(arm)).mkdir(parents=True)
    index = load_event_index(evidence)
    page_rows, table_count = [], 0
    for uid in order:
        ref = plan['pages'][uid]
        folder = evidence / uid
        trace = json.loads((folder / 'trace.json').read_text(encoding='utf8'))
        if trace.get('uid') != uid or trace.get('name') != ref['name']:
            raise ValueError('trace binding mismatch')
        sealed = (folder / 'P0R.md').read_bytes()
        try:
            events, source = primary_events(evidence, uid, index)
            an = analyse_primary(evidence, uid, events)
            page = run_page(evidence, uid, trace, an, events, arms, params_by_arm)
            page_tables = page['tables']
        except Exception as exc:
            source = 'page_error'
            page = {'arms': {arm: {'md': sealed, 'changed_tables': 0} for arm in arms},
                    'tables': [], 'errors': [f'page:{type(exc).__name__}: {exc}']}
            page_tables = []
        for arm in arms:
            md = page['arms'][arm]['md']
            target = out / 'arms' / arm_slug(arm) / (Path(ref['name']).stem + '.md')
            if target.exists():
                raise ValueError('duplicate prediction target')
            target.write_bytes(md)
            page_rows.append({'uid': uid, 'name': ref['name'], 'arm': arm,
                              'md_sha256': sha(md), 'changed_tables': page['arms'][arm]['changed_tables'],
                              'errors': page['errors'], 'event_source': source})
        table_count += len(page_tables)
        with (out / 'table_records.jsonl').open('a', encoding='utf8') as f:
            for record in page_tables:
                f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n')
    with (out / 'pages.jsonl').open('x', encoding='utf8') as f:
        for row in page_rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
    summary = {'schema': 'hd.r006.offline_tables.v1', 'plan_sha256': file_sha(plan_path),
               'run_id': plan['run_id'], 'pages': len(order), 'arms': list(arms),
               'page_arm_rows': len(page_rows), 'table_arm_records': table_count,
               'errors': sorted({e for row in page_rows for e in row['errors']}),
               'params_by_arm': params_by_arm or {},
               'table_arms_defaults': {'P2': table_arms.P2_PARAMS, 'B': table_arms.B_PARAMS,
                                       'glyph': table_arms.GLYPH_PARAMS, 'D': table_arms.D_PARAMS}}
    write_json(out / 'run_summary.json', summary)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--evidence', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--arms', default=','.join(DEFAULT_ARMS))
    ap.add_argument('--params', type=Path)
    args = ap.parse_args()
    params = json.loads(args.params.read_text(encoding='utf8')) if args.params else {}
    summary = run_all(args.evidence, args.plan, args.out,
                      tuple(part.strip() for part in args.arms.split(',') if part.strip()), params)
    print(json.dumps({k: summary[k] for k in ('pages', 'arms', 'page_arm_rows', 'table_arm_records', 'errors')},
                     ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
