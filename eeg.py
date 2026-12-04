"""EEG acquisition and relaxation (alpha/beta) feature extraction.

Signal chain, built with g.tec's gPype:

    gp.HybridBlack (Unicorn) ────────────────┐
                                             ├─> gp.Bandstop 48-52 Hz ─> gp.Bandpass 2-40 Hz ─> RingBufferSink
    gp.Generator (noise) ─> RelaxModulator ──┘        (--sim: simulated headset, still through gPype)

The game thread pulls the last two seconds out of the ring buffer a few
times per second and computes log10(alpha power / beta power) over the
posterior channels (Pz, PO7, Oz, PO8), where alpha rises as a person relaxes.

Written for gPype 4.x, where the Unicorn Hybrid Black is ``gp.HybridBlack``
(it needs the ``devices`` extra: ``pip install "gpype[devices]"``). On gPype
3.x it falls back to ``gp.BCICore8``.

There is also an "offline" simulator (--offline-sim) that bypasses gPype
entirely and runs the same filters with SciPy, for working on the game
without gPype installed.
"""
from __future__ import annotations

import sys
import threading
import time
import types
from typing import Optional

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi, welch

FS = 250  # Unicorn / BCI Core-8 sampling rate (Hz)
N_CH = 8
UNICORN_CHANNELS = ["Fz", "C3", "Cz", "C4", "Pz", "PO7", "Oz", "PO8"]
POSTERIOR = [4, 5, 6, 7]  # Pz, PO7, Oz, PO8: where alpha is strongest
# Channels calibration may choose from. Fz is left out: it sits right above the
# eyes, so blinks and eye movements (and forehead muscle in beta) dominate it.
CANDIDATES = [1, 2, 3, 4, 5, 6, 7]  # C3, Cz, C4, Pz, PO7, Oz, PO8
# Channel selection: a channel is used if relax and focus differ by at least
# MIN_EFFECT pooled standard deviations, and by at least SELECT_FRACTION of
# the best channel's difference.
MIN_EFFECT = 0.5
SELECT_FRACTION = 0.6
ALPHA_BAND = (8.0, 12.0)
BETA_BAND = (13.0, 30.0)
# All bands shown in the debug overlay (inclusive 1 Hz Welch bins). Delta is
# mostly removed by the 2 Hz high-pass and gamma is cut at 40 Hz, so those two
# are for monitoring (e.g. drift, muscle) rather than interpretation.
BANDS = {
    "delta": (1.0, 3.0),
    "theta": (4.0, 7.0),
    "alpha": ALPHA_BAND,
    "beta": BETA_BAND,
    "gamma": (31.0, 40.0),
}
# Band-pass applied to the raw EEG. 2 Hz removes drift and much of the slow
# blink/movement energy. The upper cutoff sits well above the top of the beta
# band (30 Hz): a cutoff is where the filter already attenuates (-3 dB), so the
# bands we measure must lie inside the passband, not on its edge. With gPype's
# order-2 Butterworth, 40 Hz keeps ~96 % of beta power (30 Hz would keep ~84 %
# and under-weight 25-30 Hz). Mains hum is removed by the separate notch.
BANDPASS_HZ = (2.0, 40.0)
NOTCH_HZ = 50.0  # mains frequency (use 60 in the Americas)
UDP_PORT = 56000  # only used if gPype rejects the custom sink node

# Signal quality: peak-to-peak amplitude of the filtered signal (BANDPASS_HZ)
# over the last QUALITY_WINDOW_S seconds.
QUALITY_WINDOW_S = 2.0
PTP_GOOD_UV = 100.0  # green: <= 100 uV
PTP_FAIR_UV = 200.0  # yellow: <= 200 uV, red above


def quality_level(ptp_uv: float) -> str:
    """'good', 'fair' or 'bad' for a peak-to-peak amplitude in uV."""
    if ptp_uv <= PTP_GOOD_UV:
        return "good"
    if ptp_uv <= PTP_FAIR_UV:
        return "fair"
    return "bad"


