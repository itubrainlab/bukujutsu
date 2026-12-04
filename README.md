# BukuJutsu 🧘

A relaxation neurofeedback game for the **g.tec Unicorn** headset, built with **Panda3D** and **gPype**. A cartoon fighter sits in lotus pose on a stage. The more relaxed you are, the higher he floats. Keep him in the air for **30 seconds in a row** within the **2-minute** session to reach enlightenment.
The game is intended as a demo showcasing a possible brain-computer interaction paradigm.

## Main menu

| Option | What it does |
|---|---|
| **Start Training** | signal check → calibration (focus, relax) → 2-minute session |
| **Check EEG Signal** | top-down head montage of the 8 Unicorn electrodes, colour-coded by signal quality |
| **Options** | choose the headset: a Unicorn found over Bluetooth (or auto-detect), or the simulated headset |
| **About** | what the game does, how relaxation is detected, and credits |

**Signal quality** is the peak-to-peak amplitude of the filtered signal (2–40 Hz,
mains notch) over the last 2 s: **green ≤ 100 µV**, **yellow ≤ 200 µV**,
**red > 200 µV**. Electrodes follow the standard Unicorn montage: Fz, C3, Cz,
C4, Pz, PO7, Oz, PO8. Red channels are also left out of the relaxation score.

## How it works

```
gp.HybridBlack (Unicorn, 8 ch @ 250 Hz)
   └─> gp.Bandstop 48–52 Hz ─> gp.Bandpass 2–40 Hz ─> RingBufferSink (custom gp.INode)
                                                              │
game (4×/s): Welch PSD over the last 2 s, per channel (all but Fz)  ◄┘
             relax index = log10(alpha 8–12 Hz / beta 13–30 Hz), median over the
             clean channels in use (Pz, PO7, Oz, PO8 until calibration picks its own)
```

* **Calibration**, three steps:
  1. **Signal check**: the head montage. Adjust the headset until the electrodes are green.
  2. **Focus (20 s)**: mental arithmetic problems on screen (beta up, alpha down).
  3. **Relax (20 s)**: slow breathing with the on-screen orb (alpha up).

  **Channel selection**: for each channel (C3, Cz, C4, Pz, PO7, Oz, PO8) the
  game measures how far its relax index moves from focus to relax, in pooled
  standard deviations (effect size). It keeps the channels with an effect of at
  least 0.5 and at least 60 % of the best channel's, plus a spare if only one
  qualifies. Fz is never used: it sits above the eyes, so blinks and forehead
  muscle dominate it. If no channel separates, it stays with the back of the
  head (Pz, PO7, Oz, PO8). Posterior alpha is strongest but also drops whenever
  the eyes are busy; choosing per player lets central channels take over when
  they separate better.

  The medians of the two phases on the chosen channels set the range of the
  calm meter. If they overlap, it falls back to an adaptive range based on the
  spread of all calibration data.
* **Gameplay**: the calm level (0–1) is smoothed with a 1 s time constant. The
  monk lifts off at 0.4 and lands again below 0.3 (hysteresis). The streak timer
  runs only while he is aloft and resets when he lands.
* **Artefacts**: channels that are flat (< 1 µV) or red (> 200 µV
  peak-to-peak) are skipped; a window with no clean channel in use is skipped. After 3 s without clean data the monk
  slowly sinks.

## Running

Open this folder in VS Code; it picks up `venv/bin/python` as the interpreter
(see `.vscode/settings.json`). Choose a configuration in *Run and Debug*:

| Configuration | What it does |
|---|---|
| BukuJutsu | starts on the main menu with the Unicorn (auto-detect) selected |
| BukuJutsu (fullscreen) | same, fullscreen |
| BukuJutsu (simulated headset preselected) | simulated headset through gPype, **hold SPACE to relax** |
| BukuJutsu (offline simulator, no gPype) | simulated headset without gPype |

Or from a terminal:

```bash
venv/bin/python bukujutsu.py
```

Options: `--sim` preselects the simulated headset, `--serial UN-XXXX.XX.XX`
preselects a specific Unicorn, `--notch 60` sets the mains notch for 60 Hz
countries, and `--fullscreen` runs fullscreen.

**Keys:** `↑`/`↓` + `ENTER` in menus (or the mouse) · `SPACE` relax (simulator only) ·
`C` recalibrate · `D` debug overlay (live delta/theta/alpha/beta/gamma power and relax index) ·
`ESC` back to the menu / quit · `R` retry after a connection error.

### Releases (Windows, macOS, Linux)

Ready-made builds are on the GitHub **Releases** page: a zip for macOS 14+
(Apple silicon) and Windows 10/11 (64-bit), and a tar.gz for Linux x86-64.
`.github/workflows/release.yml` builds them with PyInstaller on GitHub's
runners. To publish a new version:

1. set `__version__` in `version.py` (e.g. `0.2.0`) and commit;
2. tag and push: `git tag v0.2.0 && git push origin v0.2.0`.

