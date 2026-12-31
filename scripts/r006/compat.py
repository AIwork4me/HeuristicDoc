"""Raw loopback HTTP helpers for R006 recovery (no SDK automatic retries)."""
import base64
import hashlib
import json
import re
import urllib.error
import urllib.request


def _opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def post_json(port, path, payload, timeout=600):
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf8')
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data,
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with _opener().open(req, timeout=timeout) as response:
            raw = response.read()
            return response.status, raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def get_json(port, path, timeout=30):
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', method='GET')
    with _opener().open(req, timeout=timeout) as response:
        return response.status, response.read()


def build_chat_body(spec, encoded_png):
    """Reconstruct the exact OpenAI-compatible body from a recorded R003 request spec."""
    url = 'data:image/png;base64,' + base64.b64encode(encoded_png).decode('ascii')
    messages = []
    for msg in spec['messages']:
        content = []
        for part in msg['content']:
            if part.get('type') == 'image_url':
                content.append({'type': 'image_url', 'image_url': {'url': url}})
            else:
                content.append(part)
        messages.append({'role': msg['role'], 'content': content})
    body = {'model': spec['model'], 'messages': messages}
    for key, value in (spec.get('request_kwargs') or {}).items():
        if key == 'extra_body':
            body.update(value or {})
        else:
            body[key] = value
    return body


def chat_resume(port, spec, encoded_png, timeout=600):
    body = build_chat_body(spec, encoded_png)
    status, raw = post_json(port, '/v1/chat/completions', body, timeout=timeout)
    return {'request': {k: v for k, v in body.items() if k != 'messages'}, 'http_status': status,
            'raw': raw, 'response': _parse(raw)}


def _parse(raw):
    try:
        return json.loads(raw.decode('utf8'))
    except Exception:
        return None


def compat_completion(port, messages, encoded_png, request_kwargs, timeout=600):
    """Obtain a full raw completion through /apply-template + /completion."""
    tpl_status, tpl_raw = post_json(port, '/apply-template', {'messages': messages}, timeout=60)
    tpl = _parse(tpl_raw)
    if tpl_status != 200 or not isinstance(tpl, dict) or not isinstance(tpl.get('prompt'), str):
        return {'ok': False, 'stage': 'apply_template', 'http_status': tpl_status,
                'raw': tpl_raw, 'response': tpl}
    prompt = tpl['prompt']
    # Exact prompt-token count of the original chat body, without generation.
    count_body = {'messages': messages}
    count_body.update({k: v for k, v in request_kwargs.items() if k != 'extra_body'})
    count_body.update((request_kwargs.get('extra_body') or {}))
    c_status, c_raw = post_json(port, '/v1/chat/completions/input_tokens', count_body, timeout=120)
    count_obj = _parse(c_raw)
    chat_tokens = count_obj.get('input_tokens') if isinstance(count_obj, dict) else None
    # Stops are the template's own special markers; recorded for audit.
    try:
        _, props_raw = get_json(port, '/props')
        props = _parse(props_raw) or {}
    except Exception:
        props = {}
    template = props.get('chat_template') or ''
    stops = sorted(set(re.findall(r'<\|[^>]+\|>|</s>', template)))
    b64 = base64.b64encode(encoded_png).decode('ascii')
    body = {
        'prompt': {'prompt_string': prompt, 'multimodal_data': [b64]},
        'n_predict': request_kwargs.get('max_tokens', 4096),
        'temperature': request_kwargs.get('temperature', 0),
        'cache_prompt': False,
        'return_tokens': True,
        'stream': False,
        'stop': stops,
    }
    if 'top_p' in request_kwargs:
        body['top_p'] = request_kwargs['top_p']
    if 'skip_special_tokens' in request_kwargs:
        body['skip_special_tokens'] = request_kwargs['skip_special_tokens']
    if 'skip_special_tokens' in (request_kwargs.get('extra_body') or {}):
        body['skip_special_tokens'] = request_kwargs['extra_body']['skip_special_tokens']
    status, raw = post_json(port, '/completion', body, timeout=timeout)
    obj = _parse(raw)
    evaluated = obj.get('tokens_evaluated') if isinstance(obj, dict) else None
    cached = obj.get('tokens_cached') if isinstance(obj, dict) else None
    total = evaluated if isinstance(evaluated, int) else None
    verified = (status == 200 and isinstance(obj, dict) and isinstance(obj.get('content'), str)
                and isinstance(chat_tokens, int) and total == chat_tokens
                and obj.get('stop_type') in ('eos', 'word') and obj.get('truncated') is False)
    content = obj.get('content') if isinstance(obj, dict) else None
    return {'ok': bool(verified), 'stage': 'completion', 'http_status': status,
            'template_prompt_sha256': hashlib.sha256(prompt.encode('utf8')).hexdigest(),
            'chat_input_tokens': chat_tokens, 'completion_tokens_total': total,
            'stops': stops, 'request_meta': {k: v for k, v in body.items() if k != 'prompt'},
            'response': obj, 'raw': raw, 'content': content}