# --------------------------------------------------------------------------
# Shared building blocks (no gPype dependency)
# --------------------------------------------------------------------------
class RingBuffer:
    """Thread-safe buffer of the most recent multichannel samples."""

    def __init__(self, seconds: float = 8.0, channels: int = N_CH):
        self._capacity = int(seconds * FS)
        self._lock = threading.Lock()
        self.reset(channels)

    def reset(self, channels: int):
        with self._lock:
            self._buf = np.zeros((self._capacity, channels))
            self._write = 0
            self._filled = 0

    def push(self, frame: np.ndarray):
        with self._lock:
            for row in frame:
                self._buf[self._write] = row
                self._write = (self._write + 1) % self._capacity
            self._filled = min(self._filled + len(frame), self._capacity)

    def latest(self, n: int) -> Optional[np.ndarray]:
        """Last n samples (n x channels), oldest first; None if not enough yet."""
        with self._lock:
            if self._filled < n:
                return None
            idx = np.arange(self._write - n, self._write) % self._capacity
            return self._buf[idx].copy()


class RelaxSignalModel:
    """Turns white noise into EEG-like data whose alpha follows a relax level.

    ``relax_target`` (0..1) is set by the game (SPACE held = relaxing). The
    internal level drifts toward it over a few seconds, the way a real alpha
    rhythm builds up and fades.
    """

    def __init__(self, channels: int = N_CH):
        self.relax_target = 0.0
        self._relax = 0.0
        self._rng = np.random.default_rng()
        self._pink = np.zeros(channels)
        self._phase_a = self._rng.uniform(0, 2 * np.pi, channels)
        self._phase_b = self._rng.uniform(0, 2 * np.pi, channels)
        self._alpha_w = np.array([1.0 if c in POSTERIOR else 0.5 for c in range(channels)])

    def process(self, noise: np.ndarray) -> np.ndarray:
        out = np.empty(noise.shape, dtype=float)
        dt = 1.0 / FS
        ch = noise.shape[1]
        for i in range(noise.shape[0]):
            self._relax += (self.relax_target - self._relax) * dt / 2.5
            r = self._relax
            self._pink = 0.985 * self._pink + noise[i] * 0.5  # 1/f-ish background
            self._phase_a += 2 * np.pi * (10.0 + 0.3 * self._rng.standard_normal(ch)) * dt
            self._phase_b += 2 * np.pi * (20.0 + 1.0 * self._rng.standard_normal(ch)) * dt
            out[i] = (self._pink + noise[i]
                      + (3.0 + 17.0 * r) * self._alpha_w * np.sin(self._phase_a)
                      + (6.0 - 3.5 * r) * np.sin(self._phase_b))
        return out


# --------------------------------------------------------------------------
# gPype (imported lazily so --offline-sim works without it)
# --------------------------------------------------------------------------
_gp = None


def import_gpype():
    """Import gpype, tolerating a missing native liblsl library.

    gpype imports pylsl for its LSLSender node, and pylsl raises at import
    time if liblsl is not installed. This game never streams to LSL, so a
    placeholder module is enough for gpype to load.
    """
    global _gp
    if _gp is not None:
        return _gp
    try:
        import gpype as gp
    except RuntimeError as err:
        if "LSL" not in str(err):
            raise
        for name in [m for m in sys.modules if m.split(".")[0] in ("pylsl", "gpype")]:
            del sys.modules[name]
        stub = types.ModuleType("pylsl")

        class _Unavailable:
            def __init__(self, *a, **k):
                raise RuntimeError("liblsl is not installed; LSL output is unavailable.")

        stub.StreamInfo = stub.StreamOutlet = _Unavailable
        stub.cf_double64 = 6
        sys.modules["pylsl"] = stub
        import gpype as gp
        print("[eeg] liblsl not found - gPype loaded without LSL support (not needed here).")
    _gp = gp
    return gp


def _build_gpype_nodes():
    """Define the custom gPype nodes (needs gpype imported first)."""
    gp = import_gpype()
    port_in = gp.Constants.Defaults.PORT_IN
    port_out = gp.Constants.Defaults.PORT_OUT

    class RingBufferSink(gp.INode):
        """gPype sink that hands filtered samples over to the game."""

        def __init__(self, ring: RingBuffer = None, **kwargs):
            super().__init__(**kwargs)
            self.ring = ring

        def setup(self, data, port_context_in):
            self.ring.reset(port_context_in[port_in][gp.Constants.Keys.CHANNEL_COUNT])
            return super().setup(data, port_context_in)

        def step(self, data):
            self.ring.push(data[port_in])
            return None

    class RelaxModulator(gp.IONode):
        """Simulator stage: shapes gp.Generator noise into relax-dependent EEG."""

        def __init__(self, model: RelaxSignalModel = None, **kwargs):
            super().__init__(**kwargs)
            self.model = model

        def step(self, data):
            return {port_out: self.model.process(data[port_in])}

    return RingBufferSink, RelaxModulator