The workflow builds all three, runs each app's `--self-test` (imports
everything and checks the OpenGL plugin is bundled), and creates the release
with `packaging/RELEASE_NOTES.md` as its description. The tag must match
`version.py`. Running the workflow by hand (Actions tab) builds without
releasing. Locally, `python packaging/build.py` does the same for the current
system and writes the archive to `dist/release/`.

### Mac app

Build a stand-alone `BukuJutsu.app` (Apple silicon, no Python needed to run it):

```bash
packaging/build_mac_app.sh
```

The app lands in `dist/BukuJutsu.app`. Drag it to `/Applications` and start it
like any other app. The same command-line options work for testing, e.g.
`dist/BukuJutsu.app/Contents/MacOS/BukuJutsu --sim`.

* **Bluetooth:** the app declares why it needs Bluetooth, so on first launch
  macOS asks once: click **Allow**. gPype checks for g.tec devices in the
  background even with the simulated headset, so the question can come up
  before you pick a Unicorn.
* **Other Macs:** the build is signed ad hoc, which is enough on the Mac that
  built it. On another Mac, Gatekeeper blocks it the first time: right-click
  the app, choose **Open**, and confirm. To hand it out widely, sign it with a
  Developer ID (`codesign_identity` in `packaging/BukuJutsu.spec`) and
  notarize it.
* **Icon:** `packaging/build_mac_app.sh --icon` re-renders it from the monk model.

### Bluetooth permission (macOS)

Finding and opening a Unicorn uses Bluetooth. When you run the Python script,
macOS only allows that if the app you start it from (e.g. Visual Studio Code or Terminal) has been granted
Bluetooth under **System Settings › Privacy & Security › Bluetooth**. Without
it, macOS kills the process outright. Discovery therefore runs in a child
process, and the game shows a message instead of closing.

### Connecting the Unicorn on Linux

On Linux, g.tec's driver finds the Unicorn with a classic Bluetooth inquiry
and then opens a Bluetooth serial (RFCOMM) connection to it. If the headset is
found but the connection fails (`OPEN_DEVICE_FAILED`), the game retries three
times and then shows what to check:

1. **Pair and trust it once.** Switch the Unicorn on, then in KDE/GNOME
   Bluetooth settings pair it, or in a terminal:

   ```bash
   bluetoothctl
   ```

   then, inside bluetoothctl: `scan on`, wait for `UN-xxxx.xx.xx` and note its
   address, `scan off`, `pair <address>`, `trust <address>`, `quit`. Don't
   `connect` it from the desktop: the game opens the connection itself.
2. **One connection at a time.** The Unicorn accepts a single connection: close
   other programs that use it (Unicorn Suite, another game instance) and switch
   Bluetooth off on other computers it was paired with.
3. **Still failing?** Turn the headset off and on, and restart Bluetooth
   (`sudo systemctl restart bluetooth`). g.tec ships the Unicorn with its own
   Bluetooth dongle; use it if the built-in adapter keeps failing.

## Setup

Everything runs from the local virtual environment in `venv/` (Python 3.13,
gPype 4.2). To recreate it:

```bash
python3.13 -m venv venv
venv/bin/python -m pip install -r requirements.txt
```

The `devices` extra of gPype brings in the Unicorn driver (`gtec-unicorn`); plain
`pip install gpype` leaves it out since gPype 4.0.

## Tuning

Constants at the top of `bukujutsu.py`:

| Constant | Default | Meaning |
|---|---|---|
| `SESSION_S` | 120 | session length |
| `WIN_STREAK_S` | 30 | consecutive seconds aloft to win |
| `CAL_PHASE_S` | 20 | length of each calibration phase |
| `LEVEL_TAU_S` | 1.0 | smoothing of the calm level (higher = steadier, slower) |
| `LIFT_ON` / `LIFT_OFF` | 0.4 / 0.3 | lift-off / landing thresholds |

Quality thresholds (`PTP_GOOD_UV`, `PTP_FAIR_UV`), frequency bands and channel
selection are in `eeg.py`.

## Files

* `bukujutsu.py`: game, main menu, options, scenes/state machine, HUD
* `montage.py`: head montage widget for the signal check
* `eeg.py`: gPype pipeline, Unicorn discovery, simulator, signal quality, alpha/beta feature, calibration
* `world.py`: procedural Tenkaichi Budokai arena (tiled fighting stage with
  start lines, grandstand, kanji banners, demon masks, palm trees, drifting
  petals) and the Tien-style monk
* `geometry.py`: mesh builder with cartoon outlines (inverted hull); no external assets
* `packaging/`: app builds (`build.py` for any OS, `build_mac_app.sh`, PyInstaller spec, icon renderer, bundled Panda3D config, release notes)
* `.github/workflows/release.yml`: builds Windows, macOS and Linux and publishes tagged releases
* `version.py`: the version number

If gPype ever rejects the custom sink node, the Unicorn pipeline automatically
uses gPype's stock `UDPSender` (localhost:56000) instead, and the game receives
the samples over UDP.
