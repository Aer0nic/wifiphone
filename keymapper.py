#!/usr/bin/python3
"""BlueStacks-style key mapping for the scrcpy window (X11).

Started by phonectl alongside scrcpy: `keymapper.py <scrcpy-pid> <window-title>`.

Presets live in keymaps/<name>.json:
  {"orientation": "portrait"|"landscape", "keys": {"a": [0.12, 0.83], "space": [0.5, 0.9], ...}}
where coordinates are fractions (0..1) of the phone's screen in that orientation.
keymaps/_active.json = {"name": "<preset>", "enabled": true} selects the live preset; this
helper re-reads it whenever it changes, so presets can be switched while scrcpy runs.

While the scrcpy window has keyboard focus, pressing a mapped key (without Ctrl/Alt/Shift)
clicks that spot inside the scrcpy window via XTEST; scrcpy turns the click into a touch on the
phone, so it's as fast as clicking yourself. The mouse pointer jumps back instantly.
F12 in the scrcpy window toggles mapping on/off (so you can type normally).

Optional board grid (crosswords like CodyCross), in the preset:
  "grid": {"x0","y0": centre of top-left cell, "x1","y1": centre of bottom-right cell (fractions),
           "cols", "rows", "advance": "right"|"down"|"none", "backspace": "left"|"up"|"none"}
Arrow keys move a cursor cell-by-cell and tap it. Typing a mapped letter/digit moves the cursor the
way the game does ("advance"), BackSpace moves it back. Clicking a cell with the mouse re-syncs it.
"""
import json
import os
import select
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path

from Xlib import X, XK, display
from Xlib.ext import xinput, xtest

HERE = Path(__file__).resolve().parent
KEYMAPS = HERE / "keymaps"
ACTIVE = KEYMAPS / "_active.json"
LOCKS = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)  # CapsLock / NumLock combinations
TOGGLE_KEY = "F12"
LOG = os.environ.get("KEYMAPPER_LOG")


def log(*a):
    if LOG:
        with open(LOG, "a") as f:
            print(time.strftime("%H:%M:%S"), *a, file=f)