class _UDPReceiver:
    """Receives float64 frames sent by gp.UDPSender into the ring buffer."""

    def __init__(self, ring: RingBuffer, port: int):
        import socket
        self.ring = ring
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", port))
        self.sock.settimeout(0.5)
        self._running = False

    def start(self):
        self._running = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._running = False
        self.sock.close()

    def _run(self):
        while self._running:
            try:
                data = self.sock.recv(65536)
            except OSError:
                continue
            frame = np.frombuffer(data, dtype=np.float64)
            if frame.size and frame.size % N_CH == 0:
                self.ring.push(frame.reshape(-1, N_CH))


FROZEN = bool(getattr(sys, "frozen", False))   # running inside the packaged BukuJutsu.app

BLUETOOTH_BLOCKED = (
    "macOS blocked Bluetooth. Allow it for BukuJutsu in System Settings > Privacy & Security > "
    "Bluetooth, then restart BukuJutsu." if FROZEN else
    "macOS blocked Bluetooth. Allow it for the app you start the game from (e.g. VS Code) in "
    "System Settings > Privacy & Security > Bluetooth, then restart that app.")

DISCOVERY_FLAG = "--discover-unicorns"

# Opening a Unicorn that discovery has found can still fail: on Linux the
# driver connects over a Bluetooth serial (RFCOMM) socket, which fails if the
# headset is not paired, is connected to another computer, or the adapter is
# still busy with an inquiry. Transient failures are retried a few times.
OPEN_ATTEMPTS = 3
OPEN_RETRY_DELAY_S = 2.0
_RETRYABLE = ("OPEN_DEVICE_FAILED", "CONNECTION_PROBLEM")


class OpenFailed(RuntimeError):
    """A Unicorn was found but could not be connected to; ``title`` and
    ``detail`` are written for the player."""

    def __init__(self, serial: Optional[str]):
        name = f"Unicorn {serial}" if serial else "the Unicorn"
        self.title = f"Found {name} but could not connect"
        if sys.platform.startswith("linux"):
            self.detail = ("Pair it in System Settings > Bluetooth (or bluetoothctl: pair, trust) "
                           "and make sure no other computer or app is connected to it.")
        else:
            self.detail = ("Make sure it is paired with this computer and not connected to "
                           "another one.")
        super().__init__(f"{self.title}. {self.detail}")


def discovery_main():
    """Child-process entry point: print the Unicorns gPype can see, then exit."""
    import json
    gp = import_gpype()
    print("UNICORNS=" + json.dumps(sorted(gp.HybridBlack.get_available_devices())), flush=True)


def list_unicorns(timeout_s: float = 45.0):
    """Serial numbers of the Unicorn Hybrid Blacks the host can open.

    Returns ``(serials, error)``; ``error`` is None on success.

    Uses gPype's own discovery (``gp.HybridBlack.get_available_devices``),
    which scans Bluetooth for several seconds. It runs in a child process:
    when the launching app has no Bluetooth permission, macOS kills the
    process that touches Bluetooth outright (SIGABRT), and that must not
    be the game.
    """
    import json
    import os
    import signal
    import subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        # a frozen app has no interpreter to pass "-c" to: it re-runs itself with a flag
        cmd = ([sys.executable, DISCOVERY_FLAG] if FROZEN
               else [sys.executable, "-c", _DISCOVERY_CODE.format(here=here)])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return [], "Bluetooth discovery timed out."
    if proc.returncode == -signal.SIGABRT:
        return [], BLUETOOTH_BLOCKED
    for line in proc.stdout.splitlines():
        if line.startswith("UNICORNS="):
            return json.loads(line[len("UNICORNS="):]), None
    err = (proc.stderr.strip().splitlines() or ["unknown error"])[-1]
    return [], f"Unicorn discovery failed: {err}"


