"""Supersampling anti-aliasing (SSAA) for the 3D scene.

The 3D camera renders into an off-screen buffer ``factor`` times the window
size (with MSAA on top), which is then drawn scaled down onto the window.
The HUD (aspect2d) still renders directly to the window, so text stays sharp.

Why: thin geometry (outlines, lattices, tile grout) is often narrower than a
pixel, so with plain MSAA it shimmers as the camera drifts. Panda3D 1.10 also
has no Retina support on macOS: the window renders at point resolution and
macOS stretches it 2x, which doubles every stair-step. Rendering at 2x and
averaging each 2x2 block removes most of that crawl.
"""
from __future__ import annotations

from direct.showbase.DirectObject import DirectObject
from panda3d.core import (CardMaker, FrameBufferProperties, GraphicsOutput,
                          GraphicsPipe, SamplerState, Texture, WindowProperties)


class Supersampler(DirectObject):
    def __init__(self, base, factor: int = 2, multisamples: int = 4):
        super().__init__()
        self.base, self.factor = base, factor
        self.buf = None
        self.card = None
        self._old_regions = []
        self.tex = Texture("supersampled_scene")
        win = base.win
        w, h = win.getXSize() * factor, win.getYSize() * factor

        for samples in (multisamples, 0):
            fbp = FrameBufferProperties()
            fbp.setRgbColor(True)
            # RGBA8: the multisample renderbuffer and the resolve texture must have the
            # same format, or the resolve blit fails with GL_INVALID_OPERATION (0x502)
            fbp.setColorBits(24)
            fbp.setAlphaBits(8)
            fbp.setDepthBits(24)
            if samples:
                fbp.setMultisamples(samples)
            buf = base.graphicsEngine.makeOutput(
                base.pipe, "supersample", -2, fbp, WindowProperties.size(w, h),
                GraphicsPipe.BFRefuseWindow | GraphicsPipe.BFResizeable,
                win.getGsg(), win)
            if buf is not None and buf.getXSize() == w and buf.getYSize() == h:
                self.buf = buf
                break
            if buf is not None:  # e.g. a parasite buffer capped at the window size
                base.graphicsEngine.removeWindow(buf)
        if self.buf is None:
            return

        self.tex.setFormat(Texture.F_rgba8)
        self.buf.addRenderTexture(self.tex, GraphicsOutput.RTMBindOrCopy, GraphicsOutput.RTPColor)
        self.buf.setClearColor(win.getClearColor())
        self.buf.setClearColorActive(True)
        self.buf.setClearDepthActive(True)
        self.tex.setMinfilter(SamplerState.FT_linear)  # exact 1/factor: bilinear = box filter at 2x
        self.tex.setMagfilter(SamplerState.FT_linear)
        self.tex.setWrapU(SamplerState.WM_clamp)
        self.tex.setWrapV(SamplerState.WM_clamp)

        # move the 3D camera from the window to the buffer
        for dr in win.getDisplayRegions():
            if dr.getCamera() == base.cam and dr.isActive():
                dr.setActive(False)
                self._old_regions.append(dr)
        self.buf.makeDisplayRegion().setCamera(base.cam)

        cm = CardMaker("supersampled_scene")
        cm.setFrameFullscreenQuad()
        self.card = base.render2d.attachNewNode(cm.generate())
        self.card.setTexture(self.tex)
        self.card.setBin("background", -100)
        self.card.setDepthTest(False)
        self.card.setDepthWrite(False)
        self._size = (win.getXSize(), win.getYSize())
        self.accept("window-event", self._on_window_event)

    @property
    def active(self) -> bool:
        return self.buf is not None

    def set_clear_color(self, color):
        if self.buf is not None:
            self.buf.setClearColor(color)

    def _on_window_event(self, win):
        if win != self.base.win or self.buf is None:
            return
        size = (win.getXSize(), win.getYSize())
        if size != self._size and size[0] > 0 and size[1] > 0:
            self._size = size
            self.buf.setSize(size[0] * self.factor, size[1] * self.factor)

    def disable(self):
        """Render straight to the window again."""
        if self.buf is None:
            return
        self.ignoreAll()
        for dr in self._old_regions:
            dr.setActive(True)
        self.card.removeNode()
        self.base.graphicsEngine.removeWindow(self.buf)
        self.buf = None


def enable(base, factor: int = 2, multisamples: int = 4):
    """Turn on supersampling; returns the Supersampler, or None if factor < 2
    or the GPU could not create the buffer (the scene then renders as before)."""
    if factor < 2:
        return None
    ss = Supersampler(base, factor, multisamples)
    return ss if ss.active else None
