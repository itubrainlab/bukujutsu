"""Render the Buku-Jutsu app icon (the floating monk) to an .icns file.

    venv/bin/python packaging/make_icon.py

Writes packaging/Buku-Jutsu.icns (and Buku-Jutsu_1024.png). Uses macOS's
``sips`` and ``iconutil``.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from panda3d.core import loadPrcFileData  # noqa: E402

CANVAS, ART = 1024, 824          # Apple's icon grid: 824 px artwork on a 1024 px canvas
RADIUS = 185                     # corner radius of the rounded square at that size
loadPrcFileData("", f"window-type offscreen\nwin-size {ART} {ART}\naudio-library-name null\n"
                    "framebuffer-multisample 1\nmultisamples 8\nnotify-level error")

from direct.showbase.ShowBase import ShowBase  # noqa: E402
from panda3d.core import PNMImage  # noqa: E402

from geometry import MeshBuilder, hexcol  # noqa: E402
from world import Monk, setup_lighting  # noqa: E402


def backdrop(base):
    """Sunset gradient card behind the monk, unlit."""
    mb = MeshBuilder("backdrop")
    top, mid, low = hexcol("#f3b38a"), hexcol("#f7d7b0"), hexcol("#c9705a")
    w, z0, z1 = 9.0, -3.5, 9.5
    rows = [(z0, low), (z0 + 0.45 * (z1 - z0), mid), (z1, top)]
    n = (0, -1, 0)
    for (za, ca), (zb, cb) in zip(rows, rows[1:]):
        a = mb.vertex((-w, 6, za), n, ca)
        b = mb.vertex((w, 6, za), n, ca)
        c = mb.vertex((w, 6, zb), n, cb)
        d = mb.vertex((-w, 6, zb), n, cb)
        mb.quad(a, b, c, d)
    card = mb.node()
    card.reparentTo(base.render)
    card.setLightOff(1)
    card.setTwoSided(True)


def render_art(path):
    base = ShowBase()
    base.setBackgroundColor(0.95, 0.8, 0.65, 1)
    setup_lighting(base.render)
    backdrop(base)
    monk = Monk(base.render)
    for i in range(30):
        monk.update(1 / 30, 1.0 + i / 30, 1.0, True)
    monk.height = 1.2
    monk.update(0.0, 2.0, 1.0, True)
    base.cam.setPos(0, -7.2, 3.6)
    base.cam.lookAt(0, 0, 0.78 + 1.2 + 1.05)
    base.camLens.setFov(40)
    for _ in range(3):
        base.graphicsEngine.renderFrame()
    base.win.saveScreenshot(path)
    base.destroy()


def rounded(src_path, out_path):
    art = PNMImage(src_path)
    img = PNMImage(CANVAS, CANVAS, 4)
    img.fill(0, 0, 0)
    img.alphaFill(0)
    off = (CANVAS - ART) // 2
    for y in range(ART):
        for x in range(ART):
            # signed distance to the rounded square, anti-aliased over one pixel
            dx = max(RADIUS - x - 0.5, x + 0.5 - (ART - RADIUS), 0)
            dy = max(RADIUS - y - 0.5, y + 0.5 - (ART - RADIUS), 0)
            d = (dx * dx + dy * dy) ** 0.5 - RADIUS
            a = min(1.0, max(0.0, 0.5 - d))
            if a > 0:
                img.setXel(off + x, off + y, art.getXel(x, y))
                img.setAlpha(off + x, off + y, a)
    img.write(out_path)


def main():
    png = os.path.join(HERE, "Buku-Jutsu_1024.png")
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "art.png")
        render_art(raw)
        rounded(raw, png)
        iconset = os.path.join(tmp, "Buku-Jutsu.iconset")
        os.mkdir(iconset)
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = size * scale
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(px), str(px), png, "--out", os.path.join(iconset, name)],
                               check=True, capture_output=True)
        icns = os.path.join(HERE, "Buku-Jutsu.icns")
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns], check=True)
    print("wrote", icns)


if __name__ == "__main__":
    if not shutil.which("iconutil"):
        sys.exit("iconutil not found: this script needs macOS")
    main()