# --------------------------------------------------------------------------
# Offline simulator (pure NumPy/SciPy, mirrors the gPype chain)
# --------------------------------------------------------------------------
class _OfflineSimulator:
    def __init__(self, ring: RingBuffer, model: RelaxSignalModel, notch_hz: float):
        self.ring, self.model = ring, model
        self._sos = np.vstack([
            butter(4, [notch_hz - 2, notch_hz + 2], btype="bandstop", fs=FS, output="sos"),
            butter(4, list(BANDPASS_HZ), btype="bandpass", fs=FS, output="sos"),
        ])
        self._zi = np.zeros((self._sos.shape[0], 2, N_CH))
        self._running = False
        self._rng = np.random.default_rng()

    def start(self):
        self._running = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._running = False

    def _run(self):
        block = 10  # samples per block (40 ms)
        t_next = time.monotonic()
        while self._running:
            x = self.model.process(self._rng.standard_normal((block, N_CH)) * 4.0)
            y, self._zi = sosfilt(self._sos, x, axis=0, zi=self._zi)
            self.ring.push(y)
            t_next += block / FS
            time.sleep(max(0.0, t_next - time.monotonic()))


# --------------------------------------------------------------------------
# Controller used by the game
# --------------------------------------------------------------------------
class EEGController:
    """Owns the acquisition backend and computes features for the game.

    mode: "unicorn" (gPype + Unicorn headset), "sim" (gPype + simulated
    headset) or "offline" (simulated headset, no gPype).
    """

    WINDOW_S = 2.0

    def __init__(self, mode: str = "unicorn", serial: Optional[str] = None,
                 notch_hz: float = NOTCH_HZ):
        assert mode in ("unicorn", "sim", "offline")
        self.mode = mode
        self.serial = serial
        self.notch_hz = notch_hz
        self.ring = RingBuffer()
        self.model = RelaxSignalModel() if mode != "unicorn" else None
        self._backend = None
        self._udp = None
        self.state = "idle"  # idle | connecting | running | error
        self.error: Optional[str] = None
        self.error_title: Optional[str] = None  # short headline for errors written for the player

    @property
    def simulated(self) -> bool:
        return self.mode != "unicorn"

    # -- lifecycle ---------------------------------------------------------
    def start_async(self):
        """Start acquisition in a background thread.

        Scanning for the Unicorn over Bluetooth can take several seconds;
        this keeps the game window responsive meanwhile.
        """
        if self.state in ("connecting", "running"):
            return
        self.state, self.error, self.error_title = "connecting", None, None
        threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        try:
            if self.mode == "offline":
                self._backend = _OfflineSimulator(self.ring, self.model, self.notch_hz)
                self._backend.start()
            else:
                self._start_gpype_with_retries()
            self.state = "running"
        except Exception as exc:  # noqa: BLE001 - shown to the user in-game
            # our own RuntimeErrors are already written for the player
            self.error = str(exc) if type(exc) is RuntimeError else f"{type(exc).__name__}: {exc}"
            if isinstance(exc, OpenFailed):
                self.error_title, self.error = exc.title, exc.detail
            self.state = "error"
            self._stop_backend()

    def _start_gpype_with_retries(self):
        for attempt in range(1, OPEN_ATTEMPTS + 1):
            try:
                self._start_gpype(check=attempt == 1)
                return
            except Exception as exc:  # noqa: BLE001
                if self.mode != "unicorn" or not any(code in str(exc) for code in _RETRYABLE):
                    raise
                print(f"[eeg] opening the Unicorn failed (attempt {attempt}/{OPEN_ATTEMPTS}): {exc}")
                self._stop_backend()
                if attempt == OPEN_ATTEMPTS:
                    raise OpenFailed(self.serial) from exc
                time.sleep(OPEN_RETRY_DELAY_S)

    def _check_unicorn_reachable(self):
        """Fail with a readable message instead of letting macOS kill us.

        Opening the Unicorn touches Bluetooth in this process; without
        permission macOS aborts it, so probe in a child process first.
        """
        serials, err = list_unicorns()
        if err:
            raise RuntimeError(err)
        if not serials:
            raise RuntimeError("No Unicorn found. Switch it on (blinking LED), keep it close "
                               "and make sure Bluetooth is enabled.")
        if self.serial is None and len(serials) > 1:
            raise RuntimeError(f"Several Unicorns found ({', '.join(serials)}). "
                               "Pick one in Options.")
        if self.serial is not None and self.serial not in serials:
            raise RuntimeError(f"Unicorn {self.serial} was not found. Is it switched on?")

    def _start_gpype(self, check: bool = True):
        gp = import_gpype()
        if check and self.mode == "unicorn" and hasattr(gp, "HybridBlack"):
            self._check_unicorn_reachable()
        RingBufferSink, RelaxModulator = _build_gpype_nodes()
        p = gp.Pipeline()
        self._backend = p
        if self.mode == "sim":
            noise = gp.Generator(sampling_rate=FS, channel_count=N_CH, noise_amplitude=4.0)
            src = RelaxModulator(model=self.model)
            p.connect(noise, src)
        elif hasattr(gp, "HybridBlack"):  # gPype 4.x
            src = gp.HybridBlack(serial=self.serial, channel_selection=list(range(N_CH)))
        else:  # gPype 3.x
            src = gp.BCICore8(serial=self.serial, channel_count=N_CH)
        notch = gp.Bandstop(f_lo=self.notch_hz - 2, f_hi=self.notch_hz + 2)
        band = gp.Bandpass(f_lo=BANDPASS_HZ[0], f_hi=BANDPASS_HZ[1])
        try:
            sink = RingBufferSink(ring=self.ring)
        except Exception as exc:  # noqa: BLE001
            if "altered" not in str(exc):
                raise
            # gPype refused the custom sink: fall back to its stock UDPSender
            # and receive the filtered samples over localhost instead.
            print(f"[eeg] custom sink rejected ({exc}); streaming via gp.UDPSender")
            self._udp = _UDPReceiver(self.ring, UDP_PORT)
            self._udp.start()
            sink = gp.UDPSender(ip="127.0.0.1", port=UDP_PORT)
        p.connect(src, notch)
        p.connect(notch, band)
        p.connect(band, sink)
        p.start()

    def _stop_backend(self):
        if getattr(self, "_udp", None) is not None:
            self._udp.stop()
            self._udp = None
        if self._backend is not None:
            try:
                self._backend.stop()
            except Exception as exc:  # noqa: BLE001
                print(f"[eeg] error while stopping: {exc}")
        self._backend = None

    def stop(self):
        self._stop_backend()
        self.state = "idle"

    def set_sim_relax(self, value: float):
        if self.model is not None:
            self.model.relax_target = float(np.clip(value, 0.0, 1.0))

    # -- features ----------------------------------------------------------
    def _window(self) -> Optional[np.ndarray]:
        return self.ring.latest(int(self.WINDOW_S * FS))

    def channel_ptp(self) -> Optional[np.ndarray]:
        """Per-channel peak-to-peak amplitude (uV) of the filtered signal."""
        x = self.ring.latest(int(QUALITY_WINDOW_S * FS))
        return None if x is None else np.ptp(x, axis=0)

    def relax_index(self, channels=None) -> Optional[float]:
        """Median log10(alpha/beta) over the clean channels in use, or None."""
        feats = self.features(channels)
        return None if feats is None else feats["index"]

    def features(self, channels=None) -> Optional[dict]:
        """Relax index and band powers, or None if no candidate channel is clean.

        ``channels`` are the channels the index uses (default: POSTERIOR; after
        calibration, the ones it chose). Every clean candidate channel also gets
        its own index, which calibration uses to choose.

        Channels that are flat (<1 uV peak-to-peak) or that the signal check
        would show red (>200 uV, e.g. blinks, jaw clenches, cable movement)
        are skipped.

        Returns {"index": float or None (no clean channel in use),
        "per_channel": {channel: index}, "bands": {name: uV^2},
        "rel": {name: 0..1}, "used": [channels], "wanted": [channels]}.
        Band powers are the median over the clean channels in use; "rel" is
        each band's share of the five.
        """
        x = self._window()
        if x is None:
            return None
        wanted = list(POSTERIOR if channels is None else channels)
        chans = [c for c in CANDIDATES if c < x.shape[1]]
        ptp = np.ptp(x[:, chans], axis=0)
        good = [c for c, v in zip(chans, ptp) if 1.0 < v <= PTP_FAIR_UV]
        if not good:
            return None
        f, pxx = welch(x[:, good], fs=FS, nperseg=FS, axis=0)
        df = f[1] - f[0]
        power = {name: pxx[(f >= lo) & (f <= hi)].sum(axis=0) * df  # uV^2 per channel
                 for name, (lo, hi) in BANDS.items()}
        index = np.log10((power["alpha"] + 1e-12) / (power["beta"] + 1e-12))
        per_channel = {c: float(v) for c, v in zip(good, index)}
        use = [i for i, c in enumerate(good) if c in wanted]
        feats = {"per_channel": per_channel, "used": [good[i] for i in use], "wanted": wanted,
                 "index": None, "bands": None, "rel": None}
        if use:
            total = sum(power.values()) + 1e-12
            feats["index"] = float(np.median(index[use]))
            feats["bands"] = {k: float(np.median(v[use])) for k, v in power.items()}
            feats["rel"] = {k: float(np.median((v / total)[use])) for k, v in power.items()}
        return feats


