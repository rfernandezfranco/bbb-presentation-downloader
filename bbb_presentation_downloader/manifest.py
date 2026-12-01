"""Bounded validation of the existing schema-1 archive contract."""

from datetime import datetime
import re
import unicodedata

from .recording import safe_relative


MAX_ENTRIES = 100000
MAX_MANIFEST_BYTES = 32 * 1024 * 1024


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def _text(value, limit=4096):
    return isinstance(value, str) and len(value) <= limit


def validate_manifest(value):
    if not isinstance(value, dict) or type(value.get('schema_version')) is not int or value['schema_version'] != 1:
        raise ValueError('Unsupported manifest')
    if not _text(value.get('recording_id'), 200) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,200}', value['recording_id']):
        raise ValueError('Invalid recording ID')
    if not _text(value.get('created_at'), 64) or datetime.fromisoformat(value['created_at'].replace('Z', '+00:00')).utcoffset() is None:
        raise ValueError('Invalid creation date')
    if value.get('status') not in ('complete', 'incomplete'):
        raise ValueError('Invalid status')
    for key in ('compatibility', 'offline_audit'):
        if value.get(key) not in ('unverified', 'verified'):
            raise ValueError('Invalid verification state')
    version = value.get('server_version')
    if version is not None and (not _text(version, 128) or not re.fullmatch(r'\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.]+)?', version)):
        raise ValueError('Invalid server version')
    player = value.get('player')
    if not isinstance(player, dict) or player.get('standalone') is not True or not _text(player.get('revision'), 256) or not player['revision']:
        raise ValueError('Invalid player metadata')
    for key in ('issues', 'absent', 'capabilities'):
        items = value.get(key)
        if not isinstance(items, list) or len(items) > MAX_ENTRIES or not all(_text(item) for item in items):
            raise ValueError('Invalid metadata list')
    files = value.get('files')
    if not isinstance(files, list) or not 0 < len(files) <= MAX_ENTRIES:
        raise ValueError('Invalid inventory size')
    seen, directories = set(), set()
    for entry in files:
        if not isinstance(entry, dict):
            raise ValueError('Invalid entry')
        name = entry.get('path')
        if not _text(name, 4096):
            raise ValueError('Invalid path')
        safe_relative(name)
        if any(unicodedata.category(char).startswith('C') for char in name):
            raise ValueError('Control character in path')
        identity = unicodedata.normalize('NFC', name).casefold()
        parents = {identity[:index] for index, char in enumerate(identity) if char == '/'}
        if identity in seen or identity in directories or parents & seen:
            raise ValueError('Aliased or conflicting path')
        seen.add(identity)
        directories.update(parents)
        kind = entry.get('kind')
        if not ((name.startswith('recording/') and kind in ('recording', 'player'))
                or (name.startswith('runtime/bbb_presentation_downloader/') and kind == 'runtime')
                or (name in ('play.py', 'Play.bat', 'Play.command', 'Play.sh') and kind == 'runtime')
                or (name == 'LICENSE' and kind == 'license')):
            raise ValueError('Invalid inventory namespace')
        if type(entry.get('size')) is not int or not 0 <= entry['size'] <= 64 * 1024 ** 3:
            raise ValueError('Invalid file size')
        if not _text(entry.get('sha256'), 64) or not re.fullmatch(r'[a-f0-9]{64}', entry['sha256']):
            raise ValueError('Invalid digest')
    return value
