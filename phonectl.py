#!/usr/bin/env python3
"""phonectl - wireless ADB control for an Android phone.

Library (used by the GUI) and command-line tool (used by humans and Claude).
Run `./phone --help` for the CLI. Running `./phone` with no arguments opens the GUI.

Connection model:
  * Pairing (once per phone/computer): `phone pair CODE [HOST:PORT]`
    - the code + pairing port come from Settings > Developer options >
      Wireless debugging > "Pair device with pairing code".
  * Connecting (every time): automatic. The phone advertises itself over mDNS
    (_adb-tls-connect._tcp) whenever Wireless debugging is on; we discover the
    current IP:port (the port changes each time) and `adb connect` to it.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import commands as catalog  # noqa: E402

STATE_FILE = HERE / ".state.json"
CAPTURES = HERE / "captures"
IP_SERIAL = re.compile(r"^\d+\.\d+\.\d+\.\d+:\d+$")
NOSERIAL_ADB = {"devices", "connect", "disconnect", "pair", "mdns", "version", "kill-server", "start-server", "help"}


class AdbError(Exception):
    pass


# ───────────────────────── adb binary & low-level runner ─────────────────────────

def adb_path():
    """Prefer the newest platform-tools (SDK) over the distro adb (older, and two
    versions fighting over the adb server causes random disconnects)."""
    cands = [os.environ.get("PHONECTL_ADB"),
             str(HERE.parent / "Android/Sdk/platform-tools/adb"),
             os.path.expanduser("~/Android/Sdk/platform-tools/adb"),
             shutil.which("adb")]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    raise AdbError("adb not found. Install platform-tools (sudo apt install adb) or set PHONECTL_ADB.")


def adb_raw(args, timeout=60, binary=False, serial=None):
    full = [adb_path()] + (["-s", serial] if serial else []) + list(args)
    try:
        p = subprocess.run(full, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise AdbError(f"timed out after {timeout}s: adb {' '.join(args)}")
    if binary:
        return p
    p.stdout = p.stdout.decode("utf-8", "replace")
    p.stderr = p.stderr.decode("utf-8", "replace")
    return p


def stream(full_args, emit, stop=None):
    """Run a command, sending output to emit(text) line by line. stop is a
    threading.Event; when set the process is killed. Returns exit code."""
    proc = subprocess.Popen(full_args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    if stop is not None:
        def watch():
            while proc.poll() is None:
                if stop.wait(0.2):
                    proc.kill()
                    return
        threading.Thread(target=watch, daemon=True).start()
    for raw in iter(proc.stdout.readline, b""):
        emit(raw.decode("utf-8", "replace"))
    proc.wait()
    if stop is not None and stop.is_set():
        emit("\n[stopped]\n")
    return proc.returncode


# ───────────────────────── state ─────────────────────────

def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def saved_values(cmd_id):
    """Last options the user ran a catalog command with (remembered by the GUI)."""
    return load_state().get("last_values", {}).get(cmd_id, {})


def remember_values(cmd, values):
    keep = {p.name: values[p.name] for p in cmd.params
            if p.name in values and p.kind != "file_save"}  # don't reuse output paths (would overwrite)
    if keep:
        lv = load_state().get("last_values", {})
        lv[cmd.id] = keep
        save_state(last_values=lv)


def save_state(**kw):
    s = load_state()
    s.update(kw)
    STATE_FILE.write_text(json.dumps(s, indent=2))


# ───────────────────────── discovery & connection ─────────────────────────

def devices():
    """List of dicts: serial, state, model."""
    out = adb_raw(["devices", "-l"]).stdout
    res = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        res.append({"serial": parts[0], "state": parts[1], "model": info.get("model", ""), "device": info.get("device", "")})
    return res


def mdns_services(avahi_fallback=True):
    """Discovered wireless-debugging services: dicts name, kind ('connect'|'pairing'), addr."""
    found = {}
    try:
        out = adb_raw(["mdns", "services"], timeout=10).stdout
        for line in out.splitlines():
            m = re.match(r"^(\S+)\s+_adb-tls-(connect|pairing)\._tcp\.?\s+(\S+:\d+)", line.strip())
            if m:
                found[(m.group(2), m.group(3))] = {"name": m.group(1), "kind": m.group(2), "addr": m.group(3)}
    except AdbError:
        pass
    if not found and avahi_fallback and shutil.which("avahi-browse"):
        for kind in ("connect", "pairing"):
            try:
                out = subprocess.run(["avahi-browse", "-rpt", f"_adb-tls-{kind}._tcp"], capture_output=True, text=True, timeout=6).stdout
            except subprocess.TimeoutExpired:
                continue
            for line in out.splitlines():
                f = line.split(";")
                if f[0] == "=" and len(f) > 8 and f[2] == "IPv4":
                    found[(kind, f"{f[7]}:{f[8]}")] = {"name": f[3], "kind": kind, "addr": f"{f[7]}:{f[8]}"}
    return list(found.values())


def _pick(online):
    if not online:
        return None
    pref = load_state().get("serial")
    for d in online:
        if d["serial"] == pref:
            return d["serial"]
    for d in online:  # prefer readable ip:port serial over the mdns-name duplicate
        if IP_SERIAL.match(d["serial"]):
            return d["serial"]
    return online[0]["serial"]


def connect(addr):
    out = adb_raw(["connect", addr], timeout=20)
    text = (out.stdout + out.stderr).strip()
    return ("connected to" in text and "failed" not in text.lower()), text


def ensure_connected(log=lambda m: None):
    """Return the serial of a connected phone, auto-connecting over Wi-Fi if needed."""
    devs = devices()
    online = [d for d in devs if d["state"] == "device"]
    if online:
        s = _pick(online)
        if IP_SERIAL.match(s) and load_state().get("last_addr") != s:
            save_state(last_addr=s)
        return s
    for d in devs:  # stale wireless entries confuse adb
        if d["state"] == "offline" and ":" in d["serial"]:
            adb_raw(["disconnect", d["serial"]])
    log("No device connected - searching the network (mDNS)...")
    tried = []
    for svc in [s for s in mdns_services() if s["kind"] == "connect"]:
        tried.append(svc["addr"])
        ok, msg = connect(svc["addr"])
        log(msg)
        if ok:
            save_state(last_addr=svc["addr"], serial=svc["addr"])
            time.sleep(0.5)
            online = [d for d in devices() if d["state"] == "device"]
            if online:
                return _pick(online)
    last = load_state().get("last_addr")
    if last and last not in tried:
        ok, msg = connect(last)
        log(msg)
        if ok:
            online = [d for d in devices() if d["state"] == "device"]
            if online:
                return _pick(online)
    raise AdbError(
        "Phone not found. Check that:\n"
        "  1. Phone and PC are on the same Wi-Fi network\n"
        "  2. Settings > Developer options > Wireless debugging is ON (phone unlocked)\n"
        "  3. This PC has been paired before (otherwise: phone pair <CODE>, with the\n"
        "     'Pair device with pairing code' dialog open on the phone)")


def pair(code, addr=None, log=lambda m: None):
    if not addr:
        svcs = [s for s in mdns_services() if s["kind"] == "pairing"]
        if not svcs:
            raise AdbError("No pairing service found. Open 'Pair device with pairing code' on the phone "
                           "(keep the dialog open) or pass HOST:PORT shown in that dialog.")
        addr = svcs[0]["addr"]
    log(f"Pairing with {addr} ...")
    out = adb_raw(["pair", addr, str(code)], timeout=30)
    text = (out.stdout + out.stderr).strip()
    log(text)
    if "Successfully paired" not in text:
        raise AdbError(f"Pairing failed: {text}")
    save_state(paired_with=addr.split(":")[0])
    time.sleep(1.0)
    return ensure_connected(log)


def disconnect_all():
    return adb_raw(["disconnect"]).stdout.strip()


# ───────────────────────── high-level helpers ─────────────────────────

def adb(args, serial=None, timeout=120, binary=False):
    serial = serial or ensure_connected()
    return adb_raw(args, timeout=timeout, binary=binary, serial=serial)


def shell(cmd, serial=None, timeout=120):
    p = adb(["shell", cmd], serial=serial, timeout=timeout)
    return p.stdout + p.stderr


def screenshot(out=None, serial=None):
    out = Path(out) if out else CAPTURES / f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    p = adb(["exec-out", "screencap", "-p"], serial=serial, binary=True, timeout=30)
    if p.returncode != 0 or not p.stdout.startswith(b"\x89PNG"):
        raise AdbError("screencap failed: " + p.stderr.decode(errors="replace"))
    out.write_bytes(p.stdout)
    return out


def ui_elements(serial=None):
    """Parse the current screen's UI hierarchy. Returns list of dicts with text, desc,
    id, cls, clickable, bounds (x1,y1,x2,y2) and center (cx,cy)."""
    xml = shell("uiautomator dump /sdcard/window_dump.xml >/dev/null 2>&1; cat /sdcard/window_dump.xml", serial=serial, timeout=40)
    start = xml.find("<?xml")
    if start < 0:
        raise AdbError("UI dump failed (screen may be secure/locked or animating): " + xml[:300])
    root = ET.fromstring(xml[start:xml.rfind(">") + 1])
    res = []
    for n in root.iter("node"):
        a = n.attrib
        m = re.findall(r"\d+", a.get("bounds", ""))
        if len(m) != 4:
            continue
        x1, y1, x2, y2 = map(int, m)
        if x2 <= x1 or y2 <= y1:
            continue
        el = {"text": a.get("text", ""), "desc": a.get("content-desc", ""), "id": a.get("resource-id", "").split("/")[-1],
              "cls": a.get("class", "").split(".")[-1], "pkg": a.get("package", ""),
              "clickable": a.get("clickable") == "true", "scrollable": a.get("scrollable") == "true",
              "checked": a.get("checked") == "true", "focused": a.get("focused") == "true",
              "bounds": (x1, y1, x2, y2), "center": ((x1 + x2) // 2, (y1 + y2) // 2)}
        if el["text"] or el["desc"] or el["clickable"] or el["scrollable"]:
            res.append(el)
    return res


def format_ui(els):
    lines = []
    for e in els:
        flags = "".join(f for f, on in (("C", e["clickable"]), ("S", e["scrollable"]), ("✓", e["checked"]), ("F", e["focused"])) if on)
        parts = [f"({e['center'][0]},{e['center'][1]})", f"{e['cls']}"]
        if e["text"]:
            parts.append(f'text="{e["text"]}"')
        if e["desc"]:
            parts.append(f'desc="{e["desc"]}"')
        if e["id"]:
            parts.append(f"id={e['id']}")
        if flags:
            parts.append(f"[{flags}]")
        lines.append(" ".join(parts))
    pkgs = sorted({e["pkg"] for e in els if e["pkg"]})
    return f"# app(s): {', '.join(pkgs)}\n# (x,y)=tap center  C=clickable S=scrollable F=focused ✓=checked\n" + "\n".join(lines)


# ───────────────────────── catalog execution ─────────────────────────

def _fill(template, cmd, values):
    def rep(m):
        name = m.group(1)
        p = next((p for p in cmd.params if p.name == name), None)
        if p is None:
            return m.group(0)
        v = str(values.get(name, p.default) if values.get(name, "") != "" else p.default)
        if p.kind in ("file_open", "dir", "package") and not v:
            raise AdbError(f"'{p.label}' is required")
        if p.kind == "int" and not re.fullmatch(r"-?\d+", v):
            raise AdbError(f"'{p.label}' must be a whole number")
        if p.kind == "float" and not re.fullmatch(r"-?\d+(\.\d+)?", v):
            raise AdbError(f"'{p.label}' must be a number")
        if p.kind in ("int", "float", "raw") or (p.kind == "choice" and v in p.choices):
            return v
        if p.kind == "inputtext":
            v = v.replace(" ", "%s")
        if p.kind == "package" and not re.fullmatch(r"[\w.]+", v):
            raise AdbError(f"'{v}' doesn't look like a package name")
        return shlex.quote(v)
    return re.sub(r"\{(\w+)\}", rep, template)


def render(cmd, values):
    """Turn a catalog command + parameter values into a list of adb argv lists."""
    templates = cmd.cmd if isinstance(cmd.cmd, list) else [cmd.cmd]
    out = []
    for t in templates:
        s = _fill(t, cmd, values)
        out.append(["shell", s[6:]] if s.startswith("shell ") else shlex.split(s))
    return out


def preview(cmd, values):
    if cmd.special:
        return f"(built-in action: {cmd.special})"
    try:
        return "\n".join("adb " + (f"shell {shlex.quote(a[1])}" if a[0] == "shell" else " ".join(shlex.quote(x) for x in a))
                         for a in render(cmd, values))
    except AdbError as e:
        return f"(incomplete: {e})"


def execute(cmd, values=None, serial=None, emit=print, stop=None):
    """Run a catalog command, streaming output to emit(). Returns exit code."""
    values = {**{p.name: p.default for p in cmd.params}, **{k: v for k, v in (values or {}).items() if v != ""}}
    if cmd.special:
        return SPECIALS[cmd.special](values, serial, emit, stop)
    if not cmd.noserial:
        serial = serial or ensure_connected(emit)
    rc = 0
    for argv in render(cmd, values):
        full = [adb_path()] + ([] if cmd.noserial else ["-s", serial]) + argv
        rc = stream(full, emit, stop)
        if stop is not None and stop.is_set():
            break
    return rc


def _sp_screenshot(v, serial, emit, stop):
    p = screenshot(v.get("out") or None, serial)
    emit(f"Saved screenshot: {p}\n")
    return 0


def _sp_screenrecord(v, serial, emit, stop):
    serial = serial or ensure_connected(emit)
    secs = max(1, min(180, int(v.get("secs") or 10)))
    out = Path(v.get("out") or CAPTURES / f"screenrecord_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    remote = "/sdcard/phonectl_rec.mp4"
    emit(f"Recording {secs}s ... (Stop ends early)\n")
    stream([adb_path(), "-s", serial, "shell", f"screenrecord --time-limit {secs} {remote}"], emit, stop)
    if stop is not None and stop.is_set():
        adb_raw(["shell", "pkill -INT screenrecord"], serial=serial)
        time.sleep(1.5)
    rc = stream([adb_path(), "-s", serial, "pull", remote, str(out)], emit)
    adb_raw(["shell", f"rm -f {remote}"], serial=serial)
    if rc == 0:
        emit(f"Saved recording: {out}\n")
    return rc


def _sp_pull_apk(v, serial, emit, stop):
    serial = serial or ensure_connected(emit)
    pkg = v.get("pkg", "")
    if not re.fullmatch(r"[\w.]+", pkg):
        raise AdbError("Enter a package name")
    paths = [l.split(":", 1)[1].strip() for l in shell(f"pm path {pkg}", serial).splitlines() if l.startswith("package:")]
    if not paths:
        raise AdbError(f"Package {pkg} not found")
    dest = Path(v.get("dir") or CAPTURES / "apks") / pkg
    dest.mkdir(parents=True, exist_ok=True)
    rc = 0
    for p in paths:
        rc |= stream([adb_path(), "-s", serial, "pull", p, str(dest / (pkg + ".apk" if p.endswith("/base.apk") else Path(p).name))], emit, stop)
    emit(f"APK(s) saved in {dest}\n")
    return rc


def _sp_install_multi(v, serial, emit, stop):
    serial = serial or ensure_connected(emit)
    apks = sorted(str(p) for p in Path(v.get("dir", "")).glob("*.apk"))
    if not apks:
        raise AdbError("No .apk files in that folder")
    emit("Installing:\n  " + "\n  ".join(apks) + "\n")
    return stream([adb_path(), "-s", serial, "install-multiple", "-r"] + apks, emit, stop)


def _sp_ui(v, serial, emit, stop):
    emit(format_ui(ui_elements(serial)) + "\n")
    return 0


KEYMAPS = HERE / "keymaps"


def load_keymap_active():
    try:
        return json.loads((KEYMAPS / "_active.json").read_text())
    except Exception:
        return {}


def keymap_presets():
    return sorted(p.stem for p in KEYMAPS.glob("*.json") if not p.stem.startswith("_"))


def set_keymap_active(name, enabled=True):
    """Select the preset the running Live screen uses (keymapper.py picks it up live). name=None = off."""
    KEYMAPS.mkdir(exist_ok=True)
    (KEYMAPS / "_active.json").write_text(json.dumps({"name": name, "enabled": bool(name) and enabled}))


def _zoom_helper_ok():
    if os.environ.get("XDG_SESSION_TYPE") != "x11" or "cinnamon" not in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
        return False
    return subprocess.run(["/usr/bin/python3", "-c", "import Xlib, gi"], capture_output=True).returncode == 0


def _sp_scrcpy(v, serial, emit, stop):
    # Menu/desktop launchers don't have Homebrew on PATH, so check its location explicitly
    exe = shutil.which("scrcpy") or next((x for x in ("/home/linuxbrew/.linuxbrew/bin/scrcpy", "/snap/bin/scrcpy")
                                          if os.access(x, os.X_OK)), None)
    if not exe:
        emit("scrcpy is not installed. Install it with:\n  brew install scrcpy\nThen click again.\n")
        return 1
    serial = serial or ensure_connected(emit)
    title = "Phone (live)"
    args = [exe, "-s", serial, "--window-title", title,
            "--max-size", str(v.get("maxsize") or 0), "--video-bit-rate", v.get("bitrate") or "8M",
            "--max-fps", str(v.get("fps") or 60)]
    audio = v.get("audio", "PC only")
    if audio == "off":
        args.append("--no-audio")
    elif audio == "PC + phone":  # playback capture keeps sound on the phone too (some apps block capture)
        args += ["--audio-source=playback", "--audio-dup"]
    # physical = UHID: phone sees a real keyboard, so games/apps that ignore injected key events still get input
    args.append("--keyboard=" + ("sdk" if v.get("keyboard", "").startswith("software") else "uhid"))
    if v.get("phone_screen", "on").startswith("off"):
        args.append("--turn-screen-off")
    sleep = {"30 min": 1800, "2 h": 7200}.get(v.get("sleep", ""))
    if sleep:  # scrcpy restores the phone's own timeout when it exits
        args.append(f"--screen-off-timeout={sleep}")
    orient = v.get("orientation", "follow phone")
    if orient in ("portrait", "landscape"):
        adb_raw(["shell", "settings put system accelerometer_rotation 0; settings put system user_rotation "
                 + ("0" if orient == "portrait" else "1")], serial=serial)
        emit(f"Phone locked to {orient} (auto-rotate off). Run 'Auto-rotate' to turn it back on.\n")
    env = dict(os.environ, ADB=adb_path())  # same adb version as ours, or the servers fight
    proc = subprocess.Popen(args, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    zoom = ""
    if os.environ.get("XDG_SESSION_TYPE") == "x11" and subprocess.run(
            ["/usr/bin/python3", "-c", "import Xlib.ext.xtest"], capture_output=True).returncode == 0:
        m = re.findall(r"(\d+)x(\d+)", adb_raw(["shell", "wm size"], serial=serial).stdout)
        if m:  # last line = override size if set, else physical; keymapper needs it to place taps
            save_state(screen_size=[int(m[-1][0]), int(m[-1][1])])
        subprocess.Popen(["/usr/bin/python3", str(HERE / "keymapper.py"), str(proc.pid), title],
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        active = load_keymap_active()
        if active.get("name") and active.get("enabled", True):
            zoom += f"Key mapping preset '{active['name']}' is on (F12 toggles). "
    if v.get("zoom", "on") == "on":
        if _zoom_helper_ok():
            subprocess.Popen(["/usr/bin/python3", str(HERE / "zoomhelper.py"), str(proc.pid), title],
                             start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            zoom = "Ctrl+scroll zooms (resets when the mouse leaves the window). "
        else:
            emit("Ctrl+scroll zoom needs Cinnamon on X11 with python3-xlib; skipped.\n")

    def watch():  # surface scrcpy errors instead of failing silently
        for raw in iter(proc.stderr.readline, b""):
            line = raw.decode("utf-8", "replace")
            if line.startswith(("ERROR", "WARN")) and "VA-API" not in line:  # VA-API: harmless, falls back to software decoding
                emit("scrcpy: " + line)
        emit(f"scrcpy window closed (exit {proc.wait()}).\n")
    threading.Thread(target=watch, daemon=True).start()
    emit("Live screen opened: click = tap, drag = swipe, right-click = back, middle-click = home. " + zoom + "\n"
         "Keyboard goes to the phone while the window is focused. Shortcuts (Left Alt): Alt+H home, Alt+B back, Alt+S recents,\n"
         "Alt+N notifications, Alt+F fullscreen, Alt+R rotate phone, Alt+Left/Right rotate window only.\n"
         "Alt+O = phone screen dark but keep mirroring (use instead of the power button), Alt+Shift+O = back on.\n"
         "Alt+K = phone's physical-keyboard layout settings (if typed letters come out wrong).\n"
         "Key mapping: open ⌨ Key mapper to map keys to screen spots; F12 in the window toggles mapping on/off.\n")
    return 0


SPECIALS = {"screenshot": _sp_screenshot, "screenrecord": _sp_screenrecord, "pull_apk": _sp_pull_apk,
            "install_multi": _sp_install_multi, "ui": _sp_ui, "scrcpy": _sp_scrcpy}


# ───────────────────────── CLI ─────────────────────────

def _print(s):
    sys.stdout.write(s)
    sys.stdout.flush()


def cli(argv):
    ap = argparse.ArgumentParser(prog="phone", description="Control an Android phone over wireless ADB. No arguments = open the GUI.")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("gui", help="open the GUI")
    sub.add_parser("status", help="adb version, connected devices, discovered phones")
    c = sub.add_parser("connect", help="auto-connect (discovers the phone over mDNS)")
    c.add_argument("addr", nargs="?", help="explicit HOST:PORT (optional)")
    p = sub.add_parser("pair", help="pair with a 6-digit code (needed once)")
    p.add_argument("code")
    p.add_argument("addr", nargs="?", help="HOST:PORT from the pairing dialog (auto-discovered if omitted)")
    sub.add_parser("disconnect", help="disconnect all wireless devices")
    s = sub.add_parser("sh", help="run a shell command on the phone: phone sh 'ls /sdcard'")
    s.add_argument("command", nargs=argparse.REMAINDER)
    a = sub.add_parser("adb", help="run raw adb with the phone selected: phone adb pull /sdcard/x .")
    a.add_argument("args", nargs=argparse.REMAINDER)
    ss = sub.add_parser("screenshot", help="save a PNG screenshot (default: captures/)")
    ss.add_argument("out", nargs="?")
    r = sub.add_parser("record", help="screen record N seconds to MP4")
    r.add_argument("secs", type=int)
    r.add_argument("out", nargs="?")
    sub.add_parser("ui", help="list on-screen UI elements with tap coordinates")
    t = sub.add_parser("tap", help="tap X Y, or tap an element by its visible text/desc/id")
    t.add_argument("target", nargs="+")
    sw = sub.add_parser("swipe", help="swipe X1 Y1 X2 Y2 [MS]")
    sw.add_argument("coords", nargs="+", type=int)
    tx = sub.add_parser("text", help="type text into the focused field")
    tx.add_argument("text", nargs="+")
    k = sub.add_parser("key", help="key event: home, back, recents, enter, power, KEYCODE_* or number")
    k.add_argument("key")
    la = sub.add_parser("launch", help="launch an app by package name")
    la.add_argument("pkg")
    ls = sub.add_parser("list", help="list catalog commands (optionally filtered)")
    ls.add_argument("query", nargs="*")
    sh = sub.add_parser("show", help="show details of a catalog command")
    sh.add_argument("id")
    ru = sub.add_parser("run", help="run a catalog command: phone run brightness level=200")
    ru.add_argument("id")
    ru.add_argument("kv", nargs="*", help="param=value")
    ru.add_argument("-y", "--yes", action="store_true", help="skip confirmation for dangerous commands")

    ns = ap.parse_args(argv)
    if ns.cmd in (None, "gui"):
        import phone_gui
        phone_gui.main()
        return 0

    log = lambda m: print(m, file=sys.stderr)
    if ns.cmd == "status":
        print("adb:", adb_path(), "|", adb_raw(["version"]).stdout.splitlines()[1])
        print("\nConnected devices:")
        for d in devices():
            print(f"  {d['serial']:50} {d['state']:12} {d['model']}")
        print("\nDiscovered on network (mDNS):")
        for svc in mdns_services():
            print(f"  {svc['kind']:8} {svc['addr']:22} {svc['name']}")
        print("\nSaved state:", load_state())
        return 0
    if ns.cmd == "connect":
        if ns.addr:
            ok, msg = connect(ns.addr)
            print(msg)
            if not ok:
                return 1
            save_state(last_addr=ns.addr, serial=ns.addr)
        print("Connected:", ensure_connected(log))
        return 0
    if ns.cmd == "pair":
        print("Connected:", pair(ns.code, ns.addr, log))
        return 0
    if ns.cmd == "disconnect":
        print(disconnect_all())
        return 0
    if ns.cmd == "sh":
        serial = ensure_connected(log)
        return stream([adb_path(), "-s", serial, "shell", " ".join(ns.command)], _print)
    if ns.cmd == "adb":
        if ns.args and ns.args[0] in NOSERIAL_ADB:
            return stream([adb_path()] + ns.args, _print)
        serial = ensure_connected(log)
        return stream([adb_path(), "-s", serial] + ns.args, _print)
    if ns.cmd == "screenshot":
        print(screenshot(ns.out, ensure_connected(log)))
        return 0
    if ns.cmd == "record":
        return _sp_screenrecord({"secs": ns.secs, "out": ns.out}, None, _print, None)
    if ns.cmd == "ui":
        print(format_ui(ui_elements(ensure_connected(log))))
        return 0
    if ns.cmd == "tap":
        serial = ensure_connected(log)
        if len(ns.target) == 2 and all(x.isdigit() for x in ns.target):
            x, y = ns.target
        else:
            q = " ".join(ns.target).lower()
            els = ui_elements(serial)
            match = ([e for e in els if q in (e["text"].lower(), e["desc"].lower(), e["id"].lower())]
                     or [e for e in els if q in e["text"].lower() or q in e["desc"].lower() or q in e["id"].lower()])
            if not match:
                print(f"No element matching '{q}'. Run `phone ui` to see what's on screen.", file=sys.stderr)
                return 1
            e = match[0]
            x, y = e["center"]
            print(f"Tapping {e['cls']} text={e['text']!r} desc={e['desc']!r} at ({x},{y})")
        return stream([adb_path(), "-s", serial, "shell", f"input tap {x} {y}"], _print)
    if ns.cmd == "swipe":
        c = ns.coords + ([300] if len(ns.coords) == 4 else [])
        if len(c) != 5:
            print("usage: phone swipe X1 Y1 X2 Y2 [MS]", file=sys.stderr)
            return 2
        return stream([adb_path(), "-s", ensure_connected(log), "shell", "input swipe " + " ".join(map(str, c))], _print)
    if ns.cmd == "text":
        return stream([adb_path(), "-s", ensure_connected(log), "shell",
                       "input text " + shlex.quote(" ".join(ns.text).replace(" ", "%s"))], _print)
    if ns.cmd == "key":
        alias = {"home": "HOME", "back": "BACK", "recents": "APP_SWITCH", "enter": "ENTER", "power": "POWER", "menu": "MENU",
                 "delete": "DEL", "del": "DEL", "tab": "TAB", "up": "DPAD_UP", "down": "DPAD_DOWN", "left": "DPAD_LEFT",
                 "right": "DPAD_RIGHT", "wake": "WAKEUP", "sleep": "SLEEP", "volup": "VOLUME_UP", "voldown": "VOLUME_DOWN",
                 "mute": "VOLUME_MUTE", "play": "MEDIA_PLAY_PAUSE", "search": "SEARCH", "escape": "ESCAPE"}
        key = ns.key if ns.key.isdigit() or ns.key.upper().startswith("KEYCODE_") else "KEYCODE_" + alias.get(ns.key.lower(), ns.key.upper())
        return stream([adb_path(), "-s", ensure_connected(log), "shell", f"input keyevent {shlex.quote(key.upper() if not key.isdigit() else key)}"], _print)
    if ns.cmd == "launch":
        return execute(catalog.BY_ID["launch"], {"pkg": ns.pkg}, emit=_print)
    if ns.cmd == "list":
        q = " ".join(ns.query).lower()
        cur = None
        for cm in catalog.COMMANDS:
            if q and q not in (cm.id + cm.name + cm.desc + cm.cat).lower():
                continue
            if cm.cat != cur:
                cur = cm.cat
                print(f"\n## {cur}")
            ps = " ".join(f"{p.name}=" for p in cm.params)
            print(f"  {cm.id:22} {cm.name}{'  ⚠' if cm.danger else ''}{'  [' + ps + ']' if ps else ''}")
        return 0
    if ns.cmd == "show":
        cm = catalog.BY_ID.get(ns.id)
        if not cm:
            print("Unknown id. Try: phone list", file=sys.stderr)
            return 1
        print(f"{cm.name}  [{cm.cat}]\n{cm.desc}")
        if cm.danger:
            print("WARNING:", cm.danger)
        for p in cm.params:
            ch = f" choices={p.choices}" if p.choices else ""
            print(f"  {p.name}= ({p.kind}) {p.label}; default={p.default!r}{ch}")
        print(preview(cm, {}))
        return 0
    if ns.cmd == "run":
        cm = catalog.BY_ID.get(ns.id)
        if not cm:
            print("Unknown id. Try: phone list", file=sys.stderr)
            return 1
        vals = dict(kv.split("=", 1) for kv in ns.kv if "=" in kv)
        if cm.id == "mirror":  # use the options the user picked in the GUI, unless overridden
            vals = {**saved_values("mirror"), **vals}
        if cm.danger and not ns.yes:
            if not sys.stdin.isatty():
                print(f"Refusing dangerous command without --yes: {cm.danger}", file=sys.stderr)
                return 1
            if input(f"WARNING: {cm.danger}\nContinue? [y/N] ").strip().lower() != "y":
                return 1
        stop = threading.Event()
        try:
            return execute(cm, vals, emit=_print, stop=stop)
        except KeyboardInterrupt:
            stop.set()
            return 130
    return 0


def main():
    try:
        sys.exit(cli(sys.argv[1:]))
    except AdbError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
    except BrokenPipeError:  # e.g. piped into `head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)


if __name__ == "__main__":
    main()
