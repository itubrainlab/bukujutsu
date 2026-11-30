#!/bin/zsh
# Build dist/Bukujutsu.app from the project venv.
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

if [[ "${1:-}" == "--icon" || ! -f packaging/Bukujutsu.icns ]]; then
  $PY packaging/make_icon.py
fi

# gPype's PyInstaller hooks import the g.tec drivers. If the app running this
# script (Terminal, VS Code) has no Bluetooth permission, macOS kills
# PyInstaller with SIGABRT as it shuts down, after the app is already built.
# So judge the build by its result, not by PyInstaller's exit status.
rm -rf dist/Bukujutsu.app
$PY -m PyInstaller --noconfirm --clean \
  --distpath dist --workpath build \
  packaging/Bukujutsu.spec || rc=$?
if [[ ! -x dist/Bukujutsu.app/Contents/MacOS/Bukujutsu ]]; then
  echo "PyInstaller failed (exit ${rc:-?})" >&2
  exit 1
fi

# PyInstaller signs ad hoc; check the bundle is intact
codesign --verify --deep --strict dist/Bukujutsu.app
echo
echo "Built dist/Bukujutsu.app ($(du -sh dist/Bukujutsu.app | cut -f1))"
