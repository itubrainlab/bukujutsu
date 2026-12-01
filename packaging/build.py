"""Build Buku-Jutsu with PyInstaller and pack it for release.

    python packaging/build.py                 # build, self-test, archive
    python packaging/build.py --name macos-arm64

Writes the app to dist/ and the archive to dist/release/:
    Buku-Jutsu-<version>-<name>.zip      (macOS, Windows)
    Buku-Jutsu-<version>-<name>.tar.gz   (Linux; keeps the executable bit)

<name> defaults to "<os>-<cpu>", e.g. macos-arm64, windows-x64, linux-x64.
Run it with the Python environment that has requirements.txt and
packaging/requirements-build.txt installed. On a GitHub tag build it also
checks that the tag matches version.py.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
APP = "Buku-Jutsu"

sys.path.insert(0, ROOT)
from version import __version__  # noqa: E402


def default_name():
    os_name = {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux")
    cpu = platform.machine().lower()
    cpu = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(cpu, cpu)
    return f"{os_name}-{cpu}"


def check_tag():
    ref = os.environ.get("GITHUB_REF", "")
    if ref.startswith("refs/tags/"):
        tag = ref[len("refs/tags/"):]
        if tag != f"v{__version__}":
            sys.exit(f"tag {tag} does not match version.py ({__version__}); expected v{__version__}")


def run_pyinstaller():
    for path in (os.path.join(DIST, APP), os.path.join(DIST, f"{APP}.app")):
        shutil.rmtree(path, ignore_errors=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", DIST, "--workpath", os.path.join(ROOT, "build"),
           os.path.join(HERE, f"{APP}.spec")]
    rc = subprocess.call(cmd, cwd=ROOT)
    # On a Mac, gPype's hooks import the g.tec drivers; without Bluetooth
    # permission macOS kills PyInstaller with SIGABRT as it shuts down, after
    # the app is built. So judge the build by its result, not its exit status.
    exe = executable()
    if not os.path.isfile(exe):
        sys.exit(f"PyInstaller failed (exit {rc}): {exe} not found")
    if rc:
        print(f"note: PyInstaller exited with {rc}, but the app was built")


def executable():
    if sys.platform == "darwin":
        return os.path.join(DIST, f"{APP}.app", "Contents", "MacOS", APP)
    return os.path.join(DIST, APP, APP + (".exe" if sys.platform == "win32" else ""))


def self_test():
    out = subprocess.run([executable(), "--self-test"], capture_output=True, text=True, timeout=300)
    print(out.stdout.strip(), out.stderr.strip()[-2000:], sep="\n")
    if out.returncode:
        sys.exit(f"self-test of the built app failed (exit {out.returncode})")


def archive(name):
    os.makedirs(os.path.join(DIST, "release"), exist_ok=True)
    base = os.path.join(DIST, "release", f"{APP}-{__version__}-{name}")
    if sys.platform == "darwin":
        # ditto keeps the bundle's symlinks and code signature intact
        subprocess.check_call(["codesign", "--verify", "--deep", "--strict", os.path.join(DIST, f"{APP}.app")])
        path = base + ".zip"
        subprocess.check_call(["ditto", "-c", "-k", "--keepParent", os.path.join(DIST, f"{APP}.app"), path])
    elif sys.platform == "win32":
        path = shutil.make_archive(base, "zip", DIST, APP)
    else:
        path = base + ".tar.gz"
        with tarfile.open(path, "w:gz") as tar:
            tar.add(os.path.join(DIST, APP), arcname=APP)
    print(f"wrote {path} ({os.path.getsize(path) / 1e6:.0f} MB)")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--name", default=default_name(), help="platform part of the archive name")
    p.add_argument("--no-archive", action="store_true", help="build and self-test only")
    args = p.parse_args()
    check_tag()
    run_pyinstaller()
    self_test()
    if not args.no_archive:
        archive(args.name)


if __name__ == "__main__":
    main()
