"""Optional loopback connections. No third-party installation or auto-download."""
import json
import re
import time
import urllib.request
import urllib.error
import uuid
import wave
from pathlib import Path


def local_url(value):
    value = value.strip().rstrip('/')
    if value and not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?', value):
        raise ValueError('本地服务请填写 http://127.0.0.1:端口 或 http://localhost:端口')
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def request(base, path, body=None, timeout=4):
    req = urllib.request.Request(local_url(base) + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type': 'application/json', 'X-Voicebox-Client-Id': 'tomoai'})
    return client.open(req, timeout=timeout)


def inspect_service(kind, base):
    if not base or kind not in ('voicebox', 'bonsai'):
        raise ValueError('请先填写本地服务地址')
    with request(base, '/profiles' if kind == 'voicebox' else '/v1/models') as res:
        data = json.load(res)
    if isinstance(data, dict):
        data = data.get('profiles' if kind == 'voicebox' else 'data', [])
    if not isinstance(data, list):
        raise ValueError('本地服务返回格式不兼容')
    return [item for item in data if isinstance(item, dict) and item.get('id')]


def profile(cfg):
    name = cfg.get('voice_profile_name', '')
    if not name:
        return dict(ok=False, error='请在设置中选择音色')
    try:
        for item in inspect_service('voicebox', cfg['voicebox_url']):
            if item.get('name') == name:
                return dict(ok=True, id=item['id'], name=name)
        return dict(ok=False, error='未找到所选音色，请重新检测')
    except (OSError, ValueError):
        return dict(ok=False, error='请启动 Voicebox 并检查本地地址')


def synthesize(cfg, text, directory, cancel):
    prof = profile(cfg)
    if not prof['ok']:
        raise ValueError(prof['error'])
    base = cfg['voicebox_url']
    size = cfg.get('voice_model_size') or '1.7B'
    body = dict(profile_id=prof['id'], text=text, language='zh', engine='qwen',
                model_size=size, max_chunk_chars=800, personality=False)
    with request(base, '/generate', body, 60) as res:
        job = json.load(res).get('id', '')
    if not re.fullmatch(r'[\w-]+', job):
        raise ValueError('Voicebox 未返回有效任务编号')
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        if cancel and cancel.is_set():
            raise ValueError('已取消等待配音')
        try:
            with request(base, '/audio/' + job, timeout=30) as res:
                if res.status == 200 and 'json' not in res.headers.get_content_type():
                    audio = res.read()
                    if audio:
                        break
        except urllib.error.HTTPError as exc:
            if exc.code not in (404, 409, 425):
                raise
        time.sleep(2)
    else:
        raise ValueError('等待配音超时，请在 Voicebox 检查任务')
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (uuid.uuid4().hex + '.wav')
    path.write_bytes(audio)
    with wave.open(str(path), 'rb') as wav:
        duration = wav.getnframes() / wav.getframerate()
    return dict(profile=prof, out_dir=str(directory), merged_path=str(path),
                total_segments=1, submitted_chunks=1, total_duration=duration,
                failed_indices=[], once=True, model_size=size, soft_limit=cfg.get('voice_soft_limit'))
