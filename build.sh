#!/bin/sh
# Build the plugin zip that calibre-customize -a installs. Usage: build.sh [OUT.zip]
set -eu
root=$(cd "$(dirname "$0")" && pwd)
out=${1:-"$root/dist/kindle-popup-footnotes.zip"}
mkdir -p "$(dirname "$out")"
out=$(cd "$(dirname "$out")" && pwd)/$(basename "$out")
rm -f "$out"
cd "$root/plugin"
zip -q -X "$out" __init__.py footnotes.py plugin-import-name-kindle_popup_footnotes.txt
echo "$out"
