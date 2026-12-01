"""Conservative upstream security-support window for accepted CPython branches."""

from datetime import date
import sys


def runtime_supported(version=None, today=None):
    version = sys.version_info[:2] if version is None else tuple(version[:2])
    today = date.today() if today is None else today
    # Upstream schedules end security support in October. Fail closed from the
    # first of that month; maintainers review this table with each new branch.
    return (version[0] == 3 and 11 <= version[1] <= 15
            and today < date(2016 + version[1], 10, 1))


def require_supported_runtime():
    if sys.implementation.name != 'cpython' or not runtime_supported():
        raise SystemExit('Please install a security-supported CPython 3.11–3.15 release '
                         'from https://www.python.org/downloads/ and use its latest security update.')
