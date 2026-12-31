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
