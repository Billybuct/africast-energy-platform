"""Durable request reservations prevent double execution after retries or crashes."""
import asyncio
import hashlib
import sqlite3
from pathlib import Path
from contextlib import closing


class IdempotencyMiddleware:
    def __init__(self, app, path):
        self.app, self.path = app, Path(path)
        self.locks = {}
        self.guard = asyncio.Lock()
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS request_receipts(scope TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, status INTEGER, body BLOB, headers BLOB)')

    async def __call__(self, scope, receive, send):
        headers = dict(scope.get('headers', []))
        key = headers.get(b'idempotency-key')
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH') or not key:
            return await self.app(scope, receive, send)
        from starlette.responses import JSONResponse, Response
        if len(key) > 160 or len(key) < 8:
            return await JSONResponse({'detail': 'Invalid Idempotency-Key'}, 422)(scope, receive, send)
        data = b''
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            data += message.get('body', b'')
            if len(data) > 65536:
                return await JSONResponse({'detail': 'Request too large'}, 413)(scope, receive, send)
            if not message.get('more_body'):
                break
        actor = headers.get(b'authorization', b'') + headers.get(b'cookie', b'') + headers.get(b'x-afri-request-actor', b'')
        identity = hashlib.sha256(scope['path'].encode() + scope['method'].encode() + key + hashlib.sha256(actor).digest()).hexdigest()
        fingerprint = hashlib.sha256(data + scope.get('query_string', b'')).hexdigest()
        import json
        async with self.guard:
            lock, users = self.locks.get(identity, (asyncio.Lock(), 0))
            self.locks[identity] = (lock, users + 1)
        try:
            async with lock:
                await self._process(identity, fingerprint, data, scope, receive, send)
        finally:
            async with self.guard:
                held, users = self.locks[identity]
                if users == 1:
                    del self.locks[identity]
                else:
                    self.locks[identity] = (held, users - 1)

    async def _process(self, identity, fingerprint, data, scope, receive, send):
        from starlette.responses import JSONResponse, Response
        import json
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            row = db.execute('SELECT fingerprint,status,body,headers FROM request_receipts WHERE scope=?', (identity,)).fetchone()
            if row:
                if row[0] != fingerprint:
                    response = JSONResponse({'detail': 'Idempotency key belongs to a different payload'}, 409)
                elif row[1] is None:
                    response = JSONResponse({'detail': 'Request pending or interrupted; inspect saved record before retrying'}, 409)
                else:
                    response = Response(row[2], status_code=row[1], headers=json.loads(row[3]))
                return await response(scope, receive, send)
            db.execute('INSERT INTO request_receipts(scope,fingerprint) VALUES(?,?)', (identity, fingerprint))
        events, supplied = [], False
        async def replay():
            nonlocal supplied
            if not supplied:
                supplied = True
                return {'type': 'http.request', 'body': data, 'more_body': False}
            return await receive()
        async def capture(event):
            events.append(event)
        await self.app(scope, replay, capture)
        start = next(e for e in events if e['type'] == 'http.response.start')
        body = b''.join(e.get('body', b'') for e in events if e['type'] == 'http.response.body')
        saved_headers = {k.decode('latin1'): v.decode('latin1') for k, v in start.get('headers', [])}
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute('UPDATE request_receipts SET status=?,body=?,headers=? WHERE scope=?', (start['status'], body, json.dumps(saved_headers), identity))
        for event in events:
            await send(event)
