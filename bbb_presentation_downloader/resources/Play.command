#!/bin/sh
app_dir=$(CDPATH= cd -P "$(dirname "$0")" && pwd) || exit 1
if command -v python3 >/dev/null 2>&1; then
    exec python3 "$app_dir/play.py"
fi
printf '%s\n' 'Please install Python 3.8 or newer from https://www.python.org/downloads/' 'Then open this file again.'
exit 1
