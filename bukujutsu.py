"""BukuJutsu - a relaxation neurofeedback game for the g.tec Unicorn.

The more relaxed you are (posterior alpha power over beta power), the higher
the monk floats. Keep him in the air for 30 consecutive seconds within the
two-minute session to win.

Main menu:
    Start Training     signal check -> calibration -> 2-minute session
    Check EEG Signal   head montage with peak-to-peak quality per electrode
    Options            choose the headset: a Unicorn in range or the simulator

Run with the project venv (venv/bin/python):
    venv/bin/python bukujutsu.py                  # Unicorn headset via gPype
    venv/bin/python bukujutsu.py --sim            # simulated headset preselected
    venv/bin/python bukujutsu.py --offline-sim    # simulated headset, no gPype

Keys: arrows + ENTER in menus - SPACE "relax" (simulator only) -
      C recalibrate - D debug overlay (band powers) - ESC back / quit
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import threading
from dataclasses import dataclass
from typing import Optional

if getattr(sys, "frozen", False) and sys.stderr is not None:
    import faulthandler
    faulthandler.enable()  # Python stack on a hard crash (e.g. a macOS privacy kill)

if __name__ == "__main__" and sys.argv[1:2] == ["--discover-unicorns"]:
    # child process of the packaged app: Bluetooth discovery only, no window
    import eeg
    eeg.discovery_main()
    sys.exit(0)

if __name__ == "__main__" and sys.argv[1:2] == ["--self-test"]:
    # used by CI on the packaged app: import everything the game needs and
    # check the OpenGL plugin is bundled, without opening a window or Bluetooth
    import glob
    import direct.showbase.ShowBase  # noqa: F401
    import panda3d.core  # noqa: F401
    import scipy.signal  # noqa: F401
    import eeg, geometry, montage, supersample, world  # noqa: E401, F401
    from version import __version__
    _base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    _plugins = glob.glob(os.path.join(_base, "panda3d", "libpandagl.*"))
    if getattr(sys, "frozen", False) and not _plugins:
        sys.exit("self-test: libpandagl not bundled")
    print(f"self-test ok: BukuJutsu {__version__}")
    sys.exit(0)

from panda3d.core import (Filename, KeyboardButton, LightRampAttrib, TextNode,
                          TransparencyAttrib, loadPrcFileData)

from eeg import (BANDPASS_HZ, BANDS, UNICORN_CHANNELS, Calibration, EEGController, FS,
                 channel_names, list_unicorns)

GAME_NAME = "BukuJutsu"

# ---------------------------------------------------------------------------
# Game parameters
# ---------------------------------------------------------------------------
SESSION_S = 120.0       # length of the levitation session
WIN_STREAK_S = 30.0     # consecutive seconds aloft needed to win
CAL_PHASE_S = 20.0      # duration of each calibration phase
CAL_SETTLE_S = 3.0      # ignore the start of each phase (window still holds old data)
FEATURE_PERIOD_S = 0.25 # how often the alpha/beta index is recomputed
LEVEL_TAU_S = 1.0       # smoothing of the levitation level
LIFT_ON, LIFT_OFF = 0.4, 0.3  # hysteresis thresholds on the 0..1 level


def parse_args():
    p = argparse.ArgumentParser(description=f"{GAME_NAME} - Unicorn relaxation game")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--sim", action="store_true", help="preselect the simulated headset (hold SPACE to relax)")
    g.add_argument("--offline-sim", action="store_true", help="simulated headset without gPype")
    p.add_argument("--serial", help="preselect a Unicorn by serial number")
    p.add_argument("--notch", type=float, default=50.0, help="mains notch frequency, 50 or 60 Hz")
    p.add_argument("--fullscreen", action="store_true", help="run fullscreen")
    p.add_argument("--ssaa", type=int, default=2, choices=[1, 2, 3],
                   help="render the 3D scene at N times the window resolution (1 = off)")
    p.add_argument("--debug", action="store_true", help="start with the EEG debug overlay shown (toggle: D)")
    # developer helpers
    p.add_argument("--fast", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--autopilot", choices=["win", "lose"], help=argparse.SUPPRESS)
    p.add_argument("--screenshots", help=argparse.SUPPRESS)  # folder: save a shot per screen
    p.add_argument("--no-scan", action="store_true", help=argparse.SUPPRESS)  # skip Bluetooth discovery
    # parse_known_args: Finder may add its own arguments (e.g. -psn_...) when launching the app
    return p.parse_known_args()[0]


ARGS = parse_args() if __name__ == "__main__" else argparse.Namespace(
    sim=False, offline_sim=False, serial=None, notch=50.0, fullscreen=False, ssaa=2,
    fast=False, autopilot=None, screenshots=None, no_scan=False, debug=False)

if ARGS.fast:
    SESSION_S, WIN_STREAK_S, CAL_PHASE_S = 45.0, 10.0, 8.0

loadPrcFileData("", f"window-title {GAME_NAME}  ·  brAIn lab")
loadPrcFileData("", "win-size 1440 900")
loadPrcFileData("", "framebuffer-multisample 1")
loadPrcFileData("", "multisamples 4")
loadPrcFileData("", "sync-video 1")
loadPrcFileData("", "textures-power-2 none")
loadPrcFileData("", "notify-level-display error")
loadPrcFileData("", "audio-library-name null")
if getattr(sys, "frozen", False):
    # BukuJutsu.app: Panda3D's Config.prc is not bundled, so point it at the
    # display plugin that the PyInstaller spec copies next to the panda3d package
    _p3d = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "panda3d")
    loadPrcFileData("", f"plugin-path {Filename.fromOsSpecific(_p3d).getFullpath()}")
    loadPrcFileData("", "load-display pandagl")
from direct.gui import DirectGuiGlobals as DGG  # noqa: E402
from direct.gui.DirectGui import DirectButton, DirectFrame  # noqa: E402
from direct.gui.OnscreenImage import OnscreenImage  # noqa: E402
from direct.gui.OnscreenText import OnscreenText  # noqa: E402
from direct.showbase.ShowBase import ShowBase  # noqa: E402

import supersample  # noqa: E402
from version import __version__  # noqa: E402
from geometry import radial_texture  # noqa: E402
from montage import HeadMontage  # noqa: E402
from world import Monk, build_environment, setup_lighting  # noqa: E402

FONT_CANDIDATES = [
    "/System/Library/Fonts/Avenir Next.ttc",
    "/System/Library/Fonts/Supplemental/Futura.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",       # Debian, Ubuntu
    "/usr/share/fonts/TTF/DejaVuSans.ttf",                   # Arch
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",     # Fedora
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
]

CREAM = (1.0, 0.97, 0.9, 1)
GOLDEN = (1.0, 0.82, 0.38, 1)
SHADOW = (0.1, 0.05, 0.05, 0.6)
PANEL = (0.12, 0.07, 0.08, 0.55)
PANEL_HI = (0.55, 0.22, 0.12, 0.85)


@dataclass(frozen=True)
class Headset:
    kind: str                     # "unicorn" | "sim" | "offline"
    serial: Optional[str] = None  # Unicorn serial; None = auto-detect

    @property
    def label(self) -> str:
        if self.kind == "unicorn":
            return f"Unicorn {self.serial}" if self.serial else "Unicorn (auto-detect)"
        return "Simulated headset" if self.kind == "sim" else "Simulated headset (offline)"

    @property
    def simulated(self) -> bool:
        return self.kind != "unicorn"


class Bar:
    """Simple progress bar made from two DirectFrames."""

    def __init__(self, parent, pos, size, color, vertical=False, bg=(0, 0, 0, 0.45)):
        w, h = size
        self.vertical, self.w, self.h = vertical, w, h
        self.bg = DirectFrame(parent=parent, frameColor=bg, frameSize=(0, w, 0, h), pos=(pos[0], 0, pos[1]))
        self.fill = DirectFrame(parent=self.bg, frameColor=color, frameSize=(0, 0.0001, 0, h))

    def set(self, frac):
        frac = max(0.0001, min(1.0, frac))
        if self.vertical:
            self.fill["frameSize"] = (0, self.w, 0, self.h * frac)
        else:
            self.fill["frameSize"] = (0, self.w * frac, 0, self.h)

    def set_color(self, c):
        self.fill["frameColor"] = c

    def add_marker(self, frac, color=(1, 1, 1, 0.9)):
        if self.vertical:
            fs = (-0.015, self.w + 0.015, self.h * frac - 0.004, self.h * frac + 0.004)
        else:
            fs = (self.w * frac - 0.004, self.w * frac + 0.004, -0.015, self.h + 0.015)
        DirectFrame(parent=self.bg, frameColor=color, frameSize=fs)

    def show(self):
        self.bg.show()

    def hide(self):
        self.bg.hide()


class Menu:
    """Vertical list of buttons, driven by mouse or arrow keys + ENTER."""

    def __init__(self, parent, font, items, pos=(0, 0), width=0.95, heading=None, selected=0):
        self.root = parent.attachNewNode("menu")
        self.root.setPos(pos[0], 0, pos[1])
        self.items = items
        self.buttons = []
        n = len(items)
        top = 0.06 + (0.12 if heading else 0)
        DirectFrame(parent=self.root, frameColor=PANEL,
                    frameSize=(-width / 2 - 0.05, width / 2 + 0.05, -(n - 1) * 0.14 - 0.1, top + 0.05))
        if heading:
            OnscreenText(parent=self.root, text=heading, pos=(0, 0.1), scale=0.055, fg=GOLDEN,
                         shadow=SHADOW, font=font, mayChange=False)
        for i, (label, _cb) in enumerate(items):
            b = DirectButton(parent=self.root, text=label, text_font=font, text_scale=0.058,
                             text_fg=CREAM, text_shadow=SHADOW, text_align=TextNode.ACenter,
                             text_pos=(0, -0.02), frameSize=(-width / 2, width / 2, -0.055, 0.06),
                             frameColor=PANEL, relief=DGG.FLAT, pos=(0, 0, -i * 0.14),
                             command=self.activate, extraArgs=[i],
                             clickSound=None, rolloverSound=None)
            b.bind(DGG.ENTER, self._hover, [i])
            self.buttons.append(b)
        self.index = max(0, min(selected, n - 1))
        self._highlight()

    def _hover(self, i, _event=None):
        self.index = i
        self._highlight()

    def _highlight(self):
        for i, b in enumerate(self.buttons):
            b["frameColor"] = PANEL_HI if i == self.index else (0, 0, 0, 0.25)
            b["text_fg"] = GOLDEN if i == self.index else CREAM

    def move(self, delta):
        self.index = (self.index + delta) % len(self.buttons)
        self._highlight()

    def activate(self, i=None):
        if i is not None:
            self.index = i
        self.items[self.index][1]()

    def destroy(self):
        for b in self.buttons:
            b.destroy()
        self.root.removeNode()


class DebugOverlay:
    """Top-right panel (toggled with D): live band powers and the relax index."""

    COLORS = {
        "delta": (0.62, 0.55, 0.75, 0.95),
        "theta": (0.55, 0.75, 0.6, 0.95),
        "alpha": GOLDEN,
        "beta": (0.5, 0.85, 1.0, 0.95),
        "gamma": (0.95, 0.55, 0.5, 0.95),
    }
    ROW = 0.052
    TEXT = 0.032

    def __init__(self, parent, font):
        self.root = parent.attachNewNode("debug_overlay")
        self.font = font
        n_rows = 2 + len(BANDS) + 5
        DirectFrame(parent=self.root, frameColor=(0.06, 0.04, 0.05, 0.78),
                    frameSize=(-0.9, -0.05, -0.04 - (n_rows + 0.6) * self.ROW, -0.04))
        y = -0.04 - 0.8 * self.ROW
        self._label((-0.86, y), "EEG debug", GOLDEN, scale=0.038)
        self._label((-0.09, y), "D to hide", (1, 0.9, 0.75, 0.7), TextNode.ARight)
        y -= self.ROW
        dim = (1, 0.9, 0.75, 0.7)
        self._label((-0.86, y), "band", dim)
        self._label((-0.69, y), "Hz", dim)
        self._label((-0.53, y), "share of 1-40 Hz", dim)
        self._label((-0.09, y), "µV²", dim, TextNode.ARight)
        self.bars, self.share, self.power = {}, {}, {}
        for name, (lo, hi) in BANDS.items():
            y -= self.ROW
            self._label((-0.86, y), name, self.COLORS[name])
            self._label((-0.69, y), f"{lo:.0f}-{hi:.0f}", CREAM)
            self.bars[name] = Bar(self.root, (-0.53, y - 0.002), (0.2, 0.022), self.COLORS[name],
                                  bg=(1, 1, 1, 0.12))
            self.share[name] = self._label((-0.24, y), "", CREAM, TextNode.ARight)
            self.power[name] = self._label((-0.09, y), "", CREAM, TextNode.ARight)
        y -= 0.45 * self.ROW
        DirectFrame(parent=self.root, frameColor=(1, 0.9, 0.75, 0.25),
                    frameSize=(-0.86, -0.09, y, y + 0.003))
        self.stats = []
        for label in ("relax index  log10(α/β)", "calm level", "calibration lo / hi",
                      "channels in use"):
            y -= self.ROW
            self._label((-0.86, y), label, CREAM)
            self.stats.append(self._label((-0.09, y), "", CREAM, TextNode.ARight))
        y -= self.ROW
        self.channel_list = self._label((-0.86, y), "", (1, 0.9, 0.75, 0.8))
        self.visible = False
        self.root.hide()

    def _label(self, pos, text, fg, align=TextNode.ALeft, scale=None):
        return OnscreenText(parent=self.root, text=text, pos=pos, scale=scale or self.TEXT, fg=fg,
                            shadow=SHADOW, align=align, font=self.font, mayChange=True)

    def toggle(self):
        self.visible = not self.visible
        self.root.show() if self.visible else self.root.hide()

    def set_top(self, z):
        self.root.setZ(z)

    def update(self, feats, level, levitating, calib, status):
        if not self.visible:
            return
        no_index = feats is None or feats["index"] is None
        for name in BANDS:
            if no_index:
                self.bars[name].set(0)
                self.share[name].setText("-")
                self.power[name].setText("-")
            else:
                rel = feats["rel"][name]
                self.bars[name].set(rel)
                self.share[name].setText(f"{100 * rel:.0f}%")
                self.power[name].setText(f"{feats['bands'][name]:.1f}")
        self.stats[0].setText(status if no_index else f"{feats['index']:+.2f}")
        wanted = calib.channels if feats is None else feats["wanted"]
        clean = 0 if feats is None else len(feats["used"])
        self.stats[3].setText(f"{clean} / {len(wanted)} clean")
        self.channel_list.setText(channel_names(wanted))
        state = "aloft" if levitating else "grounded"
        self.stats[1].setText(f"{level:.2f}  (lift {LIFT_ON:.1f} / land {LIFT_OFF:.1f})  {state}")
        self.stats[2].setText(f"{calib.lo:+.2f} / {calib.hi:+.2f}")


class BukuJutsuGame(ShowBase):
    def __init__(self, args):
        ShowBase.__init__(self)
        self.args = args
        self.disableMouse()
        if args.fullscreen:
            from panda3d.core import WindowProperties
            wp = WindowProperties()
            wp.setFullscreen(True)
            wp.setSize(self.pipe.getDisplayWidth(), self.pipe.getDisplayHeight())
            self.win.requestProperties(wp)
        self.setBackgroundColor(0.98, 0.82, 0.68, 1)
        self.font = self._load_font()

        if args.offline_sim:
            self.headset = Headset("offline")
        elif args.sim:
            self.headset = Headset("sim")
        else:
            self.headset = Headset("unicorn", args.serial)
        self.eeg: Optional[EEGController] = None
        self.eeg_headset: Optional[Headset] = None
        self.calib = Calibration()

        # Unicorn discovery (runs in a background thread)
        self.found_unicorns: list = []
        self.scan_error: Optional[str] = None
        self.scanning = False
        self.scanned_once = False

        # --- scene -----------------------------------------------------------
        self.env, self.petals = build_environment(self.render)
        self.monk = Monk(self.render)
        setup_lighting(self.render)
        self.render.setShaderAuto()
        self.render.setAttrib(LightRampAttrib.makeDoubleThreshold(0.12, 0.55, 0.55, 1.0))
        self.camLens.setFov(60)
        self.camLens.setNearFar(0.5, 1000)
        # supersampling: thin outlines and lattices otherwise shimmer as the camera drifts
        self.ssaa = supersample.enable(self, args.ssaa)

        self._build_hud()

        # --- state ------------------------------------------------------------
        self.t = 0.0
        self.state = None
        self.state_t = 0.0
        self.menu: Optional[Menu] = None
        self.menu_selection = {"menu": 0, "options": 0}
        self.connect_next = "menu"
        self.montage_purpose = "check"
        self.feature_t = 0.0
        self.last_index = None
        self.last_feats = None
        self.no_data_t = 0.0
        self.level = 0.0
        self.levitating = False
        self.streak = 0.0
        self.best_streak = 0.0
        self.aloft_total = 0.0
        self.win_time = None
        self._shot_states = set()
        self._task_problem_t = 0.0
        self._autopilot_visits = 0

        self.accept("escape", self.on_escape)
        self.accept("enter", self.on_continue)
        self.accept("return", self.on_continue)
        self.accept("arrow_up", self.on_arrow, [-1])
        self.accept("arrow_down", self.on_arrow, [1])
        self.accept("c", self.on_recalibrate)
        self.accept("r", self.on_retry)
        self.accept("d", self.debug.toggle)
        self.taskMgr.add(self.update, "update")
        self.set_state("menu")

    # ------------------------------------------------------------------ HUD
    def _load_font(self):
        for path in FONT_CANDIDATES:
            if os.path.exists(path):
                f = self.loader.loadFont(Filename.fromOsSpecific(path).getFullpath())
                if f and f.isValid():
                    f.setPixelsPerUnit(80)
                    return f
        return None

    def _text(self, parent, pos, scale, fg=CREAM, align=TextNode.ACenter, wordwrap=None, mayChange=True):
        return OnscreenText(parent=parent, text="", pos=pos, scale=scale, fg=fg, shadow=SHADOW,
                            align=align, font=self.font, wordwrap=wordwrap, mayChange=mayChange)

    def _build_hud(self):
        a = self.aspect2d
        self.title = self._text(self.a2dTopCenter, (0, -0.17), 0.1, fg=GOLDEN)
        self.subtitle = self._text(self.a2dTopCenter, (0, -0.26), 0.05)
        self.panel = DirectFrame(parent=self.a2dBottomCenter, frameColor=PANEL,
                                 frameSize=(-1.05, 1.05, 0.03, 0.3))
        self.info = self._text(self.a2dBottomCenter, (0, 0.22), 0.048, wordwrap=40)
        self.hint = self._text(self.a2dBottomCenter, (0, 0.07), 0.038, fg=(1, 0.9, 0.75, 0.9))
        self.big = self._text(a, (0, 0.25), 0.22, fg=GOLDEN)

        # top-left: time remaining; top-right: streak
        self.timer = self._text(self.a2dTopLeft, (0.08, -0.13), 0.075, align=TextNode.ALeft)
        self.timer_label = self._text(self.a2dTopLeft, (0.08, -0.19), 0.04, align=TextNode.ALeft)
        self.streak_text = self._text(self.a2dTopRight, (-0.08, -0.13), 0.075, align=TextNode.ARight)
        self.streak_label = self._text(self.a2dTopRight, (-0.08, -0.19), 0.04, align=TextNode.ARight)
        self.streak_bar = Bar(self.a2dTopRight, (-0.68, -0.27), (0.6, 0.035), GOLDEN)
        self.best_text = self._text(self.a2dTopRight, (-0.08, -0.33), 0.035, align=TextNode.ARight)

        # left: calm meter
        self.calm_bg = DirectFrame(parent=self.a2dLeftCenter, frameColor=PANEL,
                                   frameSize=(0.04, 0.4, -0.6, 0.52))
        self.calm_bar = Bar(self.a2dLeftCenter, (0.1, -0.45), (0.06, 0.9), (0.5, 0.85, 1.0, 0.95), vertical=True)
        self.calm_bar.add_marker(LIFT_ON, (1, 0.85, 0.4, 1))
        self.calm_label = self._text(self.a2dLeftCenter, (0.13, -0.54), 0.04)
        self.calm_label.setText("calm")
        self.calm_top = self._text(self.a2dLeftCenter, (0.24, LIFT_ON * 0.9 - 0.45 - 0.012), 0.035,
                                   align=TextNode.ALeft)
        self.calm_top.setText("lift-off")

        # calibration progress
        self.cal_bar = Bar(self.a2dBottomCenter, (-0.6, 0.34), (1.2, 0.025), GOLDEN)

        # breathing orb (bottom right)
        self.orb_bg = DirectFrame(parent=self.a2dBottomRight, frameColor=PANEL,
                                  frameSize=(-0.55, -0.09, 0.12, 0.66))
        self.orb = OnscreenImage(image=radial_texture(128, power=1.3), parent=self.a2dBottomRight,
                                 pos=(-0.32, 0, 0.42), scale=0.12)
        self.orb.setTransparency(TransparencyAttrib.MAlpha)
        self.orb.setColor(0.85, 0.95, 1.0, 1.0)
        self.orb_text = self._text(self.a2dBottomRight, (-0.32, 0.18), 0.04)

        # signal-quality head montage (left of the monk)
        self.montage = HeadMontage(self.a2dLeftCenter, self.font, pos=(0.78, 0.1), radius=0.47)

        self._build_about()
        self.debug = DebugOverlay(self.a2dTopRight, self.font)
        if self.args.debug:
            self.debug.toggle()

        # status line: which headset is active
        self.sim_badge = self._text(self.a2dTopCenter, (0, -0.05), 0.035, fg=(1, 0.9, 0.6, 0.9))

    def _build_about(self):
        """About page: what the game does, how relaxation is detected, credits."""
        self.about = self.aspect2d.attachNewNode("about")
        DirectFrame(parent=self.about, frameColor=PANEL, frameSize=(-1.42, 1.42, -0.44, 0.64))
        cols = [
            (-1.34, "What it does", (
                "Start Training\n"
                "A quick signal check, then a 40-second calibration: 20 s of mental "
                "sums (focus) and 20 s of slow breathing (relax). Then a "
                f"{SESSION_S / 60:.0f}-minute session: keep the monk in the air for "
                f"{WIN_STREAK_S:.0f} seconds in a row to win.\n\n"
                "Check EEG Signal\n"
                "Signal quality of the 8 Unicorn electrodes on a head map, measured "
                "as the peak-to-peak amplitude over the last 2 s: green up to 100 µV, "
                "yellow up to 200 µV, red above.\n\n"
                "Options\n"
                "Pick a Unicorn found over Bluetooth, or the simulated headset "
                "(hold SPACE to relax).")),
            (0.06, "How relaxation is detected", (
                "1.  The g.tec Unicorn streams 8 EEG channels at 250 Hz through gPype, "
                f"cleaned by a mains notch and a {BANDPASS_HZ[0]:.0f}-{BANDPASS_HZ[1]:.0f} Hz "
                "band-pass filter.\n"
                "2.  Four times a second, the last 2 s of each channel go through "
                "a Welch power spectrum (Fz is left out: blinks dominate it).\n"
                "3.  Relaxation index = log10 of alpha power (8-12 Hz) over beta power "
                "(13-30 Hz), the median over the clean channels in use. Alpha grows "
                "when the mind settles; beta grows with concentration.\n"
                "4.  Calibration picks the channels where your focus and relax differ "
                "most (the back of the head until then) and maps your own focus and "
                "relax medians onto a 0-1 calm level, so the scale fits your brain.\n"
                "5.  The level is smoothed over about 1 s. The monk lifts off above "
                f"{LIFT_ON:.1f} and lands below {LIFT_OFF:.1f}. Noisy stretches "
                "(red channels, e.g. blinks or jaw clenching) are skipped.")),
        ]
        for x, heading, body in cols:
            OnscreenText(parent=self.about, text=heading, pos=(x, 0.53), scale=0.05, fg=GOLDEN,
                         shadow=SHADOW, align=TextNode.ALeft, font=self.font, mayChange=False)
            OnscreenText(parent=self.about, text=body, pos=(x, 0.44), scale=0.034, fg=CREAM,
                         shadow=SHADOW, align=TextNode.ALeft, font=self.font, wordwrap=37,
                         mayChange=False)
        DirectFrame(parent=self.about, frameColor=(1, 0.9, 0.75, 0.25),
                    frameSize=(-1.34, 1.34, -0.305, -0.302))
        OnscreenText(parent=self.about,
                     text=f"The characters and settings are inspired by the work of Akira Toriyama"
                          f"   ·   version {__version__}",
                     pos=(0, -0.375), scale=0.03, fg=(0.85, 0.77, 0.66, 0.95), shadow=SHADOW,
                     font=self.font, mayChange=False)
        self.about.hide()

    def _hud_visibility(self, play=False, calm=False, cal=False, orb=False, montage=False, panel=True,
                        about=False):
        for w in (self.timer, self.timer_label, self.streak_text, self.streak_label, self.best_text):
            w.show() if play else w.hide()
        self.streak_bar.show() if play else self.streak_bar.hide()
        for w in (self.calm_label, self.calm_top):
            w.show() if calm else w.hide()
        self.calm_bar.show() if calm else self.calm_bar.hide()
        self.calm_bg.show() if calm else self.calm_bg.hide()
        self.cal_bar.show() if cal else self.cal_bar.hide()
        for w in (self.orb, self.orb_text, self.orb_bg):
            w.show() if orb else w.hide()
        self.montage.show() if montage else self.montage.hide()
        self.about.show() if about else self.about.hide()
        self.panel.show() if panel else self.panel.hide()

    def _say(self, title="", subtitle="", info="", hint="", big=""):
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.info.setText(info)
        self.hint.setText(hint)
        self.big.setText(big)

    def _update_badge(self):
        in_session = self.state not in ("menu", "options", "about")
        if in_session and self.headset.simulated:
            self.sim_badge.setText("SIMULATED HEADSET  ·  hold SPACE to relax")
        else:
            self.sim_badge.setText("")

    def _close_menu(self):
        if self.menu is not None:
            self.menu_selection[self.state] = self.menu.index
            self.menu.destroy()
            self.menu = None

    # ---------------------------------------------------------------- EEG
    def _ensure_eeg(self):
        """Start acquisition for the selected headset, reusing a running one."""
        if (self.eeg is not None and self.eeg_headset == self.headset
                and self.eeg.state in ("connecting", "running")):
            return
        if self.eeg is not None:
            self.eeg.stop()
        self.eeg = EEGController(mode=self.headset.kind, serial=self.headset.serial,
                                 notch_hz=self.args.notch)
        self.eeg_headset = self.headset
        self.eeg.start_async()

    def _eeg_ready(self) -> bool:
        return (self.eeg is not None and self.eeg_headset == self.headset
                and self.eeg.state == "running" and self.eeg.ring.latest(int(2 * FS)) is not None)

    def _start_scan(self):
        if self.scanning or self.args.no_scan:
            self.scanned_once = True
            return
        self.scanning = True

        def scan():
            found, err = list_unicorns()
            self.found_unicorns, self.scan_error = found, err
            self.scanning = False
            self.scanned_once = True
        threading.Thread(target=scan, daemon=True).start()

    # ---------------------------------------------------------------- states
    def set_state(self, name):
        self._close_menu()
        self.state, self.state_t = name, 0.0
        getattr(self, f"enter_{name}")()
        self._update_badge()

    # -- main menu -----------------------------------------------------------
    def enter_menu(self):
        self._hud_visibility()
        self._say(GAME_NAME, "the art of floating  ·  an EEG relaxation game by brAIn lab",
                  f"Headset: {self.headset.label}",
                  "UP / DOWN select   ·   ENTER confirm   ·   ESC quit")
        self.menu = Menu(self.a2dLeftCenter, self.font, [
            ("Start Training", self.on_start),
            ("Check EEG Signal", self.on_check_signal),
            ("Options", lambda: self.set_state("options")),
            ("About", lambda: self.set_state("about")),
        ], pos=(0.62, 0.22), width=0.82, selected=self.menu_selection["menu"])

    def update_menu(self, dt):
        pass

    def on_start(self):
        self.montage_purpose = "calib"
        self._go_connected("montage")

    def on_check_signal(self):
        self.montage_purpose = "check"
        self._go_connected("montage")

    def _go_connected(self, target):
        self._ensure_eeg()
        if self._eeg_ready():
            self.set_state(target)
        else:
            self.connect_next = target
            self.set_state("connect")

    # -- about -----------------------------------------------------------------
    def enter_about(self):
        self._hud_visibility(about=True)
        self._say(f"About {GAME_NAME}", "the art of floating", "",
                  "ENTER or ESC back to the menu")

    def update_about(self, dt):
        pass

    # -- options ---------------------------------------------------------------
    def enter_options(self):
        self._hud_visibility()
        if not self.scanned_once:
            self._start_scan()
        self._build_options_menu()

    def _headset_choices(self):
        choices = [Headset("unicorn", None)]
        choices += [Headset("unicorn", s) for s in self.found_unicorns]
        choices.append(Headset("offline") if self.args.offline_sim else Headset("sim"))
        if self.headset not in choices:  # e.g. --serial for a unit not found
            choices.insert(1, self.headset)
        return choices

    def _build_options_menu(self):
        keep = self.menu.index if self.menu is not None else None
        if self.menu is not None:
            self.menu.destroy()
            self.menu = None
        items = []
        for h in self._headset_choices():
            label = f"•  {h.label}  •" if h == self.headset else h.label
            items.append((label, lambda h=h: self._select_headset(h)))
        items.append(("Scanning..." if self.scanning else "Rescan for Unicorns", self._start_scan))
        items.append(("Back", lambda: self.set_state("menu")))
        self._options_signature = (tuple(self.found_unicorns), self.scanning, self.headset, self.scan_error)
        sel = keep if keep is not None else self.menu_selection["options"]
        self.menu = Menu(self.a2dLeftCenter, self.font, items, pos=(0.62, 0.32), width=0.86,
                         heading="Headset", selected=sel)
        n = len(self.found_unicorns)
        if self.scanning:
            found = "Searching for Unicorns over Bluetooth..."
        elif self.scan_error:
            found = self.scan_error
        elif self.scanned_once and not self.args.no_scan:
            found = (f"{n} Unicorn{'s' if n != 1 else ''} found. Switch the Unicorn on (blinking LED) "
                     "and keep it close. The simulated headset needs no hardware.")
        else:
            found = "Switch the Unicorn on (blinking LED) and keep it close. The simulated headset needs no hardware."
        self._say("Options", "choose the EEG headset", found,
                  "UP / DOWN select   ·   ENTER choose   ·   ESC back")

    def _select_headset(self, h: Headset):
        if h != self.headset:
            self.headset = h
            if self.eeg is not None:
                self.eeg.stop()
                self.eeg, self.eeg_headset = None, None
        self._build_options_menu()

    def update_options(self, dt):
        sig = (tuple(self.found_unicorns), self.scanning, self.headset, self.scan_error)
        if sig != getattr(self, "_options_signature", None):
            self._build_options_menu()

    # -- connecting --------------------------------------------------------------
    def enter_connect(self):
        self._hud_visibility()
        self._ensure_eeg()
        self._say(GAME_NAME, "connecting",
                  f"Connecting to {self.headset.label}...",
                  "Switch the Unicorn on and make sure Bluetooth is enabled.   ·   ESC menu"
                  if not self.headset.simulated else "ESC menu")

    def update_connect(self, dt):
        dots = "." * (1 + int(self.state_t * 2) % 3)
        if self.eeg.state == "connecting":
            self.info.setText(f"Connecting to {self.headset.label}{dots}")
        elif self.eeg.state == "error":
            if "supported IDEs" in (self.eeg.error or ""):
                msg = ("gPype only runs inside VS Code, PyCharm or Spyder (or with the g.Pype Runtime). "
                       "Start the game from one of those.")
            elif self.eeg.error_title:
                msg = self.eeg.error
            else:
                msg = f"Could not start EEG: {self.eeg.error}"
            self._say(GAME_NAME, self.eeg.error_title or "connection problem", msg,
                      "R retry   ·   ESC menu (pick another headset in Options)")
        elif self._eeg_ready():
            self.set_state(self.connect_next)
        else:
            self.info.setText(f"Receiving data{dots}")

    # -- signal montage ------------------------------------------------------------
    def enter_montage(self):
        self._hud_visibility(montage=True)
        self.montage.update(None)
        if self.montage_purpose == "check":
            self._say("EEG Signal", self.headset.label,
                      "Sit still and relax your jaw. Wiggle electrodes that are yellow or red "
                      "through the hair until they turn green.",
                      "ENTER / ESC back to menu")
        else:
            self._say("Calibration", "step 1 of 3  ·  signal check",
                      "Sit comfortably and keep still. Relax your jaw and shoulders. "
                      "Adjust the headset until the electrodes are green, especially at the back of the head.",
                      "ENTER start calibration   ·   ESC menu")

    def update_montage(self, dt):
        self.montage.update(self.eeg.channel_ptp() if self.eeg else None)

    # -- calibration -------------------------------------------------------------
    def enter_cal_focus(self):
        self._hud_visibility(cal=True)
        self.calib = Calibration()
        self._say("Calibration", "step 2 of 3  ·  focus",
                  "Keep your eyes on the monk and solve the sums in your head.", "")
        self._task_problem_t = 0.0
        self._new_problem()

    def _new_problem(self):
        a, b = random.randint(120, 480), random.randint(13, 89)
        self.big.setText(f"{a} − {b}")

    def update_cal_focus(self, dt):
        self._task_problem_t += dt
        if self._task_problem_t > 3.5:
            self._task_problem_t = 0.0
            self._new_problem()
        self.cal_bar.set(self.state_t / CAL_PHASE_S)
        if self.state_t >= CAL_PHASE_S:
            self.set_state("cal_relax")

    def enter_cal_relax(self):
        self._hud_visibility(cal=True, orb=True)
        self._say("Calibration", "step 3 of 3  ·  relax",
                  "Soften your gaze and let your face and shoulders go loose. "
                  "Breathe slowly with the glowing orb. Let thoughts drift by.",
                  "Simulator: hold SPACE now" if self.headset.simulated else "")

    def update_cal_relax(self, dt):
        self.cal_bar.set(self.state_t / CAL_PHASE_S)
        if self.state_t >= CAL_PHASE_S:
            self.set_state("cal_done")

    def enter_cal_done(self):
        self._hud_visibility()
        msg = self.calib.finish()
        self._say("Calibration complete", msg,
                  f"Your calm is read from {channel_names(self.calib.channels)}. The calmer you are, "
                  f"the higher the monk floats: keep him up for {WIN_STREAK_S:.0f} s in a row.",
                  "ENTER begin   ·   C recalibrate   ·   ESC menu")
        effects = "  ".join(f"{UNICORN_CHANNELS[c]} {e:+.2f}" for c, e in self.calib.effects.items())
        print(f"[calibration] focus n={len(self.calib.focus)}  relax n={len(self.calib.relax)}  "
              f"effect size per channel: {effects}")
        print(f"[calibration] using {channel_names(self.calib.channels)}  "
              f"range=[{self.calib.lo:.2f}, {self.calib.hi:.2f}]  ({msg})")

    def update_cal_done(self, dt):
        pass

    # -- session -----------------------------------------------------------------
    def enter_countdown(self):
        self._hud_visibility(calm=True, orb=True, panel=False)
        self._say()
        self.level, self.levitating = 0.0, False
        self.streak = self.best_streak = self.aloft_total = 0.0
        self.win_time = None

    def update_countdown(self, dt):
        left = 4.0 - self.state_t
        self.big.setText(str(int(math.ceil(left - 1))) if left > 1 else "breathe")
        self._update_level(dt)
        if left <= 0:
            self.set_state("play")

    def enter_play(self):
        self._hud_visibility(play=True, calm=True, orb=True, panel=False)
        self._say()
        self.timer_label.setText("remaining")
        self.streak_label.setText(f"aloft  ·  goal {WIN_STREAK_S:.0f} s in a row")

    def update_play(self, dt):
        self._update_level(dt)
        if self.levitating:
            self.streak += dt
            self.aloft_total += dt
        else:
            self.streak = 0.0
        self.best_streak = max(self.best_streak, self.streak)
        remaining = max(0.0, SESSION_S - self.state_t)
        self.timer.setText(f"{int(remaining // 60)}:{int(remaining % 60):02d}")
        self.streak_text.setText(f"{self.streak:4.1f} s")
        self.streak_bar.set(self.streak / WIN_STREAK_S)
        self.best_text.setText(f"best {self.best_streak:.1f} s")
        if self.no_data_t > 1.5:
            self.subtitle.setText("noisy signal - keep still and relax your jaw")
        elif self.state_t < 6:
            self.subtitle.setText("relax to lift the monk")
        else:
            self.subtitle.setText("")
        if self.streak >= WIN_STREAK_S:
            self.win_time = self.state_t
            self.set_state("win")
        elif remaining <= 0:
            self.set_state("end")

    def enter_win(self):
        self._hud_visibility()
        self._say("Enlightenment!",
                  f"The monk floated for {WIN_STREAK_S:.0f} seconds in a row.",
                  f"You reached it after {self.win_time:.0f} s of the session.",
                  "ENTER play again   ·   C recalibrate   ·   ESC menu")

    def update_win(self, dt):
        pass

    def enter_end(self):
        self._hud_visibility()
        self._say("Time's up",
                  f"Longest float: {self.best_streak:.1f} s of {WIN_STREAK_S:.0f} s",
                  f"The monk spent {self.aloft_total:.0f} s in the air during the session. "
                  "Try breathing out more slowly and letting your gaze soften.",
                  "ENTER try again   ·   C recalibrate   ·   ESC menu")

    def update_end(self, dt):
        pass

    # ----------------------------------------------------------- level logic
    def _update_level(self, dt):
        if self.last_index is not None and self.no_data_t < 3.0:
            raw = self.calib.level(self.last_index)
            self.level += (raw - self.level) * (1 - math.exp(-dt / LEVEL_TAU_S))
        else:
            # no clean data for a while: let the monk drift down slowly
            self.level *= math.exp(-dt / 4.0)
        if self.levitating and self.level < LIFT_OFF:
            self.levitating = False
        elif not self.levitating and self.level >= LIFT_ON:
            self.levitating = True
        self.calm_bar.set(self.level)
        self.calm_bar.set_color((1.0, 0.82, 0.4, 0.95) if self.levitating else (0.5, 0.85, 1.0, 0.95))

    def _sample_features(self, dt):
        self.feature_t += dt
        if self.feature_t < FEATURE_PERIOD_S:
            return
        self.feature_t = 0.0
        running = self.eeg is not None and self.eeg.state == "running"
        feats = self.eeg.features(self.calib.channels) if running else None
        self.last_feats = feats
        if feats is not None and self.state_t >= CAL_SETTLE_S:
            # calibration keeps every clean channel's index, to choose channels from
            if self.state == "cal_focus":
                self.calib.focus.append(feats["per_channel"])
            elif self.state == "cal_relax":
                self.calib.relax.append(feats["per_channel"])
        if feats is None or feats["index"] is None:
            self.no_data_t += FEATURE_PERIOD_S
            return
        self.no_data_t = 0.0
        self.last_index = feats["index"]

    # ---------------------------------------------------------------- input
    def on_arrow(self, delta):
        if self.menu is not None:
            self.menu.move(delta)

    def on_continue(self):
        if self.menu is not None:
            self.menu.activate()
        elif self.state == "montage":
            self.set_state("menu" if self.montage_purpose == "check" else "cal_focus")
        elif self.state == "about":
            self.set_state("menu")
        elif self.state in ("cal_done", "win", "end"):
            self.set_state("countdown")

    def on_escape(self):
        if self.state == "menu":
            self.quit()
        else:
            self.set_state("menu")

    def on_recalibrate(self):
        if self.state in ("cal_done", "win", "end", "play", "countdown"):
            self.montage_purpose = "calib"
            self.set_state("montage")

    def on_retry(self):
        if self.state == "connect" and self.eeg is not None and self.eeg.state == "error":
            self.eeg.stop()
            self.eeg = None
            self.set_state("connect")

    def _sim_input(self):
        if self.eeg is None or not self.headset.simulated:
            return
        if self.args.autopilot:
            relax = 1.0 if self.state in ("cal_relax", "countdown", "play") else 0.0
            if self.state == "play" and self.args.autopilot == "lose" and self.state_t % 14 > 4:
                relax = 0.0  # keep losing focus so the streak never reaches the goal
        else:
            relax = 1.0 if self.mouseWatcherNode.isButtonDown(KeyboardButton.space()) else 0.0
        self.eeg.set_sim_relax(relax)

    def _autopilot(self):
        """Developer tour: Options -> Check signal -> Start (for screenshots)."""
        if not self.args.autopilot or self.state_t < 2.5:
            return
        if self.state == "menu":
            self._autopilot_visits += 1
            step = self._autopilot_visits
            if step == 1:
                self.set_state("options")
            elif step == 2:
                self.on_check_signal()
            else:
                self.on_start()
        elif self.state == "options" and not self.scanning:
            self._select_headset(Headset("offline") if self.args.offline_sim else Headset("sim"))
            self.set_state("menu")
        elif self.state == "montage" and self.state_t > 4.0:
            self.on_continue()
        elif self.state == "cal_done":
            self.on_continue()

    def _screenshot(self):
        folder = self.args.screenshots
        if not folder:
            return
        key = self.state
        if key == "montage":
            key = f"montage_{self.montage_purpose}"
        if key == "connect" and self.eeg is not None and self.eeg.state == "error":
            self._err_frames = getattr(self, "_err_frames", 0) + 1
            if self._err_frames < 10:
                return
            key = "connect_error"
        delay = {"menu": 1.5, "options": 2.0, "connect": 0.3, "montage_check": 3.5, "montage_calib": 3.0,
                 "cal_focus": 2.0, "cal_relax": 4.0, "cal_done": 1.5, "countdown": 1.2, "play": 7.0,
                 "win": 3.0, "end": 2.0}.get(key, 1.0)
        if key not in self._shot_states and self.state_t > delay:
            self._shot_states.add(key)
            os.makedirs(folder, exist_ok=True)
            self.win.saveScreenshot(Filename.fromOsSpecific(
                os.path.join(folder, f"{len(self._shot_states):02d}_{key}.png")))
            if key in ("win", "end", "connect_error"):
                self.quit()

    def _update_debug(self):
        # sit below the streak readout while a session is on screen
        self.debug.set_top(-0.38 if self.state == "play" else 0.0)
        if self.eeg is None or self.eeg.state != "running":
            status = "no EEG stream"
        else:
            status = "noisy window"
        self.debug.update(self.last_feats, self.level, self.levitating, self.calib, status)

    # ---------------------------------------------------------------- loop
    def update(self, task):
        dt = min(globalClock.getDt(), 0.1)  # noqa: F821 - Panda3D builtin
        self.t += dt
        self.state_t += dt
        self._sim_input()
        self._sample_features(dt)
        getattr(self, f"update_{self.state}")(dt)
        self._update_debug()
        self._screenshot()
        self._autopilot()

        if self.state == "win":
            self.level = min(1.0, self.level + dt * 0.5)
            self.monk.update(dt, self.t, 1.0, True)
            self.petals.update(dt, self.t, extra_lift=0.25)
        else:
            aloft = self.levitating and self.state in ("countdown", "play")
            lvl = self.level if self.state in ("countdown", "play") else 0.0
            self.monk.update(dt, self.t, lvl, aloft)
            self.petals.update(dt, self.t)

        # breathing guide: 4 s in, 6 s out
        ph = self.t % 10.0
        breath = ph / 4.0 if ph < 4.0 else 1.0 - (ph - 4.0) / 6.0
        breath = 0.5 - 0.5 * math.cos(math.pi * breath)
        self.orb.setScale(0.08 + 0.13 * breath)
        self.orb_text.setText("breathe in" if ph < 4.0 else "breathe out")

        # gentle camera drift that follows the monk upward
        h = self.monk.height
        self.camera.setPos(0.8 * math.sin(self.t * 0.07), -19.0 - 0.5 * h, 4.4 + 0.4 * h)
        self.camera.lookAt(0, 0, 3.3 + 0.55 * h)
        return task.cont

    def quit(self):
        try:
            if self.eeg is not None:
                self.eeg.stop()
        finally:
            self.userExit()


def main():
    game = BukuJutsuGame(ARGS)
    game.run()


if __name__ == "__main__":
    main()
