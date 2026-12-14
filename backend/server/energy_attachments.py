"""Validation of files attached to site evidence.

A file supports an evidence record; it never changes the state of a review item by itself. Only a small set of
document and image types is accepted, the content must match the type it claims, and a file name can never be a path.
The server stores the bytes together with their SHA256 so that the handover can show exactly what was attached.
"""
import hashlib
import re
import unicodedata

MAX_BYTES = 5 * 1024 * 1024
MAX_FILES_PER_PLAN = 20
MAX_BYTES_PER_PLAN = 20 * 1024 * 1024
MAX_NAME = 120
# extension: (content type, check of the first bytes or None for text)
TYPES = {'pdf': ('application/pdf', b'%PDF-'), 'png': ('image/png', b'\x89PNG\r\n\x1a\n'), 'jpg': ('image/jpeg', b'\xff\xd8\xff'),
         'jpeg': ('image/jpeg', b'\xff\xd8\xff'), 'txt': ('text/plain', None), 'csv': ('text/csv', None)}
_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


def clean_name(value):
    """The base name only, without control or path characters, at most MAX_NAME characters; ValueError if nothing is left."""
    if not isinstance(value, str):
        raise ValueError('File name required')
    name = unicodedata.normalize('NFC', value).replace('\\', '/').split('/')[-1].strip()
    if name.startswith('.'):
        raise ValueError('File name must not start with a dot')
    name = _UNSAFE.sub('_', name).strip(' .')
    if not name or len(name) > MAX_NAME:
        raise ValueError('File name must be 1 to 120 characters')
    return name


def clean_attachment(name, content_type, data):
    """Validated metadata of an upload: name, content type and SHA256. Raises ValueError with the reason."""
    name = clean_name(name)
    extension = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if extension not in TYPES:
        raise ValueError('Allowed file types: ' + ', '.join(sorted(TYPES)))
    expected, magic = TYPES[extension]
    if content_type not in (None, '') and str(content_type).split(';')[0].strip().lower() != expected:
        raise ValueError('The content type does not match the file type')
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError('The file is empty')
    if len(data) > MAX_BYTES:
        raise ValueError('The file is larger than 5 MB')
    if magic is not None:
        if not bytes(data).startswith(magic):
            raise ValueError('The file content does not match its type')
    else:
        try:
            bytes(data).decode('utf-8')
        except UnicodeDecodeError:
            raise ValueError('Text files must be UTF-8') from None
        if b'\x00' in data:
            raise ValueError('Text files must not contain null bytes')
    return {'name': name, 'content_type': expected, 'size': len(data), 'sha256': hashlib.sha256(bytes(data)).hexdigest()}


def disposition(name):
    """A Content-Disposition value with an ASCII fallback and the exact UTF-8 name; the file is always a download, never shown inline."""
    from urllib.parse import quote
    ascii_name = re.sub(r'[^A-Za-z0-9._-]', '_', name) or 'file'
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"
