"""Proposal-only offline attribution repair for one R006 page.

No model, GPU, network or score. Reads an incomplete capture directory, detects a strict
duplicate (encoded image, prompt) request collision under the old R003 adapter, builds the
corrected event view in memory, and writes a NEW proposal directory. The capture directory,
events.jsonl and objects are never modified. Applying a proposal requires separate explicit
authorization and is intentionally not implemented here.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import types
from pathlib import Path

from scripts.r006 import capture
from scripts.r006.core import canonical, file_sha, sha, write_json

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'task' / 'R006' / 'support'))
import repair_contract as rc


def obj_getter(evidence):
    root = Path(evidence) / 'objects'

    def get(ref):
        path = root / ref['sha256']
        if not path.is_file() or path.is_symlink():
            raise ValueError('missing or linked object ' + ref['sha256'])
        data = path.read_bytes()
        if sha(data) != ref['sha256']:
            raise ValueError('object digest mismatch ' + ref['sha256'])
        return data

    return get


def _role_ref(event, role, fmt=None):
    for ref in event.get('objects', []):
        if ref.get('role') == role and (fmt is None or ref.get('format') == fmt):
            return ref
    raise ValueError('event lacks object role ' + role)


def _begin_info(event, get):
    spec_ref = _role_ref(event, 'request', 'json')
    spec = json.loads(get(spec_ref))
    image_ref = _role_ref(event, 'encoded_image', 'png')
    content_sha = sha(canonical({k: v for k, v in spec.items() if k not in ('region', 'attempt')}))
    query = None
    for message in spec.get('messages', []):
        for part in message.get('content', []):
            if part.get('type') == 'text':
                query = part.get('text')
    if query is None:
        raise ValueError('request spec lacks text query')
    return {'seq': event['seq'], 'event_id': event['event_id'],
            'request_id': event.get('request_id'), 'attempt': event.get('attempt'),
            'regions': list(event.get('regions') or []),
            'encoded_sha256': image_ref['sha256'], 'spec_sha256': spec_ref['sha256'],
            'spec_content_sha256': content_sha, 'query': query,
            'model': spec.get('model'), 'image_format': spec.get('image_format')}


def _response_info(event, get):
    raw_ref = _role_ref(event, 'raw_response', 'json')
    raw = get(raw_ref)
    payload = json.loads(raw)
    choices = payload.get('choices') or []
    if len(choices) != 1:
        raise ValueError('response is not exactly one choice')
    content = (choices[0].get('message') or {}).get('content')
    if not isinstance(content, str):
        raise ValueError('response content is not text')
    return {'seq': event['seq'], 'event_id': event['event_id'],
            'request_id': event.get('request_id'), 'attempt': event.get('attempt'),
            'regions': list(event.get('regions') or []),
            'raw_json_sha256': raw_ref['sha256'], 'raw_json_bytes': len(raw),
            'content': content, 'content_sha256': sha(content.encode('utf8'))}


def plan_correction(events, entries, raw_results, get):
    """Return the strict single-collision correction or raise ValueError."""
    begins, responses, skipped, response_errors = {}, {}, [], []
    for event in events:
        if event.get('stage') == 'request' and event.get('state') == 'begin':
            begins.setdefault((event.get('request_id'), event.get('attempt')), []).append(event)
        elif event.get('stage') == 'response' and event.get('state') == 'ok':
            responses.setdefault((event.get('request_id'), event.get('attempt')), []).append(event)
        elif event.get('stage') == 'request' and event.get('state') == 'skipped':
            skipped.append(event)
        elif event.get('stage') == 'response' and event.get('state') == 'error':
            response_errors.append(event)
    if response_errors:
        raise ValueError('page has response errors; not an attribution-only repair')
    duplicate_keys = [key for key, value in begins.items() if len(value) > 1]
    if len(duplicate_keys) != 1:
        raise ValueError('expected exactly one duplicated request id')
    dup_key = duplicate_keys[0]
    if dup_key[1] != 1 or len(skipped) != 1:
        raise ValueError('expected one attempt-1 duplicate and one skipped request')
    dup_begins = sorted(begins[dup_key], key=lambda e: e['seq'])
    dup_responses = sorted(responses.get(dup_key, []), key=lambda e: e['seq'])
    if len(dup_begins) != 2 or len(dup_responses) != 2:
        raise ValueError('expected exactly two begins and two responses for the duplicate id')
    skip = skipped[0]
    missing_rid = skip.get('request_id')
    if not isinstance(missing_rid, str) or not missing_rid:
        raise ValueError('skipped request lacks request id')
    if any(key[0] == missing_rid for key in begins) or any(key[0] == missing_rid for key in responses):
        raise ValueError('skipped request id also has dispatched events')
    b_infos = sorted((_begin_info(e, get) for e in dup_begins), key=lambda x: x['seq'])
    r_infos = sorted((_response_info(e, get) for e in dup_responses), key=lambda x: x['seq'])
    if len({x['encoded_sha256'] for x in b_infos}) != 1 or len({x['query'] for x in b_infos}) != 1:
        raise ValueError('duplicated requests do not have identical crop bytes and query')
    if len({x['spec_content_sha256'] for x in b_infos}) != 1:
        raise ValueError('duplicated request payloads differ')
    if len({x['content_sha256'] for x in r_infos}) != 1:
        raise ValueError('duplicated response contents differ')
    dup_regions = {tuple(e.get('regions') or []) for e in dup_begins + dup_responses}
    if len(dup_regions) != 1 or len(next(iter(dup_regions))) != 1:
        raise ValueError('duplicated requests do not share exactly one region label')
    dup_region = next(iter(dup_regions))[0]
    obligations = ['r%d' % j for j in sorted(entries)]
    if dup_region not in obligations:
        raise ValueError('duplicated region is not an obligation')
    if set(raw_results) != set(obligations):
        raise ValueError('raw_results do not cover exactly the obligations')
    ok_by_region = {}
    for key, events_for_key in responses.items():
        for event in events_for_key:
            for region in event.get('regions') or []:
                ok_by_region.setdefault(region, []).append(event)
    missing_regions = [r for r in obligations if r not in ok_by_region]
    if len(missing_regions) != 1:
        raise ValueError('expected exactly one missing response region')
    missing_region = missing_regions[0]
    for region in obligations:
        if region in (dup_region, missing_region):
            continue
        if len(ok_by_region.get(region, [])) != 1:
            raise ValueError('non-duplicate region does not have exactly one response: ' + region)
    if len(ok_by_region.get(dup_region, [])) != 2:
        raise ValueError('duplicated region does not have exactly two responses')
    entry_dup = entries[int(dup_region[1:])]
    entry_missing = entries[int(missing_region[1:])]
    for entry in (entry_dup, entry_missing):
        if entry.get('crop_sha256') != b_infos[0]['encoded_sha256']:
            raise ValueError('entry crop differs from duplicated request image')
        if entry.get('prompt') != b_infos[0]['query']:
            raise ValueError('entry prompt differs from duplicated request query')
    if entry_dup.get('pixel_key') != entry_missing.get('pixel_key'):
        raise ValueError('duplicated entries have different pixel keys')
    if raw_results[missing_region] is None or raw_results[missing_region] != raw_results[dup_region]:
        raise ValueError('raw_results for the two regions differ')
    if r_infos[0]['content'] != raw_results[dup_region]:
        raise ValueError('saved response text differs from raw_results')
    for begin, response in zip(b_infos, r_infos):
        if not begin['seq'] < response['seq']:
            raise ValueError('response precedes its paired request')
    if not (b_infos[0]['seq'] < b_infos[1]['seq'] and r_infos[0]['seq'] < r_infos[1]['seq']):
        raise ValueError('duplicate event order is not deterministic')
    correction = {'duplicate_request_id': dup_key[0], 'attempt': dup_key[1],
                  'duplicate_region': dup_region, 'missing_request_id': missing_rid,
                  'missing_region': missing_region, 'encoded_sha256': b_infos[0]['encoded_sha256'],
                  'query': b_infos[0]['query'], 'pixel_key': entry_dup.get('pixel_key'),
                  'request_spec_content_sha256': b_infos[0]['spec_content_sha256'],
                  'request_spec_object_sha256': [x['spec_sha256'] for x in b_infos],
                  'response_content_sha256': r_infos[0]['content_sha256'],
                  'response_text_bytes': len(r_infos[0]['content'].encode('utf8')),
                  'response_raw_json_sha256': [x['raw_json_sha256'] for x in r_infos],
                  'response_raw_json_bytes': [x['raw_json_bytes'] for x in r_infos],
                  'raw_results_region_equal': True,
                  'pairs': [{'begin_seq': b['seq'], 'begin_event_id': b['event_id'],
                             'response_seq': r['seq'], 'response_event_id': r['event_id'],
                             'response_raw_json_sha256': r['raw_json_sha256']}
                            for b, r in zip(b_infos, r_infos)],
                  'skipped_event': {'seq': skip['seq'], 'event_id': skip['event_id'],
                                    'request_id': skip.get('request_id'),
                                    'regions': list(skip.get('regions') or []),
                                    'reason': skip.get('reason')}}
    return correction


def apply_correction(events, correction):
    """Return corrected copies of the page events; original events are untouched."""
    corrected = copy.deepcopy(events)
    by_seq = {e['seq']: e for e in corrected}
    pairs = correction['pairs']
    first_begin = by_seq[pairs[0]['begin_seq']]
    first_response = by_seq[pairs[0]['response_seq']]
    second_begin = by_seq[pairs[1]['begin_seq']]
    second_response = by_seq[pairs[1]['response_seq']]
    first_begin['request_id'] = correction['missing_request_id']
    first_begin['attempt'] = 1
    first_begin['regions'] = [correction['missing_region']]
    first_response['request_id'] = correction['missing_request_id']
    first_response['attempt'] = 1
    first_response['regions'] = [correction['missing_region']]
    first_response['parents'] = [first_begin['event_id']]
    second_response['parents'] = [second_begin['event_id']]
    removed = {correction['skipped_event']['event_id']: by_seq[correction['skipped_event']['seq']]}
    kept = [e for e in corrected if e['event_id'] not in removed]

    def expand(parents):
        out = []
        for parent in parents or []:
            if parent in removed:
                out.extend(removed[parent].get('parents') or [])
            else:
                out.append(parent)
        return out

    for event in kept:
        if 'parents' in event:
            event['parents'] = expand(event.get('parents'))
    return kept


def _load_page_events(evidence, uid):
    path = Path(evidence) / 'events.jsonl'
    if not path.is_file() or path.is_symlink():
        raise ValueError('events.jsonl required')
    out = []
    with path.open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get('page_id') == uid:
                out.append(event)
    if not out:
        raise ValueError('no events for uid')
    return out


def propose(evidence, plan_path, ledger, uid, stage, out):
    evidence = Path(evidence)
    plan_path = Path(plan_path)
    ledger = Path(ledger)
    out = Path(out)
    if out.exists():
        raise ValueError('proposal output must be fresh')
    if out.resolve().is_relative_to(evidence.resolve()):
        raise ValueError('proposal must be outside the capture directory')
    plan = json.loads(plan_path.read_text(encoding='utf8'))
    if plan.get('phase') != 'full' or uid not in plan.get('pages', {}) or uid not in plan.get('order', []):
        raise ValueError('full plan must contain uid')
    ref = plan['pages'][uid]
    run = json.loads((evidence / 'run.json').read_text(encoding='utf8'))
    if run.get('run_id') != plan['run_id'] or run.get('stage') != stage:
        raise ValueError('run binding mismatch')
    for key in ('config_sha256', 'model_sha256'):
        if run.get(key) != plan.get(key):
            raise ValueError(key + ' mismatch')
    if run.get('status') != 'incomplete':
        raise ValueError('run is not incomplete')
    order_index = plan['order'].index(uid)
    slot = capture.stage_slot(stage, order_index)
    slot_path = ledger / 'slots' / (slot + '.json')
    result_path = ledger / 'results' / (slot + '.json')
    if not slot_path.is_file() or slot_path.is_symlink():
        raise ValueError('slot is not claimed')
    if result_path.exists():
        raise ValueError('slot already has a ledger result')
    slot_rec = json.loads(slot_path.read_text(encoding='utf8'))
    meta = slot_rec.get('meta') or {}
    if meta.get('uid') != uid or meta.get('run_id') != plan['run_id'] or meta.get('stage') != stage:
        raise ValueError('slot metadata mismatch')
    if meta.get('image_sha256') != ref['image_sha256'] or meta.get('name') != ref['name']:
        raise ValueError('slot input binding mismatch')
    folder = evidence / uid
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError('page folder missing')
    if (folder / 'trace.json').exists():
        raise ValueError('page already has a trace')
    if not (folder / 'P0.md').is_file() or not (folder / 'result.json').is_file():
        raise ValueError('completed model outputs are missing')
    events = _load_page_events(evidence, uid)
    terminals = [e for e in events if e.get('stage') == 'terminal']
    if len(terminals) != 1 or terminals[0].get('state') != 'ok':
        raise ValueError('page terminal is not exactly one ok')
    rec = types.SimpleNamespace(dir=evidence)
    settings = capture.find_obj(rec, events, lambda o: 'entries' in o)
    raw = capture.find_obj(rec, events, lambda o: 'raw_results' in o)
    if settings is None or raw is None:
        raise ValueError('entries or raw_results missing')
    entries = {e['j']: e for e in settings[2]['entries']}
    raw_results = raw[2]['raw_results']
    get = obj_getter(evidence)
    correction = plan_correction(events, entries, raw_results, get)
    kept = apply_correction(events, correction)
    if [e for e in kept if e.get('stage') == 'terminal'][0].get('state') != 'ok':
        raise ValueError('corrected terminal changed')
    md = (folder / 'P0.md').read_bytes()
    if not md.strip():
        raise ValueError('completed P0 output is empty')
    result_bytes = (folder / 'result.json').read_bytes()
    an = capture.analyse(rec, kept, 'ok', None, None, None, 0, 0, sha(result_bytes))
    case = capture.route_case(an['primary'])
    if case != 'OK':
        raise ValueError('corrected analysis is not an identity OK page')
    response_by_region = {}
    for event in kept:
        if event.get('stage') != 'response' or event.get('state') != 'ok':
            continue
        raw_ref = _role_ref(event, 'raw_response', 'json')
        raw_bytes = get(raw_ref)
        for region in event.get('regions') or []:
            if region in response_by_region:
                raise ValueError('duplicate response region after correction')
            response_by_region[region] = raw_bytes
    if set(response_by_region) != set(an['obligations']):
        raise ValueError('corrected responses do not cover obligations')
    input_events = [e for e in kept if e.get('stage') == 'input' and e.get('state') == 'begin']
    terminal = [e for e in kept if e.get('stage') == 'terminal'][0]
    if len(input_events) != 1:
        raise ValueError('input begin count mismatch')
    ms = (terminal['mono_ns'] - input_events[0]['mono_ns']) / 1e6
    primary = an['primary']
    primary['md_sha256'] = sha(md)
    resolved = {r: {'method': 'reuse', 'run_id': plan['run_id'],
                    'response_sha256': an['responses'][r], 'nonempty': True}
                for r in an['obligations']}
    row = {k: plan[k] for k in rc.BINDINGS}
    row.update(uid=uid, image_sha256=ref['image_sha256'], name=ref['name'], arm='P0R',
               origin='live_same_run', capture_sha256=an['capture_sha256'],
               action=rc.ACTIONS[case], primary=primary, terminal='ok', resolved=resolved,
               md_sha256=sha(md), attempts=1, all_regions_accounted=True,
               omitted_regions=[], errors=[], case=case, ms=round(ms, 6), recovery_ms=0.0,
               extra={'offline_repair': 'duplicate_request_attribution_v1'})
    out.mkdir(parents=True)
    (out / 'P0.md').write_bytes(md)
    (out / 'P0R.md').write_bytes(md)
    for region, raw_bytes in sorted(response_by_region.items()):
        (out / ('response-' + region + '.json')).write_bytes(raw_bytes)
    (out / 'repaired-events.jsonl').write_bytes(b''.join(
        canonical(event) + b'\n' for event in kept))
    write_json(out / 'trace.json', row)
    rc.check_page(plan, uid, ref, out, row, pending_judgment=True)
    trace_bytes = (out / 'trace.json').read_bytes()
    if json.loads(trace_bytes) != row:
        raise ValueError('trace write mismatch')
    receipt = {
        'schema': 'hd.r006.repair-proposal.v1', 'status': 'PROPOSAL_ONLY_NOT_APPLIED',
        'uid': uid, 'name': ref['name'], 'slot': slot, 'stage': stage,
        'plan_sha256': file_sha(plan_path), 'run_id': plan['run_id'],
        'config_sha256': plan['config_sha256'], 'model_sha256': plan['model_sha256'],
        'evidence': {'events_file_sha256': file_sha(evidence / 'events.jsonl'),
                     'page_events': len(events),
                     'page_events_canonical_sha256': sha(canonical(events)),
                     'page_events_ok': sum(1 for e in events if e.get('state') == 'ok'),
                     'P0_md_sha256': sha(md), 'P0_md_bytes': len(md),
                     'result_json_sha256': sha(result_bytes), 'result_json_bytes': len(result_bytes),
                     'trace_existed': False},
        'ledger': {'slot': slot, 'slot_file_sha256': file_sha(slot_path),
                   'slot_claimed': True, 'slot_result_existed': False},
        'correction': correction,
        'corrected': {'page_events_after': len(kept),
                      'removed_skipped_event_id': correction['skipped_event']['event_id'],
                      'terminal_parents_after': terminal.get('parents'),
                      'events_canonical_sha256': sha(canonical(kept)),
                      'analysis_regions_ok': sum(1 for s in an['state'].values() if s == 'ok'),
                      'analysis_obligations': len(an['obligations']),
                      'raw_results_regions': sorted(raw_results),
                      'route': case, 'action': row['action'], 'md_sha256': row['md_sha256'],
                      'response_sha256_by_region': an['responses'],
                      'capture_sha256': an['capture_sha256'],
                      'ms_from_event_span': row['ms'],
                      'trace_sha256': sha(trace_bytes)},
        'contract': {'check_page': 'PASS', 'pending_judgment': True},
        'no_model_calls': True, 'evidence_modified': False,
        'limitations': [
            'The original request-spec object embeds the stale region label on the first duplicate pair; request bytes and messages are identical, and this repair attributes request_id/regions on the events.',
            'The two duplicate raw response JSON objects differ only in response id, timings, cached token counts and prompt count while text content is identical; assignment uses observed HTTP order matching registration order and does not assert physical thread identity.',
            'Applying this proposal to the capture directory, finishing the ledger slot and sealing a new index require explicit reviewer authorization; this tool never does that.'
        ]
    }
    write_json(out / 'repair-receipt.json', receipt)
    return receipt


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--evidence', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--ledger', type=Path, required=True)
    ap.add_argument('--uid', required=True)
    ap.add_argument('--stage', choices=('full', 'full2'), required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    try:
        receipt = propose(args.evidence, args.plan, args.ledger, args.uid, args.stage, args.out)
    except (OSError, ValueError, LookupError, TypeError, KeyError, AttributeError) as exc:
        print('Repair proposal rejected:', type(exc).__name__, str(exc)[:300], file=sys.stderr)
        return 1
    print('PROPOSAL_ONLY_NOT_APPLIED', receipt['slot'], 'events', receipt['evidence']['page_events'],
          '->', receipt['corrected']['page_events_after'], 'trace_sha256',
          receipt['corrected']['trace_sha256'], 'check_page', receipt['contract']['check_page'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
