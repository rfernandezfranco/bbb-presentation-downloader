"""Open the local application using a security-supported CPython runtime."""

import sys

if __name__ == "__main__":
    if sys.version_info < (3, 11):
        raise SystemExit("Please install Python 3.11 or newer from https://www.python.org/downloads/")
    from bbb_presentation_downloader.app import main
    raise SystemExit(main())
