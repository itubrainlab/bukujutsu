BukuJutsu is a relaxation neurofeedback game for the g.tec Unicorn EEG headset: the calmer you are, the higher the monk floats. Keep him in the air for 30 seconds in a row within the two-minute session to win.

No headset? Pick **Simulated headset** in Options and hold SPACE to relax.

## Downloads

| System | File |
|---|---|
| macOS 14+ (Apple silicon) | `BukuJutsu-*-macos-arm64.zip` |
| Windows 10/11 (64-bit) | `BukuJutsu-*-windows-x64.zip` |
| Linux x86-64 (glibc 2.35+, e.g. Ubuntu 22.04+) | `BukuJutsu-*-linux-x64.tar.gz` |

## Installing

**macOS.** Unzip and move `BukuJutsu.app` to Applications. The app is not notarized, so the first time, right-click it and choose **Open** (or run `xattr -dr com.apple.quarantine /Applications/BukuJutsu.app`). Allow Bluetooth when macOS asks: the Unicorn connects over Bluetooth.

**Windows.** Unzip anywhere and run `BukuJutsu\BukuJutsu.exe`. SmartScreen may warn about an unrecognized app: choose **More info → Run anyway**.

**Linux.** `tar xzf BukuJutsu-*-linux-x64.tar.gz` and run `BukuJutsu/BukuJutsu`. It needs OpenGL and X11 (or XWayland), and BlueZ for the headset. Pair and trust the Unicorn once in the Bluetooth settings (or with `bluetoothctl`: `pair` and `trust` its address) before the first session; if the game says it found the Unicorn but could not connect, see "Connecting the Unicorn on Linux" in the README.

## In this version

- Signal check, 40-second calibration (focus and relax) and a two-minute levitation session
- Relaxation index: log10(alpha 8–12 Hz / beta 13–30 Hz), 2–40 Hz band-pass with mains notch
- Calibration chooses each player's channels: the ones where focus and relax differ most (Fz is never used)
- Debug overlay (press **D**): live delta, theta, alpha, beta and gamma power, relax index and calm level
- About page explaining how relaxation is detected
- App icon updated to resemble the redesigned main character (bald, third eye, bare chest, green gi with a red sash)
- Renamed the app to **BukuJutsu** (from Buku-Jutsu); all references and packaged filenames updated
