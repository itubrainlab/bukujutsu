"""Procedural Tenkaichi Budokai fighting stage and a cartoon fighter modelled
on Tien Shinhan: bald, three-eyed, bare-chested, in green gi trousers with a
red sash (two arms only)."""
from __future__ import annotations

import math
import random

from panda3d.core import (AmbientLight, CardMaker, ColorBlendAttrib,
                          DirectionalLight, Fog, NodePath, PointLight,
                          TransparencyAttrib, Vec3)

from geometry import (MeshBuilder, hexcol, mix, petal_texture, radial_texture,
                      shade)

# Palette -------------------------------------------------------------------
VERMILION = hexcol("#c8402e")
DARK_WOOD = hexcol("#4a3020")
WOOD = hexcol("#7a5234")
PLASTER = hexcol("#f1ead8")
SHOJI = hexcol("#efe3c4")
STONE = hexcol("#9c978c")
STONE_LIGHT = hexcol("#b9b4a8")
ROOF = hexcol("#3d4858")
ROOF_UNDER = hexcol("#5a3d27")
GOLD = hexcol("#e0b340")
PALM = [hexcol("#3f7d4e"), hexcol("#4a8a57"), hexcol("#356b44")]  # palm fronds
# the monk's training outfit (Tien's: bare chest, green gi, red sash)
TROUSERS = hexcol("#3f8f3e")      # loose green gi trousers
SASH = hexcol("#c8102e")          # wide red sash
SASH_DARK = hexcol("#9a0c22")
WRAP = hexcol("#2f7d38")          # green wrist wraps (red trim below)
WRAP_TRIM = hexcol("#d02a24")     # red band at the end of each wrap
SKIN = hexcol("#f5cba0")
INK = hexcol("#3b2418")


def _glow_mode(np_: NodePath):
    np_.setTransparency(TransparencyAttrib.MAlpha)
    np_.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                        ColorBlendAttrib.OIncomingAlpha,
                                        ColorBlendAttrib.OOne))
    np_.setDepthWrite(False)
    np_.setLightOff(1)
    np_.setShaderOff(1)
    np_.setBin("fixed", 10)


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------
def build_sky(parent: NodePath) -> NodePath:
    mb = MeshBuilder("sky")
    zenith, mid, horizon = hexcol("#2f6fc4"), hexcol("#79aede"), hexcol("#d8e9f2")

    def col(u):
        z = u.z
        if z < 0:
            return horizon
        if z < 0.25:
            return mix(horizon, mid, z / 0.25)
        return mix(mid, zenith, min(1, (z - 0.25) / 0.6))

    mb.add_sphere((0, 0, 0), 400, horizon, seg=32, rings=24, color_fn=col)
    sky = mb.node()
    sky.reparentTo(parent)
    sky.setTwoSided(True)
    sky.setLightOff(1)
    sky.setShaderOff(1)
    sky.setFogOff(1)
    sky.setBin("background", 0)
    sky.setDepthWrite(False)
    sky.setCompass()

    # a few big puffy white clouds
    rng = random.Random(4)
    clouds = MeshBuilder("clouds")
    for _ in range(9):
        cx, cy, cz = rng.uniform(-260, 260), rng.uniform(250, 330), rng.uniform(55, 120)
        for _ in range(5):
            clouds.add_sphere((cx + rng.uniform(-25, 25), cy, cz + rng.uniform(-3, 4)),
                              (rng.uniform(16, 30), 7, rng.uniform(5, 8)),
                              (1.0, 1.0, 1.0, 0.85), seg=12, rings=6)
    cl = clouds.node()
    cl.reparentTo(sky)
    cl.setTransparency(TransparencyAttrib.MAlpha)
    cl.setBin("background", 2)
    return sky


def build_mountains(parent):
    mb = MeshBuilder("mountains")
    rng = random.Random(7)
    for i in range(14):
        x = -260 + i * 40 + rng.uniform(-15, 15)
        y = rng.uniform(150, 230)
        r = rng.uniform(40, 75)
        h = rng.uniform(28, 55)
        c = mix(hexcol("#8496b4"), hexcol("#a7bcd2"), rng.random())
        mb.add_cylinder((x, y, -2), r, r * 0.08, h, c, seg=9, caps=False)
    # a snow-capped volcano
    mb.add_cylinder((70, 260, -2), 110, 18, 85, hexcol("#6f7aa3"), seg=28, caps=False)
    mb.add_cylinder((70 + 0, 260, 64.5), 31, 14, 18.6, hexcol("#f4f0f4"), seg=28, caps=True)
    m = mb.node()
    m.reparentTo(parent)
    return m


