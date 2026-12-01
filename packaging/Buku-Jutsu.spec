# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Buku-Jutsu on macOS, Windows and Linux.

Build with packaging/build.py (used by CI), or on a Mac with
packaging/build_mac_app.sh. Output:
    macOS    dist/Buku-Jutsu.app
    Windows  dist/Buku-Jutsu/Buku-Jutsu.exe
    Linux    dist/Buku-Jutsu/Buku-Jutsu

gPype and the g.tec driver packages bring their own PyInstaller hooks
(registered through the ``pyinstaller40`` entry point), so they need
nothing here. Panda3D has no hook: its display plugin is loaded at run
time, so it is added by hand below.
"""
import os
import sys

import panda3d

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
P3D = os.path.dirname(panda3d.__file__)
APP_NAME = "Buku-Jutsu"
_version = {}
exec(open(os.path.join(ROOT, "version.py")).read(), _version)
VERSION = _version["__version__"]

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
GL_PLUGIN = {"darwin": "libpandagl.dylib", "win32": "libpandagl.dll"}.get(sys.platform, "libpandagl.so")

a = Analysis(
    [os.path.join(ROOT, "bukujutsu.py")],
    pathex=[ROOT],
    binaries=[
        # OpenGL display plugin, loaded by name at run time (see "plugin-path" in bukujutsu.py)
        (os.path.join(P3D, GL_PLUGIN), "panda3d"),
    ],
    datas=[
        # found by Panda3D's "<auto>etc" search next to libp3dtool; silences its start-up warning
        (os.path.join(SPECPATH, "etc", "Config.prc"), "etc"),
    ],
    hiddenimports=[
        "direct.showbase.ShowBase",
        "direct.gui.DirectGui",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # not used by the game; keeps the bundle smaller
        "tkinter", "PySide6", "PyQt5", "PyQt6", "pyqtgraph", "matplotlib", "IPython",
        "pytest", "panda3d.bullet", "panda3d.ode", "panda3d.vision", "panda3d.rocket",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
    target_arch=None,             # the architecture of the Python that builds it
    codesign_identity=None,       # macOS: ad-hoc signature; set a Developer ID to distribute
    entitlements_file=None,
    # Windows: PyInstaller converts the PNG to .ico (needs Pillow)
    icon=os.path.join(SPECPATH, "Buku-Jutsu_1024.png") if WINDOWS else None,
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP_NAME)

if MAC:
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=os.path.join(SPECPATH, "Buku-Jutsu.icns"),
        bundle_identifier="com.brainlab.buku-jutsu",
        version=VERSION,
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSApplicationCategoryType": "public.app-category.games",
            # the g.tec Bluetooth driver (gtec-ble) is built for macOS 14+
            "LSMinimumSystemVersion": "14.0",
            "NSHighResolutionCapable": True,
            # Without this key macOS kills the app the moment it touches Bluetooth;
            # with it, macOS asks the user once and remembers the answer.
            "NSBluetoothAlwaysUsageDescription":
                "Buku-Jutsu connects to your g.tec Unicorn EEG headset over Bluetooth "
                "to measure how relaxed you are.",
            "NSHumanReadableCopyright": "brAIn lab",
        },
    )
