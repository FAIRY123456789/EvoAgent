#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
exec python3 -X utf8 lab.py "${1:-demo}"