def build_ground(parent):
    """Flat tan tiled arena floor with grout lines, from the viewer to the wall."""
    mb = MeshBuilder("ground")
    TILES = hexcol("#d9c47a")
    GROUT = hexcol("#b3a05e")
    mb.add_box((0, 6, -0.05), (50, 54, 0.12), TILES)
    for x in range(-24, 25, 3):
        mb.add_box((x, 6, 0.018), (0.07, 54, 0.012), GROUT)
    for y in range(-21, 34, 3):
        mb.add_box((0, y, 0.018), (50, 0.07, 0.012), GROUT)
    g = mb.node()
    g.reparentTo(parent)
    return g


def build_stage(parent):
    """The fighting ring: painted circle and start lines on the tiles,
    and the cushion the fighter sits on."""
    mb = MeshBuilder("stage")
    # stone ring outlining the fighting area
    mb.add_annulus((0, 0, 0.03), 2.55, 2.7, hexcol("#8f8577"), seg=72)
    # two parallel start lines near the centre
    for y in (-0.75, 0.75):
        mb.add_box((0, y, 0.026), (3.4, 0.14, 0.012), hexcol("#efe8d4"))
    # zafu meditation cushion resting on the tiles
    mb.add_sphere((0, 0, 0.24), (1.05, 1.05, 0.22), hexcol("#7e2433"), seg=32, rings=12)
    d = mb.node(ink=0.03)
    d.reparentTo(parent)
    return d


def _hall_body(mb: MeshBuilder, cx, cy, z0, width, depth, height, bays, open_center=True):
    """Pillared hall: posts, beams, shoji walls and lattice."""
    xs = [cx - width / 2 + i * width / bays for i in range(bays + 1)]
    yf, yb = cy - depth / 2, cy + depth / 2
    for x in xs:
        for y in (yf, yb):
            mb.add_cylinder((x, y, z0), 0.42, 0.42, 0.25, STONE, seg=12)
            mb.add_cylinder((x, y, z0 + 0.25), 0.3, 0.28, height - 0.25, VERMILION, seg=14)
    for y in (cy - depth / 6, cy + depth / 6):
        for x in (xs[0], xs[-1]):
            mb.add_cylinder((x, y, z0), 0.3, 0.28, height, VERMILION, seg=14)
    # beams
    for y in (yf, yb):
        mb.add_box((cx, y, z0 + height - 0.35), (width + 0.8, 0.45, 0.5), VERMILION)
        mb.add_box((cx, y, z0 + height - 1.5), (width, 0.3, 0.32), VERMILION)
    for x in (xs[0], xs[-1]):
        mb.add_box((x, cy, z0 + height - 0.35), (0.45, depth + 0.8, 0.5), VERMILION)
    # plaster band and teal/white bracket course under the eaves
    mb.add_box((cx, cy, z0 + height + 0.15), (width + 1.0, depth + 1.0, 0.5), PLASTER)
    mb.add_box((cx, cy, z0 + height + 0.55), (width + 1.6, depth + 1.6, 0.3), hexcol("#2f6b5f"))
    for x in [cx - width / 2 - 0.4 + i * 0.9 for i in range(int((width + 0.8) / 0.9) + 1)]:
        for y in (yf - 0.6, yb + 0.6):
            mb.add_box((x, y, z0 + height + 0.85), (0.35, 0.5, 0.3), DARK_WOOD)
    # walls
    for i in range(bays):
        x0, x1 = xs[i], xs[i + 1]
        xm, w = (x0 + x1) / 2, x1 - x0 - 0.55
        centre = open_center and i == bays // 2
        for y, front in ((yf, True), (yb, False)):
            if centre and front:
                continue
            ph = height - 1.7
            yy = y + (0.05 if front else -0.05)
            mb.add_box((xm, yy, z0 + ph / 2), (w, 0.12, ph), SHOJI)
            off = -0.08 if front else 0.08
            for k in range(1, 5):
                mb.add_box((x0 + 0.27 + k * w / 5, yy + off, z0 + ph / 2), (0.06, 0.05, ph), DARK_WOOD)
            for k in range(1, 7):
                mb.add_box((xm, yy + off, z0 + k * ph / 7), (w, 0.05, 0.06), DARK_WOOD)
            mb.add_box((xm, yy, z0 + ph + 0.4), (w, 0.14, 0.8), PLASTER)
    for x, sgn in ((xs[0], 1), (xs[-1], -1)):
        mb.add_box((x + sgn * 0.05, cy, z0 + (height - 1.7) / 2), (0.12, depth - 0.6, height - 1.7), SHOJI)
    if open_center:
        # dim interior with a golden altar glimpsed through the open bay
        i = bays // 2
        xm = (xs[i] + xs[i + 1]) / 2
        mb.add_box((xm, cy + depth / 2 - 0.3, z0 + height / 2), (width / bays, 0.1, height), hexcol("#2a1c14"))
        pass  # warm interior glow is added as a light card in build_main_hall


