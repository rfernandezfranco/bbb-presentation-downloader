#!/usr/bin/env python3
"""Build a portable, self-contained Python zipapp and launcher ZIP."""

import argparse
import json
from pathlib import Path
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
import zipapp
import zipfile


ROOT = Path(__file__).resolve().parent.parent

# Explicit release inventory. Adding a module or resource requires review here;
# a broad glob must never pick up a maintainer's untracked/private file.
APPLICATION_FILES = (
    '__init__.py', '__main__.py', 'app.py', 'archive.py', 'cli.py', 'errors.py', 'http_service.py',
    'importer.py', 'limits.py', 'locking.py', 'manifest.py', 'network.py', 'paths.py', 'player.py', 'recording.py', 'runtime.py', 'server.py', 'storage.py', 'transfer.py',
    'resources/__init__.py', 'resources/Play.bat', 'resources/Play.command', 'resources/Play.sh',
    'resources/app.html', 'resources/app.js', 'resources/i18n.js', 'resources/style.css',
    'resources/player-bundle.json', 'resources/player.zip',
)


def application_inventory():
    source = ROOT / 'bbb_presentation_downloader'
    actual = set()
    for path in source.rglob('*'):
        relative = path.relative_to(source)
        if path.is_symlink():
            raise ValueError('Symbolic links are not allowed in application sources')
        if '__pycache__' in relative.parts or path.suffix == '.pyc':
            continue
        if path.is_file():
            actual.add(relative.as_posix())
    if actual != set(APPLICATION_FILES):
        raise ValueError('Application files do not match the reviewed packaging inventory')
    for name in ('Start.bat', 'Start.command', 'Start.sh', 'LICENSE'):
        if (ROOT / name).is_symlink() or not (ROOT / name).is_file():
            raise ValueError('Missing or unsafe distribution input: ' + name)
    return [(name, source / name) for name in APPLICATION_FILES]


def package(output):
    inputs = application_inventory()
    # Validate the shipped bundle before putting it into a distribution.
    sys.path.insert(0, str(ROOT))
    from bbb_presentation_downloader.player import _bundle
    _bundle()
    output.mkdir(parents=True, exist_ok=True)
    app = output / "BBB-Presentation-Downloader.pyz"
    bundle = output / "BBB-Presentation-Downloader.zip"
    if app.exists() or bundle.exists():
        raise ValueError("Choose a new output directory; existing distributions are preserved")
    with TemporaryDirectory(prefix="bbb-package-") as temporary:
        stage = Path(temporary)
        package_root = stage / "bbb_presentation_downloader"
        package_root.mkdir()
        for name, source in inputs:
            target = package_root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        shutil.copyfile(ROOT / "LICENSE", package_root / "resources/LICENSE")
        (stage / "__main__.py").write_text(
            'import sys\n'
            'if sys.version_info < (3, 11):\n'
            ' raise SystemExit("Please install Python 3.11 or newer from https://www.python.org/downloads/")\n'
            'from bbb_presentation_downloader.app import main\n'
            'raise SystemExit(main())\n', encoding="utf-8")
        zipapp.create_archive(stage, target=app, interpreter="/usr/bin/env python3",
                              compressed=True)
    guide = (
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
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ("Start.bat", "Start.command", "Start.sh", "LICENSE"):
            info = zipfile.ZipInfo("BBB Presentation Downloader/" + name, date_time=(1980, 1, 1, 0, 0, 0))
            mode = 0o755 if name.endswith((".command", ".sh")) else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            archive.writestr(info, (ROOT / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        archive.write(app, "BBB Presentation Downloader/" + app.name)
        archive.writestr("BBB Presentation Downloader/READ ME.txt", guide)
    print(json.dumps({"application": str(app), "download": str(bundle)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    try:
        package(args.output_dir)
    except (OSError, ValueError) as error:
        parser.exit(1, "Packaging failed: " + str(error) + "\n")
