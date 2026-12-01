"""Top-down head montage showing per-electrode signal quality.

Electrode positions follow the standard Unicorn Hybrid Black montage
(10-20 system): Fz, C3, Cz, C4, Pz, PO7, Oz, PO8. Positions are an
azimuthal projection with the nose up and Cz in the centre; Oz sits at
80 % of the drawn head radius.
"""
from __future__ import annotations

import math

from panda3d.core import LineSegs, PNMImage, TextNode, Texture, TransparencyAttrib
from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenImage import OnscreenImage
from direct.gui.OnscreenText import OnscreenText

from eeg import BANDPASS_HZ, PTP_FAIR_UV, PTP_GOOD_UV, UNICORN_CHANNELS, quality_level


def _polar(radius, angle_from_nose_deg):
    a = math.radians(angle_from_nose_deg)
    return radius * math.sin(a), radius * math.cos(a)


# (x, y) in head radii; +y towards the nose, +x towards the right ear
UNICORN_POSITIONS = {
    "Fz": _polar(0.41, 0),
    "C3": _polar(0.41, -90),
    "Cz": (0.0, 0.0),
    "C4": _polar(0.41, 90),
    "Pz": _polar(0.41, 180),
    "PO7": _polar(0.82, -144),
    "Oz": _polar(0.80, 180),
    "PO8": _polar(0.82, 144),
}

COLORS = {
    "good": (0.30, 0.82, 0.38, 1),
    "fair": (1.00, 0.80, 0.22, 1),
    "bad": (0.92, 0.26, 0.22, 1),
    "none": (0.55, 0.55, 0.58, 1),
}
INK = (0.16, 0.08, 0.07, 1)
LINE = (0.98, 0.94, 0.86, 1)


def _disc_texture(size=128) -> Texture:
    """White anti-aliased disc on transparent background."""
    img = PNMImage(size, size, 4)
    c = (size - 1) / 2
    for x in range(size):
        for y in range(size):
            d = math.hypot(x - c, y - c)
            a = max(0.0, min(1.0, c - d))
            img.setXelA(x, y, 1, 1, 1, a)
    tex = Texture("disc")
    tex.load(img)
    tex.setMinfilter(Texture.FTLinearMipmapLinear)
    return tex


class HeadMontage:
    """Panel with a head outline and colour-coded electrodes."""

    def __init__(self, parent, font, pos=(0, 0), radius=0.45):
        self.root = parent.attachNewNode("montage")
        self.root.setPos(pos[0], 0, pos[1])
        r = radius
        DirectFrame(parent=self.root, frameColor=(0.12, 0.07, 0.08, 0.62),
                    frameSize=(-r * 1.32, r * 1.32, -r * 1.62, r * 1.42))
        head = self.root.attachNewNode("head")
        head.setScale(r)
        self._draw_head(head)

        tex = _disc_texture()
        self.discs, self.values = {}, {}
        for name in UNICORN_CHANNELS:
            x, y = UNICORN_POSITIONS[name]
            rim = OnscreenImage(image=tex, parent=head, pos=(x, 0, y), scale=0.175)
            rim.setTransparency(TransparencyAttrib.MAlpha)
            rim.setColor(*INK)
            disc = OnscreenImage(image=tex, parent=head, pos=(x, 0, y), scale=0.155)
            disc.setTransparency(TransparencyAttrib.MAlpha)
            disc.setColor(*COLORS["none"])
            # name and value both sit inside the disc so neighbours never collide
            OnscreenText(parent=head, text=name, pos=(x, y + 0.01), scale=0.08,
                         fg=INK, font=font, mayChange=False)
            val = OnscreenText(parent=head, text="", pos=(x, y - 0.085), scale=0.058,
                               fg=INK, font=font, mayChange=True)
            self.discs[name], self.values[name] = disc, val

        # legend
        ly = -r * 1.45
        items = [("good", f"≤ {PTP_GOOD_UV:.0f} µV"), ("fair", f"≤ {PTP_FAIR_UV:.0f} µV"),
                 ("bad", f"> {PTP_FAIR_UV:.0f} µV")]
        for i, (lvl, label) in enumerate(items):
            lx = -r * 1.25 + i * r * 0.9
            d = OnscreenImage(image=tex, parent=self.root, pos=(lx, 0, ly + 0.012), scale=0.022)
            d.setTransparency(TransparencyAttrib.MAlpha)
            d.setColor(*COLORS[lvl])
            OnscreenText(parent=self.root, text=label, pos=(lx + 0.04, ly), scale=0.036,
                         fg=LINE, align=TextNode.ALeft, font=font, mayChange=False)
        self.caption = OnscreenText(parent=self.root, text=f"peak-to-peak, last 2 s, {BANDPASS_HZ[0]:.0f}–{BANDPASS_HZ[1]:.0f} Hz",
                                    pos=(0, ly - 0.07), scale=0.03, fg=(1, 0.9, 0.75, 0.85),
                                    font=font, mayChange=False)

    @staticmethod
    def _draw_head(node):
        ls = LineSegs("head_outline")
        ls.setThickness(3.0)
        ls.setColor(*LINE)
        n = 96
        for i in range(n + 1):
            a = 2 * math.pi * i / n
            (ls.moveTo if i == 0 else ls.drawTo)(math.cos(a), 0, math.sin(a))
        # nose
        ls.moveTo(-0.14, 0, 0.99)
        ls.drawTo(0.0, 0, 1.16)
        ls.drawTo(0.14, 0, 0.99)
        # ears
        for sx in (-1, 1):
            pts = [(0.995, 0.16), (1.06, 0.15), (1.09, 0.05), (1.08, -0.08), (1.05, -0.17), (0.99, -0.18)]
            for i, (px, py) in enumerate(pts):
                (ls.moveTo if i == 0 else ls.drawTo)(sx * px, 0, py)
        # faint midline and ear-to-ear guides
        node.attachNewNode(ls.create())
        guide = LineSegs("guides")
        guide.setThickness(1.0)
        guide.setColor(LINE[0], LINE[1], LINE[2], 0.25)
        guide.moveTo(0, 0, 0.95)
        guide.drawTo(0, 0, -0.95)
        guide.moveTo(-0.95, 0, 0)
        guide.drawTo(0.95, 0, 0)
        for i in range(65):
            a = 2 * math.pi * i / 64
            (guide.moveTo if i == 0 else guide.drawTo)(0.41 * math.cos(a), 0, 0.41 * math.sin(a))
        g = node.attachNewNode(guide.create())
        g.setTransparency(TransparencyAttrib.MAlpha)

    def update(self, ptp):
        """ptp: per-channel peak-to-peak in uV (Unicorn channel order), or None."""
        for i, name in enumerate(UNICORN_CHANNELS):
            if ptp is None or i >= len(ptp):
                self.discs[name].setColor(*COLORS["none"])
                self.values[name].setText("…")
                continue
            v = float(ptp[i])
            self.discs[name].setColor(*COLORS[quality_level(v)])
            self.values[name].setText(f"{v:.0f} µV" if v < 1000 else f"{v / 1000:.1f} mV")

    def show(self):
        self.root.show()

    def hide(self):
        self.root.hide()