def build_main_hall(parent):
    mb = MeshBuilder("main_hall")
    cx, cy = 0.0, 17.0
    # stone podium with steps
    mb.add_box((cx, cy, 0.5), (22.5, 12, 1.0), STONE)
    mb.add_box((cx, cy, 1.05), (21.5, 11, 0.1), WOOD)
    for k in range(3):
        mb.add_box((cx, cy - 6 - 0.5 - k * 0.5, 0.33 * (3 - k) / 2 + 0.0),
                   (6.5, 0.5 + k * 0.0, 0.33 * (3 - k)), STONE_LIGHT)
    _hall_body(mb, cx, cy, 1.1, 18.0, 9.0, 5.6, 5)
    # lower roof
    mb.add_hip_roof((cx, cy, 7.65), 26.0, 16.5, 3.4, ROOF, ROOF_UNDER, curl=1.3)
    # upper storey and roof
    mb.add_box((cx, cy, 10.2), (11.0, 5.0, 2.0), PLASTER)
    for x in (-5.3, -1.8, 1.8, 5.3):
        for y in (cy - 2.45, cy + 2.45):
            mb.add_box((x, y, 10.2), (0.35, 0.2, 2.0), VERMILION)
    mb.add_box((cx, cy, 11.3), (12.0, 6.0, 0.25), hexcol("#2f6b5f"))
    mb.add_hip_roof((cx, cy, 11.45), 16.0, 9.0, 3.0, ROOF, ROOF_UNDER, curl=1.0)
    ridge_z = 11.45 + 3.0
    mb.add_box((cx, cy, ridge_z + 0.12), (7.0 * 0.9 * 2 * 0.5 + 0.6, 0.45, 0.35), shade(ROOF, 0.8))
    for x in (-3.5, 3.5):  # golden shachi ornaments
        mb.add_sphere((x, cy, ridge_z + 0.55), (0.25, 0.25, 0.5), GOLD, seg=10, rings=8)
        mb.add_cylinder((x, cy, ridge_z + 0.9), 0.22, 0.0, 0.5, GOLD, seg=8, hpr=(0, 0, 25 if x < 0 else -25))
    # name plaque
    mb.add_box((cx, cy - 4.75, 6.0), (2.6, 0.12, 0.9), GOLD)
    mb.add_box((cx, cy - 4.83, 6.0), (2.3, 0.12, 0.66), hexcol("#1f1a17"))
    node = mb.node(ink=0.05)
    node.reparentTo(parent)

    # red paper lanterns hanging from the front eave (glowing)
    lanterns = parent.attachNewNode("hall_lanterns")
    _add_glow(lanterns, (cx, cy + 3.0, 3.2), 2.6, (1.0, 0.6, 0.25, 0.55))
    for x in (-5.4, 5.4):
        lb = MeshBuilder("lantern")
        lb.add_cylinder((x, cy - 5.2, 6.75), 0.02, 0.02, 0.6, INK, seg=4, caps=False)
        lb.add_sphere((x, cy - 5.2, 6.2), (0.45, 0.45, 0.6), hexcol("#e2483a"), seg=16, rings=10)
        lb.add_cylinder((x, cy - 5.2, 5.55), 0.3, 0.3, 0.12, INK, seg=12)
        lb.add_cylinder((x, cy - 5.2, 6.73), 0.3, 0.3, 0.12, INK, seg=12)
        ln = lb.node()
        ln.reparentTo(lanterns)
        ln.setLightOff(1)
        ln.setShaderOff(1)
        _add_glow(lanterns, (x, cy - 5.2, 6.2), 2.2, (1.0, 0.45, 0.25, 0.55))
    return node


