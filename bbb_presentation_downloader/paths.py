"""User storage defaults shared by the graphical app and CLI."""

import hashlib
import os
from pathlib import Path
import sys

from .recording import RecordingSource


def default_library():
    return Path.home() / "Downloads" / "BBB Recordings"


def default_cache():
    if os.environ.get("BBB_PLAYER_CACHE"):
        return Path(os.environ["BBB_PLAYER_CACHE"])
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
    elif sys.platform == "darwin":
        root = Path.home() / "Library/Caches"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    return root / "bbb-presentation-downloader" / "players"


def recording_folder(url, library=None):
    source = RecordingSource.parse(url)
    key = hashlib.sha256(source.base_url.encode()).hexdigest()[:16]
    return Path(library) / ("Recording-" + key) if library is not None else default_library() / ("Recording-" + key)
