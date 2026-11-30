"""Open the local application. Python 3.8+ is the only runtime dependency."""

import sys

if __name__ == "__main__":
    if sys.version_info < (3, 8):
        raise SystemExit("Please install Python 3.8 or newer from https://www.python.org/downloads/")
    from bbb_presentation_downloader.app import main
    raise SystemExit(main())