def channel_names(channels) -> str:
    return ", ".join(UNICORN_CHANNELS[c] for c in channels)


class Calibration:
    """Chooses the channels to use and maps their relax index onto 0..1.

    ``focus`` and ``relax`` collect one {channel: index} sample per feature
    update during the two calibration phases.
    """

    MIN_SAMPLES = 8  # per phase, for a channel to be considered

    def __init__(self):
        self.focus: list = []
        self.relax: list = []
        self.channels = list(POSTERIOR)
        self.effects: dict = {}
        self.lo = -0.5
        self.hi = 0.5

    def _effect(self, ch):
        """Relax-minus-focus difference of the channel's index, in pooled SDs."""
        f = np.array([s[ch] for s in self.focus if ch in s])
        r = np.array([s[ch] for s in self.relax if ch in s])
        if len(f) < self.MIN_SAMPLES or len(r) < self.MIN_SAMPLES:
            return None
        sd = float(np.sqrt((f.var() + r.var()) / 2)) or 1e-6
        return (float(np.median(r)) - float(np.median(f))) / sd

    def _choose_channels(self):
        effects = {c: e for c in CANDIDATES if (e := self._effect(c)) is not None}
        self.effects = effects
        ranked = sorted(effects, key=effects.get, reverse=True)
        if not ranked or effects[ranked[0]] < MIN_EFFECT:
            return list(POSTERIOR), False
        best = effects[ranked[0]]
        chosen = [c for c in ranked if effects[c] >= max(MIN_EFFECT, SELECT_FRACTION * best)]
        if len(chosen) == 1 and len(ranked) > 1 and effects[ranked[1]] > 0:
            chosen.append(ranked[1])  # a spare, so one bad electrode does not stop the game
        return sorted(chosen), True

    def _series(self, samples):
        out = [np.median([s[c] for c in self.channels if c in s]) for s in samples
               if any(c in s for c in self.channels)]
        return np.array(out, dtype=float)

    def finish(self) -> str:
        self.channels, separated = self._choose_channels()
        f, r = self._series(self.focus), self._series(self.relax)
        if not len(f):
            f = np.array([-0.5])
        if not len(r):
            r = np.array([0.5])
        lo, hi = float(np.median(f)), float(np.median(r))
        pooled = float(np.std(np.concatenate([f, r]))) or 0.2
        if separated and hi - lo >= 0.5 * pooled:
            # Clear separation: focus maps to 0 and full levitation needs a
            # little more than the calibration relax level.
            self.lo, self.hi = lo, lo + (hi - lo) * 1.1
            return "Great - your relaxed state is clearly visible in your EEG."
        # Weak separation: use the spread of all calibration data, so that
        # relaxing beyond your session average still lifts the monk.
        mid = float(np.median(np.concatenate([f, r])))
        self.lo, self.hi = mid - 0.5 * pooled, mid + 1.0 * pooled
        return "Focus and relax looked similar - using an adaptive range."

    def level(self, index: float) -> float:
        return float(np.clip((index - self.lo) / max(self.hi - self.lo, 1e-6), 0.0, 1.0))
