#!/bin/sh
# Copy the engine onto your PATH. Pass a prefix to override /usr/local.
set -e
prefix="${1:-/usr/local}"
here=$(cd "$(dirname "$0")" && pwd)
install -d "$prefix/bin"
install -m 755 "$here/mihbar" "$prefix/bin/mihbar"
echo "installed $prefix/bin/mihbar"
