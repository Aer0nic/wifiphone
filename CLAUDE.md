# Phone control (wireless ADB) — guide for Claude

The user's Android phone (Google Pixel 10 Pro, Android 17, serial 58141FDCH002CU) can be
controlled from this PC over Wi-Fi with `/mnt/63e48db4-1384-4466-b992-cddc6117176e/wifiphone/phone`.
Use it **only when the user asks** for something on their phone.

`P=/mnt/63e48db4-1384-4466-b992-cddc6117176e/wifiphone/phone`

## Connecting
- Every command auto-connects: it finds the phone over mDNS (the port changes every time
  Wireless debugging is toggled) and runs `adb connect`. Pairing is already done; no code is needed.
- `$P status` shows connected devices and discovered phones.
- If it says "Phone not found", ask the user to unlock the phone and turn on
  Settings › Developer options › **Wireless debugging** (same Wi-Fi as the PC). It turns off
  after reboots, and sometimes when Wi-Fi changes.
- If pairing is ever lost, the user opens "Pair device with pairing code" and gives you the
  6-digit code; run `$P pair <CODE>` (address auto-discovered; or `$P pair <CODE> IP:PORT`).
- Always use `$P` or the SDK adb (`/mnt/63e48db4-1384-4466-b992-cddc6117176e/Android/Sdk/platform-tools/adb`).
  Do NOT use `/usr/bin/adb`: it's an older version, and two adb versions kill each other's server.

## Everyday commands
| Goal | Command |
|---|---|
| Run any shell command on phone | `$P sh 'dumpsys battery'` |
| Raw adb (device pre-selected) | `$P adb pull /sdcard/Download/x.pdf ~/` · `$P adb install app.apk` |
| See the screen | `$P screenshot [out.png]` → saves to `wifiphone/captures/`; then Read the PNG |
| What's on screen (text + tap coords) | `$P ui` → lines like `(540,1205) TextView text="Wi-Fi" id=title [C]` |
| Tap | `$P tap 540 1200` or `$P tap "Wi-Fi"` (matches visible text/desc/id) |
| Swipe / scroll | `$P swipe 540 1800 540 600 [ms]` · `$P run scroll_down` |
| Type text | `$P text hello world` |
| Keys | `$P key home|back|recents|enter|power|wake|volup|...|KEYCODE_*` |
| Launch app | `$P launch com.android.chrome` |
| Record screen | `$P record 10 [out.mp4]` |
| Live mirror window for the user | `$P run mirror [orientation=landscape] [audio='PC + phone'|off]` (scrcpy 5.0.1 via Homebrew; gets the SDK adb via the `ADB` env var) |

Screen is 1080x2410. Prefer `$P ui` (cheap, text) over screenshots for navigation; use
screenshots when visuals matter. A screenshot takes ~4 s over Wi-Fi.

## Command catalog (233 commands, same as the GUI)
- `$P list [search words]`: list ids by category (⚠ = dangerous)
- `$P show <id>`: description, params, and the exact adb command
- `$P run <id> key=value ...`: e.g. `$P run brightness level=200`, `$P run app_version pkg=com.whatsapp`
- Dangerous commands (uninstall, clear data, reboot, wifi off, delete files, calls...) refuse to run
  non-interactively without `--yes`. **Ask the user before passing `--yes`.**
- Turning Wi-Fi off or enabling airplane mode will cut the wireless ADB connection itself.

## Files
- `phonectl.py`: library + CLI (connection, discovery, catalog execution, UI parsing)
- `commands.py`: the catalog (add new commands here; the GUI and CLI pick them up)
- `phone_gui.py`: Tkinter GUI (`$P` with no args opens it)
- `zoomhelper.py`: Ctrl+scroll zoom for the scrcpy window (X11 grab + Cinnamon magnifier; runs on /usr/bin/python3)
- `keymapper.py` + `keymaps/<name>.json`: BlueStacks-style key→tap presets for the scrcpy window (XTEST clicks;
  `keymaps/_active.json` selects the live preset; F12 toggles; optional `grid` = arrow-key cell cursor). Edited in the GUI's ⌨ Key mapper.
- `.state.json`: last serial/address, screen size, remembered options; `captures/`: screenshots, recordings, pulled APKs

## Privacy
The phone holds the user's personal data (messages, contacts, photos, notifications). Only read
what the task needs, and don't copy phone data anywhere external.
