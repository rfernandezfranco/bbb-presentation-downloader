#!/bin/sh
app_dir=$(CDPATH= cd -P "$(dirname "$0")" && pwd) || exit 1
app_file="$app_dir/start.py"
if [ ! -f "$app_file" ]; then
    app_file="$app_dir/BBB-Presentation-Downloader.pyz"
fi
for interpreter in python3.15 python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$interpreter" >/dev/null 2>&1 && "$interpreter" -c 'import sys; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 15)))' >/dev/null 2>&1; then
        exec "$interpreter" "$app_file"
    fi
done
printf '%s\n' 'Please install Python 3.11 or newer from https://www.python.org/downloads/' 'Then open this file again. Git, Node.js and npm are not required.'
exit 1