def _add_glow(parent, pos, size, color):
    cm = CardMaker("glow")
    cm.setFrame(-1, 1, -1, 1)
    g = parent.attachNewNode(cm.generate())
    g.setTexture(_GLOW_TEX())
    g.setColor(*color)
    g.setPos(*pos)
    g.setScale(size)
    g.setBillboardPointEye()
    _glow_mode(g)
    return g


_glow_cache = {}


def _GLOW_TEX():
    if "t" not in _glow_cache:
        _glow_cache["t"] = radial_texture(128, power=2.2)
    return _glow_cache["t"]


def build_demon_mask(parent, pos, scale=1.0):
    """Wall-mounted grey oni mask with curved horns and a fanged grin."""
    mb = MeshBuilder("mask")
    GRAY = hexcol("#8f8e96")
    BONE = hexcol("#ded8c6")
    mb.add_sphere((0, 0, 0), (1.5, 0.55, 1.2), GRAY, seg=24, rings=14)
    for sx in (-1, 1):
        mb.add_tube([(sx * 0.7, -0.3, 0.85), (sx * 1.15, -0.5, 1.45), (sx * 1.5, -0.7, 2.0)],
                    [0.2, 0.15, 0.08], BONE, seg=8)                              # horn
        mb.add_sphere((sx * 0.52, -0.5, 0.35), 0.3, hexcol("#efe9dc"), seg=10, rings=8)   # eye
        mb.add_sphere((sx * 0.52, -0.63, 0.35), 0.13, hexcol("#332115"), seg=8, rings=6)  # pupil
    mb.add_box((0, -0.5, -0.45), (1.5, 0.5, 0.55), hexcol("#3a2619"))           # mouth

    def fang(x, base, h, down):
        mb.add_cylinder((x, -0.55, base), 0.06, 0.0, h, BONE, seg=6,
                        hpr=(0, 0, 180 if down else 0))
    for i in range(6):
        x = -0.55 + i * 0.22
        fang(x, -0.22, 0.24, True)          # upper fangs point down
        fang(x + 0.11, -0.52, 0.2, False)   # lower teeth point up
    m = mb.node(ink=0.04)
    m.reparentTo(parent)
    m.setPos(*pos)
    m.setScale(scale)
    return m


def build_banners(parent):
    """Tall wooden poles with plain red cloth banners, flanking the arena."""
    for sx in (-1, 1):
        x = sx * 7.2
        mb = MeshBuilder("banner")
        mb.add_cylinder((x, 3.6, 0), 0.14, 0.14, 6.6, hexcol("#6b4a2c"), seg=10)
        mb.add_box((x, 3.55, 4.9), (0.9, 0.05, 3.0), hexcol("#c8402e"))
        mb.add_box((x, 3.54, 6.35), (1.05, 0.07, 0.12), GOLD)
        n = mb.node(ink=0.03)
        n.reparentTo(parent)


def build_palm(parent, pos, scale=1.0, seed=0):
    """Coconut palm for the Budokai island."""
    rng = random.Random(seed)
    mb = MeshBuilder("palm")
    x, y, z = pos
    trunk = [(x, y, z), (x + 0.5 * scale, y, z + 2.3 * scale),
             (x + 0.9 * scale, y, z + 4.0 * scale)]
    mb.add_tube(trunk, [0.32 * scale, 0.25 * scale, 0.18 * scale],
                hexcol("#8a6a42"), seg=8)
    top = Vec3(*trunk[-1])
    for k in range(7):
        a = 2 * math.pi * k / 7 + rng.uniform(-0.2, 0.2)
        d = Vec3(math.cos(a), math.sin(a), 0)
        p1 = top + d * 1.4 * scale + Vec3(0, 0, 0.3 * scale)
        p2 = top + d * 2.4 * scale - Vec3(0, 0, 0.4 * scale)
        mb.add_tube([top, p1, p2], [0.38 * scale, 0.3 * scale, 0.12 * scale],
                    rng.choice(PALM), seg=6)
    t = mb.node(ink=0.06)
    t.reparentTo(parent)
    return t


def build_walls(parent):
    mb = MeshBuilder("walls")
    for sx in (-1, 1):
        x = sx * 24
        mb.add_box((x, 6, 1.3), (0.8, 52, 2.6), PLASTER)
        mb.add_box((x, 6, 0.3), (0.85, 52, 0.6), STONE)
        mb.add_box((x, 6, 2.75), (1.8, 52.5, 0.25), ROOF)
    mb.add_box((0, 32, 1.3), (48.8, 0.8, 2.6), PLASTER)
    mb.add_box((0, 32, 2.75), (49, 1.8, 0.25), ROOF)
    w = mb.node(ink=0.05)
    w.reparentTo(parent)
    return w


