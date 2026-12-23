"""Local provider profiles. Never include credentials in browser responses."""
import json
import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit

STORE = Path(__file__).resolve().parent / 'data' / 'model-settings.json'
TASKS = ('chapters', 'shots', 'titles', 'proof', 'subtitles', 'storyboard', 'screen', 'short', 'long', 'topics', 'rewrite')


def read():
    if not STORE.exists():
        return {'profiles': [], 'routes': {}}
    return json.loads(STORE.read_text('utf8'))


def public():
    data = read()
    for row in data['profiles']:
        row['has_key'] = bool(row.pop('api_key', ''))
    return data


def save(data, cfg):
    old = {p['id']:p for p in read()['profiles']}
    profiles = {}
    for row in data['profiles']:
        ident = row['id']
        if not isinstance(ident, str) or not ident or ident in profiles or ident in ('default','local'):
            raise ValueError('服务编号重复，请重新添加')
        base = row['base_url'].strip().rstrip('/')
        url = urlsplit(base)
        if not url.hostname or url.username or url.password or url.query or url.fragment or not (
                url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('localhost','127.0.0.1','::1'))):
            raise ValueError('请使用 HTTPS 或本机 HTTP 地址，密钥单独填写')
        if base.endswith('/chat/completions'):
            base = base[:-len('/chat/completions')]
        name, model = row['name'].strip(), row['model'].strip()
        if not name or not model:
            raise ValueError('请填写服务名称和模型名')
        prior = old.get(ident,{})
        key = row.get('api_key','').strip()
        if not key and prior.get('base_url') == base:
            key = prior.get('api_key','')
        if not key and url.hostname not in ('localhost','127.0.0.1','::1'):
            raise ValueError('请填写 API Key，更换地址后需重新输入')
        profiles[ident] = dict(id=ident,name=name,base_url=base,model=model,api_key=key)
    routes = {}
    for task in TASKS:
        route = data['routes'].get(task,'')
        if route == 'default':
            if not (cfg.get('ai_fallback') or {}).get('base_url'):
                raise ValueError('请先在工作台设置默认在线 AI，或添加独立服务')
        elif route and route not in profiles:
            raise ValueError('请重新选择有效的服务')
        routes[task] = route
    tmp = STORE.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_text(json.dumps(dict(profiles=list(profiles.values()),routes=routes),ensure_ascii=False,indent=2),'utf8')
    os.replace(tmp, STORE)
    return public()


def resolve(cfg, task):
    data = read()
    route = data['routes'].get(task)
    if not route:
        if task in ('screen','short','long','topics'):
            return resolve(cfg,'titles')
        return cfg
    if route == 'default':
        ai = cfg.get('ai_fallback') or {}
        if not ai.get('base_url'):
            raise ValueError('默认在线 AI 未配置')
        return dict(cfg, ai_fallback=dict(ai, enabled=True))
    profile = next((p for p in data['profiles'] if p['id']==route), None)
    if not profile:
        raise ValueError('请重新选择 API 服务')
    return dict(cfg, ai_fallback=dict(profile,enabled=True), agnes_key_file='')
