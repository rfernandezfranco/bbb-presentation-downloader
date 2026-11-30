#!/bin/sh
app_dir=$(CDPATH= cd -P "$(dirname "$0")" && pwd) || exit 1
app_file="$app_dir/start.py"
if [ ! -f "$app_file" ]; then
    app_file="$app_dir/BBB-Presentation-Downloader.pyz"
fi
if command -v python3 >/dev/null 2>&1; then
    exec python3 "$app_file"
fi
printf '%s\n' 'Please install Python 3.8 or newer from https://www.python.org/downloads/' 'Then open this file again. Git, Node.js and npm are not required.'
exit 1