def notify(msg):
    try:
        subprocess.Popen(["notify-send", "-t", "1500", "-i", "input-keyboard", "Key mapping", msg],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def find_window(d, title):
    def walk(w):
        try:
            if w.get_wm_name() == title:
                return w
            for c in w.query_tree().children:
                r = walk(c)
                if r:
                    return r
        except Exception:
            pass
        return None
    return walk(d.screen().root)


def read_json(p, default):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def device_size():
    """Phone's natural (portrait) resolution, cached by phonectl in .state.json."""
    st = read_json(HERE / ".state.json", {})
    w, h = st.get("screen_size", [1080, 2410])
    return min(w, h), max(w, h)


class Mapper:
    def __init__(self, d, win):
        self.d, self.win, self.root = d, win, d.screen().root
        self.grabbed = []          # keycodes currently grabbed
        self.by_code = {}          # keycode -> (nx, ny)
        self.enabled = True
        self.preset = None
        self.orientation = "portrait"
        self.active_mtime = None
        self.last_release = {}     # keycode -> time (to drop auto-repeat)
        self.grid = None           # board grid config (see module doc)
        self.cursor = None         # (col, row) of the highlighted cell, as far as we know
        self.arrow_codes = {}      # keycode -> (dcol, drow)
        self.last_synth = 0.0      # monotonic time of our own last synthetic click
        self.toggle_code = d.keysym_to_keycode(XK.string_to_keysym(TOGGLE_KEY))
        for m in LOCKS:
            win.grab_key(self.toggle_code, m, False, X.GrabModeAsync, X.GrabModeAsync)
        d.flush()

    def ungrab(self):
        for code in self.grabbed:
            for m in LOCKS:
                self.win.ungrab_key(code, m)
        self.grabbed = []
        self.d.flush()

    def reload(self, force=False):
        try:
            mt = ACTIVE.stat().st_mtime
        except OSError:
            mt = None
        if not force and mt == self.active_mtime:
            return
        self.active_mtime = mt
        act = read_json(ACTIVE, {})
        name = act.get("name")
        preset = read_json(KEYMAPS / f"{name}.json", None) if name else None
        self.ungrab()
        self.by_code = {}
        self.keysym_of = {}
        self.preset = name if preset else None
        self.enabled = bool(act.get("enabled", True)) and preset is not None
        if not preset:
            log("no active preset")
            return
        self.orientation = preset.get("orientation", "portrait")
        for key, (nx, ny) in preset.get("keys", {}).items():
            code = self.d.keysym_to_keycode(XK.string_to_keysym(key))
            if code and code != self.toggle_code:
                self.by_code[code] = (nx, ny)
                self.keysym_of[code] = key
        self.grid = preset.get("grid")
        self.arrow_codes = {}
        if self.grid:
            for key, delta in (("Up", (0, -1)), ("Down", (0, 1)), ("Left", (-1, 0)), ("Right", (1, 0))):
                code = self.d.keysym_to_keycode(XK.string_to_keysym(key))
                if code and code not in self.by_code:  # an explicit tap mapping on an arrow wins
                    self.arrow_codes[code] = delta
            self.cursor = self.cursor if self.cursor and self.cell_ok(*self.cursor) else None
        if self.enabled:
            for code in list(self.by_code) + list(self.arrow_codes):
                for m in LOCKS:
                    self.win.grab_key(code, m, False, X.GrabModeAsync, X.GrabModeAsync)
                self.grabbed.append(code)
            self.d.flush()
        log("preset", name, "enabled", self.enabled, "keys", len(self.by_code))

    def toggle(self):
        if not self.preset:
            notify("No preset loaded. Open ⌨ Key mapper in Phone Control and press 'Use this preset'.")
            return
        act = read_json(ACTIVE, {})
        act["enabled"] = not self.enabled
        ACTIVE.write_text(json.dumps(act))
        self.reload(force=True)
        notify(f"'{self.preset}' {'ON' if self.enabled else 'OFF (keys type normally)'}")

    def content_rect(self):
        """Where the phone image sits inside the scrcpy window (it letterboxes)."""
        g = self.win.get_geometry()
        pw, ph = device_size()
        landscape = g.width > g.height
        dw, dh = (ph, pw) if landscape else (pw, ph)
        s = min(g.width / dw, g.height / dh)
        cw, ch = dw * s, dh * s
        return (g.width - cw) / 2, (g.height - ch) / 2, cw, ch, landscape

    # ── board grid ──
    def cell_ok(self, c, r):
        return 0 <= c < self.grid["cols"] and 0 <= r < self.grid["rows"]

    def cell_xy(self, c, r):
        g = self.grid
        fx = c / (g["cols"] - 1) if g["cols"] > 1 else 0
        fy = r / (g["rows"] - 1) if g["rows"] > 1 else 0
        return g["x0"] + fx * (g["x1"] - g["x0"]), g["y0"] + fy * (g["y1"] - g["y0"])

    def nearest_cell(self, nx, ny):
        """Cell under a normalized point, or None if it's outside the board (half a cell of slack)."""
        g = self.grid
        cw = (g["x1"] - g["x0"]) / (g["cols"] - 1) if g["cols"] > 1 else 1
        ch = (g["y1"] - g["y0"]) / (g["rows"] - 1) if g["rows"] > 1 else 1
        c = round((nx - g["x0"]) / cw) if g["cols"] > 1 else 0
        r = round((ny - g["y0"]) / ch) if g["rows"] > 1 else 0
        if not self.cell_ok(c, r):
            return None
        cx, cy = self.cell_xy(c, r)
        if abs(nx - cx) > abs(cw) * 0.5 + 1e-6 or abs(ny - cy) > abs(ch) * 0.5 + 1e-6:
            return None
        return c, r

    def move_cursor(self, dc, dr, tap=True):
        if self.cursor is None:
            self.cursor = (0, 0)
            dc = dr = 0
        c = min(self.grid["cols"] - 1, max(0, self.cursor[0] + dc))
        r = min(self.grid["rows"] - 1, max(0, self.cursor[1] + dr))
        self.cursor = (c, r)
        if tap:
            self.tap(*self.cell_xy(c, r))
        log("cursor", self.cursor)

    def after_key(self, keysym):
        """Mirror the game's own cursor movement after typing / deleting."""
        if not self.grid or self.cursor is None:
            return
        steps = {"right": (1, 0), "down": (0, 1), "left": (-1, 0), "up": (0, -1)}
        if keysym == "BackSpace":
            d = steps.get(self.grid.get("backspace", "left"))
        elif len(keysym) == 1 and keysym.isalnum():
            d = steps.get(self.grid.get("advance", "right"))
        else:
            d = None
        if d:
            self.move_cursor(*d, tap=False)

    def on_click(self):
        """A real mouse click anywhere (XInput2 raw event): if it landed on a board cell, sync the cursor."""
        if time.monotonic() - self.last_synth < 0.3:  # that was our own XTEST click
            return
        p = self.root.query_pointer()
        ox, oy, cw, ch, landscape = self.content_rect()
        t = self.win.translate_coords(self.root, 0, 0)
        nx, ny = (p.root_x + t.x - ox) / cw, (p.root_y + t.y - oy) / ch
        cell = self.nearest_cell(nx, ny) if 0 <= nx <= 1 and 0 <= ny <= 1 else None
        if cell:
            self.cursor = cell
            log("click -> cursor", cell)

    def tap(self, nx, ny):
        ox, oy, cw, ch, landscape = self.content_rect()
        if landscape != (self.orientation == "landscape"):
            notify(f"Preset '{self.preset}' was made in {self.orientation}; rotate the phone to match.")
            return
        t = self.win.translate_coords(self.root, 0, 0)  # window origin in root coords (negated)
        x, y = int(-t.x + ox + nx * cw), int(-t.y + oy + ny * ch)
        p = self.root.query_pointer()
        xtest.fake_input(self.d, X.MotionNotify, x=x, y=y)
        xtest.fake_input(self.d, X.ButtonPress, 1)
        self.d.sync()
        time.sleep(0.025)
        xtest.fake_input(self.d, X.ButtonRelease, 1)
        self.d.sync()
        time.sleep(0.01)
        xtest.fake_input(self.d, X.MotionNotify, x=p.root_x, y=p.root_y)
        self.d.sync()
        self.last_synth = time.monotonic()
        log("tap", nx, ny, "->", x, y)

    def handle(self, e):
        if getattr(e, "evtype", None) == xinput.RawButtonPress and hasattr(e, "data"):  # XI2 GenericEvent
            # python-xlib leaves raw events unparsed: data = deviceid(2) time(4) detail(4) ...
            button = e.data.detail if hasattr(e.data, "detail") else struct.unpack_from("<I", bytes(e.data), 6)[0]
            if button == 1 and self.grid and self.enabled:
                self.on_click()
            return
        if e.type == X.KeyPress:
            if self.last_release.get(e.detail) == e.time:  # X auto-repeat sends release+press with same time
                return
            if e.detail == self.toggle_code:
                self.toggle()
            elif self.enabled and e.detail in self.by_code:
                self.tap(*self.by_code[e.detail])
                self.after_key(self.keysym_of.get(e.detail, ""))
            elif self.enabled and e.detail in self.arrow_codes:
                self.move_cursor(*self.arrow_codes[e.detail])
        elif e.type == X.KeyRelease:
            self.last_release[e.detail] = e.time


def main():
    pid, title = int(sys.argv[1]), sys.argv[2]
    KEYMAPS.mkdir(exist_ok=True)
    d = display.Display()
    win = None
    while alive(pid) and win is None:
        win = find_window(d, title)
        if win is None:
            time.sleep(0.4)
    if win is None:
        return
    win.change_attributes(event_mask=X.StructureNotifyMask)
    m = Mapper(d, win)
    try:  # raw (non-exclusive) mouse button events, to follow clicks on the board
        d.screen().root.xinput_select_events([(xinput.AllMasterDevices, xinput.RawButtonPressMask)])
    except Exception as ex:
        log("xinput unavailable:", ex)
    m.reload(force=True)
    if m.preset and m.enabled:
        notify(f"Using preset '{m.preset}' ({len(m.by_code)} keys). F12 toggles.")
    while alive(pid):
        if not d.pending_events():
            select.select([d.fileno()], [], [], 0.5)
        m.reload()
        while d.pending_events():
            e = d.next_event()
            if e.type == X.DestroyNotify:
                return
            try:
                m.handle(e)
            except Exception as ex:  # never let one odd event kill the mapper
                log("error handling event:", repr(ex))


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    try:
        main()
    except KeyboardInterrupt:
        pass
