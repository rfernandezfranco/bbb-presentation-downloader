#!/usr/bin/env python3
"""Build a reproducible, self-contained Python zipapp and launcher ZIP."""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import mkdtemp
import uuid
import zipfile


ROOT = Path(__file__).resolve().parent.parent
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
BUILD_TIME = "1980-01-01T00:00:00Z"
APP_NAME = "BBB-Presentation-Downloader"
APPLICATION_FILES = (
    '__init__.py', '__main__.py', 'app.py', 'archive.py', 'cli.py', 'errors.py', 'http_service.py',
    'importer.py', 'limits.py', 'locking.py', 'manifest.py', 'network.py', 'paths.py', 'player.py', 'recording.py', 'runtime.py', 'server.py', 'storage.py', 'transfer.py',
    'resources/__init__.py', 'resources/Play.bat', 'resources/Play.command', 'resources/Play.sh',
    'resources/app.html', 'resources/app.js', 'resources/i18n.js', 'resources/style.css',
    'resources/player-bundle.json', 'resources/player.zip',
)
__main___BODY = (
    'import sys\n'
    'if sys.version_info < (3, 11):\n'
    ' raise SystemExit("Please install Python 3.11 or newer from https://www.python.org/downloads/")\n'
    'from bbb_presentation_downloader.app import main\n'
    'raise SystemExit(main())\n'
).encode('utf-8')


def application_inventory():
    source = ROOT / 'bbb_presentation_downloader'
    if source.is_symlink():
        raise ValueError('Application source must not be a symbolic link')
    actual = set()
    for path in source.rglob('*'):
        relative = path.relative_to(source)
        if path.is_symlink():
            raise ValueError('Symbolic links are not allowed in application sources')
        if '__pycache__' in relative.parts or path.suffix == '.pyc':
            continue
        if path.is_file():
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('Application sources must be regular single-link files')
            actual.add(relative.as_posix())
    if actual != set(APPLICATION_FILES):
        raise ValueError('Application files do not match the reviewed packaging inventory')
    for name in ('Start.bat', 'Start.command', 'Start.sh', 'LICENSE'):
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Missing or unsafe distribution input: ' + name)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Unsafe distribution input: ' + name)
    return [(name, source / name) for name in APPLICATION_FILES]


def _git_identity():
    try:
        commit = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'],
                                check=True, capture_output=True, text=True).stdout.strip()
        status = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain',
                                 '--untracked-files=all'],
                                check=True, capture_output=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return {'commit': None, 'dirty': None, 'source': 'worktree'}
    return {'commit': commit or None, 'dirty': bool(status), 'source': 'git'}


def _head_blobs():
    result = subprocess.run(['git', '-C', str(ROOT), 'ls-tree', '-r', '-z', '--full-tree', 'HEAD'],
                            check=True, capture_output=True)
    entries = {}
    for line in result.stdout.split(b'\0'):
        if not line:
            continue
        metadata, path = line.split(b'\t', 1)
        mode, kind, oid = metadata.split(b' ')
        if kind == b'blob':
            entries[path.decode('utf-8')] = oid.decode('ascii')
    return entries


def _verify_clean_sources(check_status=True):
    if check_status:
        identity = _git_identity()
        if identity.get('commit') is None or identity.get('dirty') is not False:
            raise ValueError('Release builds require a clean Git worktree with a commit')
    blobs = _head_blobs()
    required = ['bbb_presentation_downloader/' + name for name in APPLICATION_FILES]
    required += ['Start.bat', 'Start.command', 'Start.sh', 'LICENSE', 'tools/player-lock.json',
                 'tools/player-package.json', 'tools/player-package-lock.json', 'tools/sca-exceptions.json']
    required += [path.relative_to(ROOT).as_posix()
                 for path in sorted((ROOT / 'tools/player-overrides').rglob('*'))
                 if path.is_file()]
    for name in required:
        oid = blobs.get(name)
        if oid is None:
            raise ValueError('Release input is not tracked at HEAD: ' + name)
        expected = subprocess.run(['git', '-C', str(ROOT), 'cat-file', 'blob', oid],
                                  check=True, capture_output=True).stdout
        path = ROOT / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != expected:
            raise ValueError('Release input differs from HEAD: ' + name)


