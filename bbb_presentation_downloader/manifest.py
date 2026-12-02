"""Bounded validation of schema-1 and data-only schema-2 archive contracts."""

from datetime import datetime
from pathlib import Path
import re
import unicodedata

from .recording import recording_data_name, safe_relative


MAX_ENTRIES = 100000
MAX_MANIFEST_BYTES = 32 * 1024 * 1024
DATA_CONTRACT = "bbb-playback-data-v1"
SUPPORTED_DATA_CONTRACTS = frozenset({DATA_CONTRACT})
EXECUTABLE_SUFFIXES = {".js", ".mjs", ".cjs", ".wasm"}
FORBIDDEN_DATA_PREFIXES = ("static/", "styles/", "offline-assets/", "licenses/", "sources/")
FORBIDDEN_DATA_FILES = {"index.html", "player.json", "manifest.json", "asset-manifest.json"}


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
    if not isinstance(value, dict) or type(value.get('schema_version')) is not int:
        raise ValueError('Unsupported manifest')
    if value['schema_version'] == 1:
        return _validate_v1(value)
    if value['schema_version'] == 2:
        return _validate_v2(value)
    raise ValueError('Unsupported manifest')


def _validate_v1(value):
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


def _validate_v2(value):
    allowed = {'schema_version', 'recording_id', 'created_at', 'server_version',
               'compatibility', 'offline_audit', 'status', 'exporter_version',
               'data_contract', 'capabilities', 'absent', 'issues', 'files'}
    if set(value) - allowed:
        raise ValueError('Unexpected manifest field')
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
    exporter = value.get('exporter_version')
    if not _text(exporter, 64) or not re.fullmatch(r'[a-zA-Z0-9._-]{1,64}', exporter):
        raise ValueError('Invalid exporter version')
    contract = value.get('data_contract')
    if not _text(contract, 64) or not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}', contract):
        raise ValueError('Invalid data contract')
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
        if not _text(name, 4096) or not name.startswith('recording/'):
            raise ValueError('Invalid path')
        safe_relative(name)
        if any(unicodedata.category(char).startswith('C') for char in name):
            raise ValueError('Control character in path')
        relative = name[len('recording/'):]
        if Path(relative).name.lower() in ('index.html', 'index.htm'):
            raise ValueError('Index document in data inventory')
        if relative in FORBIDDEN_DATA_FILES or relative.startswith(FORBIDDEN_DATA_PREFIXES):
            raise ValueError('Player or application file in data inventory')
        if not recording_data_name(relative):
            raise ValueError('Unexpected data path')
        if Path(relative).suffix.lower() in EXECUTABLE_SUFFIXES:
            raise ValueError('Executable file in data inventory')
        identity = unicodedata.normalize('NFC', name).casefold()
        parents = {identity[:index] for index, char in enumerate(identity) if char == '/'}
        if identity in seen or identity in directories or parents & seen:
            raise ValueError('Aliased or conflicting path')
        seen.add(identity)
        directories.update(parents)
        if entry.get('kind') != 'recording':
            raise ValueError('Invalid inventory namespace')
        if type(entry.get('size')) is not int or not 0 <= entry['size'] <= 64 * 1024 ** 3:
            raise ValueError('Invalid file size')
        if not _text(entry.get('sha256'), 64) or not re.fullmatch(r'[a-f0-9]{64}', entry['sha256']):
            raise ValueError('Invalid digest')
    return value