class Petals:
    """Cherry-blossom petals drifting through the courtyard."""

    def __init__(self, parent, count=110):
        self.root = parent.attachNewNode("petals")
        tex = petal_texture()
        cm = CardMaker("petal")
        cm.setFrame(-0.09, 0.09, -0.12, 0.12)
        self.rng = random.Random(11)
        self.items = []
        for _ in range(count):
            p = self.root.attachNewNode(cm.generate())
            p.setTexture(tex)
            p.setTransparency(TransparencyAttrib.MAlpha)
            p.setTwoSided(True)
            p.setLightOff(1)
            p.setShaderOff(1)
            p.setColorScale(1, 1, 1, 0.95)
            self.items.append([p, self._spawn(initial=True)])

    def _spawn(self, initial=False):
        r = self.rng
        return {
            "pos": Vec3(r.uniform(-16, 16), r.uniform(-12, 18), r.uniform(0, 14) if initial else r.uniform(9, 14)),
            "vel": Vec3(r.uniform(0.2, 0.6), r.uniform(-0.2, 0.2), -r.uniform(0.35, 0.7)),
            "spin": Vec3(r.uniform(-120, 120), r.uniform(-160, 160), r.uniform(-90, 90)),
            "hpr": Vec3(r.uniform(0, 360), r.uniform(0, 360), r.uniform(0, 360)),
            "phase": r.uniform(0, 6.28),
        }

    def update(self, dt, t, extra_lift=0.0):
        for item in self.items:
            node, s = item
            sway = math.sin(t * 1.3 + s["phase"]) * 0.5
            s["pos"] += (s["vel"] + Vec3(sway, 0, extra_lift)) * dt
            s["hpr"] += s["spin"] * dt
            if s["pos"].z < 0.02 or s["pos"].x > 20:
                item[1] = s = self._spawn()
            node.setPos(s["pos"])
            node.setHpr(s["hpr"])


def setup_lighting(render):
    amb = AmbientLight("ambient")
    amb.setColor((0.50, 0.46, 0.52, 1))
    render.setLight(render.attachNewNode(amb))
    sun = DirectionalLight("key")
    sun.setColor((1.0, 0.86, 0.72, 1))
    sun_np = render.attachNewNode(sun)
    sun_np.setHpr(28, -48, 0)
    render.setLight(sun_np)
    rim = DirectionalLight("rim")
    rim.setColor((0.35, 0.38, 0.55, 1))
    rim_np = render.attachNewNode(rim)
    rim_np.setHpr(200, -25, 0)
    render.setLight(rim_np)
    fog = Fog("haze")
    fog.setColor(0.98, 0.80, 0.70)
    fog.setExpDensity(0.0032)
    render.setFog(fog)


def build_environment(render):
    """Builds the static Tenkaichi Budokai stage; returns (static_root, petals)."""
    root = render.attachNewNode("environment")
    build_sky(render)
    static = root.attachNewNode("static")
    build_mountains(static)
    build_ground(static)
    build_stage(static)
    build_main_hall(static)  # serves as the tournament grandstand behind the ring
    build_walls(static)
    build_banners(static)
    for sx in (-1, 1):  # demon masks mounted on the wall flanking the gate
        build_demon_mask(static, (sx * 6.5, 10.8, 2.8), 1.3)
    for i, (pos, sc) in enumerate([((-10, 4, 0), 1.15), ((10.5, 3, 0), 1.2),
                                   ((-13.5, 13, 0), 1.0), ((14, 12, 0), 1.05),
                                   ((-12.5, -6, 0), 1.1), ((12.5, -7, 0), 1.0),
                                   ((-18, 24, 0), 1.2), ((20, 22, 0), 1.2)]):
        build_palm(static, pos, sc, seed=i)
    static.flattenStrong()
    petals = Petals(root)
    return root, petals


