"""Small procedural mesh toolkit for Panda3D (no external model files).

Everything in the scene is built from these primitives with per-vertex
colours, so the game ships as plain Python files.
"""
from __future__ import annotations

import math
from typing import Callable, Iterable, Sequence, Tuple, Union

from panda3d.core import (Geom, GeomNode, GeomTriangles, GeomVertexData,
                          GeomVertexFormat, GeomVertexWriter, NodePath,
                          PNMImage, Quat, Texture, Vec3, Vec4)

Color = Tuple[float, float, float, float]


def hexcol(h: str, a: float = 1.0) -> Color:
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, a)


def shade(c: Color, f: float) -> Color:
    """Lighten (f>1) or darken (f<1) a colour."""
    return (min(c[0] * f, 1), min(c[1] * f, 1), min(c[2] * f, 1), c[3])


def mix(a: Color, b: Color, t: float) -> Color:
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(4))


def _quat(hpr) -> Quat:
    q = Quat()
    q.setHpr(Vec3(*hpr))
    return q


class MeshBuilder:
    """Accumulates coloured triangles and produces a single GeomNode."""

    def __init__(self, name: str = "mesh"):
        self.name = name
        self.vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4(), Geom.UHStatic)
        self._vw = GeomVertexWriter(self.vdata, "vertex")
        self._nw = GeomVertexWriter(self.vdata, "normal")
        self._cw = GeomVertexWriter(self.vdata, "color")
        self._tris = GeomTriangles(Geom.UHStatic)
        self._pos = []
        self._nrm = []
        self._tri_list = []

    # -- low level -----------------------------------------------------------
    def vertex(self, p, n, c) -> int:
        p, n = Vec3(*p), Vec3(*n)
        if n.lengthSquared() > 0:
            n.normalize()
        self._vw.addData3(p)
        self._nw.addData3(n)
        self._cw.addData4(Vec4(*c))
        self._pos.append(p)
        self._nrm.append(n)
        return len(self._pos) - 1

    def _hull_offsets(self):
        """Per-vertex push directions for the outline hull.

        Vertices at the same position (a box corner has three, one per
        face) share one mitred direction, so the hull stays a closed shell.
        Pushing each copy along its own face normal instead tears the hull
        into loose slivers at every edge, and those slivers shimmer and
        z-fight with neighbouring faces as the camera moves.
        """
        groups = {}
        for i, p in enumerate(self._pos):
            groups.setdefault((round(p.x, 4), round(p.y, 4), round(p.z, 4)), []).append(i)
        out = [Vec3(0, 0, 0)] * len(self._pos)
        for idx in groups.values():
            normals = []
            for i in idx:  # distinct face normals only, so a flat face isn't over-weighted
                n = self._nrm[i]
                if n.lengthSquared() > 0 and all((n - m).lengthSquared() > 1e-6 for m in normals):
                    normals.append(n)
            if not normals:
                continue
            d = Vec3(0, 0, 0)
            for n in normals:
                d += n
            if d.lengthSquared() < 1e-8:
                d = Vec3(normals[0])
            d.normalize()
            # mitre: stretch so every adjacent face moves out by the full ink width
            k = min(d.dot(n) for n in normals)
            d *= 1.0 / max(k, 0.35)
            for i in idx:
                out[i] = d
        return out

    def tri(self, a: int, b: int, c: int):
        """Add a triangle, flipping it if needed so it faces its normals."""
        pa, pb, pc = self._pos[a], self._pos[b], self._pos[c]
        face = (pb - pa).cross(pc - pa)
        if face.lengthSquared() < 1e-14:
            return
        if face.dot(self._nrm[a] + self._nrm[b] + self._nrm[c]) < 0:
            b, c = c, b
        self._tris.addVertices(a, b, c)
        self._tri_list.append((a, b, c))

    def quad(self, a, b, c, d):
        self.tri(a, b, c)
        self.tri(a, c, d)

    def node(self, ink: float = 0.0, ink_color: Color = (0.2, 0.09, 0.07, 1)) -> NodePath:
        """Build the mesh. ``ink`` > 0 adds a cartoon outline of that width.

        The outline is an "inverted hull": a copy of the mesh pushed out along
        its normals with reversed faces, so only its back faces show around
        the silhouette. It needs no shaders, so it works on any GPU.
        """
        geom = Geom(self.vdata)
        geom.addPrimitive(self._tris)
        gn = GeomNode(self.name)
        gn.addGeom(geom)
        np_ = NodePath(gn)
        if ink > 0 and self._tri_list:
            hull = GeomVertexData(self.name + "_ink", GeomVertexFormat.getV3(), Geom.UHStatic)
            vw = GeomVertexWriter(hull, "vertex")
            for p, d in zip(self._pos, self._hull_offsets()):
                vw.addData3(p + d * ink)
            tris = GeomTriangles(Geom.UHStatic)
            for a, b, c in self._tri_list:
                tris.addVertices(a, c, b)
            g2 = Geom(hull)
            g2.addPrimitive(tris)
            gn2 = GeomNode(self.name + "_ink")
            gn2.addGeom(g2)
            outline = np_.attachNewNode(gn2)
            outline.setColor(*ink_color)
            outline.setLightOff(1)
            outline.setShaderOff(1)
            outline.setFogOff(1)
        return np_

    # -- primitives ------------------------------------------------------------
    def add_box(self, center, size, color, hpr=(0, 0, 0)):
        q = _quat(hpr)
        c = Vec3(*center)
        hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
        faces = [
            (Vec3(1, 0, 0), [(hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz)]),
            (Vec3(-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
            (Vec3(0, 1, 0), [(-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz)]),
            (Vec3(0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
            (Vec3(0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
            (Vec3(0, 0, -1), [(-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz)]),
        ]
        for n, corners in faces:
            nn = q.xform(n)
            idx = [self.vertex(c + q.xform(Vec3(*p)), nn, color) for p in corners]
            self.quad(*idx)

    def add_cylinder(self, base, r0, r1, h, color, seg=20, hpr=(0, 0, 0),
                     caps=True, top_color=None):
        q = _quat(hpr)
        b = Vec3(*base)
        slope = (r0 - r1) / h if h else 0
        ring0, ring1 = [], []
        for j in range(seg + 1):
            a = 2 * math.pi * j / seg
            ca, sa = math.cos(a), math.sin(a)
            n = q.xform(Vec3(ca, sa, slope))
            ring0.append(self.vertex(b + q.xform(Vec3(r0 * ca, r0 * sa, 0)), n, color))
            ring1.append(self.vertex(b + q.xform(Vec3(r1 * ca, r1 * sa, h)), n, color))
        for j in range(seg):
            self.quad(ring0[j], ring0[j + 1], ring1[j + 1], ring1[j])
        if caps:
            for z, r, sgn in ((0, r0, -1), (h, r1, 1)):
                if r <= 0:
                    continue
                cc = top_color if (top_color and sgn > 0) else color
                n = q.xform(Vec3(0, 0, sgn))
                ctr = self.vertex(b + q.xform(Vec3(0, 0, z)), n, cc)
                rim = [self.vertex(b + q.xform(Vec3(r * math.cos(2 * math.pi * j / seg),
                                                    r * math.sin(2 * math.pi * j / seg), z)), n, cc)
                       for j in range(seg + 1)]
                for j in range(seg):
                    self.tri(ctr, rim[j], rim[j + 1])

    def add_sphere(self, center, radius: Union[float, Sequence[float]], color,
                   seg=20, rings=12, hpr=(0, 0, 0), color_fn: Callable = None):
        q = _quat(hpr)
        c = Vec3(*center)
        rx, ry, rz = (radius, radius, radius) if isinstance(radius, (int, float)) else radius
        grid = []
        for i in range(rings + 1):
            th = math.pi * i / rings
            row = []
            for j in range(seg + 1):
                ph = 2 * math.pi * j / seg
                u = Vec3(math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), math.cos(th))
                p = Vec3(u.x * rx, u.y * ry, u.z * rz)
                n = Vec3(u.x / rx, u.y / ry, u.z / rz)
                col = color_fn(u) if color_fn else color
                row.append(self.vertex(c + q.xform(p), q.xform(n), col))
            grid.append(row)
        for i in range(rings):
            for j in range(seg):
                self.quad(grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1])

    def add_tube(self, points: Iterable, radius, color, seg=10, round_ends=True):
        pts = [Vec3(*p) for p in points]
        n = len(pts)
        radii = list(radius) if isinstance(radius, (list, tuple)) else [radius] * n
        tangents = []
        for i in range(n):
            t = pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]
            t.normalize()
            tangents.append(t)
        up = Vec3(0, 0, 1) if abs(tangents[0].z) < 0.9 else Vec3(1, 0, 0)
        nrm = tangents[0].cross(up)
        nrm.normalize()
        rings = []
        for i in range(n):
            t = tangents[i]
            nrm = nrm - t * nrm.dot(t)  # parallel transport
            nrm.normalize()
            bi = t.cross(nrm)
            ring = []
            for j in range(seg + 1):
                a = 2 * math.pi * j / seg
                d = nrm * math.cos(a) + bi * math.sin(a)
                ring.append(self.vertex(pts[i] + d * radii[i], d, color))
            rings.append(ring)
        for i in range(n - 1):
            for j in range(seg):
                self.quad(rings[i][j], rings[i + 1][j], rings[i + 1][j + 1], rings[i][j + 1])
        if round_ends:
            self.add_sphere(pts[0], radii[0], color, seg=seg, rings=max(4, seg // 2))
            self.add_sphere(pts[-1], radii[-1], color, seg=seg, rings=max(4, seg // 2))

    def add_annulus(self, center, r_in, r_out, color, seg=48, outer_color=None):
        c = Vec3(*center)
        up = Vec3(0, 0, 1)
        oc = outer_color or color
        inner, outer = [], []
        for j in range(seg + 1):
            a = 2 * math.pi * j / seg
            d = Vec3(math.cos(a), math.sin(a), 0)
            inner.append(self.vertex(c + d * r_in, up, color))
            outer.append(self.vertex(c + d * r_out, up, oc))
        for j in range(seg):
            self.quad(inner[j], outer[j], outer[j + 1], inner[j + 1])

    def add_surface(self, fn: Callable[[float, float], Vec3], nu: int, nv: int,
                    color, facing=None):
        """Parametric surface p = fn(u, v), u, v in [0, 1].

        ``facing``: optional direction the surface normals should point to.
        """
        eps = 1e-3
        grid = []
        for i in range(nu + 1):
            u = i / nu
            row = []
            for j in range(nv + 1):
                v = j / nv
                p = fn(u, v)
                du = fn(min(u + eps, 1), v) - fn(max(u - eps, 0), v)
                dv = fn(u, min(v + eps, 1)) - fn(u, max(v - eps, 0))
                n = du.cross(dv)
                if facing is not None and n.dot(Vec3(*facing)) < 0:
                    n = -n
                col = color(u, v) if callable(color) else color
                row.append(self.vertex(p, n, col))
            grid.append(row)
        for i in range(nu):
            for j in range(nv):
                self.quad(grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1])

    def add_hip_roof(self, center, width, depth, height, color, under_color,
                     curl=0.8, sag=1.6, thickness=0.25, ridge_ratio=None):
        """Japanese-style hip roof: concave slopes with upturned eave corners.

        ``center`` is the middle of the eave rectangle (at eave height).
        """
        cx, cy, cz = center
        hw, hd = width / 2, depth / 2
        ridge = (hw - hd) * 0.9 if ridge_ratio is None else hw * ridge_ratio
        ridge = max(ridge, 0.0)

        def point(side, s, t, dz=0.0):
            # t=0 at ridge, t=1 at eave; s in [-1, 1] along the edge
            z = height * (1 - t) ** sag + curl * (abs(s) ** 6) * (t ** 3) + dz
            if side in (0, 1):  # front (-y) / back (+y)
                half = ridge + (hw - ridge) * t
                x, y = s * half, (hd * t) * (-1 if side == 0 else 1)
            else:  # left (-x) / right (+x)
                xr = ridge + (hw - ridge) * t
                x = xr * (-1 if side == 2 else 1)
                y = s * hd * t
            return Vec3(cx + x, cy + y, cz + z)

        for side in range(4):
            def top(u, v, side=side):
                return point(side, u * 2 - 1, v)

            def bottom(u, v, side=side):
                return point(side, u * 2 - 1, v, -thickness)

            def tint(u, v, base=color):
                # subtle tile rows
                return shade(base, 0.92 if int(v * 10) % 2 else 1.0)

            out = [(0, -1, 0), (0, 1, 0), (-1, 0, 0), (1, 0, 0)][side]
            self.add_surface(top, 16, 10, tint, facing=(out[0], out[1], 1.5))
            self.add_surface(bottom, 16, 10, under_color, facing=(-out[0] * .2, -out[1] * .2, -1))
            # eave fascia
            def fascia(u, v, side=side):
                p = point(side, u * 2 - 1, 1.0)
                return p - Vec3(0, 0, thickness * v)
            self.add_surface(fascia, 16, 1, shade(under_color, 0.8), facing=out)


def radial_texture(size=128, inner=(1, 1, 1, 1), power=2.0) -> Texture:
    """Soft round glow texture (white centre fading to transparent)."""
    img = PNMImage(size, size, 4)
    c = (size - 1) / 2
    for x in range(size):
        for y in range(size):
            d = math.hypot(x - c, y - c) / c
            a = max(0.0, 1.0 - d) ** power
            img.setXelA(x, y, inner[0], inner[1], inner[2], a * inner[3])
    tex = Texture("glow")
    tex.load(img)
    tex.setWrapU(Texture.WMClamp)
    tex.setWrapV(Texture.WMClamp)
    return tex


def petal_texture(size=64) -> Texture:
    """Cherry-blossom petal shape with a notch at the tip."""
    img = PNMImage(size, size, 4)
    for x in range(size):
        for y in range(size):
            u = (x / (size - 1)) * 2 - 1
            v = (y / (size - 1)) * 2 - 1
            inside = (u / 0.7) ** 2 + ((v + 0.1) / 1.0) ** 2 <= 1.0
            notch = v > 0.6 and abs(u) < (v - 0.6) * 0.9
            if inside and not notch:
                t = max(0.0, min(1.0, (v + 1) / 2))
                img.setXelA(x, y, 1.0, 0.80 + 0.12 * t, 0.86 + 0.08 * t, 1.0)
            else:
                img.setXelA(x, y, 1.0, 0.85, 0.9, 0.0)
    tex = Texture("petal")
    tex.load(img)
    return tex
