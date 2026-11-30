#!/bin/sh
app_dir=$(CDPATH= cd -P "$(dirname "$0")" && pwd) || exit 1
exec "$app_dir/Start.command"
