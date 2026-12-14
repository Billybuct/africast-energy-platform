"""Authenticated reverse-proxy gateway; the application origin stays loopback-only."""
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, RedirectResponse
from starlette.middleware.gzip import GZipMiddleware

from .identities import load_identities, verify_identity


LOGIN_PAGE = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AfriCast · Sign in</title><style>body{font:16px system-ui;background:#f3f7f5;color:#15394a;display:grid;place-items:center;min-height:90vh;margin:12px}main{max-width:400px;width:100%;box-sizing:border-box;background:white;padding:32px;border-radius:18px;box-shadow:0 10px 40px #1233}label{display:grid;gap:8px;margin:20px 0}input,select,button{font:inherit;padding:12px;border:1px solid #c9d8d2;border-radius:8px}button{background:#173c4d;color:white;width:100%;cursor:pointer}small{color:#58757a;line-height:1.6}h1{margin-bottom:4px}</style>
<main><h1>AfriCast</h1><p>Island Energy · 海岛清洁能源决策工作台</p><form method="post" action="/access/login"><label>Access / 访问身份<select name="role"><option value="viewer">Visitor / 访客</option><option value="editor">Team member / 团队成员</option></select></label><label>Identity / 身份编号 (optional)<input name="identity" maxlength="32" autocomplete="username"></label><label>Password / 访问口令<input type="password" name="password" required autocomplete="current-password"></label><button>Sign in / 登录</button></form><p><small>Ask the project owner for an access code.<br>请向项目负责人获取访问口令。</small></p></main></html>'''


def create_gateway(upstream=None, viewer_password=None, editor_password=None, transport=None, identities=None):
    upstream = upstream or os.environ.get('AFRICAST_ORIGIN', 'http://127.0.0.1:8000')
    if urlsplit(upstream).hostname not in {'127.0.0.1', 'localhost', 'app'}:
        raise RuntimeError('Gateway origin must be the local application service')
    viewer_password = viewer_password or os.environ.get('AFRICAST_VIEWER_PASSWORD', '')
    editor_password = editor_password or os.environ.get('AFRICAST_EDITOR_PASSWORD', '')
    if identities is None:
        identities = load_identities(os.environ['AFRICAST_IDENTITIES_FILE']) if os.environ.get('AFRICAST_IDENTITIES_FILE') else {}
    if not identities and (min(len(viewer_password), len(editor_password)) < 16 or viewer_password == editor_password):
        raise RuntimeError('Set distinct AFRICAST_VIEWER_PASSWORD and AFRICAST_EDITOR_PASSWORD, at least 16 characters each, or configure named identities')
    if identities and (any(0 < len(code) < 16 for code in (viewer_password, editor_password)) or (viewer_password and viewer_password == editor_password)):
        raise RuntimeError('Role access codes, when set, must be distinct and at least 16 characters')
    signing_key = secrets.token_bytes(32)
    revoked = {}
    passwords = {role: hashlib.sha256(code.encode()).digest() for role, code in (('viewer', viewer_password), ('editor', editor_password)) if code}
    buckets = defaultdict(deque)

    def rate_limit(key, maximum):
        stamp = time.monotonic()
        if len(buckets) > 4096:
            for old in list(buckets):
                if not buckets[old] or buckets[old][-1] < stamp - 60:
                    del buckets[old]
            if len(buckets) > 4096:
                return False
        bucket = buckets[key]
        while bucket and bucket[0] < stamp - 60:
            bucket.popleft()
        if len(bucket) >= maximum:
            return False
        bucket.append(stamp)
        return True

    def sign(role, identity=None):
        raw = (f'{role}:{int(time.time())}:{secrets.token_hex(16)}' + (f':{identity}' if identity else '')).encode()
        return base64.urlsafe_b64encode(raw).decode() + '.' + hmac.new(signing_key, raw, hashlib.sha256).hexdigest()

    def session(cookie):
        """(role, identity) of a valid session cookie, otherwise None; identity is None for a role-password session."""
        try:
            for old in list(revoked):
                if revoked[old] <= time.time():
                    del revoked[old]
            if hashlib.sha256(cookie.encode()).hexdigest() in revoked:
                return None
            raw64, signature = cookie.split('.')
            raw = base64.urlsafe_b64decode(raw64)
            if not hmac.compare_digest(signature, hmac.new(signing_key, raw, hashlib.sha256).hexdigest()):
                return None
            parts = raw.decode().split(':')
            if len(parts) not in (3, 4):
                return None
            role, issued, identity = parts[0], parts[1], (parts[3] if len(parts) == 4 else None)
            known = identities.get(identity, {}).get('role') == role if identity else role in passwords
            if known and 0 <= time.time() - int(issued) < 28800:
                return role, identity
        except (ValueError, TypeError, UnicodeError):
            pass
        return None

    def identify(cookie):
        found = session(cookie)
        return found[0] if found else None

    def actor_header(cookie):
        """The data owner forwarded to the application: the named identity when there is one, otherwise the session."""
        found = session(cookie)
        return 'user-' + found[1] if found and found[1] else hashlib.sha256(cookie.encode()).hexdigest()

    @asynccontextmanager
    async def lifespan(app):
        yield
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    @app.middleware('http')
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = ('private, max-age=3600' if request.url.path.startswith('/static/') and response.status_code == 200 else 'no-store')
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    @app.get('/access/status')
    def status(request: Request):
        role = identify(request.cookies.get('africast_session', ''))
        return {'role': role, 'protected': True, 'expires_hours': 8}

    @app.post('/access/login')
    async def login(request: Request):
        # Rate-limit all attempts across proxy addresses; never trust forwarded IPs.
        if not rate_limit('login', 12):
            return JSONResponse({'detail': 'Too many attempts; retry in one minute'}, 429)
        if request.headers.get('origin') and (urlsplit(request.headers['origin']).netloc != request.url.netloc or urlsplit(request.headers['origin']).scheme != request.url.scheme):
            return JSONResponse({'detail': 'Same-origin login required'}, 403)
        body = await request.body()
        if len(body) > 2048:
            return JSONResponse({'detail': 'Request too large'}, 413)
        is_json = 'application/json' in request.headers.get('content-type', '')
        try:
            payload = json.loads(body) if is_json else {k: v[0] for k, v in parse_qs(body.decode()).items()}
            role, password, identity = payload.get('role'), payload.get('password', ''), payload.get('identity') or None
            if identity is not None:
                role = verify_identity(identities, identity, password)
                valid = role is not None
            else:
                valid = role in passwords and isinstance(password, str) and hmac.compare_digest(passwords[role], hashlib.sha256(password.encode()).digest())
        except (ValueError, AttributeError, TypeError):
            valid, identity = False, None
        if not valid:
            return JSONResponse({'detail': 'Invalid access code / 访问口令不正确'}, 401)
        response = JSONResponse({'role': role}) if is_json else RedirectResponse('/', status_code=303)
        response.set_cookie('africast_session', sign(role, identity), max_age=28800, httponly=True, secure=request.url.scheme == 'https' or request.headers.get('x-forwarded-proto') == 'https', samesite='strict')
        return response

    @app.post('/access/logout')
    async def logout(request: Request):
        cookie = request.cookies.get('africast_session', '')
        if not request.headers.get('origin') or (urlsplit(request.headers['origin']).netloc != request.url.netloc or urlsplit(request.headers['origin']).scheme != request.url.scheme):
            return JSONResponse({'detail': 'Same-origin request required'}, 403)
        if identify(cookie):
            async with httpx.AsyncClient(transport=transport, timeout=10) as client:
                try:
                    cleanup = await client.delete(upstream.rstrip('/') + '/api/model-settings', headers={
                        'X-Afri-Gateway-Role': identify(cookie),
                        'X-Afri-Request-Actor': actor_header(cookie),
                        'Origin': str(request.url).split('/access/')[0],
                        'X-Afri-Public-Origin': str(request.url).split('/access/')[0]})
                    if cleanup.status_code >= 300:
                        return JSONResponse({'detail': 'Logout cleanup unavailable; retry'}, 503)
                except httpx.RequestError:
                    return JSONResponse({'detail': 'Logout cleanup unavailable; retry'}, 503)
            revoked[hashlib.sha256(cookie.encode()).hexdigest()] = time.time() + 28800
        response = RedirectResponse('/', status_code=303)
        response.delete_cookie('africast_session')
        return response

    @app.api_route('/{path:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'])
    async def proxy(path: str, request: Request):
        role = identify(request.cookies.get('africast_session', ''))
        if not role:
            return HTMLResponse(LOGIN_PAGE) if request.method == 'GET' and not path.startswith('api/') else JSONResponse({'detail': 'Sign in required'}, 401)
        cookie = request.cookies.get('africast_session', '')
        if not rate_limit(hashlib.sha256(cookie.encode()).hexdigest(), 180):
            return JSONResponse({'detail': 'Request rate limit; retry shortly'}, 429)
        mutating = request.method not in ('GET', 'HEAD')
        personal_action = (path == 'api/model-settings' and request.method in {'POST', 'DELETE'}) or (path == 'api/model-settings/test' and request.method == 'POST') or (path in {'api/energy/plans','api/energy/assistant'} and request.method == 'POST')
        if mutating and role != 'editor' and not personal_action:
            return JSONResponse({'detail': 'Viewer access is read-only / 访客为只读模式'}, 403)
        if mutating and (not request.headers.get('origin') or (urlsplit(request.headers['origin']).netloc != request.url.netloc or urlsplit(request.headers['origin']).scheme != request.url.scheme)):
            return JSONResponse({'detail': 'Same-origin request required'}, 403)
        if path in {'docs', 'redoc', 'openapi.json'}:
            return JSONResponse({'detail': 'Not available on public gateway'}, 404)
        params = dict(request.query_params)
        # an attachment upload carries a file (base64 of at most 5 MB); every other request keeps the 64 KiB limit
        limit = 7 * 1024 * 1024 if (path == 'api/energy/attachments' and request.method == 'POST') else 65536
        declared = request.headers.get('content-length', '')
        if declared.isdigit() and int(declared) > limit:
            return JSONResponse({'detail': 'Request too large'}, 413)
        body = await request.body()
        if len(body) > limit:
            return JSONResponse({'detail': 'Request too large'}, 413)
        headers = {k: v for k, v in request.headers.items() if k.lower() in {'content-type', 'accept', 'idempotency-key', 'origin'}}
        headers['X-Afri-Public-Origin'] = f'{request.url.scheme}://{request.url.netloc}'
        headers['X-Afri-Gateway-Role'] = role
        headers['X-Afri-Request-Actor'] = actor_header(cookie)
        issued = int(base64.urlsafe_b64decode(cookie.split('.')[0]).decode().split(':')[1])
        headers['X-Afri-Session-Remaining'] = str(max(0, int(28800 - (time.time() - issued))))
        async with httpx.AsyncClient(transport=transport, timeout=90) as client:
            try:
                result = await client.request(request.method, upstream.rstrip('/') + '/' + path.lstrip('/'), params=params, content=body, headers=headers)
            except httpx.RequestError:
                return JSONResponse({'detail': 'Application temporarily unavailable; retry / 服务暂不可用，请重试'}, 503)
        returned = {k: v for k, v in result.headers.items() if k.lower() in {'content-type', 'content-disposition'}}
        return Response(result.content, status_code=result.status_code, headers=returned)
    return app


def main():
    import uvicorn
    uvicorn.run(create_gateway(), host=os.environ.get('AFRICAST_GATEWAY_HOST', '127.0.0.1'), port=int(os.environ.get('AFRICAST_GATEWAY_PORT', '8010')), proxy_headers=True, forwarded_allow_ips='127.0.0.1')


if __name__ == '__main__':
    main()