def _player_lock():
    path = ROOT / 'tools/player-lock.json'
    try:
        body = path.read_bytes()
        lock = json.loads(body)
    except (OSError, ValueError, TypeError):
        raise ValueError('Missing or invalid tools/player-lock.json') from None
    if not isinstance(lock, dict) or not isinstance(lock.get('player'), dict):
        raise ValueError('Invalid player lock')
    return lock, hashlib.sha256(body).hexdigest()


def _verify_player_source(lock):
    player_zip = ROOT / 'bbb_presentation_downloader/resources/player.zip'
    try:
        with zipfile.ZipFile(player_zip) as archive:
            source = archive.read('sources/bbb-playback.tar')
            outer_lock = json.loads(archive.read('sources/player-lock.json'))
        if hashlib.sha256(source).hexdigest() != lock['player'].get('source_archive_sha256'):
            raise ValueError('Player source archive does not match the lock')
        with tarfile.open(fileobj=io.BytesIO(source), mode='r') as archive:
            package_lock = archive.extractfile('bbb-playback/package-lock.json').read()
            package_json = archive.extractfile('bbb-playback/package.json').read()
            upstream_package = archive.extractfile('bbb-playback/upstream-package.json').read()
            embedded_lock = json.loads(archive.extractfile('bbb-playback/player-lock.json').read())
        expected_lock = json.loads(json.dumps(lock))
        expected_lock['player'].pop('source_archive_sha256', None)
        if embedded_lock != expected_lock or outer_lock != expected_lock:
            raise ValueError('Embedded player lock is not the reviewed lock')
        tracked_lock = (ROOT / 'tools/player-package-lock.json').read_bytes()
        tracked_package = (ROOT / 'tools/player-package.json').read_bytes()
        if (hashlib.sha256(package_lock).hexdigest() != lock['player'].get('package_lock_sha256')
                or tracked_lock != package_lock):
            raise ValueError('Player package lock does not match the reviewed lock')
        if (hashlib.sha256(package_json).hexdigest() != lock['player'].get('package_json_sha256')
                or tracked_package != package_json):
            raise ValueError('Player package metadata does not match the review')
        if hashlib.sha256(upstream_package).hexdigest() != lock['player'].get('upstream_package_json_sha256'):
            raise ValueError('Upstream player package metadata does not match the review')
    except (OSError, KeyError, TypeError, zipfile.BadZipFile, tarfile.TarError):
        raise ValueError('Player source provenance is missing or invalid') from None


