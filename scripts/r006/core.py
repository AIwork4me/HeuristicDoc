"""Shared R006 constants and deterministic fingerprint helpers."""
import hashlib
import json
import platform
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN_BINDINGS = ('phase', 'run_id', 'config_sha256', 'model_sha256')
MODEL_ALIAS = 'PaddleOCR-VL-1.8-0.9B'
PIPELINE_VERSION = 'v1.8'
LAYOUT_MODEL = 'PP-DocLayoutV4'
RECOVERY_POLICY = {
    'version': 'r006-v4-recovery-2',
    'NO_BOX': {'method': 'full_page_ocr', 'use_layout_detection': False, 'prompt_label': 'ocr',
               'max_requests_per_page': 1},
    'EMPTY_RESPONSE': {'method': 'expand_crop_once', 'height_fraction': 0.1, 'rounding': 'ceil',
                       'clamp_to_page': True, 'avoid_neighbor_midlines': True,
                       'use_layout_detection': False, 'prompt_label': 'ocr', 'max_requests_per_page': 1},
    'IGNORED_ONLY': {'method': 'export_header', 'new_model_calls': 0},
    'PEG_500': {'method': 'compat_resume', 'compat_tool': 'llama-mtmd-cli.exe',
                'prompt_template_source': '/apply-template',
                'token_count_source': '/v1/chat/completions/input_tokens',
                'raw_generation_transport': 'single-turn multimodal CLI; same model, mmproj, image, prompt text, template, sampling; raw stdout capture',
                'automatic_retries': 0,
                'max_compat_per_failed_region': 1, 'max_resume_per_remaining_region': 1,
                'require_same_prompt_token_count': True, 'require_eog_before_predict_limit': True,
                'invalid_utf8_transport': 'client UTF-8 decode replaces invalid bytes with U+FFFD; server JSON parser not used'},
    'identity_for_native_ok': True,
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf8')


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2,
                                   allow_nan=False) + '\n', encoding='utf8')


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def uid_for_name(name):
    return sha(('page\0' + name).encode('utf8'))


def packages():
    out = {}
    for name in ('paddleocr', 'paddlex', 'paddlepaddle', 'openai', 'httpx2', 'Pillow',
                 'numpy', 'pydantic'):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    try:
        import cv2
        out['opencv'] = cv2.__version__
    except Exception:
        out['opencv'] = None
    return out


def asset_files(assets):
    assets = Path(assets)
    return sorted(p.relative_to(assets).as_posix() for p in assets.rglob('*')
                  if p.is_file() and p.name != 'lock.json' and not p.is_symlink())


def model_sha256(assets, server, rocm_repo):
    import subprocess
    assets = Path(assets)
    server = Path(server)
    files = {rel: file_sha(assets / rel) for rel in asset_files(assets)}
    rocm_commit = subprocess.check_output(['git', '-C', str(rocm_repo), 'rev-parse', 'HEAD'],
                                          text=True).strip()
    desc = {'pipeline_version': PIPELINE_VERSION, 'alias': MODEL_ALIAS,
            'layout_model_name': LAYOUT_MODEL, 'asset_files': files,
            'server_exe_sha256': file_sha(server), 'rocm_repo_commit': rocm_commit,
            'rocm_repo_dirty': bool(subprocess.check_output(
                ['git', '-C', str(rocm_repo), 'status', '--porcelain'], text=True).strip())}
    return sha(canonical(desc)), desc


def config_sha256(pipeline, server_args, pkgs, port, compat_cli=None):
    # Absolute paths are represented by their model fingerprints, not their location.
    def norm_args(args):
        out = []
        skip = False
        for i, item in enumerate(args):
            if skip:
                skip = False
                continue
            out.append(item)
            if item in ('--model', '--mmproj'):
                out.append(Path(args[i + 1]).name)
                skip = True
        return out
    desc = {
        'pipeline': {k: (('<assets>/' + Path(v).name) if k in ('layout_detection_model_dir',) else v)
                     for k, v in pipeline.items()},
        'server_args': norm_args(server_args),
        'port': port,
        'packages': pkgs,
        'platform': 'windows-hip',
        'layout_cpu': True,
        'os': platform.platform(),
        'python': platform.python_version(),
        'recovery_policy': RECOVERY_POLICY,
        'compat_cli_exe_sha256': file_sha(compat_cli) if compat_cli else None,
    }
    return sha(canonical(desc)), desc


def load_bound(path, expected_sha, label='file'):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError(f'missing or linked {label}')
    raw = path.read_bytes()
    if sha(raw) != expected_sha:
        raise ValueError(f'{label} digest mismatch')
    return json.loads(raw)


def write_new_json(path, obj):
    path = Path(path)
    if path.exists():
        raise ValueError(f'refusing to overwrite {path.name}')
    write_json(path, obj)