def cli_completion(cli_exe, model, mmproj, device, port, messages, encoded_png, request_kwargs,
                   page_dir, region, timeout=900):
    """Same prompt/image/sampling raw completion via one-shot llama-mtmd-cli stdout."""
    import os
    import subprocess
    import time
    page_dir = __import__('pathlib').Path(page_dir)
    tpl_status, tpl_raw = post_json(port, '/apply-template', {'messages': messages}, timeout=60)
    tpl = _parse(tpl_raw)
    if tpl_status != 200 or not isinstance(tpl, dict) or not isinstance(tpl.get('prompt'), str):
        return {'ok': False, 'stage': 'apply_template', 'reason': 'http_' + str(tpl_status),
                'http_status': tpl_status, 'raw': tpl_raw}
    prompt = tpl['prompt']
    count_body = {'messages': messages}
    count_body.update({k: v for k, v in request_kwargs.items() if k != 'extra_body'})
    count_body.update((request_kwargs.get('extra_body') or {}))
    _, c_raw = post_json(port, '/v1/chat/completions/input_tokens', count_body, timeout=120)
    count_obj = _parse(c_raw)
    chat_tokens = count_obj.get('input_tokens') if isinstance(count_obj, dict) else None
    try:
        _, props_raw = get_json(port, '/props')
        props = _parse(props_raw) or {}
    except Exception:
        props = {}
    media_marker = props.get('media_marker')
    texts = [part['text'] for msg in messages for part in msg.get('content', [])
             if part.get('type') == 'text']
    if len(texts) != 1 or not isinstance(texts[0], str):
        return {'ok': False, 'stage': 'prompt_text', 'reason': 'expected one text part'}
    prompt_text = texts[0]
    prompt_file = page_dir / f'compat-{region}.prompt.txt'
    crop_file = page_dir / f'compat-{region}.crop.png'
    prompt_file.write_text(prompt_text, encoding='utf8')
    crop_file.write_bytes(encoded_png)
    marker = 'HD_R006_RESPONSE_' + hashlib.sha256(encoded_png + prompt_text.encode('utf8')).hexdigest()[:16]
    n_predict = int(request_kwargs.get('max_tokens', 4096))
    argv = [str(cli_exe), '-m', str(model), '--mmproj', str(mmproj), '--image', str(crop_file),
            '-f', str(prompt_file), '--jinja', '--temp', str(request_kwargs.get('temperature', 0)),
            '-n', str(n_predict), '-c', '16384', '-ngl', '99', '--device', device,
            '--no-warmup', '--top-k', '40', '--top-p', '0.95', '--min-p', '0.05',
            '--repeat-penalty', '1.0', '--repeat-last-n', '64', '--log-verbosity', '5',
            '--log-colors', 'off']
    env = os.environ.copy()
    env['MTMD_TEST_RESPONSE_MARKER'] = marker
    started = time.perf_counter()
    proc = subprocess.run(argv, cwd=page_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout)
    elapsed = time.perf_counter() - started
    stdout, stderr = proc.stdout, proc.stderr
    (page_dir / f'compat-{region}.log').write_bytes(stderr)
    (page_dir / f'compat-{region}.stdout').write_bytes(stdout)
    ok, reason = True, None
    raw_content = b''
    prefix = (marker + '\n').encode('utf8')
    if proc.returncode != 0:
        ok, reason = False, 'nonzero_exit'
    elif not stdout.startswith(prefix):
        ok, reason = False, 'missing_marker'
    else:
        rest = stdout[len(prefix):]
        if not rest.startswith(b'\n'):
            ok, reason = False, 'missing_leading_newline'
        else:
            body = rest[1:]
            if not body.endswith(b'\n'):
                ok, reason = False, 'missing_trailing_newline'
            else:
                raw_content = body[:-1]
    text = stderr.decode('utf8', 'replace')
    pm = re.search(r'prompt eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s+tokens', text)
    em = re.search(r'(?<!prompt )eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s+(?:runs|tokens)', text)
    cli_prompt_tokens = int(pm.group(1)) if pm else None
    cli_generated_tokens = int(em.group(1)) if em else None
    if ok and (not isinstance(chat_tokens, int) or cli_prompt_tokens != chat_tokens):
        ok, reason = False, 'prompt_token_mismatch'
    if ok and cli_generated_tokens is None:
        ok, reason = False, 'missing_generation_count'
    if ok and cli_generated_tokens >= n_predict:
        ok, reason = False, 'predict_limit_reached'
    if raw_content:
        try:
            content = raw_content.decode('utf8')
            invalid = 0
        except UnicodeDecodeError:
            content = raw_content.decode('utf8', 'replace')
            invalid = content.count('\ufffd')
    else:
        content, invalid = '', 0
    return {'ok': ok, 'stage': 'mtmd_cli', 'reason': reason, 'http_status': None,
            'returncode': proc.returncode,
            'template_prompt_sha256': hashlib.sha256(prompt.encode('utf8')).hexdigest(),
            'server_media_marker': media_marker, 'chat_input_tokens': chat_tokens,
            'cli_prompt_tokens': cli_prompt_tokens, 'cli_generated_tokens': cli_generated_tokens,
            'n_predict': n_predict,
            'prompt_text_sha256': hashlib.sha256(prompt_text.encode('utf8')).hexdigest(),
            'raw_content_sha256': hashlib.sha256(raw_content).hexdigest(),
            'valid_utf8': invalid == 0, 'replacement_chars': invalid,
            'content': content if ok else None, 'raw': stdout, 'elapsed_s': elapsed,
            'request_meta': {'argv': argv, 'marker': marker}}