def _player_metadata(lock):
    _verify_player_source(lock)
    sys.path.insert(0, str(ROOT))
    from bbb_presentation_downloader.player import _bundle
    metadata, files = _bundle()
    override_path = ROOT / 'tools/player-overrides/manifest.json'
    override_manifest = json.loads(override_path.read_text())
    override_digest = hashlib.sha256(json.dumps(
        override_manifest, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    if (metadata.get('revision') != lock['player'].get('revision')
            or metadata.get('version') != lock['player'].get('version')
            or metadata.get('adaptation') != lock['player'].get('adaptation')
            or metadata.get('overrides_sha256') != lock['player'].get('overrides_sha256')
            or metadata.get('toolchain') != lock['player'].get('toolchain')
            or override_digest != lock['player'].get('overrides_sha256')):
        raise ValueError('Player provenance does not match tools/player-lock.json')
    try:
        player = json.loads(files['player.json'])
    except (KeyError, ValueError, TypeError):
        raise ValueError('Player bundle is missing player.json') from None
    expected = [{key: asset.get(key) for key in ('name', 'version', 'integrity')}
                for asset in lock.get('assets', [])]
    if player.get('asset_packages') != expected:
        raise ValueError('Player asset packages do not match tools/player-lock.json')
    if player.get('toolchain') != lock['player'].get('toolchain'):
        raise ValueError('Player toolchain does not match tools/player-lock.json')
    return metadata, files


def _entry(name, body, mode=0o644):
    return {'name': name, 'body': body, 'mode': mode,
            'size': len(body), 'sha256': hashlib.sha256(body).hexdigest()}


def _inventory(entries):
    return [
        {'path': entry['name'], 'size': entry['size'], 'sha256': entry['sha256']}
        for entry in sorted(entries, key=lambda item: item['name'].encode('utf-8'))
    ]


def _inventory_hash(entries):
    return hashlib.sha256((json.dumps(_inventory(entries), sort_keys=True,
                                      separators=(',', ':')) + '\n').encode('utf-8')).hexdigest()


def _zip_info(name, mode):
    try:
        name.encode('ascii')
    except UnicodeEncodeError:
        raise ValueError('Release archive names must be ASCII') from None
    info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
    info.compress_type = zipfile.ZIP_STORED
    info.create_system = 3
    info.create_version = 20
    info.extract_version = 20
    info.external_attr = (stat.S_IFREG | mode) << 16
    info.internal_attr = 0
    info.flag_bits = 0
    return info


def _write_zip(target, entries, shebang=b''):
    names = [entry['name'] for entry in entries]
    if len(names) != len(set(names)):
        raise ValueError('Release archive contains duplicate names')
    with target.open('wb') as stream:
        stream.write(shebang)
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
            for entry in sorted(entries, key=lambda item: item['name'].encode('utf-8')):
                archive.writestr(_zip_info(entry['name'], entry['mode']), entry['body'])


def _read_application_entries():
    entries = [_entry('bbb_presentation_downloader/' + name, path.read_bytes())
               for name, path in application_inventory()]
    entries.append(_entry('bbb_presentation_downloader/resources/LICENSE',
                          (ROOT / 'LICENSE').read_bytes()))
    entries.append(_entry('__main__.py', __main___BODY))
    return entries


def _guide():
    return (
        "BBB Presentation Downloader\n\n"
        "Requires a security-supported CPython 3.11–3.15 release and an updated web browser.\n"
        "If Python is missing, install it once from https://www.python.org/downloads/\n\n"
        "The interface follows your browser language: English, Spanish, or Portuguese.\n"
        "Button names in these instructions use English.\n\n"
        "1. Extract this ZIP into a folder of your choice.\n"
        "2. Windows: open Start.bat. macOS: open Start.command. Linux: run Start.sh.\n"
        "3. Your browser opens. Paste a recording link and choose Save recording.\n"
        "4. Choose Watch to play, or Create ZIP to share a copy.\n\n"
        "Use Cancel to stop an operation; paste the same link to resume a download.\n"
        "Standard limits: 32 GiB, 10,000 recording resources, and 24 hours.\n"
        "If offered, Retry with larger limits applies only to that operation.\n"
        "At least 512 MiB of disk space must remain free.\n\n"
        "Recordings are saved automatically under Downloads/BBB Recordings.\n"
        "Keep the application running during downloads and playback.\n"
        "Use Exit app when you are finished.\n\n"
        "If your file manager does not run the launcher, open a terminal in this\n"
        "folder and run: python3 BBB-Presentation-Downloader.pyz\n\n"
        "The player is included. No Git, Node.js, npm, or manual setup is needed.\n"
        "BBB 2.3 through 4.0 is the compatibility target; full parity is not yet verified.\n"
    )


def _bundle_entries(app_body):
    entries = []
    for name in ('Start.bat', 'Start.command', 'Start.sh', 'LICENSE'):
        body = (ROOT / name).read_bytes()
        entries.append(_entry('BBB Presentation Downloader/' + name, body,
                              0o755 if name.endswith(('.command', '.sh')) else 0o644))
    entries.append(_entry('BBB Presentation Downloader/' + APP_NAME + '.pyz', app_body, 0o755))
    entries.append(_entry('BBB Presentation Downloader/READ ME.txt',
                          _guide().encode('utf-8'), 0o644))
    return entries


def _sri_checksum(value):
    try:
        algorithm, encoded = str(value).split('-', 1)
        if algorithm != 'sha512':
            return None
        return base64.b64decode(encoded, validate=True).hex()
    except (TypeError, ValueError):
        return None


def _sbom(app_entries, player_metadata, player_lock, app_hash, identity):
    inventory_hash = _inventory_hash(app_entries)
    app_id = 'SPDXRef-Package-application'
    player_id = 'SPDXRef-Package-bbb-playback'
    runtime_id = 'SPDXRef-Package-cpython'
    files = []
    relationships = [
        {'spdxElementId': 'SPDXRef-DOCUMENT', 'relationshipType': 'DESCRIBES',
         'relatedSpdxElement': app_id},
        {'spdxElementId': app_id, 'relationshipType': 'DEPENDS_ON',
         'relatedSpdxElement': player_id},
        {'spdxElementId': app_id, 'relationshipType': 'DEPENDS_ON',
         'relatedSpdxElement': runtime_id},
    ]
    for entry in sorted(app_entries, key=lambda item: item['name'].encode('utf-8')):
        file_id = 'SPDXRef-File-' + hashlib.sha256(entry['name'].encode('utf-8')).hexdigest()[:24]
        files.append({
            'SPDXID': file_id,
            'fileName': './' + entry['name'],
            'checksums': [{'algorithm': 'SHA256', 'checksumValue': entry['sha256']}],
            'fileTypes': ['OTHER'],
            'licenseConcluded': 'NOASSERTION',
            'copyrightText': 'NOASSERTION',
        })
        relationships.append({'spdxElementId': app_id, 'relationshipType': 'CONTAINS',
                              'relatedSpdxElement': file_id})
    packages = [
        {'SPDXID': app_id, 'name': 'bbb-presentation-downloader',
         'versionInfo': identity.get('commit') or 'unreleased',
         'downloadLocation': 'NOASSERTION', 'filesAnalyzed': False,
         'licenseConcluded': 'NOASSERTION', 'licenseDeclared': 'NOASSERTION',
         'copyrightText': 'NOASSERTION',
         'comment': 'Application package. Artifact SHA-256: ' + app_hash},
        {'SPDXID': player_id, 'name': 'bbb-playback',
         'versionInfo': str(player_metadata.get('version')),
         'downloadLocation': 'NOASSERTION', 'filesAnalyzed': False,
         'licenseConcluded': 'NOASSERTION', 'licenseDeclared': 'NOASSERTION',
         'copyrightText': 'NOASSERTION',
         'checksums': [{'algorithm': 'SHA256', 'checksumValue': player_metadata['sha256']}],
         'comment': ('Prebuilt opaque player bundle revision '
                     + str(player_metadata.get('revision'))
                     + '; adaptation ' + str(player_metadata.get('adaptation'))
                     + '; overrides SHA-256 ' + str(player_metadata.get('overrides_sha256'))
                     + '. npm transitive dependencies are enumerated in the '
                     'separate player dependency SBOM.')},
        {'SPDXID': runtime_id, 'name': 'cpython',
         'versionInfo': platform.python_version(), 'downloadLocation': 'https://www.python.org/',
         'filesAnalyzed': False, 'licenseConcluded': 'NOASSERTION',
         'licenseDeclared': 'NOASSERTION', 'copyrightText': 'NOASSERTION',
         'comment': 'External runtime, not included in the application artifact.'},
    ]
    for index, asset in enumerate(player_lock.get('assets', [])):
        package = {
            'SPDXID': 'SPDXRef-Package-asset-%d' % index,
            'name': str(asset.get('name', 'asset')),
            'versionInfo': str(asset.get('version', '')),
            'downloadLocation': str(asset.get('url', 'NOASSERTION')),
            'filesAnalyzed': False, 'licenseConcluded': 'NOASSERTION',
            'licenseDeclared': 'NOASSERTION', 'copyrightText': 'NOASSERTION',
            'comment': 'Pinned asset integrity (SRI): ' + str(asset.get('integrity', 'NOASSERTION')),
        }
        checksum = _sri_checksum(asset.get('integrity'))
        if checksum:
            package['checksums'] = [{'algorithm': 'SHA512', 'checksumValue': checksum}]
        packages.append(package)
        relationships.append({'spdxElementId': player_id, 'relationshipType': 'DEPENDS_ON',
                              'relatedSpdxElement': packages[-1]['SPDXID']})
    document = {
        'spdxVersion': 'SPDX-2.3',
        'dataLicense': 'CC0-1.0',
        'SPDXID': 'SPDXRef-DOCUMENT',
        'name': 'bbb-presentation-downloader',
        'documentNamespace': None,
        'creationInfo': {'created': BUILD_TIME,
                         'creators': ['Tool: bbb-presentation-downloader-supply-chain-1']},
        'documentDescribes': [app_id],
        'comment': ('Application SBOM. SCA and vulnerability scanning are not run here. '
                    'Player npm transitive dependencies are enumerated in the separate '
                    'player dependency SBOM. Runtime is external.'),
        'packages': packages,
        'files': files,
        'relationships': relationships,
    }
    canonical = json.dumps(document, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    document['documentNamespace'] = 'urn:uuid:' + str(uuid.uuid5(
        uuid.NAMESPACE_URL, 'bbb-sbom:' + hashlib.sha256(canonical.encode('utf-8')).hexdigest()))
    return document


def _provenance(app_entries, player_metadata, player_lock, lock_hash, identity,
                app_sha256, bundle_sha256, sbom_sha256):
    artifacts = {
        'application': {'name': APP_NAME + '.pyz', 'sha256': app_sha256},
        'download': {'name': APP_NAME + '.zip', 'sha256': bundle_sha256},
        'sbom': {'name': APP_NAME + '.spdx.json', 'sha256': sbom_sha256},
    }
    return {
        'schema_version': 1,
        'created_at': BUILD_TIME,
        'source': identity,
        'inventory_sha256': _inventory_hash(app_entries),
        'player': {
            'revision': player_metadata.get('revision'),
            'version': player_metadata.get('version'),
            'adaptation': player_metadata.get('adaptation'),
            'overrides_sha256': player_metadata.get('overrides_sha256'),
            'bundle_sha256': player_metadata.get('sha256'),
            'bundle_size': player_metadata.get('size'),
            'lock_sha256': lock_hash,
        },
        'artifacts': artifacts,
        'runtime': {
            'implementation': platform.python_implementation(),
            'version': platform.python_version(),
            'platform': platform.platform(),
        },
        'claims': {
            'signature': 'none',
            'trust_anchor': 'none',
            'key_custody': 'pending',
            'sca': 'not-run',
            'ci': 'not-run',
            'player_rebuild': 'pinned-toolchain-local',
            'independent_rebuild': 'validated-github-actions',
        },
        'reproducibility': {
            'scope': ('Same application source bytes, player bundle, CPython runtime '
                      'and deterministic ZIP writer produce identical application and '
                      'download bytes. Player rebuild is verified on the pinned local toolchain, '
                      'by independent Linux A/B CI and by macOS/Windows platform CI; '
                      'cross-platform runtime assets match with bounded license differences.'),
        },
    }


def _write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + '\n',
                    encoding='utf-8')
    path.chmod(0o644)


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sync_file(path):
    with path.open('rb') as stream:
        os.fsync(stream.fileno())


def _sync_directory(path):
    try:
        descriptor = os.open(str(path), os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    except OSError:
        return
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _write_checksums(directory, names):
    lines = []
    for name in sorted(names):
        path = directory / name
        lines.append(_sha256(path) + '  ' + name)
    (directory / 'SHA256SUMS').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (directory / 'SHA256SUMS').chmod(0o644)


def _verify_release(directory):
    directory = Path(directory)
    for path in directory.rglob('*'):
        if path.is_symlink() or not path.is_file():
            raise ValueError('Release directory contains an unexpected entry')
    sums_path = directory / 'SHA256SUMS'
    expected = {}
    for line in sums_path.read_text(encoding='utf-8').splitlines():
        if not line:
            continue
        parts = line.split('  ', 1)
        if len(parts) != 2 or not re.fullmatch(r'[0-9a-f]{64}', parts[0]):
            raise ValueError('Invalid SHA256SUMS entry')
        name = parts[1]
        if ('/' in name or '\\' in name or name in ('.', '..') or name in expected):
            raise ValueError('Unsafe SHA256SUMS entry')
        expected[name] = parts[0]
    actual = {path.name for path in directory.iterdir()
              if path.is_file() and path.name != 'SHA256SUMS'}
    if set(expected) != actual:
        raise ValueError('SHA256SUMS does not cover exactly the release files')
    for name, digest in expected.items():
        if _sha256(directory / name) != digest:
            raise ValueError('Release checksum mismatch: ' + name)
    app = directory / (APP_NAME + '.pyz')
    bundle = directory / (APP_NAME + '.zip')
    launcher_names = {
        'BBB Presentation Downloader/' + APP_NAME + '.pyz',
        'BBB Presentation Downloader/LICENSE',
        'BBB Presentation Downloader/READ ME.txt',
        'BBB Presentation Downloader/Start.bat',
        'BBB Presentation Downloader/Start.command',
        'BBB Presentation Downloader/Start.sh',
    }
    with zipfile.ZipFile(bundle) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or set(names) != launcher_names:
            raise ValueError('Launcher ZIP contains an unexpected inventory')
        member = 'BBB Presentation Downloader/' + APP_NAME + '.pyz'
        if archive.read(member) != app.read_bytes():
            raise ValueError('Launcher ZIP does not contain the verified application')
    provenance = json.loads((directory / (APP_NAME + '.provenance.json')).read_text())
    sbom = json.loads((directory / (APP_NAME + '.spdx.json')).read_text())
    if provenance.get('artifacts', {}).get('application', {}).get('sha256') != _sha256(app):
        raise ValueError('Provenance does not match the application')
    if provenance.get('artifacts', {}).get('download', {}).get('sha256') != _sha256(bundle):
        raise ValueError('Provenance does not match the launcher ZIP')
    if provenance.get('artifacts', {}).get('sbom', {}).get('sha256') != _sha256(
            directory / (APP_NAME + '.spdx.json')):
        raise ValueError('Provenance does not match the SBOM')
    if sbom.get('spdxVersion') != 'SPDX-2.3' or not sbom.get('files'):
        raise ValueError('Invalid SBOM')
    with zipfile.ZipFile(app) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError('Application ZIP contains duplicate names')
        bodies = {name: archive.read(name) for name in names}
        declared = {}
        file_ids = set()
        for item in sbom.get('files', []):
            name = item.get('fileName', '')
            if not name.startswith('./'):
                raise ValueError('SBOM file names must be archive-relative')
            name = name[2:]
            if name in declared or item.get('SPDXID') in file_ids:
                raise ValueError('SBOM contains duplicate files')
            file_ids.add(item.get('SPDXID'))
            checksums = item.get('checksums', [])
            if len(checksums) != 1 or checksums[0].get('algorithm') != 'SHA256':
                raise ValueError('SBOM file checksum is missing')
            declared[name] = checksums[0].get('checksumValue')
        if set(declared) != set(names):
            raise ValueError('SBOM does not cover exactly the application archive')
        for name, digest in declared.items():
            if hashlib.sha256(bodies[name]).hexdigest() != digest:
                raise ValueError('SBOM checksum mismatch: ' + name)
        inventory = [_entry(name, body) for name, body in bodies.items()]
        if provenance.get('inventory_sha256') != _inventory_hash(inventory):
            raise ValueError('Provenance inventory hash mismatch')
        player_bundle = json.loads(bodies['bbb_presentation_downloader/resources/player-bundle.json'])
        player_digest = hashlib.sha256(bodies['bbb_presentation_downloader/resources/player.zip']).hexdigest()
        if player_digest != player_bundle.get('sha256'):
            raise ValueError('Player bundle checksum mismatch')
        if provenance.get('player', {}).get('bundle_sha256') != player_digest:
            raise ValueError('Provenance does not match the player bundle')
        if provenance.get('player', {}).get('bundle_size') != len(
                bodies['bbb_presentation_downloader/resources/player.zip']):
            raise ValueError('Provenance player size mismatch')
        with zipfile.ZipFile(io.BytesIO(bodies['bbb_presentation_downloader/resources/player.zip'])) as player_archive:
            player_info = json.loads(player_archive.read('player.json'))
        packages = sbom.get('packages', [])
        package_ids = [package.get('SPDXID') for package in packages]
        if len(package_ids) != len(set(package_ids)):
            raise ValueError('SBOM contains duplicate packages')
        player_package = next((package for package in packages
                               if package.get('name') == 'bbb-playback'), None)
        player_checksums = player_package.get('checksums', []) if player_package else []
        if (len(player_checksums) != 1
                or player_checksums[0].get('algorithm') != 'SHA256'
                or player_checksums[0].get('checksumValue') != player_digest):
            raise ValueError('SBOM player package checksum mismatch')
        assets = {package.get('name'): package for package in packages
                  if package.get('SPDXID', '').startswith('SPDXRef-Package-asset-')}
        expected_assets = {asset.get('name') for asset in player_info.get('asset_packages', [])}
        if set(assets) != expected_assets:
            raise ValueError('SBOM asset package set mismatch')
        for asset in player_info.get('asset_packages', []):
            package = assets.get(asset.get('name'))
            checksum = _sri_checksum(asset.get('integrity'))
            checksums = package.get('checksums', []) if package else []
            if (package is None or package.get('versionInfo') != asset.get('version')
                    or checksum is None or len(checksums) != 1
                    or checksums[0].get('algorithm') != 'SHA512'
                    or checksums[0].get('checksumValue') != checksum):
                raise ValueError('SBOM asset checksum mismatch')
    return {'application': str(app), 'download': str(bundle),
            'sbom': str(directory / (APP_NAME + '.spdx.json')),
            'provenance': str(directory / (APP_NAME + '.provenance.json')),
            'checksums': str(sums_path)}

def package(output, require_clean=False):
    if require_clean:
        _verify_clean_sources()
    inputs = _read_application_entries()
    identity = _git_identity()
    lock, lock_hash = _player_lock()
    player_metadata, _player_files = _player_metadata(lock)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('Choose a new output directory; existing distributions are preserved')
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(mkdtemp(prefix=output.name + '.build-', dir=str(output.parent)))
    try:
        app = staging / (APP_NAME + '.pyz')
        _write_zip(app, inputs, shebang=b'#!/usr/bin/env python3\n')
        app.chmod(0o755)
        bundle = staging / (APP_NAME + '.zip')
        bundle_entries = _bundle_entries(app.read_bytes())
        _write_zip(bundle, bundle_entries)
        bundle.chmod(0o644)
        sbom = staging / (APP_NAME + '.spdx.json')
        _write_json(sbom, _sbom(inputs, player_metadata, lock, _sha256(app), identity))
        provenance = staging / (APP_NAME + '.provenance.json')
        _write_json(provenance, _provenance(
            inputs, player_metadata, lock, lock_hash, identity,
            _sha256(app), _sha256(bundle), _sha256(sbom)))
        _write_checksums(staging, [app.name, bundle.name, sbom.name, provenance.name])
        staging.chmod(0o755)
        for path in staging.iterdir():
            _sync_file(path)
        _sync_directory(staging)
        _verify_release(staging)
        if require_clean:
            _verify_clean_sources(check_status=False)
        if output.exists() or output.is_symlink():
            raise ValueError('Choose a new output directory; existing distributions are preserved')
        staging.rename(output)
        _sync_directory(output.parent)
        result = _verify_release(output)
        print(json.dumps(result))
        return result
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'dist')
    parser.add_argument('--require-clean', action='store_true',
                        help='Fail unless the application sources are a clean Git worktree')
    parser.add_argument('--verify', type=Path,
                        help='Verify an existing release directory instead of building')
    args = parser.parse_args()
    try:
        if args.verify is not None:
            print(json.dumps(_verify_release(args.verify)))
        else:
            package(args.output_dir, require_clean=args.require_clean)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        parser.exit(1, 'Packaging failed: ' + str(error) + '\n')
