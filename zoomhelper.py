#!/usr/bin/python3
"""Ctrl+scroll zoom for the scrcpy window (X11 + Cinnamon).

Started by phonectl alongside scrcpy: `zoomhelper.py <scrcpy-pid> <window-title>`.
It grabs Ctrl+scroll *only on the scrcpy window* (Ctrl+scroll elsewhere keeps working
normally) and drives Cinnamon's built-in live magnifier, which follows the mouse.
Zoom resets when the pointer leaves the window and when scrcpy exits; the user's original
magnifier settings are restored.

Needs python3-xlib and gi (both present in the system /usr/bin/python3).
"""
import os
import select
import signal
import sys
import time

from Xlib import X, display
import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio  # noqa: E402

LOG = os.environ.get("ZOOMHELPER_LOG")


def log(*a):
    if LOG:
        with open(LOG, "a") as f:
            print(time.strftime("%H:%M:%S"), *a, file=f)


STEPS = [1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0]
APPS = Gio.Settings.new("org.cinnamon.desktop.a11y.applications")
MAG = Gio.Settings.new("org.cinnamon.desktop.a11y.magnifier")


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"  # zombie = exited
    except OSError:
        return False


def find_window(d, title):
    def walk(w):
        try:
            name = w.get_wm_name()
            if name == title:
                return w
            for c in w.query_tree().children:
                r = walk(c)
                if r:
                    return r
        except Exception:
            pass
        return None
    return walk(d.screen().root)


def main():
    pid, title = int(sys.argv[1]), sys.argv[2]
    orig = (APPS.get_boolean("screen-magnifier-enabled"), MAG.get_double("mag-factor"),
            MAG.get_string("mouse-tracking"), MAG.get_string("screen-position"), MAG.get_boolean("lens-mode"))
    level = 0

    def apply(i):
        nonlocal level
        level = max(0, min(len(STEPS) - 1, i))
        log("apply level", level, STEPS[level])
        if level == 0:
            APPS.set_boolean("screen-magnifier-enabled", orig[0])
            MAG.set_double("mag-factor", orig[1])
            MAG.set_string("mouse-tracking", orig[2])
            MAG.set_string("screen-position", orig[3])
            MAG.set_boolean("lens-mode", orig[4])
        else:
            MAG.set_string("mouse-tracking", "proportional")
            MAG.set_string("screen-position", "full-screen")
            MAG.set_boolean("lens-mode", False)
            MAG.set_double("mag-factor", STEPS[level])
            APPS.set_boolean("screen-magnifier-enabled", True)
        Gio.Settings.sync()

    d = display.Display()
    win = None
    while alive(pid) and win is None:  # scrcpy's window appears ~1s after launch
        win = find_window(d, title)
        if win is None:
            time.sleep(0.4)
    if win is None:
        return
    log("window", hex(win.id), win.get_wm_name())
    # Grab Ctrl+wheel with every combination of CapsLock / NumLock
    for extra in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
        for btn in (4, 5):
            win.grab_button(btn, X.ControlMask | extra, False, X.ButtonPressMask,
                            X.GrabModeAsync, X.GrabModeAsync, X.NONE, X.NONE)
    win.change_attributes(event_mask=X.LeaveWindowMask | X.StructureNotifyMask)
    d.flush()
    try:
        while alive(pid):
            if not d.pending_events():
                select.select([d.fileno()], [], [], 1.0)
            while d.pending_events():
                e = d.next_event()
                log("event", e.type, getattr(e, "detail", None), getattr(e, "state", None))
                if e.type == X.ButtonPress and e.detail in (4, 5):
                    apply(level + (1 if e.detail == 4 else -1))
                elif e.type == X.LeaveNotify and e.mode == X.NotifyNormal and e.detail != X.NotifyInferior and level:
                    apply(0)
                elif e.type == X.DestroyNotify:
                    return
    finally:
        if level:
            apply(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))  # still restores settings via finally
    try:
        main()
    except KeyboardInterrupt:
        pass
