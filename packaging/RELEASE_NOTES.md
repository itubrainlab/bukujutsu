Buku-Jutsu is a relaxation neurofeedback game for the g.tec Unicorn EEG headset: the calmer you are, the higher the monk floats. Keep him in the air for 30 seconds in a row within the two-minute session to win.

No headset? Pick **Simulated headset** in Options and hold SPACE to relax.

## Downloads

| System | File |
|---|---|
| macOS 14+ (Apple silicon) | `Buku-Jutsu-*-macos-arm64.zip` |
| Windows 10/11 (64-bit) | `Buku-Jutsu-*-windows-x64.zip` |
| Linux x86-64 (glibc 2.35+, e.g. Ubuntu 22.04+) | `Buku-Jutsu-*-linux-x64.tar.gz` |

## Installing

**macOS.** Unzip and move `Buku-Jutsu.app` to Applications. The app is not notarized, so the first time, right-click it and choose **Open** (or run `xattr -dr com.apple.quarantine /Applications/Buku-Jutsu.app`). Allow Bluetooth when macOS asks: the Unicorn connects over Bluetooth.

**Windows.** Unzip anywhere and run `Buku-Jutsu\Buku-Jutsu.exe`. SmartScreen may warn about an unrecognized app: choose **More info → Run anyway**.

**Linux.** `tar xzf Buku-Jutsu-*-linux-x64.tar.gz` and run `Buku-Jutsu/Buku-Jutsu`. It needs OpenGL and X11 (or XWayland), and BlueZ for the headset.

## In this version

- Signal check, 40-second calibration (focus and relax) and a two-minute levitation session
- Relaxation index: log10(alpha 8–12 Hz / beta 13–30 Hz), 2–40 Hz band-pass with mains notch
- Calibration chooses each player's channels: the ones where focus and relax differ most (Fz is never used)
- Debug overlay (press **D**): live delta, theta, alpha, beta and gamma power, relax index and calm level
- About page explaining how relaxation is detected
- App icon updated to resemble the redesigned main character (bald, third eye, bare chest, green gi with a red sash)
