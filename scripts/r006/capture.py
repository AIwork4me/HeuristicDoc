"""R006 live capture: one frozen page path, five generic recovery routes, sealed per-page evidence."""
import argparse
import copy
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from scripts import r002_baseline as b0
from scripts.r003.trace import Recorder, RecorderError, canonical, load_schema, write
from scripts.r003.adapters import install
from scripts.r006 import assemble, compat
from scripts.r006.core import (ROOT, RECOVERY_POLICY, canonical as jbytes, config_sha256,
                               file_sha, model_sha256, packages, sha, uid_for_name, write_json)
from scripts.r006.ledger import Ledger

sys.path.insert(0, str(ROOT / 'task' / 'R006' / 'support'))
import repair_contract as rc

LICENSE = ('R006 engineering capture of the authorized OmniDocBench v1.6_full baseline. '
           'All raw outputs, crops, responses and traces stay in this private directory.')

STAGE_PHASE = {'warmup': 'warmup', 'five': 'five', 'retry': 'five',
               'five-extra': 'five', 'full': 'full', 'full2': 'full'}


def stage_slot(stage, index):
    """Ledger slots never reuse an earlier stage's namespace."""
    if stage in ('full', 'full2'):
        return f'{stage}-{index + 1:04d}'
    return f'{stage}-{index + 1}'


def utc():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def dedupe_objects(objects):
    """Keep one content-addressed reference per (sha256, role, format)."""
    if not objects:
        return objects
    out, seen = [], set()
    for obj in objects:
        data, role, fmt = obj[0], obj[1], obj[2]
        key = (sha(data), role, fmt)
        if key in seen:
            continue
        seen.add(key)
        out.append(obj)
    return out


def guard_recorder_objects(rec):
    """Make repeated references to identical objects schema-valid for all R006 events."""
    original = rec.event

    def event(*args, **kwargs):
        if "objects" in kwargs:
            kwargs["objects"] = dedupe_objects(kwargs["objects"])
        elif len(args) >= 8:
            args = list(args)
            args[7] = dedupe_objects(args[7])
            args = tuple(args)
        return original(*args, **kwargs)

    rec.event = event


def is_recorder_schema_failure(row):
    texts = [((row.get("primary") or {}).get("reason") or "")]
    texts += [str(x) for x in (row.get("errors") or [])]
    texts += [str(x) for x in ((row.get("extra") or {}).get("recovery_error") or [])]
    return any("Event violates schema" in t or "RecorderError" in t for t in texts)


def file_prefix_sha(path, size):
    with Path(path).open('rb') as stream:
        return sha(stream.read(size))


def next_continuation_dir(out):
    out = Path(out)
    numbers = []
    for entry in out.iterdir():
        if entry.is_dir() and entry.name.startswith('continuation-'):
            suffix = entry.name.split('-', 1)[1]
            if suffix.isdigit():
                numbers.append(int(suffix))
    index = max(numbers, default=0) + 1
    path = out / f'continuation-{index:02d}'
    if path.exists():
        raise ValueError('continuation directory already exists')
    return index, path


def inspect_existing_slots(out, plan, stage, ledger):
    """Return (claimed, unclaimed) after strict continuity checks. Never repairs or reruns."""
    claimed, unclaimed = [], []
    out = Path(out)
    for index, uid in enumerate(plan['order']):
        slot = stage_slot(stage, index)
        page_dir = out / uid
        trace_path = page_dir / 'trace.json'
        result_path = Path(ledger.root) / 'results' / (slot + '.json')
        has_claim = ledger.claimed(slot)
        has_trace = trace_path.is_file() and not trace_path.is_symlink()
        has_result = result_path.is_file() and not result_path.is_symlink()
        if has_claim:
            if not has_trace or not has_result:
                raise ValueError(f'slot {slot} is claimed without both trace.json and ledger result; apply an authorized repair first')
            row = json.loads(trace_path.read_text(encoding='utf8'))
            result = json.loads(result_path.read_text(encoding='utf8')).get('result') or {}
            if row.get('uid') != uid or result.get('uid') != uid:
                raise ValueError(f'slot {slot} uid mismatch')
            if (result.get('capture_sha256') != row.get('capture_sha256') or
                    result.get('md_sha256') != row.get('md_sha256')):
                raise ValueError(f'slot {slot} ledger result differs from trace')
            claimed.append(uid)
        else:
            if has_trace or has_result or page_dir.exists():
                raise ValueError(f'slot {slot} has unclaimed page evidence')
            unclaimed.append((index, uid))
    return claimed, unclaimed


def validate_resume_run(run, plan, stage, plan_sha, model_sha, config_sha, assets_lock,
                        server_sha, compat_sha, rocm_commit, out):
    if run.get('schema') != 'hd.r006.capture.v1' or run.get('stage') != stage:
        raise ValueError('run metadata stage/schema mismatch')
    if run.get('status') != 'incomplete':
        raise ValueError('only an incomplete run can be resumed')
    checks = (('run_id', plan['run_id'], 'run_id'), ('plan_sha256', plan_sha, 'plan hash'),
              ('config_sha256', config_sha, 'config hash'), ('model_sha256', model_sha, 'model hash'),
              ('assets', assets_lock, 'assets lock'), ('server_sha256', server_sha, 'server hash'),
              ('compat_cli_sha256', compat_sha, 'compat hash'), ('rocm_commit', rocm_commit, 'rocm commit'))
    for key, expected, label in checks:
        if run.get(key) != expected:
            raise ValueError('resume metadata mismatch: ' + label)
    protocol = run.get('protocol')
    if not isinstance(protocol, dict) or protocol.get('pages') != len(plan['pages']):
        raise ValueError('resume protocol page count mismatch')
    if not isinstance(run.get('started_utc'), str) or not run.get('commit'):
        raise ValueError('resume run lacks start metadata')
    for name in ('manifest.json', 'seal.json', 'index.json', '_run_stats.json', 'pages.jsonl'):
        if (Path(out) / name).exists():
            raise ValueError('resume run already has final artifact ' + name)


def validate_terminal_coverage(rec, claimed, unclaimed):
    terminal_uids = {entry['page_id'] for entry in rec.terminals}
    missing = [uid for uid in claimed if uid not in terminal_uids]
    if missing:
        raise ValueError('claimed page has no terminal event in the existing log')
    stray = [uid for _, uid in unclaimed if uid in terminal_uids]
    if stray:
        raise ValueError('unclaimed page already has a terminal event in the existing log')


def obj_bytes(rec, ref):
    return (rec.dir / 'objects' / ref['sha256']).read_bytes()


def events_since(rec, offset):
    data = (rec.dir / 'events.jsonl').read_bytes()[offset:]
    return [json.loads(line) for line in data.split(b'\n') if line]


