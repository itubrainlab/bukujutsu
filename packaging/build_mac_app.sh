#!/bin/zsh
# Build dist/Buku-Jutsu.app from the project venv.
#   packaging/build_mac_app.sh            build the app
#   packaging/build_mac_app.sh --icon     also re-render the icon first
set -euo pipefail
cd "$(dirname "$0")/.."

PY=venv/bin/python
if [[ ! -x $PY ]]; then
  echo "venv/ not found: create it first (see README)" >&2
  exit 1
fi
$PY -m pip install --quiet -r packaging/requirements-build.txt

if [[ "${1:-}" == "--icon" ]]; then
  shift
  $PY packaging/make_icon.py
elif [[ ! -f packaging/Buku-Jutsu.icns ]]; then
  $PY packaging/make_icon.py
fi

# builds dist/Buku-Jutsu.app, runs its self-test and zips it into dist/release/
$PY packaging/build.py "$@"
