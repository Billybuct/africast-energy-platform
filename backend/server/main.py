"""Seychelles island-energy decision workspace."""
from pathlib import Path
import hashlib
import json
import secrets
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .energy_api import register_energy
from .idempotency import IdempotencyMiddleware
from .personal_models import PersonalModels, provider_failure

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT.parent / "frontend" / "static"
DATA = ROOT / "data"


class SecretSafeIdempotencyMiddleware(IdempotencyMiddleware):
    async def __call__(self, scope, receive, send):
        if scope.get("path", "").startswith("/api/model-settings"):
            return await self.app(scope, receive, send)
        return await super().__call__(scope, receive, send)


def create_app(db_path: Path | None = None, cache_path: Path | None = None):
    # A supplied database path selects an isolated data directory for tests.
    data_dir = Path(db_path).parent if db_path else DATA
    data_dir.mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="AfriCast Seychelles Island Energy", version="1.4.0")
    app.add_middleware(SecretSafeIdempotencyMiddleware,
                       path=data_dir / 'request_receipts.sqlite3')
    personal_models = PersonalModels()
    app.state.personal_models = personal_models
    local_sessions = {}

    def personal_actor(request, response=None):
        actor = request.headers.get('x-afri-request-actor')
        if actor and request.headers.get('x-afri-gateway-role') in {'viewer', 'editor'}:
            return 'gateway:' + actor
        # The application origin is loopback-only; public access goes through the gateway.
        cookie = request.cookies.get('africast_personal', '')
        stamp = personal_models.clock()
        for old in list(local_sessions):
            if local_sessions[old] <= stamp:
                personal_models.delete('local:' + old)
                del local_sessions[old]
        hashed = hashlib.sha256(cookie.encode()).hexdigest() if cookie else ''
        if hashed not in local_sessions:
            if response is None:
                return None
            cookie = secrets.token_urlsafe(32)
            hashed = hashlib.sha256(cookie.encode()).hexdigest()
            local_sessions[hashed] = stamp + 28800
            response.set_cookie('africast_personal', cookie, max_age=28800, httponly=True,
                                secure=request.url.scheme == 'https', samesite='strict')
        return 'local:' + hashed

    def personal_origin(request):
        origin = request.headers.get('origin')
        expected = request.headers.get('x-afri-public-origin') if request.headers.get('x-afri-gateway-role') in {'viewer', 'editor'} else str(request.base_url).rstrip('/')
        if not origin or not expected or urlsplit(origin).netloc != urlsplit(expected).netloc or urlsplit(origin).scheme != urlsplit(expected).scheme:
            raise HTTPException(403, 'Same-origin request required')

    @app.get('/api/model-settings')
    def get_model_settings(request: Request, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        return personal_models.status(personal_actor(request, response))

    @app.post('/api/model-settings')
    async def set_model_settings(request: Request):
        personal_origin(request)
        response = JSONResponse({})
        actor = personal_actor(request, response)
        try:
            raw = await request.body()
            if len(raw) > 2048:
                raise ValueError()
            payload = json.loads(raw)
            key = payload.get('api_key') or personal_models.credentials(actor)[0]
            models = personal_models.models(key)
            model = payload.get('model') or ('deepseek-flash' if 'deepseek-flash' in models else models[0])
            remaining = int(request.headers.get('x-afri-session-remaining', 28800)) if actor.startswith('gateway:') else int(local_sessions[actor[6:]] - personal_models.clock())
            result = personal_models.configure(actor, key, model, models, ttl=remaining)
        except Exception as error:
            # Never expose provider response text or validation input containing a key.
            return JSONResponse(provider_failure(error), 400, headers={'Cache-Control': 'no-store'})
        response.body = json.dumps(result).encode()
        response.headers['content-length'] = str(len(response.body))
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.delete('/api/model-settings')
    def delete_model_settings(request: Request):
        personal_origin(request)
        result = personal_models.delete(personal_actor(request))
        response = JSONResponse(result, headers={'Cache-Control': 'no-store'})
        response.delete_cookie('africast_personal')
        return response

    @app.post('/api/model-settings/test')
    def test_model_settings(request: Request):
        personal_origin(request)
        try:
            return JSONResponse(personal_models.test(personal_actor(request)), headers={'Cache-Control': 'no-store'})
        except Exception as error:
            return JSONResponse(provider_failure(error), 400, headers={'Cache-Control': 'no-store'})

    register_energy(app, data_dir, STATIC, personal_actor, personal_origin, personal_models)
    app.mount('/static', StaticFiles(directory=str(STATIC)), name='static')

    @app.get('/')
    def index():
        return FileResponse(STATIC / 'energy.html')

    @app.get('/api/health')
    def health():
        return {'status': 'ok', 'version': '1.4.0',
                'product': 'island_energy',
                'energy_available': app.state.energy.status()['available']}

    @app.get('/api/config')
    def runtime_config():
        return {'region': 'seychelles', 'country': 'Seychelles',
                'timezone': 'Indian/Mahe', 'languages': ['zh', 'en'],
                'scope': 'historical_reference', 'forecast_horizon_hours': 48}

    return app


app = create_app()
