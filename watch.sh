#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python tools/watch.py "${1:-http://127.0.0.1:18080/}" "${2:-60}"
