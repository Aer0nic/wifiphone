# Phone Control: wireless ADB GUI + CLI

## Start
```
./phone            # opens the GUI
./phone --help     # command-line usage
```

## First-time setup (once per phone)
1. Phone: Settings › About phone › tap **Build number** 7× to enable Developer options.
2. Settings › System › Developer options › **Wireless debugging** → ON.
3. In the GUI click **Pair new phone…**, then on the phone tap *Pair device with pairing code*
   and type the 6-digit code. (CLI: `./phone pair 123456`.)

After that, just turn on Wireless debugging and click **Connect**, or run any command, which
connects automatically.

## GUI
- **Left:** 233 commands in categories, with search. Orange ones ask for confirmation first.
- **Right:** what the selected command does, its fields (file pickers, app dropdown), the exact
  adb command it will run, **Run / Stop**, and *Copy command* / *Copy CLI*.
- **▶ Live screen:** real-time video of the phone (scrcpy) that you control with the mouse:
  click = tap, drag = swipe, wheel = scroll, right-click = back, middle-click = home, type to
  enter text, **Ctrl+scroll = zoom** (resets when the mouse leaves the window).
  Don't press the phone's power button while mirroring (the phone sleeps and locks); press
  **Alt+O** in the window instead (phone screen goes dark, mirroring continues; Alt+Shift+O = on).
  Alt+R rotates the phone. Open it from *Display & Screen* to choose orientation
  (follow phone / portrait / landscape), audio (PC only / PC + phone / off), phone screen
  on/off, auto-sleep, size, bitrate and FPS.
- **⌨ Key mapper** (BlueStacks-style): for games that ignore the keyboard. Create a preset, click
  a spot on the phone screenshot, press a key; while ▶ Live screen is open that key taps the spot.
  Presets are saved in `keymaps/` (New / Rename / Delete / Clear keys). *Use this preset* switches it
  on, even while mirroring; **F12** in the mirror window toggles mapping so you can type normally.
  **▦ Board grid…** (crosswords like CodyCross): click the centre of the top-left and bottom-right
  cells, enter columns × rows; then the **arrow keys** move between cells, typing a letter advances
  the cursor like the game does, and clicking a cell with the mouse re-syncs it.
- **Quick bar:** Home, Back, Recents, Wake, Sleep, volume, media, notifications, Screenshot,
  Snapshot view (slow screenshot-based fallback), UI list.
- **Bottom bar:** type any adb command, e.g. `shell ls /sdcard`. Up/Down recall history.

Live mirroring uses scrcpy (installed via Homebrew). If you run `scrcpy` yourself from a terminal, first set
`export ADB=/mnt/63e48db4-1384-4466-b992-cddc6117176e/Android/Sdk/platform-tools/adb` so it uses the same adb version.