# ---------------------------------------------------------------------------
# The monk
# ---------------------------------------------------------------------------
class Monk:
    """A sturdy cartoon fighter modelled on Tien Shinhan: bald, three-eyed
    and bare-chested, sitting in lotus pose (two arms only).

    ``root`` sits on the cushion; ``float_np`` is what rises when levitating.
    """

    SIT_Z = 0.42

    def __init__(self, parent: NodePath):
        self.root = parent.attachNewNode("monk_root")
        self.root.setPos(0, 0, self.SIT_Z)
        self.float_np = self.root.attachNewNode("monk_float")
        self.body = self._build_body()
        self.body.reparentTo(self.float_np)
        self.head = self._build_head()
        self.head.reparentTo(self.float_np)
        self.head.setPos(0, -0.05, 2.05)
        self._build_effects(parent)
        self.height = 0.0

    # -- construction --------------------------------------------------------
    def _build_body(self) -> NodePath:
        mb = MeshBuilder("monk_body")
        # crossed legs in loose trousers
        mb.add_sphere((0, 0, 0.32), (1.3, 0.98, 0.38), TROUSERS, seg=28, rings=14)
        mb.add_tube([(-1.05, -0.15, 0.32), (-0.2, -0.64, 0.38), (0.55, -0.74, 0.42)], 0.34, TROUSERS, seg=14)
        mb.add_tube([(1.05, -0.15, 0.32), (0.2, -0.57, 0.42), (-0.55, -0.68, 0.52)], 0.32,
                    shade(TROUSERS, 0.95), seg=14)
        # bare feet resting on the opposite thighs
        mb.add_sphere((0.62, -0.8, 0.6), (0.24, 0.14, 0.12), SKIN, seg=12, rings=8, hpr=(25, 0, 0))
        mb.add_sphere((-0.62, -0.74, 0.68), (0.24, 0.14, 0.12), SKIN, seg=12, rings=8, hpr=(-25, 0, 0))
        # bare, stocky torso, wider at the shoulders
        mb.add_sphere((0, 0.05, 1.12), (0.86, 0.62, 0.8), SKIN, seg=28, rings=16)
        mb.add_sphere((0, 0.06, 1.5), (0.98, 0.56, 0.34), SKIN, seg=28, rings=12)
        # pectorals
        for sx in (-1, 1):
            mb.add_sphere((sx * 0.37, -0.5, 1.5), (0.29, 0.15, 0.21), shade(SKIN, 1.03),
                          seg=14, rings=9, hpr=(sx * 6, 0, 0))
        # six-pack: two columns of small bumps down the belly
        for k, z in enumerate((1.28, 1.12, 0.96)):
            for sx in (-1, 1):
                mb.add_sphere((sx * 0.17, -0.56 - (0.02 if k == 1 else 0), z),
                              (0.1, 0.07, 0.06), shade(SKIN, 1.02), seg=10, rings=7)
        # wide red sash wrapped around the waist, knotted at the front
        band = []
        for i in range(33):
            a = 2 * math.pi * i / 32
            band.append((0.92 * math.cos(a), 0.7 * math.sin(a) + 0.04, 0.9))
        for dz, col in ((-0.09, SASH_DARK), (0.0, SASH), (0.09, SASH)):
            pts = [(x * (1 + 0.02 * (dz == 0)), y * (1 + 0.02 * (dz == 0)), z + dz) for x, y, z in band]
            mb.add_tube(pts, 0.1, col, seg=10, round_ends=False)
        # knot on the right hip with two short tails falling over the thigh
        mb.add_sphere((0.55, -0.6, 0.92), (0.15, 0.11, 0.14), SASH_DARK, seg=12, rings=8)
        mb.add_tube([(0.6, -0.66, 0.86), (0.74, -0.74, 0.7), (0.82, -0.78, 0.56)], [0.08, 0.07, 0.06],
                    SASH, seg=8)
        mb.add_tube([(0.52, -0.68, 0.86), (0.6, -0.8, 0.68), (0.66, -0.84, 0.56)], [0.08, 0.065, 0.055],
                    SASH_DARK, seg=8)
        # thick neck
        mb.add_cylinder((0, 0, 1.72), 0.27, 0.24, 0.38, SKIN, seg=14, caps=False)
        # two bare, muscular arms; hands resting on the knees in dhyana pose
        for sx in (-1, 1):
            mb.add_sphere((sx * 0.9, 0.06, 1.56), (0.37, 0.34, 0.32), SKIN, seg=16, rings=10)   # shoulder
            mb.add_tube([(sx * 0.95, 0.04, 1.5), (sx * 1.08, -0.04, 1.12), (sx * 0.94, -0.33, 0.8)],
                        [0.32, 0.34, 0.25], SKIN, seg=14)                                    # upper arm
            mb.add_sphere((sx * 1.06, -0.12, 1.2), (0.23, 0.23, 0.27), shade(SKIN, 1.02), seg=12, rings=8)
            mb.add_tube([(sx * 0.94, -0.33, 0.8), (sx * 0.5, -0.72, 0.72)], [0.25, 0.19], SKIN, seg=12)
            mb.add_tube([(sx * 0.62, -0.62, 0.74), (sx * 0.52, -0.71, 0.72)], 0.185, WRAP, seg=12,
                        round_ends=False)                                                  # wrist wrap
            mb.add_tube([(sx * 0.575, -0.665, 0.735), (sx * 0.545, -0.695, 0.725)], 0.192,
                        WRAP_TRIM, seg=12, round_ends=False)                               # red trim
        mb.add_sphere((0.18, -0.85, 0.75), (0.22, 0.17, 0.11), SKIN, seg=12, rings=8)
        mb.add_sphere((-0.18, -0.85, 0.8), (0.22, 0.17, 0.11), SKIN, seg=12, rings=8)
        mb.add_tube([(-0.05, -0.98, 0.84), (0.0, -1.01, 0.92), (0.05, -0.98, 0.84)], 0.05, SKIN, seg=6)
        return mb.node(ink=0.03)

    def _build_head(self) -> NodePath:
        mb = MeshBuilder("monk_head")
        # bald dome
        mb.add_sphere((0, 0, 0), (0.62, 0.6, 0.62), SKIN, seg=32, rings=20)
        for sx in (-1, 1):
            mb.add_sphere((sx * 0.6, 0.02, -0.02), (0.1, 0.12, 0.18), shade(SKIN, 0.96), seg=12, rings=8)
            # serene closed eyes: small arcs
            eye = []
            for i in range(9):
                u = -1 + i / 4
                eye.append((sx * 0.22 + u * 0.11, -0.565 - 0.01 * (1 - u * u), -0.02 - 0.04 * (1 - u * u)))
            mb.add_tube(eye, 0.024, INK, seg=6)
            # thick black brows, slanting down toward the middle eye
            brow = []
            for i in range(7):
                u = -1 + i / 3
                brow.append((sx * (0.24 + u * 0.11), -0.555 + 0.012 * u * u, 0.10 + 0.035 * u))
            mb.add_tube(brow, 0.04, INK, seg=6)
            # rosy cheeks
            mb.add_sphere((sx * 0.33, -0.47, -0.16), (0.11, 0.06, 0.07), hexcol("#f3a3a0"), seg=12, rings=8)
        # Tien's third eye: vertical, centred in the forehead between the brows
        mb.add_sphere((0, -0.572, 0.17), (0.045, 0.05, 0.1), (0.97, 0.96, 0.94, 1), seg=14, rings=10)
        mb.add_tube([(0, -0.622, 0.12), (0, -0.638, 0.17), (0, -0.622, 0.22)], 0.026, INK, seg=8)
        # nose and a calm half-smile
        mb.add_sphere((0, -0.62, -0.1), (0.075, 0.06, 0.065), shade(SKIN, 0.97), seg=10, rings=8)
        smile = []
        for i in range(11):
            u = -1 + i / 5
            smile.append((u * 0.12, -0.575 + 0.02 * u * u, -0.26 + 0.04 * u * u))
        mb.add_tube(smile, 0.022, hexcol("#9a3b32"), seg=6)
        # head shine
        mb.add_sphere((-0.22, -0.3, 0.47), (0.11, 0.05, 0.07), (1, 0.95, 0.88, 1), seg=10, rings=6,
                      hpr=(20, 40, 0))
        return mb.node(ink=0.02)

    def _build_effects(self, parent):
        tex = radial_texture(128, power=1.8)
        # soft shadow on the cushion that shrinks as the monk rises
        cm = CardMaker("shadow")
        cm.setFrame(-1, 1, -1, 1)
        self.shadow = parent.attachNewNode(cm.generate())
        self.shadow.setP(-90)
        self.shadow.setPos(0, 0, 0.48)
        self.shadow.setTexture(tex)
        self.shadow.setTransparency(TransparencyAttrib.MAlpha)
        self.shadow.setColor(0.15, 0.05, 0.1, 0.55)
        self.shadow.setLightOff(1)
        self.shadow.setShaderOff(1)
        self.shadow.setDepthWrite(False)
        self.shadow.setBin("transparent", 0)

        # levitation glow under the monk: a flat disc of light plus a soft core,
        # both brighten the higher he floats
        self.under_glow = self.float_np.attachNewNode(cm.generate())
        self.under_glow.setP(-90)
        self.under_glow.setPos(0, -0.05, -0.02)
        self.under_glow.setTexture(radial_texture(128, power=1.4))
        self.under_glow.setTwoSided(True)
        _glow_mode(self.under_glow)
        self.under_core = _add_glow(self.float_np, (0, -0.4, 0.05), 0.9, (1.0, 0.85, 0.5, 0.0))

        # aura behind the monk
        self.aura = _add_glow(self.float_np, (0, 0.3, 1.3), 3.0, (1.0, 0.8, 0.4, 0.0))

        # ground ripple rings and rising light motes
        self.ripples = []
        for k in range(3):
            rb = MeshBuilder("ripple")
            rb.add_annulus((0, 0, 0), 0.92, 1.0, (1.0, 0.85, 0.5, 1), seg=64)
            r = rb.node()
            r.reparentTo(parent)
            r.setPos(0, 0, 0.05 + 0.01 * k)
            _glow_mode(r)
            r.setTwoSided(True)
            self.ripples.append((r, k / 3))
        self.motes = []
        rng = random.Random(3)
        for _ in range(28):
            m = _add_glow(parent, (0, 0, 0), 0.12, (1.0, 0.9, 0.55, 0.0))
            self.motes.append([m, rng.uniform(0, 1), rng.uniform(0.6, 2.2), rng.uniform(0, 6.28)])
        self.light = PointLight("monk_glow")
        self.light.setColor((0, 0, 0, 1))
        self.light.setAttenuation((1, 0, 0.08))
        self.light_np = self.float_np.attachNewNode(self.light)
        self.light_np.setPos(0, -1.5, 1.5)
        parent.setLight(self.light_np)

    # -- animation -----------------------------------------------------------
    def update(self, dt: float, t: float, level: float, levitating: bool):
        """level: 0..1 calmness; levitating: whether the monk is airborne."""
        target = (0.25 + 3.2 * max(0.0, (level - 0.45) / 0.55) ** 1.2) if levitating else 0.12 * level
        self.height += (target - self.height) * (1 - math.exp(-dt / 0.6))
        bob = (0.07 * math.sin(t * 1.4)) * min(1.0, self.height / 0.3)
        self.float_np.setZ(self.height + bob)
        self.float_np.setR(2.0 * math.sin(t * 0.7) * min(1.0, self.height))
        breath = math.sin(t * 2 * math.pi / 5.0)  # slow 5 s breath
        self.body.setScale(1.0 + 0.012 * breath, 1.0 + 0.012 * breath, 1.0 + 0.025 * breath)
        self.head.setZ(2.05 + 0.03 * breath)
        self.head.setP(-3 + 2.5 * breath)

        h = self.height
        self.shadow.setScale(1.3 / (1 + 0.25 * h))
        self.shadow.setAlphaScale(max(0.15, 1.0 - 0.2 * h))

        glow = min(1.0, h / 2.0)
        self.aura.setColor(1.0, 0.8, 0.45, 0.15 + 0.55 * glow * level)
        self.aura.setScale(2.4 + 1.2 * glow + 0.1 * math.sin(t * 2))
        lift = min(1.0, h / 1.2)
        self.under_glow.setColor(1.0, 0.78, 0.4, 0.85 * lift)
        self.under_glow.setScale(1.3 + 0.9 * lift + 0.06 * math.sin(t * 3.1))
        self.under_core.setColor(1.0, 0.88, 0.55, 0.6 * lift)
        self.under_core.setScale(0.8 + 0.5 * lift + 0.05 * math.sin(t * 4.3))

        g = 0.9 * glow
        self.light.setColor((g, g * 0.8, g * 0.45, 1))

        for r, off in self.ripples:
            p = (t * 0.35 + off) % 1.0
            r.setScale(1.2 + 3.5 * p)
            r.setAlphaScale((1 - p) * 0.55 * glow)
        z0 = self.SIT_Z + self.height
        for m in self.motes:
            node, phase, speed, ang = m
            phase = (phase + dt * speed * 0.25) % 1.0
            m[1] = phase
            rad = 0.8 + 0.9 * phase
            a = ang + t * 0.6
            node.setPos(rad * math.cos(a), rad * math.sin(a) * 0.6, z0 - 0.3 + 3.2 * phase)
            node.setColor(1.0, 0.9, 0.55, (1 - phase) * glow)
