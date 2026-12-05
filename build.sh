#!/bin/sh
# Build the plugin zip that calibre-customize -a installs. Usage: build.sh [OUT.zip]
# The default name carries the version from plugin/__init__.py: dist/popup-footnotes-1.3.0.zip
set -eu
root=$(cd "$(dirname "$0")" && pwd)
version=$(sed -n 's/^ *version = ( *\([0-9][0-9]*\) *, *\([0-9][0-9]*\) *, *\([0-9][0-9]*\) *,\{0,1\} *).*/\1.\2.\3/p' "$root/plugin/__init__.py")
if [ -z "$version" ]; then
	echo "no version found in plugin/__init__.py" >&2
	exit 1
fi
out=${1:-"$root/dist/popup-footnotes-$version.zip"}
mkdir -p "$(dirname "$out")"
out=$(cd "$(dirname "$out")" && pwd)/$(basename "$out")
rm -f "$out"
cd "$root/plugin"
zip -q -X "$out" __init__.py footnotes.py plugin-import-name-popup_footnotes.txt
echo "$out"