def find_obj(rec, evs, predicate, reverse=True):
    seq = reversed(evs) if reverse else evs
    for e in seq:
        for ref in e.get('objects', []):
            if ref.get('format') != 'json':
                continue
            raw = obj_bytes(rec, ref)
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if isinstance(obj, dict) and predicate(obj):
                return e, ref, obj, raw
    return None


def record_result_events(rec, result, body, trace_bytes):
    res = result.json['res']
    header = canonical({'header': {k: result[k] for k in
                        ('input_path', 'page_index', 'page_count', 'width', 'height')},
                        'model_settings': res['model_settings']})
    imgs = canonical({'imgs_in_doc': [{'path': d['path']} for d in result['imgs_in_doc']]})
    rec.event('assemble', 'ok', objects=[(body, 'final_md', 'utf8'),
               (canonical({'markdown_keys': sorted(result.markdown),
                           'markdown_images': sorted(result.markdown.get('markdown_images') or {})}),
                'order', 'json'), (header, 'assembly_settings', 'json'), (imgs, 'order', 'json')])
    rec.event('order', 'ok', objects=[(canonical({'blocks': [[b.get('block_id'), b.get('block_order'),
               b.get('group_id')] for b in res['parsing_res_list']]}), 'order', 'json')])
    rec.event('serialize', 'ok', objects=[(trace_bytes, 'final_json', 'utf8')])


