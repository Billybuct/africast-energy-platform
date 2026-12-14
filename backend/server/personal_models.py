"""Ephemeral personal DeepSeek credentials. Never serialize this vault."""
import json
import re
import threading
import time

import requests

BASE = 'https://api.deepseek.com'
TTL = 28800


def provider_failure(error):
    """Only static error messages cross the HTTP boundary, never upstream text."""
    code = getattr(getattr(error, 'response', None), 'status_code', None)
    if isinstance(error, requests.Timeout):
        kind, message = 'timeout', 'Provider timed out / 模型服务超时'
    elif code in (401, 403):
        kind, message = 'authentication', 'Provider rejected authentication / 模型服务鉴权失败'
    elif code == 402:
        kind, message = 'quota', 'Provider balance or quota unavailable / 模型服务额度不足'
    elif code == 429:
        kind, message = 'rate_limit', 'Provider rate limit; retry later / 模型服务限流，请稍后重试'
    else:
        kind, message = 'provider_or_model', 'Provider request failed; verify key, model and tool support / 模型请求失败，请检查密钥、模型与工具支持'
    return {'error_code': kind, 'detail': message}


class PersonalModels:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._entries = {}
        self._lock = threading.RLock()

    def _get(self, actor):
        with self._lock:
            for key in list(self._entries):
                if self._entries[key]['expires'] <= self.clock():
                    del self._entries[key]
            return self._entries.get(actor)

    def configure(self, actor, api_key, model, models, ttl=TTL):
        if not isinstance(api_key, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{8,512}', api_key.strip()):
            raise ValueError('Invalid API key')
        if model not in models:
            raise ValueError('Select an available provider model')
        with self._lock:
            self._get(actor)
            if len(self._entries) >= 4096 and actor not in self._entries:
                raise ValueError('Session capacity reached; retry later')
            self._entries[actor] = dict(key=api_key.strip(), model=model, models=models,
                                        expires=self.clock() + min(TTL, max(0, ttl)), tested=False)
        return self.status(actor)

    def status(self, actor):
        entry = self._get(actor)
        return {'configured': bool(entry), 'tested': bool(entry and entry['tested']),
                'model': entry['model'] if entry else None,
                'models': list(entry['models']) if entry else [],
                'expires_in_seconds': max(0, int(entry['expires'] - self.clock())) if entry else 0,
                'storage': 'session_memory', 'provider': 'DeepSeek'}

    def credentials(self, actor):
        entry = self._get(actor)
        return (entry['key'], entry['model']) if entry else (None, None)

    def delete(self, actor):
        with self._lock:
            self._entries.pop(actor, None)
        return self.status(actor)

    @staticmethod
    def models(api_key):
        if not isinstance(api_key, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{8,512}', api_key.strip()):
            raise ValueError('Invalid API key')
        response = requests.get(BASE + '/models', headers={'Authorization': 'Bearer ' + api_key.strip()}, timeout=15, allow_redirects=False)
        response.raise_for_status()
        models = [row['id'] for row in response.json()['data'] if isinstance(row, dict) and isinstance(row.get('id'), str)
                  and re.fullmatch(r'deepseek-[a-z0-9.-]{1,90}', row['id']) and api_key.strip() not in row['id']]
        if not models:
            raise ValueError('No available models')
        return models

    def test(self, actor):
        key, model = self.credentials(actor)
        if not key:
            raise ValueError('Configure your personal API key first')
        with self._lock:
            entry = self._get(actor)
            if entry:
                entry['tested'] = False
        response = requests.post(BASE + '/chat/completions', headers={'Authorization': 'Bearer ' + key},
            json={'model': model, 'messages': [{'role': 'user', 'content': 'Call connection_check with ok=true.'}],
                  'max_tokens': 128, 'temperature': 0, 'thinking': {'type': 'disabled'},
                  'tools': [{'type': 'function', 'function': {'name': 'connection_check',
                    'description': 'Confirm tool support', 'parameters': {'type': 'object',
                    'properties': {'ok': {'type': 'boolean'}}, 'required': ['ok'], 'additionalProperties': False}}}],
                  'tool_choice': {'type': 'function', 'function': {'name': 'connection_check'}}}, timeout=20, allow_redirects=False)
        response.raise_for_status()
        calls = response.json()['choices'][0]['message'].get('tool_calls', [])
        if not any(c['function']['name'] == 'connection_check' and json.loads(c['function']['arguments']) == {'ok': True} for c in calls):
            raise ValueError('Provider did not return the expected tool call')
        with self._lock:
            entry = self._get(actor)
            if entry and (entry['key'], entry['model']) == (key, model):
                entry['tested'] = True
        return self.status(actor)
