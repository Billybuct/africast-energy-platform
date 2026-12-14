"""Named identities for the gateway: a stable owner for plans, evidence and reviews across sessions and restarts.

Without this, every sign-in is a new anonymous session and a plan saved yesterday cannot be reopened today.
An identity file lists people (or shared accounts) with a role and a salted hash of an access code. Plain access
codes are never stored. The gateway derives the data owner from the identity id, not from the session cookie.

File format (JSON):  {"identities": [{"id": "ops-1", "role": "editor", "hash": "scrypt$<salt hex>$<hash hex>"}]}

Manage the file with:  python -m server.identities add --file identities.json --id ops-1 --role editor
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from pathlib import Path

ID_PATTERN = re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')
ROLES = ('viewer', 'editor')
MIN_CODE_LENGTH = 16
MAX_CODE_LENGTH = 256
SCRYPT = {'n': 2 ** 14, 'r': 8, 'p': 1, 'maxmem': 64 * 1024 * 1024, 'dklen': 32}
SALT_BYTES = 16


def hash_code(code, salt=None):
    """Salted scrypt hash in the stored format `scrypt$<salt hex>$<hash hex>`."""
    salt = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
    return 'scrypt$' + salt.hex() + '$' + hashlib.scrypt(code.encode('utf-8'), salt=salt, **SCRYPT).hex()


def _parse(stored):
    parts = stored.split('$') if isinstance(stored, str) else []
    if len(parts) != 3 or parts[0] != 'scrypt':
        raise ValueError('Unsupported hash format')
    return bytes.fromhex(parts[1]), bytes.fromhex(parts[2])


# Checked against when the identity is unknown so that both cases take the same time.
_DECOY = hash_code(secrets.token_urlsafe(24))


def verify_code(code, stored):
    """Constant-time check of an access code against a stored hash; False for anything malformed."""
    if not isinstance(code, str) or not 0 < len(code) <= MAX_CODE_LENGTH:
        return False
    try:
        salt, expected = _parse(stored)
    except ValueError:
        return False
    actual = hashlib.scrypt(code.encode('utf-8'), salt=salt, **SCRYPT)
    return hmac.compare_digest(actual, expected)


def verify_identity(identities, identity_id, code):
    """The identity's role when the code is right, otherwise None. Unknown ids cost the same as wrong codes."""
    entry = identities.get(identity_id) if isinstance(identity_id, str) else None
    ok = verify_code(code, entry['hash'] if entry else _DECOY)
    return entry['role'] if entry and ok else None


def load_identities(path):
    """Identities keyed by id. Raises RuntimeError for a file that cannot be trusted rather than starting without it."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        entries = data['identities']
        if not isinstance(entries, list) or not entries:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise RuntimeError('Identity file is missing, unreadable or empty') from None
    identities = {}
    for entry in entries:
        try:
            identity_id, role, stored = entry['id'], entry['role'], entry['hash']
            _parse(stored)
        except (KeyError, TypeError, ValueError):
            raise RuntimeError('Identity file has an invalid entry') from None
        if not isinstance(identity_id, str) or not ID_PATTERN.match(identity_id) or role not in ROLES or identity_id in identities:
            raise RuntimeError('Identity file has an invalid or duplicate entry')
        identities[identity_id] = {'role': role, 'hash': stored}
    return identities


def add_identity(path, identity_id, role, code=None):
    """Add an identity and return its access code (generated when not given). The code is shown once and not stored."""
    if not ID_PATTERN.match(identity_id) or role not in ROLES:
        raise ValueError('Identity id must be 1 to 32 lowercase letters, digits, - or _; role viewer or editor')
    if code is not None and not MIN_CODE_LENGTH <= len(code) <= MAX_CODE_LENGTH:
        raise ValueError(f'Access code must have at least {MIN_CODE_LENGTH} characters')
    target = Path(path)
    entries = []
    if target.exists():
        entries = [{'id': key, 'role': value['role'], 'hash': value['hash']} for key, value in load_identities(target).items()]
    if any(entry['id'] == identity_id for entry in entries):
        raise ValueError('Identity already exists')
    code = code or secrets.token_urlsafe(18)
    entries.append({'id': identity_id, 'role': role, 'hash': hash_code(code)})
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, suffix='.tmp')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump({'identities': entries}, stream, indent=2)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return code


def main():
    parser = argparse.ArgumentParser(description='Manage gateway identities')
    commands = parser.add_subparsers(dest='command', required=True)
    add = commands.add_parser('add', help='add an identity and print its access code once')
    add.add_argument('--file', required=True)
    add.add_argument('--id', required=True)
    add.add_argument('--role', required=True, choices=ROLES)
    args = parser.parse_args()
    print(f'Access code for {args.id} (shown once, not stored): ' + add_identity(args.file, args.id, args.role))


if __name__ == '__main__':
    main()