def r006_traced_render(pipe, path, rec, page_id, trial, source, pixels):
    from PIL import Image
    with Image.open(path) as im:
        width, height = im.size
    rec.begin_page(page_id, trial, source, pixels, width, height, 3, 'uint8')
    rec.set_stage('layout')
    results = list(pipe.predict(input=str(path)))
    if len(results) != 1:
        raise ValueError('Expected one result')
    result = results[0]
    rec.set_stage('assemble')
    body = result.markdown['markdown_texts']
    if not isinstance(body, str):
        raise ValueError('Markdown is not a string')
    body_b = body.encode('utf8')
    res = result.json['res']
    trace_bytes = (json.dumps({'res': res}, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf8')
    record_result_events(rec, result, body_b, trace_bytes)
    if not body.strip():
        raise ValueError('Blank Markdown')
    return result, body_b, trace_bytes


def r006_attempt(pipe, page, md_path, trace_path, rec, page_id, trial, source, pixels, ad_state=None):
    error = error_text = None
    md_bytes = json_bytes = None
    rec.page_overhead_ns = 0
    started = time.perf_counter_ns()
    try:
        result, md_bytes, json_bytes = r006_traced_render(pipe, page, rec, page_id, trial, source, pixels)
        md_path.write_bytes(md_bytes)
        trace_path.write_bytes(json_bytes)
    except Exception as exc:
        error = type(exc).__name__
        error_text = f'{type(exc).__name__}: {exc}'
        recorder_fault = isinstance(exc, RecorderError)
        stage = rec.stage()
        if 'worker:' in error_text and not recorder_fault:
            stage = 'response'
        failure = 'recorder' if recorder_fault or stage == 'recorder' else (stage or 'unknown')
        payload = (repr(exc).encode('utf8'), 'error', 'utf8')
        if stage in ('layout', 'select', 'crop', 'parse', 'order', 'assemble', 'serialize', 'input'):
            try:
                rec.event(stage, 'error', reason=error_text[:160], failure_stage=failure, objects=[payload])
            except RecorderError:
                failure, error_text = 'recorder', 'recorder failed while recording a failure'
        if ad_state is not None and 'flush_requests' in ad_state:
            ad_state['flush_requests'](error_text)
        extras = [(f'recorder: {e}'.encode('utf8'), 'error', 'utf8')
                  for e in (ad_state or {}).get('recorder_errors', [])]
        rec.terminal('error', reason=error_text[:160], failure_stage=failure, objects=[payload] + extras)
    else:
        if ad_state is not None and 'flush_requests' in ad_state:
            ad_state['flush_requests'](None)
        extras = [(f'recorder: {e}'.encode('utf8'), 'error', 'utf8')
                  for e in (ad_state or {}).get('recorder_errors', [])]
        rec.terminal('ok', final_md=md_bytes, final_json=json_bytes, objects=extras)
    finally:
        rec.end_page()
        if ad_state is not None:
            ad_state['recorder_errors'] = []
    ms = (time.perf_counter_ns() - started) / 1e6
    return error, error_text, ms, md_bytes, json_bytes


def pipeline_full_ocr(pipe, input_obj, rec, page_id, trial, source, pixels, width, height):
    """Run the native layout-disabled OCR path once (NO_BOX / expanded crop)."""
    offset = (rec.dir / 'events.jsonl').stat().st_size
    started = time.perf_counter_ns()
    rec.begin_page(page_id, trial, source, pixels, width, height, 3, 'uint8')
    rec.know_regions(['b0'])
    error = error_text = None
    result = body = None
    try:
        results = list(pipe.predict(input=input_obj, use_layout_detection=False, prompt_label='ocr'))
        if len(results) != 1:
            raise ValueError('Expected one result')
        result = results[0]
        body = result.markdown['markdown_texts'].encode('utf8')
        res = result.json['res']
        trace_bytes = (json.dumps({'res': res}, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf8')
        rec.set_stage('assemble')
        record_result_events(rec, result, body, trace_bytes)
        if body == b'':
            rec.terminal('error', reason='natural_empty_candidate: zero-byte model response',
                         failure_stage='assemble',
                         objects=[(b'natural_empty_candidate', 'error', 'utf8')])
        else:
            rec.terminal('ok', final_md=body, final_json=trace_bytes)
    except Exception as exc:
        error = type(exc).__name__
        error_text = f'{type(exc).__name__}: {exc}'
        try:
            rec.event('assemble', 'error', reason=error_text[:160], failure_stage='assemble',
                      objects=[(repr(exc).encode('utf8'), 'error', 'utf8')])
        except RecorderError:
            pass
        rec.terminal('error', reason=error_text[:160], failure_stage='assemble',
                     objects=[(repr(exc).encode('utf8'), 'error', 'utf8')])
    finally:
        rec.end_page()
    evs = events_since(rec, offset)
    ms = (time.perf_counter_ns() - started) / 1e6
    raw_resp = None
    if error is None:
        for e in evs:
            if e['stage'] == 'response' and e['state'] == 'ok':
                for ref in e['objects']:
                    if ref['role'] == 'raw_response' and ref['format'] == 'json':
                        raw = obj_bytes(rec, ref)
                        payload = json.loads(raw)
                        raw_resp = (raw, payload)
        if raw_resp is None:
            error, error_text = 'RecoveryError', 'no raw response captured'
    return {'error': error, 'error_text': error_text, 'ms': ms, 'body': body, 'result': result,
            'events': evs, 'raw_response': raw_resp, 'offset': offset}


def response_facts(raw):
    payload = json.loads(raw)
    choices = payload.get('choices') or []
    if len(choices) != 1:
        raise ValueError('not exactly one choice')
    message = choices[0].get('message') or {}
    content = message.get('content')
    if not isinstance(content, str):
        raise ValueError('content is not a string')
    return {'content': content, 'finish_reason': choices[0].get('finish_reason'),
            'tool_calls': message.get('tool_calls'), 'raw_sha256': sha(raw),
            'raw_bytes': len(raw), 'text_sha256': sha(content.encode('utf8'))}


def expand_box(box, blocks, width, height):
    x1, y1, x2, y2 = [float(v) for v in box[:4]]
    pad = math.ceil(0.1 * (y2 - y1))
    left, top, right, bottom = x1 - pad, y1 - pad, x2 + pad, y2 + pad
    for other in blocks:
        if list(other.get('box', [])[:4]) == list(box[:4]):
            continue
        ox1, oy1, ox2, oy2 = [float(v) for v in other.get('box', [0, 0, 0, 0])[:4]]
        if oy2 > y1 and oy1 < y2:
            if ox2 <= x1:
                left = max(left, math.ceil((x1 + ox2) / 2.0))
            elif ox1 >= x2:
                right = min(right, math.floor((x2 + ox1) / 2.0))
        if ox2 > x1 and ox1 < x2:
            if oy2 <= y1:
                top = max(top, math.ceil((y1 + oy2) / 2.0))
            elif oy1 >= y2:
                bottom = min(bottom, math.floor((y2 + oy1) / 2.0))
    return [max(0, min(width, math.floor(left))), max(0, min(height, math.floor(top))),
            max(0, min(width, math.ceil(right))), max(0, min(height, math.ceil(bottom)))]


def derive_states(evs, obligations, resp_ok, terminal, header, parsed_blocks):
    state = {}
    for r in obligations:
        if r in resp_ok:
            state[r] = 'ok'
            continue
        er = [e for e in evs if r in (e.get('regions') or [])]
        if any(e['stage'] == 'request' and e['state'] == 'skipped' for e in er):
            state[r] = 'skipped'
        elif any(e['stage'] == 'response' and e['state'] == 'error' and
                 (e.get('reason') or '').startswith('http 500') for e in er):
            state[r] = 'peg500'
        elif any(e['stage'] == 'response' and e['state'] == 'error' and
                 (e.get('reason') or '').startswith('aborted_in_flight') for e in er):
            state[r] = 'aborted'
        elif any(e['stage'] == 'request' and e['state'] == 'begin' for e in er):
            state[r] = 'incomplete'
        else:
            state[r] = 'missing'
    if terminal == 'ok':
        return {r: 'ok' for r in obligations}, state
    if terminal == 'blank':
        if not obligations:
            return {}, state
        if len(obligations) == 1 and obligations[0] in resp_ok and resp_ok[obligations[0]]['content'] == '':
            return {obligations[0]: 'empty_text'}, state
        if header and parsed_blocks and obligations:
            ignore = set(header['model_settings'].get('markdown_ignore_labels') or [])
            entries = prerequisites = None
            labels = []
            for r in obligations:
                j = int(r[1:])
                if j >= len(parsed_blocks):
                    labels = []
                    break
                labels.append(parsed_blocks[j].get('label'))
            if labels and all(l in ignore for l in labels) and all(
                    r in resp_ok and resp_ok[r]['content'] != '' for r in obligations):
                return {r: 'ignored_header' for r in obligations}, state
    return state, state


def analyse(rec, evs, terminal, error_text, px, page_path, width, height, result_json_sha):
    layout_evs = [e for e in evs if e['stage'] == 'layout' and e['state'] == 'ok']
    boxes = len(layout_evs[-1]['regions']) if layout_evs else None
    transform = find_obj(rec, evs, lambda o: 'post_merge_blocks' in o)
    settings = find_obj(rec, evs, lambda o: 'entries' in o)
    layout = find_obj(rec, evs, lambda o: 'result' in o and isinstance(o.get('result'), dict))
    parsed = find_obj(rec, evs, lambda o: 'parsing_res_list' in o)
    raw_results = find_obj(rec, evs, lambda o: 'raw_results' in o)
    header = find_obj(rec, evs, lambda o: 'header' in o and 'model_settings' in o)
    entries = settings[2]['entries'] if settings else []
    obligations = sorted((f"r{e['j']}" for e in entries), key=lambda s: int(s[1:]))
    resp_ok, resp_errors, req_specs = {}, {}, {}
    for e in evs:
        if e['stage'] == 'request' and e['state'] == 'begin' and e.get('request_id'):
            for ref in e['objects']:
                if ref.get('role') == 'request' and ref.get('format') == 'json':
                    req_specs[(e['request_id'], e.get('attempt'))] = json.loads(obj_bytes(rec, ref))
        if e['stage'] == 'response' and e['state'] == 'ok':
            payload_ref = None
            for ref in e['objects']:
                if ref.get('role') == 'raw_response' and ref.get('format') == 'json':
                    payload_ref = ref
            if payload_ref is not None:
                raw = obj_bytes(rec, payload_ref)
                facts = response_facts(raw)
                facts['raw'] = raw
                for r in e.get('regions') or []:
                    resp_ok[r] = facts
        if e['stage'] == 'response' and e['state'] == 'error':
            for r in e.get('regions') or []:
                resp_errors.setdefault(r, []).append(e)
    parsed_blocks = parsed[2]['parsing_res_list'] if parsed and 'parsing_res_list' in parsed[2] else None
    if parsed_blocks and parsed_blocks and isinstance(parsed_blocks[0], list):
        parsed_blocks = parsed_blocks[0]
    state, raw_derived = derive_states(evs, obligations, resp_ok, terminal, header[2] if header else None,
                                      parsed_blocks)
    responses = {}
    for r, s in state.items():
        if s in ('ok', 'ignored_header', 'empty_text'):
            if r not in resp_ok:
                raise ValueError(f'missing raw response for {r}')
            responses[r] = resp_ok[r]['raw_sha256']
    primary = {'boxes': boxes if boxes is not None else 0, 'terminal': terminal,
               'regions': state, 'responses': responses,
               'md_sha256': None, 'failure_stage': None,
               'reason': (error_text or '')[:160],
               'raw_layout_count': boxes, 'obligation_count': len(obligations),
               'derived_states': raw_derived,
               'empty_response_regions': [r for r, f in resp_ok.items() if f['content'] == ''],
               'events_sha256': sha(canonical(evs)), 'result_json_sha256': result_json_sha}
    objects_index = sorted({(ref['role'], ref['sha256'], ref['bytes']) for e in evs for ref in e['objects']})
    capture_sha = sha(canonical({'events_sha256': primary['events_sha256'],
                                 'result_json_sha256': result_json_sha,
                                 'objects': objects_index}))
    return {'boxes': boxes, 'obligations': obligations, 'entries': entries, 'settings': settings,
            'transform': transform, 'layout': layout, 'header': header, 'parsed': parsed,
            'parsed_blocks': parsed_blocks, 'raw_results': raw_results[2]['raw_results'] if raw_results else None,
            'resp_ok': resp_ok, 'resp_errors': resp_errors, 'req_specs': req_specs,
            'state': state, 'responses': responses, 'primary': primary, 'capture_sha256': capture_sha}


def template_spec(an):
    for key, spec in an['req_specs'].items():
        if spec:
            return spec
    return None


def encoded_images(rec, evs):
    out = {}
    for e in evs:
        for ref in e.get('objects', []):
            if ref.get('role') == 'encoded_image' and ref.get('format') == 'png':
                out[ref['sha256']] = obj_bytes(rec, ref)
    return out


def spec_for_region(an, r, enc, has_spotting):
    entry = next(e for e in an['entries'] if f"r{e['j']}" == r)
    template = template_spec(an)
    if template is None:
        template = {'model': 'PaddleOCR-VL-1.8-0.9B',
                    'request_kwargs': {'temperature': 0, 'max_tokens': 4096,
                                       'extra_body': {'skip_special_tokens': True}}}
    spec = copy.deepcopy(template)
    spec['messages'] = [{'role': 'user', 'content': [
        {'type': 'image_url', 'image_url': {'url': 'sha256:' + entry['crop_sha256']}},
        {'type': 'text', 'text': entry['prompt']}]}]
    spec['region'] = r
    spec['attempt'] = 1
    rk = dict(spec.get('request_kwargs') or {})
    eb = dict(rk.get('extra_body') or {})
    eb['skip_special_tokens'] = not (len(entry.get('pixel_key') or []) == 3 or has_spotting)
    rk['extra_body'] = eb
    spec['request_kwargs'] = rk
    return spec, enc[entry['crop_sha256']]


def recover_peg(port, rec, an, page_dir, run_id, enc, cli_exe, model_path, mmproj_path, device):
    settings = an['settings'][2]
    has_spotting = bool(settings.get('has_spotting'))
    contents, resolved, details, unresolved = {}, {}, {}, {}
    for r in an['obligations']:
        s = an['state'][r]
        if s == 'ok':
            contents[r] = an['resp_ok'][r]['content']
            resolved[r] = {'method': 'reuse', 'run_id': run_id,
                           'response_sha256': an['responses'][r], 'nonempty': True}
            continue
        if s not in ('peg500', 'aborted', 'skipped'):
            raise ValueError(f'unexpected region state {r}={s}')
        spec, crop = spec_for_region(an, r, enc, has_spotting)
        if s == 'peg500':
            try:
                body = compat.build_chat_body(spec, crop)
                rk = {k: v for k, v in body.items() if k not in ('model', 'messages')}
                res = compat.cli_completion(cli_exe, model_path, mmproj_path, device, port,
                                            body['messages'], crop, rk, page_dir, r)
            except Exception as exc:
                unresolved[r] = f'{type(exc).__name__}: {exc}'
                details[r] = {'state': s, 'method': 'compat', 'ok': False,
                              'error': unresolved[r]}
                continue
            raw = res.pop('raw', b'')
            (page_dir / f'recovery-{r}.response').write_bytes(raw)
            content = res.get('content')
            ok = bool(res.get('ok') and isinstance(content, str) and content != '')
            details[r] = {'state': s, 'method': 'compat', 'ok': ok,
                          'stage': res.get('stage'), 'reason': res.get('reason'),
                          'template_prompt_sha256': res.get('template_prompt_sha256'),
                          'chat_input_tokens': res.get('chat_input_tokens'),
                          'cli_prompt_tokens': res.get('cli_prompt_tokens'),
                          'cli_generated_tokens': res.get('cli_generated_tokens'),
                          'n_predict': res.get('n_predict'),
                          'valid_utf8': res.get('valid_utf8'),
                          'replacement_chars': res.get('replacement_chars'),
                          'raw_content_sha256': res.get('raw_content_sha256'),
                          'elapsed_s': res.get('elapsed_s'),
                          'response_sha256': sha(raw) if raw else None,
                          'content_sha256': sha(content.encode('utf8')) if isinstance(content, str) else None}
            if not ok:
                unresolved[r] = (f'ValueError: compat request failed for {r}: '
                                 f'{res.get("stage")}/{res.get("reason")}')
                details[r]['error'] = unresolved[r]
                continue
            method = 'compat'
        else:
            try:
                res = compat.chat_resume(port, spec, crop)
            except Exception as exc:
                unresolved[r] = f'{type(exc).__name__}: {exc}'
                details[r] = {'state': s, 'method': 'resume', 'ok': False,
                              'error': unresolved[r]}
                continue
            raw = res.get('raw', b'')
            (page_dir / f'recovery-{r}.response').write_bytes(raw)
            obj = res.get('response')
            content = None
            valid = False
            finish = None
            if res.get('http_status') == 200 and isinstance(obj, dict):
                choices = obj.get('choices') or []
                if len(choices) == 1:
                    finish = choices[0].get('finish_reason')
                    msg = choices[0].get('message') or {}
                    content = msg.get('content')
                    valid = (finish == 'stop' and isinstance(content, str) and content != ''
                             and not msg.get('tool_calls'))
            details[r] = {'state': s, 'method': 'resume', 'ok': bool(valid),
                          'http_status': res.get('http_status'), 'finish_reason': finish,
                          'response_sha256': sha(raw) if raw else None,
                          'content_sha256': sha(content.encode('utf8')) if isinstance(content, str) else None}
            if not valid:
                unresolved[r] = f'ValueError: resume request failed for {r}'
                details[r]['error'] = unresolved[r]
                continue
            method = 'resume'
        contents[r] = content
        resolved[r] = {'method': method, 'run_id': run_id, 'response_sha256': sha(raw),
                       'nonempty': True, 'http_status': 200, 'request_completed': True,
                       'text_sha256': sha(content.encode('utf8'))}
        (page_dir / f'recovery-{r}.request.json').write_text(
            json.dumps({'spec': spec, 'http_status': 200}, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return contents, resolved, details, unresolved



def route_case(primary):
    return rc.route(primary)


def write_page_evidence(page_dir, rec, an, md_bytes, row):
    if md_bytes is not None:
        (page_dir / 'P0R.md').write_bytes(md_bytes)
    for r, digest in an['responses'].items():
        if r in an['resp_ok']:
            (page_dir / f'response-{r}.json').write_bytes(an['resp_ok'][r]['raw'])
    for r, errs in an['resp_errors'].items():
        for e in errs:
            for ref in e.get('objects', []):
                if ref.get('role') == 'error':
                    name = f"primary-error-{r}-a{e.get('attempt', 1)}.json"
                    (page_dir / name).write_bytes(obj_bytes(rec, ref))
                    break
    write_json(page_dir / 'trace.json', row)


def capture(a):
    if sys.platform != 'win32' or Path.cwd().resolve() != ROOT:
        raise SystemExit('Run from the Git repository root on native Windows')
    plan_path = a.plan.resolve(strict=True)
    plan = rc.load(plan_path, a.lock)
    phase = plan.get('phase')
    expected_phase = STAGE_PHASE[a.stage]
    if phase != expected_phase:
        raise ValueError('plan phase does not match stage')
    pages = plan.get('pages')
    if not isinstance(pages, dict) or not pages:
        raise ValueError('plan pages missing')
    order = plan.get('order') or sorted(pages)
    if set(order) != set(pages) or len(order) != len(pages):
        raise ValueError('plan order mismatch')
    if a.stage in ('five', 'retry', 'five-extra') and (len(pages) != 5 or Counter(p.get('issue') for p in pages.values()) != rc.HISTORICAL):
        raise ValueError('five plan requires the five historical cases')
    if a.stage in ('full', 'full2') and len(pages) != 1651:
        raise ValueError('full plan requires 1651 pages')
    if a.stage == 'warmup' and len(pages) > 3:
        raise ValueError('at most three synthetic warmup pages')
    images_dir = a.images.resolve(strict=True)
    verified = {}
    for uid in order:
        ref = pages[uid]
        if uid != uid_for_name(ref['name']):
            raise ValueError('uid/name mismatch')
        path = images_dir / ref['name']
        if not path.is_file() or path.is_symlink() or file_sha(path) != ref['image_sha256']:
            raise ValueError('image digest mismatch')
        verified[uid] = path
    if len({Path(r['name']).stem.casefold() for r in pages.values()}) != len(pages):
        raise ValueError('duplicate image stem')
    resume = bool(getattr(a, 'resume', False))
    if resume:
        if not a.out.is_dir() or a.out.is_symlink():
            raise ValueError('resume requires the existing output directory')
    else:
        if a.out.exists():
            raise ValueError('use a fresh output directory')
        a.out.mkdir(parents=True)
    from scripts.r002_memory import target, dxgi_adapters
    enumeration = json.loads(json.dumps(dxgi_adapters(), default=str))
    device = target(enumeration, a.luid)
    if a.runtime_root:
        a.server = b0.managed_server(a.runtime_root)
    a.server = a.server.resolve(strict=True)
    a.assets = a.assets.resolve(strict=True)
    if not (a.rocm_repo / 'eval' / 'run_eval.py').is_file():
        raise ValueError('Specify the PaddleOCR-VL-ROCm checkout')
    if a.server.name.lower() != 'llama-server.exe':
        raise ValueError('Use the checked llama-server.exe')
    compat_cli = (a.server.parent / 'llama-mtmd-cli.exe').resolve(strict=True)
    if not compat_cli.is_file():
        raise ValueError('Use the checked llama-mtmd-cli.exe beside llama-server.exe')
    model_path = a.assets / 'gguf' / 'PaddleOCR-VL-1.8-GGUF.gguf'
    mmproj_path = a.assets / 'gguf' / 'PaddleOCR-VL-1.8-GGUF-mmproj.gguf'
    lock = b0.verify(a.assets)
    model_digest, model_desc = model_sha256(a.assets, a.server, a.rocm_repo)
    cfg0 = b0.pipeline_options(a.assets, a.port)
    argv = b0.server_args(a)
    pkgs = packages()
    config_digest, config_desc = config_sha256(cfg0, argv, pkgs, a.port, compat_cli=compat_cli)
    if model_digest != plan['model_sha256'] or config_digest != plan['config_sha256']:
        raise ValueError('pre-registered model/config fingerprint drift')
    for key in ('run_id',):
        if not isinstance(plan[key], str) or len(plan[key]) != 64:
            raise ValueError('run_id must be 64 lowercase hex')
    commit0 = b0.commit(ROOT)
    rocm_commit0 = b0.commit(a.rocm_repo)
    if resume:
        run_path = a.out / 'run.json'
        if not run_path.is_file() or run_path.is_symlink():
            raise ValueError('resume requires run.json')
        run = json.loads(run_path.read_text(encoding='utf8'))
        validate_resume_run(run, plan, a.stage, a.lock, model_digest, config_digest, lock,
                            file_sha(a.server), file_sha(compat_cli), rocm_commit0, a.out)
        cont_index, cont_dir = next_continuation_dir(a.out)
        cont_dir.mkdir(parents=True)
        initial_run_sha = file_sha(run_path)
        (cont_dir / 'run-pre-continuation.json').write_bytes(run_path.read_bytes())
        initial_events_size = (a.out / 'events.jsonl').stat().st_size
        initial_events_sha = file_prefix_sha(a.out / 'events.jsonl', initial_events_size)
        cont_meta = {'schema': 'hd.r006.continuation.v1', 'index': cont_index,
                     'status': 'incomplete', 'stage': a.stage, 'run_id': plan['run_id'],
                     'plan_sha256': a.lock, 'code_commit': commit0, 'rocm_commit': rocm_commit0,
                     'config_sha256': config_digest, 'model_sha256': model_digest,
                     'started_utc': utc(), 'initial_run_sha256': initial_run_sha,
                     'initial_events_sha256': initial_events_sha,
                     'initial_events_bytes': initial_events_size}
        write_json(cont_dir / 'continuation.json', cont_meta)
    else:
        run = dict(schema='hd.r006.capture.v1', stage=a.stage, status='incomplete', commit=commit0,
                   rocm_commit=rocm_commit0, run_id=plan['run_id'], plan_sha256=a.lock,
                   phase=phase, config_sha256=config_digest, model_sha256=model_digest,
                   config_description=config_desc, model_description=model_desc,
                   protocol=dict(pages=len(pages), order='plan.order', batch=1, concurrency=1,
                                 boundary='path-through-md-and-json-close-v1',
                                 recovery_policy=RECOVERY_POLICY, stage=a.stage),
                   software=pkgs, assets=lock, pipeline=cfg0, command=argv,
                   server_sha256=file_sha(a.server), compat_cli_sha256=file_sha(compat_cli),
                   device=device, dxgi_enumeration=enumeration,
                   runtime_origin='managed' if a.runtime_root else 'explicit',
                   license=LICENSE, instrumentation='R003 bypass adapters + R006 per-page evidence',
                   started_utc=utc())
        write_json(a.out / 'run.json', run)
        cont_index = cont_dir = cont_meta = initial_run_sha = None
        initial_events_size = initial_events_sha = None
    for key in ('NO_PROXY', 'no_proxy'):
        os.environ[key] = 'localhost,127.0.0.1,' + os.environ.get(key, '')
    os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK'] = 'True'
    ledger = Ledger(a.ledger)
    claimed_count = 0
    if resume:
        claimed, unclaimed = inspect_existing_slots(a.out, plan, a.stage, ledger)
        claimed_count = len(claimed)
        rec = Recorder(a.out, load_schema(), resume=True, expected_run_id=plan['run_id'])
        guard_recorder_objects(rec)
        rec.run_meta = run
        validate_terminal_coverage(rec, claimed, unclaimed)
    else:
        claimed, unclaimed = [], []
        rec = Recorder(a.out, load_schema())
        guard_recorder_objects(rec)
        rec.run_meta = run
    uninstall = None
    ad_state = {}
    results = []
    failures = 0
    begin = time.perf_counter()
    try:
        log_args = a
        if resume:
            log_args = argparse.Namespace(**vars(a))
            log_args.out = cont_dir
        with b0.sampler(log_args):
            start = time.perf_counter()
            with b0.server(log_args, argv) as proc:
                server_ready_s = time.perf_counter() - start
                from paddleocr import PaddleOCRVL
                pipe = PaddleOCRVL(**cfg0)
                px = getattr(pipe.paddlex_pipeline, '_pipeline', None) or pipe.paddlex_pipeline
                uninstall, ad_state = install(pipe, rec)
                pipeline_ready_s = time.perf_counter() - start
                if not resume:
                    run['server_ready_s'] = server_ready_s
                    run['pipeline_ready_s'] = pipeline_ready_s
                for index, uid in enumerate(order):
                    ref = pages[uid]
                    slot = stage_slot(a.stage, index)
                    page_dir = a.out / uid
                    if ledger.claimed(slot):
                        if (page_dir / 'trace.json').is_file():
                            results.append(json.loads((page_dir / 'trace.json').read_text(encoding='utf8')))
                            continue
                        raise ValueError(f'slot {slot} was consumed by an interrupted attempt')
                    ledger.claim(slot, {'run_id': plan['run_id'], 'stage': a.stage, 'uid': uid,
                                        'name': ref['name'], 'image_sha256': ref['image_sha256'],
                                        'plan_sha256': a.lock})
                    page_dir.mkdir(exist_ok=False)
                    page = verified[uid]
                    pixels = page.read_bytes()
                    from PIL import Image
                    with Image.open(page) as im:
                        width, height = im.size
                    offset = (a.out / 'events.jsonl').stat().st_size
                    error, error_text, ms, md_bytes, json_bytes = r006_attempt(
                        pipe, page, page_dir / 'P0.md', page_dir / 'result.json', rec, uid, 1,
                        a.stage, pixels, ad_state)
                    evs = events_since(rec, offset)
                    terminal = 'ok' if error is None else ('blank' if 'Blank Markdown' in (error_text or '') else 'error')
                    an = analyse(rec, evs, terminal, error_text, px, page, width, height,
                                 sha(json_bytes) if json_bytes else None)
                    primary = an['primary']
                    if terminal == 'ok':
                        primary['md_sha256'] = sha(md_bytes)
                    case = route_case(primary)
                    resolved = {}
                    action = rc.ACTIONS.get(case, 'stop')
                    extra_meta = {}
                    recovery_started = time.perf_counter()
                    try:
                        if case == 'OK':
                            if md_bytes is None or not md_bytes.strip():
                                raise ValueError('OK without markdown')
                            (page_dir / 'P0R.md').write_bytes(md_bytes)
                            for r in an['obligations']:
                                resolved[r] = {'method': 'reuse', 'run_id': plan['run_id'],
                                               'response_sha256': an['responses'][r], 'nonempty': True}
                            row_terminal = 'ok'
                        elif case == 'NO_BOX':
                            out = pipeline_full_ocr(pipe, str(page), rec, uid, 2, 'recovery_no_box',
                                                    pixels, width, height)
                            if out['error']:
                                raise RuntimeError(out['error_text'])
                            raw, payload = out['raw_response']
                            facts = response_facts(raw)
                            if facts['finish_reason'] != 'stop':
                                raise ValueError('full-page OCR not normally stopped')
                            extra_meta['recovery'] = {'case': case, 'method': 'full_page_ocr',
                                                      'finish_reason': facts['finish_reason'],
                                                      'raw_sha256': facts['raw_sha256'],
                                                      'content_sha256': facts['text_sha256'],
                                                      'requests': sum(1 for e in out['events']
                                                                      if e['stage'] == 'request' and e['state'] == 'begin'),
                                                      'ms': out['ms']}
                            (page_dir / 'recovery-full.response').write_bytes(raw)
                            if facts['content'] == '':
                                md2 = b''
                                row_terminal = 'natural_empty'
                                (page_dir / 'recovery.response').write_bytes(raw)
                                resolved['@full'] = {'method': 'full_page_ocr', 'run_id': plan['run_id'],
                                                     'response_sha256': facts['raw_sha256'], 'nonempty': False,
                                                     'request_completed': True, 'http_status': 200,
                                                     'text_sha256': sha(b'')}
                            else:
                                md2 = out['body']
                                if not md2.strip():
                                    raise ValueError('full-page OCR produced blank markdown')
                                row_terminal = 'ok'
                                resolved['@full'] = {'method': 'full_page_ocr', 'run_id': plan['run_id'],
                                                     'response_sha256': facts['raw_sha256'], 'nonempty': True,
                                                     'request_completed': True, 'http_status': 200,
                                                     'text_sha256': facts['text_sha256']}
                            md_bytes = md2
                            (page_dir / 'P0R.md').write_bytes(md_bytes)
                        elif case == 'EMPTY_RESPONSE':
                            r = an['obligations'][0]
                            j = int(r[1:])
                            blocks_meta = an['transform'][2]['post_merge_blocks']
                            original = blocks_meta[j]['box']
                            expanded = expand_box(original, blocks_meta, width, height)
                            import cv2
                            img = cv2.imread(str(page))
                            if img is None:
                                from PIL import Image
                                import numpy as np
                                with Image.open(page) as im:
                                    img = cv2.cvtColor(np.array(im.convert('RGB')), cv2.COLOR_RGB2BGR)
                            x1, y1, x2, y2 = expanded
                            crop = img[y1:y2, x1:x2]
                            okenc, enc = cv2.imencode('.png', crop)
                            if not okenc:
                                raise ValueError('expanded crop encoding failed')
                            crop_bytes = enc.tobytes()
                            (page_dir / 'recovery-crop.png').write_bytes(crop_bytes)
                            out = pipeline_full_ocr(pipe, crop, rec, uid, 2, 'recovery_empty_expand',
                                                    crop_bytes, x2 - x1, y2 - y1)
                            if out['error']:
                                raise RuntimeError(out['error_text'])
                            raw, payload = out['raw_response']
                            facts = response_facts(raw)
                            if facts['finish_reason'] != 'stop':
                                raise ValueError('expanded crop OCR not normally stopped')
                            extra_meta['recovery'] = {'case': case, 'method': 'expand_crop_once',
                                                      'original_box': original, 'expanded_box': expanded,
                                                      'crop_size': [x2 - x1, y2 - y1],
                                                      'finish_reason': facts['finish_reason'],
                                                      'raw_sha256': facts['raw_sha256'],
                                                      'content_sha256': facts['text_sha256'],
                                                      'requests': sum(1 for e in out['events']
                                                                      if e['stage'] == 'request' and e['state'] == 'begin'),
                                                      'ms': out['ms']}
                            (page_dir / f'recovery-{r}.response').write_bytes(raw)
                            if facts['content'] == '':
                                md2 = b''
                                row_terminal = 'natural_empty'
                                (page_dir / 'recovery.response').write_bytes(raw)
                                resolved[r] = {'method': 'expand_crop_once', 'run_id': plan['run_id'],
                                               'response_sha256': facts['raw_sha256'], 'nonempty': False,
                                               'request_completed': True, 'http_status': 200,
                                               'text_sha256': sha(b'')}
                            else:
                                contents = {x: (an['resp_ok'][x]['content'] if x in an['resp_ok'] else '')
                                            for x in an['obligations']}
                                contents[r] = facts['content']
                                settings_obj = an['settings'][2] if an['settings'] else None
                                transform_obj = an['transform'][2] if an['transform'] else None
                                layout_obj = an['layout'][2]['result'] if an['layout'] else None
                                header_obj = an['header'][2] if an['header'] else None
                                if header_obj is None:
                                    header_obj = assemble.header_for(px, page, width, height)
                                md2, _, _ = assemble.assemble_from_settings(
                                    settings_obj, transform_obj, layout_obj, header_obj, contents,
                                    drop_figures=settings_obj.get('drop_figures') or [])
                                if not md2.strip():
                                    raise ValueError('expanded-crop assembly produced blank markdown')
                                row_terminal = 'ok'
                                resolved[r] = {'method': 'expand_crop_once', 'run_id': plan['run_id'],
                                               'response_sha256': facts['raw_sha256'], 'nonempty': True,
                                               'request_completed': True, 'http_status': 200,
                                               'text_sha256': facts['text_sha256']}
                            md_bytes = md2
                            (page_dir / 'P0R.md').write_bytes(md_bytes)
                        elif case == 'IGNORED_ONLY':
                            settings_obj = an['settings'][2] if an['settings'] else None
                            parsed_blocks = an['parsed_blocks']
                            if not parsed_blocks or an['header'] is None or an['layout'] is None:
                                raise ValueError('header export inputs missing')
                            present = {parsed_blocks[int(r[1:])].get('label') for r in an['obligations']}
                            ignore = set(an['header'][2]['model_settings'].get('markdown_ignore_labels') or [])
                            allow = present & ignore
                            if present - ignore:
                                raise ValueError('header export would include non-ignored labels')
                            md2, _ = assemble.assemble_from_parsed_blocks(
                                parsed_blocks, an['layout'][2]['result'], an['header'][2], allow_labels=allow)
                            if not md2.strip():
                                raise ValueError('header re-export produced blank markdown')
                            content = ''.join(an['resp_ok'][r]['content'] for r in an['obligations'])
                            verified_content = content.encode('utf8') in md2
                            extra_meta['recovery'] = {'case': case, 'method': 'export_header',
                                                      'allowed_labels': sorted(allow),
                                                      'original_ignore_labels': sorted(ignore),
                                                      'content_sha256': sha(content.encode('utf8')),
                                                      'output_sha256': sha(md2),
                                                      'content_present_in_output': verified_content,
                                                      'new_model_calls': 0}
                            md_bytes = md2
                            row_terminal = 'ok'
                            (page_dir / 'P0R.md').write_bytes(md_bytes)
                            for r in an['obligations']:
                                resolved[r] = {'method': 'reuse', 'run_id': plan['run_id'],
                                               'response_sha256': an['responses'][r], 'nonempty': True}
                        elif case == 'PEG_500':
                            enc = encoded_images(rec, evs)
                            contents, resolved, details, unresolved = recover_peg(
                                a.port, rec, an, page_dir, plan['run_id'], enc, compat_cli,
                                model_path, mmproj_path, a.hip_device)
                            extra_meta['recovery'] = {
                                'case': case, 'method': 'compat_resume',
                                'region_details': details,
                                'unresolved_regions': sorted(unresolved)}
                            if unresolved:
                                raise ValueError(f'PEG recovery left {len(unresolved)} '
                                                 f'unresolved region(s): {sorted(unresolved)}')
                            settings_obj = an['settings'][2] if an['settings'] else None
                            transform_obj = an['transform'][2] if an['transform'] else None
                            layout_obj = an['layout'][2]['result'] if an['layout'] else None
                            header_obj = an['header'][2] if an['header'] else None
                            if header_obj is None:
                                header_obj = assemble.header_for(px, page, width, height)
                            md2, _, _ = assemble.assemble_from_settings(
                                settings_obj, transform_obj, layout_obj, header_obj, contents,
                                drop_figures=settings_obj.get('drop_figures') or [])
                            if not md2.strip():
                                raise ValueError('PEG recovery assembly produced blank markdown')
                            md_bytes = md2
                            row_terminal = 'ok'
                            (page_dir / 'P0R.md').write_bytes(md_bytes)
                        else:
                            raise ValueError(f'unresolved route {case}')
                    except Exception as exc:
                        failures += 1
                        row_terminal = 'error'
                        extra_meta['recovery_error'] = f'{type(exc).__name__}: {exc}'
                    recovery_ms = (time.perf_counter() - recovery_started) * 1000
                    primary['failure_stage'] = 'recover' if row_terminal == 'error' else primary.get('failure_stage')
                    row = {k: plan[k] for k in rc.BINDINGS}
                    row.update(uid=uid, image_sha256=ref['image_sha256'], name=ref['name'],
                               arm='P0R', origin='live_same_run', capture_sha256=an['capture_sha256'],
                               action=action, primary=primary, terminal=row_terminal,
                               resolved=resolved, md_sha256=sha(md_bytes) if md_bytes is not None else None,
                               attempts=1, all_regions_accounted=True, omitted_regions=[], errors=[],
                               case=case, ms=ms, recovery_ms=recovery_ms,
                               extra=extra_meta)
                    if row_terminal == 'error':
                        row['errors'] = [extra_meta.get('recovery_error', 'unresolved')]
                        row['all_regions_accounted'] = False
                    write_page_evidence(page_dir, rec, an, md_bytes, row)
                    ledger.finish(slot, {'uid': uid, 'name': ref['name'], 'case': case,
                                         'terminal': row_terminal, 'action': action,
                                         'md_sha256': row['md_sha256'], 'capture_sha256': an['capture_sha256'],
                                         'attempts': 1})
                    results.append(row)
                    if is_recorder_schema_failure(row):
                        raise RuntimeError('Recorder schema failure; stopping further page launches')
                    if proc.poll() is not None:
                        raise RuntimeError('Server died')
    except BaseException as exc:
        if resume and cont_meta is not None:
            cont_meta['status'] = 'interrupted'
            cont_meta['finished_utc'] = utc()
            cont_meta['error_type'] = type(exc).__name__
            cont_meta['error'] = str(exc)[:300]
            write_json(cont_dir / 'continuation.json', cont_meta)
        raise
    finally:
        if uninstall is not None:
            uninstall()
        rec.close()
    elapsed = time.perf_counter() - begin
    if (b0.commit(ROOT) != commit0 or b0.commit(a.rocm_repo) != rocm_commit0):
        raise ValueError('code commit changed during capture')
    model_digest2, _ = model_sha256(a.assets, a.server, a.rocm_repo)
    config_digest2, _ = config_sha256(b0.pipeline_options(a.assets, a.port), argv, packages(), a.port,
                                      compat_cli=compat_cli)
    if model_digest2 != model_digest or config_digest2 != config_digest:
        raise ValueError('model/config fingerprint changed during capture')
    if resume:
        if file_prefix_sha(a.out / 'events.jsonl', initial_events_size) != initial_events_sha:
            raise ValueError('existing events prefix changed during continuation')
        missing = [uid for uid in order if not (a.out / uid / 'trace.json').is_file()]
        if missing:
            raise ValueError(f'cannot finalize: {len(missing)} pages lack trace.json')
        total_rows = [json.loads((a.out / uid / 'trace.json').read_text(encoding='utf8')) for uid in order]
        total_failures = sum(1 for row in total_rows if row.get('terminal') not in ('ok', 'natural_empty'))
        cont_meta.update({
            'status': 'failed_pages' if total_failures else 'recorded',
            'finished_utc': utc(), 'elapsed_s': elapsed,
            'pages_this_continuation': len(unclaimed), 'pages_reused': claimed_count,
            'pages_total': len(total_rows), 'failures_this_continuation': failures,
            'failures_total': total_failures,
            'server_ready_s': server_ready_s, 'pipeline_ready_s': pipeline_ready_s,
            'memory': json.loads((cont_dir / 'vram' / 'summary.json').read_bytes()),
            'server_log_sha256': file_sha(cont_dir / 'server.log'),
            'sampler_log_sha256': file_sha(cont_dir / 'sampler.log'),
            'events_after': {'count': rec.count, 'bytes': rec.bytes},
            'late_request_hooks': ad_state.get('late_hooks', 0),
            'final_code_commit': commit0,
            'run_pre_continuation': 'run-pre-continuation.json'})
        write_json(cont_dir / 'continuation.json', cont_meta)
        run['continuations'] = list(run.get('continuations') or []) + [cont_meta]
        run['final_code_commit'] = commit0
        run['finished_utc'] = utc()
        run['failures'] = total_failures
        run['pages'] = len(total_rows)
        run['status'] = 'failed_pages' if total_failures else 'recorded'
        if (a.out / 'server.log').is_file():
            run['server_log_sha256'] = file_sha(a.out / 'server.log')
        run['events'] = {'count': rec.count, 'bytes': rec.bytes}
        run['recorder_notes'] = {'late_request_hooks': ad_state.get('late_hooks', 0)}
        seal_extra = {'timing': {'elapsed_s': elapsed, 'pages': len(total_rows),
                                 'failures': total_failures},
                      'continuation_index': cont_index, 'initial_run_sha256': initial_run_sha}
    else:
        run['memory'] = json.loads((a.out / 'vram' / 'summary.json').read_bytes())
        run['elapsed_s'] = elapsed
        run['failures'] = failures
        run['pages'] = len(results)
        run['status'] = 'failed_pages' if failures else 'recorded'
        run['finished_utc'] = utc()
        run['server_log_sha256'] = file_sha(a.out / 'server.log')
        run['events'] = {'count': rec.count, 'bytes': rec.bytes}
        run['recorder_notes'] = {'late_request_hooks': ad_state.get('late_hooks', 0)}
        total_failures = failures
        seal_extra = {'timing': {'elapsed_s': elapsed, 'pages': len(results), 'failures': failures}}
    write_json(a.out / 'run.json', run)
    rec.seal(seal_extra)
    index = {}
    stats = []
    for uid in order:
        row = json.loads((a.out / uid / 'trace.json').read_text(encoding='utf8'))
        index[uid] = sha((a.out / uid / 'trace.json').read_bytes())
        action = row.get('action')
        status = 'ok' if action == 'identity' and row.get('terminal') == 'ok' else 'fallback:' + str(action)
        stats.append({'image': row['name'], 'status': status, 'seconds': round((row.get('ms', 0) + row.get('recovery_ms', 0)) / 1000.0, 6),
                      'attempts': 1, 'uid': uid})
    write_json(a.out / 'index.json', index)
    run_stats = {'schema_version': 1, 'count': len(stats),
                 'ok': sum(1 for s in stats if s['status'] == 'ok'),
                 'fail': total_failures, 'fallback': sum(1 for s in stats if s['status'] != 'ok'),
                 'limit_pages': None if a.stage in ('full', 'full2') else len(stats),
                 'engine': 'windows-hip', 'stats': stats}
    write_json(a.out / '_run_stats.json', run_stats)
    with (a.out / 'pages.jsonl').open('x', encoding='utf8') as f:
        for uid in order:
            row = json.loads((a.out / uid / 'trace.json').read_text(encoding='utf8'))
            f.write(json.dumps({'uid': uid, 'name': row['name'], 'image_sha256': row['image_sha256'],
                                'case': row['case'], 'terminal': row['terminal'],
                                'action': row['action'], 'md_sha256': row['md_sha256'],
                                'capture_sha256': row['capture_sha256'], 'ms': row['ms'],
                                'recovery_ms': row['recovery_ms']}, ensure_ascii=False) + '\n')
    print(run['status'], a.out, 'pages', len(results), 'failures', total_failures,
          'elapsed_s', round(elapsed, 2), 'index_sha256', file_sha(a.out / 'index.json'), flush=True)
    return 0 if total_failures == 0 else 2


def add_arguments(ap):
    ap.add_argument('--stage', choices=('warmup', 'five', 'retry', 'five-extra', 'full', 'full2'), required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--lock', required=True)
    ap.add_argument('--images', type=Path, required=True)
    ap.add_argument('--ledger', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--runtime-root', type=Path)
    group.add_argument('--server', type=Path)
    for arg in ('rocm-repo', 'assets'):
        ap.add_argument('--' + arg, type=Path, required=True)
    for arg in ('luid', 'hip-device', 'driver', 'bench-id'):
        ap.add_argument('--' + arg, required=True)
    ap.add_argument('--port', type=int, default=8118)
    ap.add_argument('--resume', action='store_true',
                    help='Continue an incomplete existing out directory; only unclaimed slots run')
    return ap


if __name__ == '__main__':
    a = add_arguments(argparse.ArgumentParser(description=__doc__)).parse_args()
    try:
        sys.exit(capture(a))
    except (ValueError, OSError, RuntimeError, RecorderError, subprocess.SubprocessError) as exc:
        print('R006 capture stopped:', type(exc).__name__, str(exc)[:300], file=sys.stderr)
        sys.exit(1)
