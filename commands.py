"""Catalog of ADB commands shown in the GUI and available via `phone run <id>`.

Each command is a Cmd with:
  id       - unique short id (used by the CLI: `phone run <id> key=value ...`)
  cat      - category shown in the GUI tree
  name     - human-readable title
  desc     - what it does / caveats
  cmd      - adb argument template (str) or list of templates run in sequence.
             Templates starting with "shell " run on the phone's shell, so pipes,
             grep, $(...) etc. work there. Others are adb-level (install, pull...).
             {param} placeholders are filled from params (shell-quoted automatically).
  params   - list of P(name, label, kind, default, choices)
             kinds: text | int | float | choice | package | file_open | file_save |
                    dir | inputtext (escaped for `input text`) | raw (inserted unquoted)
  danger   - None, or a warning string; GUI asks for confirmation before running
  stream   - True for long-running output (logcat -f style); GUI shows a Stop button
  special  - name of a python handler in phonectl.SPECIALS instead of cmd
  noserial - True if the command is not device-specific (adb devices, mdns...)
"""
from dataclasses import dataclass, field


@dataclass
class P:
    name: str
    label: str
    kind: str = "text"
    default: str = ""
    choices: list = field(default_factory=list)


@dataclass
class Cmd:
    id: str
    cat: str
    name: str
    desc: str
    cmd: object = ""
    params: list = field(default_factory=list)
    danger: str = None
    stream: bool = False
    special: str = None
    noserial: bool = False


PKG = P("pkg", "Package", "package")
ONOFF = lambda d="on": P("state", "State", "choice", d, ["on", "off"])

COMMANDS = []


def C(*a, **k):
    COMMANDS.append(Cmd(*a, **k))


# ───────────────────────── Device Info ─────────────────────────
CAT = "Device Info"
C("info", CAT, "Device summary", "Manufacturer, model, Android version, SDK level, build, security patch, serial.",
  "shell echo \"Manufacturer: $(getprop ro.product.manufacturer)\"; echo \"Model: $(getprop ro.product.model) ($(getprop ro.product.device))\"; "
  "echo \"Android: $(getprop ro.build.version.release) (SDK $(getprop ro.build.version.sdk))\"; echo \"Build: $(getprop ro.build.display.id)\"; "
  "echo \"Security patch: $(getprop ro.build.version.security_patch)\"; echo \"Serial: $(getprop ro.serialno)\"; echo \"ABI: $(getprop ro.product.cpu.abilist)\"; "
  "echo \"Uptime: $(uptime)\"")
C("getprop_all", CAT, "All system properties", "Dumps every system property (getprop). Long output - use the search in output.", "shell getprop")
C("getprop", CAT, "Get one property", "Read a single system property, e.g. ro.product.model, ro.build.fingerprint, persist.sys.timezone.",
  "shell getprop {prop}", [P("prop", "Property", default="ro.build.fingerprint")])
C("setprop", CAT, "Set a property", "Set a (non-read-only) system property. Many props need root; debug.* props usually work.",
  "shell setprop {prop} {value}", [P("prop", "Property", default="debug.layout"), P("value", "Value", default="false")])
C("serial", CAT, "Serial number", "Device serial as seen by adb.", "get-serialno")
C("state", CAT, "Connection state", "adb state of the device (device / offline / unauthorized).", "get-state")
C("uptime", CAT, "Uptime & load", "Time since boot and CPU load averages.", "shell uptime")
C("kernel", CAT, "Kernel version", "uname -a output.", "shell uname -a")
C("cpuinfo", CAT, "CPU info", "Raw /proc/cpuinfo (cores, features).", "shell cat /proc/cpuinfo")
C("meminfo_raw", CAT, "RAM (/proc/meminfo)", "Total / free / available memory in kB.", "shell cat /proc/meminfo")
C("df", CAT, "Disk usage", "Free and used space on all mounted partitions.", "shell df -h")
C("screen_info", CAT, "Screen size & density", "Physical and override resolution / DPI.", "shell wm size; wm density")
C("features", CAT, "Hardware features", "List of hardware/software features the device declares (NFC, UWB, etc).", "shell pm list features")
C("users", CAT, "User profiles", "Android users / work profiles on the device.", "shell pm list users")
C("libraries", CAT, "Shared libraries", "System shared libraries available to apps.", "shell pm list libraries")
C("sensors", CAT, "Sensors", "List of sensors and their status (dumpsys sensorservice).", "shell dumpsys sensorservice | head -150")
C("timezone", CAT, "Date / time / timezone", "Current device date and timezone.", "shell date; getprop persist.sys.timezone")
C("services", CAT, "List system services", "All binder services you can query with dumpsys.", "shell dumpsys -l")
C("dumpsys", CAT, "dumpsys <service>", "Dump the state of any system service (see 'List system services'). E.g. battery, wifi, window, activity, package.",
  "shell dumpsys {service}", [P("service", "Service", default="battery")])

# ───────────────────────── Battery & Power ─────────────────────────
CAT = "Battery & Power"
C("battery", CAT, "Battery status", "Level, temperature, voltage, health, charging source.", "shell dumpsys battery")
C("battery_health", CAT, "Battery health / cycles", "Charge cycle count and capacity info where the device exposes it.",
  "shell dumpsys battery | grep -iE 'level|health|cycle|capacity|temperature|charge'")
C("batterystats", CAT, "Battery usage stats", "Detailed per-app battery usage since last full charge (long).", "shell dumpsys batterystats --charged | head -400")
C("batterystats_reset", CAT, "Reset battery stats", "Clears collected battery statistics.", "shell dumpsys batterystats --reset",
  danger="This erases battery usage history.")
C("bat_unplug", CAT, "Simulate unplugged", "Make the system think the charger is unplugged (for testing). Undo with 'Reset battery simulation'.", "shell dumpsys battery unplug")
C("bat_level", CAT, "Simulate battery level", "Fake the reported battery percentage (testing only).", "shell dumpsys battery set level {level}",
  [P("level", "Level %", "int", "15")])
C("bat_reset", CAT, "Reset battery simulation", "Return to real battery readings after simulating.", "shell dumpsys battery reset")
C("power_state", CAT, "Screen / wake state", "Whether the device is awake, asleep or dozing.", "shell dumpsys power | grep -E 'mWakefulness=|Display Power|mHoldingWakeLockSuspendBlocker|mStayOn'")
C("wakelocks", CAT, "Active wake locks", "What is keeping the device awake.", "shell dumpsys power | grep -A40 'Wake Locks:'")
C("stayon", CAT, "Stay awake while charging", "Keep screen on while plugged in (true / false / usb / ac / wireless).", "shell svc power stayon {mode}",
  [P("mode", "Mode", "choice", "true", ["true", "false", "usb", "ac", "wireless"])])
C("battery_saver", CAT, "Battery saver", "Turn battery saver mode on or off.", "shell cmd power set-mode {mode}",
  [P("mode", "Mode (1=on 0=off)", "choice", "1", ["1", "0"])])
C("doze_force", CAT, "Force Doze (deep idle)", "Force the device into Doze immediately to test app behaviour.", "shell dumpsys deviceidle force-idle")
C("doze_unforce", CAT, "Exit forced Doze", "Leave forced idle and return to normal.", "shell dumpsys deviceidle unforce; dumpsys battery reset")
C("doze_whitelist", CAT, "Doze whitelist", "Apps exempt from battery optimisation.", "shell dumpsys deviceidle whitelist")
C("thermal", CAT, "Thermal status", "Temperatures and thermal throttling status.", "shell dumpsys thermalservice | head -80")

# ───────────────────────── Display & Screen ─────────────────────────
CAT = "Display & Screen"
C("screenshot", CAT, "Screenshot → PC", "Capture the screen and save it as PNG on this computer.", special="screenshot",
  params=[P("out", "Save to", "file_save", "")])
C("screenrecord", CAT, "Screen record → PC", "Record the screen for N seconds (max 180), then copy the MP4 to this computer.",
  special="screenrecord", params=[P("secs", "Seconds", "int", "10"), P("out", "Save to", "file_save", "")])
C("ui_dump", CAT, "UI elements on screen", "Lists every visible UI element with its text, id and tap coordinates (via uiautomator). Great for automation.",
  special="ui")
C("ui_dump_xml", CAT, "UI hierarchy (raw XML)", "Full uiautomator XML dump of the current screen.",
  "shell uiautomator dump /sdcard/window_dump.xml >/dev/null && cat /sdcard/window_dump.xml")
C("focus", CAT, "Current app / activity", "Which window and activity are in the foreground.",
  "shell dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'; dumpsys activity activities | grep -E 'topResumedActivity|ResumedActivity' | head -3")
C("brightness", CAT, "Set brightness", "Screen brightness 0-255 (turns off auto brightness).",
  ["shell settings put system screen_brightness_mode 0", "shell settings put system screen_brightness {level}"], [P("level", "Level 0-255", "int", "128")])
C("auto_brightness", CAT, "Auto brightness", "Toggle adaptive brightness.", "shell settings put system screen_brightness_mode {v}",
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("timeout", CAT, "Screen timeout", "Time before the screen turns off, in milliseconds (e.g. 30000 = 30s, 600000 = 10min).",
  "shell settings put system screen_off_timeout {ms}", [P("ms", "Milliseconds", "int", "60000")])
C("dark_mode", CAT, "Dark mode", "System dark theme: yes / no / auto.", "shell cmd uimode night {v}", [P("v", "Night", "choice", "yes", ["yes", "no", "auto"])])
C("wm_size", CAT, "Override resolution", "Change the rendered resolution, e.g. 1080x2400. Use 'Reset resolution' to undo.", "shell wm size {size}",
  [P("size", "WxH", default="1080x2400")], danger="Wrong values can make the screen hard to use. Undo with 'Reset resolution'.")
C("wm_size_reset", CAT, "Reset resolution", "Restore native resolution.", "shell wm size reset")
C("wm_density", CAT, "Override density (DPI)", "Change screen DPI - lower = more content fits. Undo with 'Reset density'.", "shell wm density {dpi}",
  [P("dpi", "DPI", "int", "420")])
C("wm_density_reset", CAT, "Reset density", "Restore native DPI.", "shell wm density reset")
C("autorotate", CAT, "Auto-rotate", "Enable or disable automatic rotation.", "shell settings put system accelerometer_rotation {v}",
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("rotate", CAT, "Force rotation", "Lock rotation: 0=portrait 1=landscape 2=reverse portrait 3=reverse landscape.",
  ["shell settings put system accelerometer_rotation 0", "shell settings put system user_rotation {r}"], [P("r", "Rotation", "choice", "1", ["0", "1", "2", "3"])])
C("font_scale", CAT, "Font scale", "System font size multiplier (1.0 = default).", "shell settings put system font_scale {s}",
  [P("s", "Scale", "float", "1.0")])
C("show_taps", CAT, "Show touches", "Show a dot wherever the screen is touched (good for recordings).", "shell settings put system show_touches {v}",
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("pointer_loc", CAT, "Pointer location overlay", "Developer overlay showing touch coordinates.", "shell settings put system pointer_location {v}",
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("animations", CAT, "Animation speed", "Set all three animation scales (0 = off, 0.5 = fast, 1 = normal).",
  ["shell settings put global window_animation_scale {s}", "shell settings put global transition_animation_scale {s}",
   "shell settings put global animator_duration_scale {s}"], [P("s", "Scale", "choice", "0.5", ["0", "0.5", "1", "1.5", "2"])])
C("layout_bounds", CAT, "Show layout bounds", "Developer overlay showing view boundaries.",
  ["shell setprop debug.layout {v}", "shell service call activity 1599295570 >/dev/null"], [P("v", "Value", "choice", "true", ["true", "false"])])
C("invert", CAT, "Color inversion", "Accessibility colour inversion.", "shell settings put secure accessibility_display_inversion_enabled {v}",
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("grayscale", CAT, "Grayscale", "Monochrome display (colour correction).",
  ["shell settings put secure accessibility_display_daltonizer_enabled {v}", "shell settings put secure accessibility_display_daltonizer 0"],
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("mirror", CAT, "Live screen (scrcpy)", "Opens a real-time video window of the phone (30-60 fps over Wi-Fi) that you control with mouse and keyboard: "
  "click = tap, drag = swipe, wheel = scroll, right-click = back, middle-click = home, type to enter text, Ctrl+V pastes your PC clipboard, "
  "Ctrl+scroll = zoom in/out (Cinnamon magnifier; resets when the mouse leaves the window). "
  "Don't press the phone's power button while mirroring (the phone sleeps and locks, so there's nothing left to capture): press Alt+O in the window "
  "instead, which turns the phone's screen dark but keeps mirroring (Alt+Shift+O turns it back on). Alt+R rotates the phone between portrait and landscape. "
  "Keyboard mode 'physical' makes the phone see a real USB-style keyboard, so games that ignore normal key events (e.g. Unity games) "
  "still get your typing; while it's connected the on-screen keyboard may hide. If letters come out wrong, set the layout once with Alt+K. "
  "Lower the size/bitrate if it stutters on weak Wi-Fi.", special="scrcpy",
  params=[P("orientation", "Orientation", "choice", "follow phone", ["follow phone", "portrait", "landscape"]),
          P("audio", "Audio", "choice", "PC only", ["PC only", "PC + phone", "off"]),
          P("phone_screen", "Phone's own screen", "choice", "on", ["on", "off (keep mirroring)"]),
          P("sleep", "Phone auto-sleep while mirroring", "choice", "30 min", ["phone setting", "30 min", "2 h"]),
          P("keyboard", "Keyboard mode", "choice", "physical (works in games)", ["physical (works in games)", "software (key events)"]),
          P("zoom", "Ctrl+scroll zoom", "choice", "on", ["on", "off"]),
          P("maxsize", "Max size (px, 0=full)", "int", "1600"), P("bitrate", "Video bitrate", "choice", "8M", ["2M", "4M", "8M", "16M"]),
          P("fps", "Max FPS", "choice", "60", ["15", "30", "60", "120"])])

# ───────────────────────── Input & Control ─────────────────────────
CAT = "Input & Control"
C("tap", CAT, "Tap at X,Y", "Simulate a tap at screen coordinates (use 'UI elements on screen' or pointer location to find them).",
  "shell input tap {x} {y}", [P("x", "X", "int", "540"), P("y", "Y", "int", "1200")])
C("long_press", CAT, "Long press at X,Y", "Press and hold for ~0.8s.", "shell input swipe {x} {y} {x} {y} 800",
  [P("x", "X", "int", "540"), P("y", "Y", "int", "1200")])
C("swipe", CAT, "Swipe", "Swipe from (x1,y1) to (x2,y2) over a duration in ms.", "shell input swipe {x1} {y1} {x2} {y2} {ms}",
  [P("x1", "X1", "int", "540"), P("y1", "Y1", "int", "1800"), P("x2", "X2", "int", "540"), P("y2", "Y2", "int", "600"), P("ms", "Duration ms", "int", "300")])
C("scroll_down", CAT, "Scroll down", "Swipe up in the middle of the screen.", 'shell s=$(wm size | tail -1 | grep -oE "[0-9]+x[0-9]+"); w=${s%x*}; h=${s#*x}; input swipe $((w/2)) $((h*7/10)) $((w/2)) $((h*3/10)) 250')
C("scroll_up", CAT, "Scroll up", "Swipe down in the middle of the screen.", 'shell s=$(wm size | tail -1 | grep -oE "[0-9]+x[0-9]+"); w=${s%x*}; h=${s#*x}; input swipe $((w/2)) $((h*3/10)) $((w/2)) $((h*7/10)) 250')
C("text", CAT, "Type text", "Type text into the focused field (like a keyboard). Spaces are handled automatically.", "shell input text {text}",
  [P("text", "Text", "inputtext", "hello world")])
C("key", CAT, "Send key event", "Send any key code by name or number (KEYCODE_HOME, KEYCODE_ENTER, 66...).", "shell input keyevent {key}",
  [P("key", "Key", "choice", "KEYCODE_ENTER", ["KEYCODE_HOME", "KEYCODE_BACK", "KEYCODE_APP_SWITCH", "KEYCODE_ENTER", "KEYCODE_DEL",
   "KEYCODE_FORWARD_DEL", "KEYCODE_TAB", "KEYCODE_ESCAPE", "KEYCODE_DPAD_UP", "KEYCODE_DPAD_DOWN", "KEYCODE_DPAD_LEFT", "KEYCODE_DPAD_RIGHT",
   "KEYCODE_MOVE_HOME", "KEYCODE_MOVE_END", "KEYCODE_PAGE_UP", "KEYCODE_PAGE_DOWN", "KEYCODE_SEARCH", "KEYCODE_CAMERA", "KEYCODE_SYSRQ",
   "KEYCODE_CUT", "KEYCODE_COPY", "KEYCODE_PASTE", "KEYCODE_BRIGHTNESS_UP", "KEYCODE_BRIGHTNESS_DOWN", "KEYCODE_ASSIST", "KEYCODE_ALL_APPS"])])
for kid, kname, kc, kdesc in [
    ("home", "Home", "KEYCODE_HOME", "Go to the home screen."),
    ("back", "Back", "KEYCODE_BACK", "Back button."),
    ("recents", "Recent apps", "KEYCODE_APP_SWITCH", "Open the recent apps / overview screen."),
    ("power", "Power button", "KEYCODE_POWER", "Press the power button (toggles screen)."),
    ("wake", "Wake screen", "KEYCODE_WAKEUP", "Turn the screen on (does nothing if already on)."),
    ("sleep", "Sleep screen", "KEYCODE_SLEEP", "Turn the screen off."),
    ("menu_unlock", "Menu / dismiss keyguard", "KEYCODE_MENU", "Menu key - also dismisses a swipe-only lock screen."),
    ("vol_up", "Volume up", "KEYCODE_VOLUME_UP", "Raise volume."),
    ("vol_down", "Volume down", "KEYCODE_VOLUME_DOWN", "Lower volume."),
    ("vol_mute", "Mute", "KEYCODE_VOLUME_MUTE", "Toggle mute."),
    ("play_pause", "Play / pause media", "KEYCODE_MEDIA_PLAY_PAUSE", "Toggle playback in the current media app."),
    ("next", "Next track", "KEYCODE_MEDIA_NEXT", "Skip to the next track."),
    ("prev", "Previous track", "KEYCODE_MEDIA_PREVIOUS", "Go to the previous track."),
    ("screenshot_key", "Screenshot (on phone)", "KEYCODE_SYSRQ", "Take a screenshot saved on the phone, as if pressing power+vol down."),
]:
    C(kid, CAT, kname, kdesc, f"shell input keyevent {kc}")
C("unlock_swipe", CAT, "Wake & swipe up", "Wake the screen and swipe up (unlocks if no PIN; otherwise shows PIN pad).",
  ["shell input keyevent KEYCODE_WAKEUP", 'shell s=$(wm size | tail -1 | grep -oE "[0-9]+x[0-9]+"); w=${s%x*}; h=${s#*x}; input swipe $((w/2)) $((h*85/100)) $((w/2)) $((h*25/100)) 200'])
C("notif_open", CAT, "Open notification shade", "Pull down notifications.", "shell cmd statusbar expand-notifications")
C("qs_open", CAT, "Open quick settings", "Pull down the full quick settings panel.", "shell cmd statusbar expand-settings")
C("shade_close", CAT, "Close shade", "Collapse notifications / quick settings.", "shell cmd statusbar collapse")
C("vibrate", CAT, "Vibrate", "Vibrate the phone for N ms (find-my-phone style test).", "shell cmd vibrator_manager synced -f oneshot {ms}",
  [P("ms", "Milliseconds", "int", "500")])

# ───────────────────────── Apps & Packages ─────────────────────────
CAT = "Apps & Packages"
C("pkgs_user", CAT, "List installed apps (yours)", "Third-party (user-installed) packages.", "shell pm list packages -3 | sed 's/package://' | sort")
C("pkgs_all", CAT, "List all packages", "Every package including system apps.", "shell pm list packages | sed 's/package://' | sort")
C("pkgs_system", CAT, "List system packages", "Preinstalled system packages.", "shell pm list packages -s | sed 's/package://' | sort")
C("pkgs_disabled", CAT, "List disabled packages", "Packages that are currently disabled.", "shell pm list packages -d | sed 's/package://' | sort")
C("pkgs_search", CAT, "Search packages", "Find packages whose name contains text.", "shell pm list packages | sed 's/package://' | grep -i {q} | sort",
  [P("q", "Contains", default="google")])
C("pkgs_paths", CAT, "Apps with APK paths", "User apps along with their APK file location.", "shell pm list packages -3 -f")
C("install", CAT, "Install APK", "Install (or update) an APK from this computer.", "install -r {apk}", [P("apk", "APK file", "file_open")])
C("install_g", CAT, "Install APK + grant perms", "Install and automatically grant all runtime permissions.", "install -r -g {apk}", [P("apk", "APK file", "file_open")])
C("install_downgrade", CAT, "Install APK (allow downgrade)", "Install over a newer version (debuggable apps only usually).", "install -r -d {apk}", [P("apk", "APK file", "file_open")])
C("install_multi", CAT, "Install split APKs", "Install a set of split APKs (base + config splits) selected from a folder.", special="install_multi",
  params=[P("dir", "Folder with .apk files", "dir")])
C("uninstall", CAT, "Uninstall app", "Completely remove an app and its data.", "uninstall {pkg}", [PKG], danger="The app and all its data will be removed.")
C("uninstall_keep", CAT, "Uninstall (keep data)", "Remove the app but keep its data and cache.", "shell cmd package uninstall -k {pkg}", [PKG],
  danger="The app will be removed (data kept).")
C("debloat", CAT, "Remove system app for user", "Uninstall a preinstalled/bloatware app for the current user (reversible with 'Restore removed system app').",
  "shell pm uninstall -k --user 0 {pkg}", [PKG], danger="Removing core system packages can break the phone. Only remove apps you recognise.")
C("restore_sys", CAT, "Restore removed system app", "Reinstall a system app previously removed for user 0.", "shell cmd package install-existing {pkg}", [PKG])
C("disable", CAT, "Disable app", "Disable an app without uninstalling (it disappears from launcher).", "shell pm disable-user --user 0 {pkg}", [PKG],
  danger="Disabling system components can cause instability.")
C("enable", CAT, "Enable app", "Re-enable a disabled app.", "shell pm enable {pkg}", [PKG])
C("launch", CAT, "Launch app", "Open an app's main screen.", "shell monkey -p {pkg} -c android.intent.category.LAUNCHER 1 2>&1 | grep -E 'injected|No activities|rror' || true", [PKG])
C("force_stop", CAT, "Force stop app", "Kill an app immediately.", "shell am force-stop {pkg}", [PKG])
C("clear_data", CAT, "Clear app data", "Wipe all data of an app (like a fresh install).", "shell pm clear {pkg}", [PKG], danger="All app data (logins, settings, files) will be erased.")
C("clear_cache", CAT, "Trim all app caches", "Ask the system to free cache space from all apps.", "shell pm trim-caches 999G && echo done")
C("app_info", CAT, "App details", "Full package dump: version, permissions, activities, install time...", "shell dumpsys package {pkg}", [PKG])
C("app_version", CAT, "App version", "Version name/code and install/update time.", "shell dumpsys package {pkg} | grep -E 'versionName|versionCode|firstInstallTime|lastUpdateTime|installerPackageName' | sort -u", [PKG])
C("apk_path", CAT, "APK location", "Where the app's APK(s) are stored on the device.", "shell pm path {pkg}", [PKG])
C("pull_apk", CAT, "Extract APK → PC", "Copy an installed app's APK(s) to a folder on this computer (backup / sideload elsewhere).", special="pull_apk",
  params=[PKG, P("dir", "Save into folder", "dir")])
C("perms_app", CAT, "App permissions", "Requested and granted permissions for an app.", "shell dumpsys package {pkg} | grep -E 'permission|granted=' ", [PKG])
C("grant", CAT, "Grant permission", "Grant a runtime permission, e.g. android.permission.CAMERA.", "shell pm grant {pkg} {perm}",
  [PKG, P("perm", "Permission", default="android.permission.POST_NOTIFICATIONS")])
C("revoke", CAT, "Revoke permission", "Revoke a runtime permission.", "shell pm revoke {pkg} {perm}",
  [PKG, P("perm", "Permission", default="android.permission.CAMERA")])
C("perms_all", CAT, "All permissions (grouped)", "Every permission defined on the device, by group.", "shell pm list permissions -g")
C("appops", CAT, "App ops", "Low-level operation permissions for an app (background run, clipboard, etc).", "shell appops get {pkg}", [PKG])
C("appops_set", CAT, "Set app op", "Change an app op, e.g. RUN_IN_BACKGROUND deny.", "shell appops set {pkg} {op} {mode}",
  [PKG, P("op", "Op", default="RUN_IN_BACKGROUND"), P("mode", "Mode", "choice", "deny", ["allow", "deny", "ignore", "default", "foreground"])])
C("app_settings", CAT, "Open app's settings page", "Open the system App Info screen for a package.",
  "shell am start -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:{pkg}", [PKG])
C("play_store", CAT, "Open in Play Store", "Open an app's Play Store page.", "shell am start -a android.intent.action.VIEW -d market://details?id={pkg}", [PKG])
C("app_mem", CAT, "App memory usage", "Detailed RAM usage of an app's process.", "shell dumpsys meminfo {pkg}", [PKG])
C("standby", CAT, "Set standby bucket", "Control how aggressively the system restricts an app in background.", "shell am set-standby-bucket {pkg} {b}",
  [PKG, P("b", "Bucket", "choice", "active", ["active", "working_set", "frequent", "rare", "restricted"])])
C("compile", CAT, "Optimise app (AOT compile)", "Compile an app ahead-of-time for speed.", "shell cmd package compile -m speed -f {pkg}", [PKG])
C("home_app", CAT, "Default launcher", "Which app is the current home screen.", "shell cmd package resolve-activity --brief -c android.intent.category.HOME -a android.intent.action.MAIN | tail -1")
C("kill_bg", CAT, "Kill background apps", "Kill all background processes that are safe to kill.", "shell am kill-all && echo done")
C("monkey", CAT, "Monkey test", "Send N random UI events to an app (stress test).", "shell monkey -p {pkg} -v {n}", [PKG, P("n", "Events", "int", "200")],
  danger="Random taps can do anything inside the app (send messages, buy things...).")

# ───────────────────────── Open / Intents ─────────────────────────
CAT = "Open & Intents"
C("url", CAT, "Open URL", "Open a web page (or any link) on the phone.", "shell am start -a android.intent.action.VIEW -d {url}", [P("url", "URL", default="https://www.google.com")])
SETTINGS_PAGES = ["android.settings.SETTINGS", "android.settings.WIFI_SETTINGS", "android.settings.BLUETOOTH_SETTINGS",
                  "android.settings.APPLICATION_DEVELOPMENT_SETTINGS", "android.settings.DISPLAY_SETTINGS", "android.settings.SOUND_SETTINGS",
                  "android.settings.LOCATION_SOURCE_SETTINGS", "android.settings.SECURITY_SETTINGS", "android.settings.PRIVACY_SETTINGS",
                  "android.settings.ACCESSIBILITY_SETTINGS", "android.settings.DATE_SETTINGS", "android.settings.LOCALE_SETTINGS",
                  "android.settings.INTERNAL_STORAGE_SETTINGS", "android.settings.DEVICE_INFO_SETTINGS", "android.settings.APPLICATION_SETTINGS",
                  "android.settings.MANAGE_ALL_APPLICATIONS_SETTINGS", "android.settings.NFC_SETTINGS", "android.settings.AIRPLANE_MODE_SETTINGS",
                  "android.settings.DATA_ROAMING_SETTINGS", "android.settings.ZEN_MODE_SETTINGS", "android.intent.action.POWER_USAGE_SUMMARY",
                  "android.settings.BATTERY_SAVER_SETTINGS", "android.settings.CAST_SETTINGS", "android.settings.INPUT_METHOD_SETTINGS",
                  "android.settings.SYNC_SETTINGS", "android.settings.USER_DICTIONARY_SETTINGS", "android.settings.WIRELESS_SETTINGS"]
C("settings_page", CAT, "Open a Settings screen", "Jump straight to a specific Settings page.", "shell am start -a {page}",
  [P("page", "Page", "choice", SETTINGS_PAGES[0], SETTINGS_PAGES)])
C("dial", CAT, "Open dialer with number", "Opens the dialer pre-filled (does not call).", "shell am start -a android.intent.action.DIAL -d tel:{num}", [P("num", "Number")])
C("call", CAT, "Place a phone call", "Immediately calls a number.", "shell am start -a android.intent.action.CALL -d tel:{num}", [P("num", "Number")],
  danger="This will actually place a call.")
C("hangup", CAT, "End call", "Hang up the current call.", "shell input keyevent KEYCODE_ENDCALL")
C("sms_compose", CAT, "Compose SMS", "Open the messaging app with a draft (you still press send).",
  "shell am start -a android.intent.action.SENDTO -d sms:{num} --es sms_body {body}", [P("num", "Number"), P("body", "Message")])
C("email", CAT, "Compose email", "Open the mail app with a draft.",
  "shell am start -a android.intent.action.SENDTO -d mailto:{to} --es android.intent.extra.SUBJECT {subj} --es android.intent.extra.TEXT {body}",
  [P("to", "To"), P("subj", "Subject"), P("body", "Body")])
C("share_text", CAT, "Share text", "Open the share sheet with some text.",
  "shell am start -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT {text}", [P("text", "Text")])
C("maps", CAT, "Search in Maps", "Open the map app at a search query or address.", "shell am start -a android.intent.action.VIEW -d geo:0,0?q={q}",
  [P("q", "Place / address", default="coffee")])
C("navigate", CAT, "Navigate to", "Start Google Maps navigation to a destination.", "shell am start -a android.intent.action.VIEW -d google.navigation:q={q}",
  [P("q", "Destination")])
C("web_search", CAT, "Web search", "Run a search on the phone.", "shell am start -a android.intent.action.WEB_SEARCH --es query {q}", [P("q", "Query")])
C("camera", CAT, "Open camera (photo)", "Launch the camera in photo mode.", "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
C("camera_video", CAT, "Open camera (video)", "Launch the camera in video mode.", "shell am start -a android.media.action.VIDEO_CAMERA")
C("alarm", CAT, "Set alarm", "Create an alarm in the clock app.",
  "shell am start -a android.intent.action.SET_ALARM --ei android.intent.extra.alarm.HOUR {h} --ei android.intent.extra.alarm.MINUTES {m} --es android.intent.extra.alarm.MESSAGE {msg} --ez android.intent.extra.alarm.SKIP_UI true",
  [P("h", "Hour (0-23)", "int", "7"), P("m", "Minute", "int", "0"), P("msg", "Label", default="Alarm")])
C("timer", CAT, "Start timer", "Start a countdown timer.",
  "shell am start -a android.intent.action.SET_TIMER --ei android.intent.extra.alarm.LENGTH {s} --es android.intent.extra.alarm.MESSAGE {msg} --ez android.intent.extra.alarm.SKIP_UI true",
  [P("s", "Seconds", "int", "300"), P("msg", "Label", default="Timer")])
C("start_activity", CAT, "Start activity (component)", "Start a specific activity, e.g. com.android.settings/.Settings.", "shell am start -n {comp}",
  [P("comp", "package/.Activity", default="com.android.settings/.Settings")])
C("start_intent", CAT, "Start custom intent", "am start with your own arguments (action, data, extras...).", "shell am start {args}",
  [P("args", "Arguments (raw)", "raw", "-a android.intent.action.VIEW -d https://example.com")])
C("broadcast", CAT, "Send broadcast", "Send a broadcast intent.", "shell am broadcast -a {action}", [P("action", "Action", default="android.intent.action.MAIN")])
C("recents_list", CAT, "Recent tasks", "Recently used tasks/apps.", "shell dumpsys activity recents | grep -E 'Recent #|realActivity' | head -60")

# ───────────────────────── Files & Storage ─────────────────────────
CAT = "Files & Storage"
C("ls", CAT, "List folder", "List files in a directory on the phone (/sdcard is your internal storage).", "shell ls -la {path}", [P("path", "Path", default="/sdcard/")])
C("push", CAT, "Copy file PC → phone", "Upload a file from this computer to the phone.", "push {src} {dst}",
  [P("src", "Local file", "file_open"), P("dst", "Phone destination", default="/sdcard/Download/")])
C("push_dir", CAT, "Copy folder PC → phone", "Upload an entire folder.", "push {src} {dst}", [P("src", "Local folder", "dir"), P("dst", "Phone destination", default="/sdcard/Download/")])
C("pull", CAT, "Copy file/folder phone → PC", "Download a file or folder from the phone.", "pull {src} {dst}",
  [P("src", "Phone path", default="/sdcard/Download/"), P("dst", "Local folder", "dir")])
C("pull_camera", CAT, "Download camera photos", "Copy the whole DCIM/Camera folder to this computer.", "pull /sdcard/DCIM/Camera {dst}", [P("dst", "Local folder", "dir")])
C("pull_screenshots", CAT, "Download screenshots", "Copy the phone's Screenshots folder.", "pull /sdcard/Pictures/Screenshots {dst}", [P("dst", "Local folder", "dir")])
C("latest_photos", CAT, "Latest photos", "Newest 20 files in the camera folder.", "shell ls -lt /sdcard/DCIM/Camera | head -21")
C("downloads", CAT, "Downloads folder", "Files in Download, newest first.", "shell ls -lt /sdcard/Download | head -50")
C("cat", CAT, "Show file contents", "Print a text file from the phone.", "shell cat {path}", [P("path", "Path", default="/sdcard/")])
C("mkdir", CAT, "Create folder", "Make a directory (with parents).", "shell mkdir -p {path}", [P("path", "Path", default="/sdcard/NewFolder")])
C("mv", CAT, "Move / rename", "Move or rename a file on the phone.", "shell mv {src} {dst}", [P("src", "From"), P("dst", "To")])
C("cp", CAT, "Copy on phone", "Copy a file/folder on the phone.", "shell cp -r {src} {dst}", [P("src", "From"), P("dst", "To")])
C("rm", CAT, "Delete file / folder", "Permanently delete a path on the phone.", "shell rm -rf {path}", [P("path", "Path")],
  danger="Deleted files cannot be recovered.")
C("du", CAT, "Folder size", "Size of a folder (and its biggest children).", "shell du -sh {path}/* 2>/dev/null | sort -h | tail -30; du -sh {path}",
  [P("path", "Path", default="/sdcard")])
C("find", CAT, "Find files", "Search by name (wildcards ok, e.g. *.pdf).", "shell find {path} -iname {pat} 2>/dev/null | head -200",
  [P("path", "Search in", default="/sdcard"), P("pat", "Name pattern", default="*.pdf")])
C("storage", CAT, "Storage summary", "Disk usage by category (apps, photos, etc).", "shell dumpsys diskstats")
C("media_scan", CAT, "Rescan media", "Make newly pushed photos/music show up in gallery apps.",
  "shell content call --method scan_volume --uri content://media --arg external_primary")

# ───────────────────────── Network ─────────────────────────
CAT = "Network & Wireless"
C("ip", CAT, "IP addresses", "Network interfaces and addresses.", "shell ip -brief addr 2>/dev/null || ip addr")
C("wifi_status", CAT, "Wi-Fi status", "Connected network, signal, speed.", "shell cmd wifi status")
C("wifi_scan", CAT, "Scan Wi-Fi networks", "Nearby networks visible to the phone.", ["shell cmd wifi start-scan", "shell sleep 3; cmd wifi list-scan-results"])
C("wifi_saved", CAT, "Saved Wi-Fi networks", "Networks the phone remembers.", "shell cmd wifi list-networks")
C("wifi_connect", CAT, "Connect to Wi-Fi", "Join a network (security: open / wpa2 / wpa3).", "shell cmd wifi connect-network {ssid} {sec} {pw}",
  [P("ssid", "SSID"), P("sec", "Security", "choice", "wpa2", ["wpa2", "wpa3", "open"]), P("pw", "Password")],
  danger="Switching networks may drop this wireless ADB connection.")
C("wifi_toggle", CAT, "Wi-Fi on/off", "Enable or disable Wi-Fi.", "shell svc wifi {v}", [P("v", "Action", "choice", "enable", ["enable", "disable"])],
  danger="Disabling Wi-Fi WILL disconnect wireless ADB - you'll need to re-enable Wi-Fi on the phone by hand.")
C("data_toggle", CAT, "Mobile data on/off", "Enable or disable cellular data.", "shell svc data {v}", [P("v", "Action", "choice", "enable", ["enable", "disable"])])
C("airplane", CAT, "Airplane mode", "Turn airplane mode on/off.", "shell cmd connectivity airplane-mode {v}", [P("v", "Action", "choice", "disable", ["enable", "disable"])],
  danger="Airplane mode usually turns Wi-Fi off and will disconnect wireless ADB.")
C("bt_toggle", CAT, "Bluetooth on/off", "Enable or disable Bluetooth.", "shell svc bluetooth {v}", [P("v", "Action", "choice", "enable", ["enable", "disable"])])
C("bt_info", CAT, "Bluetooth devices", "Bluetooth adapter state and bonded devices.", "shell dumpsys bluetooth_manager | grep -iE 'state|name|address|Bonded|connected' | head -60")
C("nfc_toggle", CAT, "NFC on/off", "Enable or disable NFC.", "shell svc nfc {v}", [P("v", "Action", "choice", "enable", ["enable", "disable"])])
C("location_toggle", CAT, "Location on/off", "Enable or disable location services.", "shell cmd location set-location-enabled {v}", [P("v", "Enabled", "choice", "true", ["true", "false"])])
C("ping", CAT, "Ping", "Ping a host from the phone.", "shell ping -c 4 {host}", [P("host", "Host", default="8.8.8.8")])
C("netstat", CAT, "Open connections", "Network sockets and listening ports.", "shell netstat -tunp 2>/dev/null | head -80")
C("private_dns", CAT, "Private DNS", "Set Private DNS mode: off / opportunistic / hostname (e.g. dns.google).",
  ["shell settings put global private_dns_mode {mode}", "shell settings put global private_dns_specifier {host}"],
  [P("mode", "Mode", "choice", "hostname", ["off", "opportunistic", "hostname"]), P("host", "Hostname", default="dns.google")])
C("data_usage", CAT, "Network usage stats", "Data usage statistics.", "shell dumpsys netstats | head -120")
C("connectivity", CAT, "Connectivity details", "Active networks, DNS servers, validation.", "shell dumpsys connectivity | head -150")
C("forward", CAT, "Port forward PC → phone", "Make localhost:<local> on this PC reach a port on the phone.", "forward tcp:{local} tcp:{remote}",
  [P("local", "PC port", "int", "8080"), P("remote", "Phone port", "int", "8080")])
C("reverse", CAT, "Port reverse phone → PC", "Make localhost:<remote> on the phone reach a port on this PC (great for dev servers).",
  "reverse tcp:{remote} tcp:{local}", [P("remote", "Phone port", "int", "3000"), P("local", "PC port", "int", "3000")])
C("forward_list", CAT, "List forwards", "Active port forwards and reverses.", ["forward --list", "reverse --list"])
C("forward_clear", CAT, "Remove all forwards", "Remove every forward and reverse rule.", ["forward --remove-all", "reverse --remove-all"])

# ───────────────────────── Sound & Notifications ─────────────────────────
CAT = "Sound & Notifications"
C("volume", CAT, "Set volume", "Set a stream's volume (music=3, ring=2, alarm=4, notification=5, call=0).",
  "shell cmd media_session volume --show --stream {stream} --set {v}",
  [P("stream", "Stream", "choice", "3", ["3", "2", "4", "5", "0", "1"]), P("v", "Level (0-25ish)", "int", "8")])
C("volume_get", CAT, "Get volume", "Current volume of a stream.", "shell cmd media_session volume --stream {stream} --get",
  [P("stream", "Stream", "choice", "3", ["3", "2", "4", "5", "0", "1"])])
C("dnd", CAT, "Do Not Disturb", "Set DND: on / priority / alarms / off.", "shell cmd notification set_dnd {v}", [P("v", "Mode", "choice", "on", ["on", "priority", "alarms", "off"])])
C("notifs", CAT, "Current notifications", "Titles and text of notifications currently showing.",
  "shell dumpsys notification --noredact | grep -E '^ +NotificationRecord|android.title=|android.text=|android.bigText=' | sed -E 's/.*NotificationRecord.* pkg=([^ ]+).*/--- \\1/; s/^ *//'")
C("notif_post", CAT, "Post a test notification", "Show a notification on the phone (handy as a PC → phone message).",
  "shell cmd notification post -S bigtext -t {title} pctag {text}", [P("title", "Title", default="From PC"), P("text", "Text", default="Hello!")])
C("media_now", CAT, "Now playing", "Active media sessions (what's playing, which app).", "shell dumpsys media_session | grep -E 'package=|state=|metadata' | head -40")
C("audio_info", CAT, "Audio state", "Audio routing, volumes, focus.", "shell dumpsys audio | head -150")
C("call_log", CAT, "Call log", "Recent calls (may be blocked by permissions on newer Android).",
  "shell content query --uri content://call_log/calls --projection number:date:duration:type 2>&1 | tail -40")
C("sms_inbox", CAT, "SMS inbox", "Received SMS (may be blocked by permissions on newer Android).",
  "shell content query --uri content://sms/inbox --projection address:date:body 2>&1 | tail -40")
C("contacts", CAT, "Contacts", "Names and numbers (may be blocked by permissions).",
  "shell content query --uri content://com.android.contacts/data/phones --projection display_name:data1 2>&1 | head -200")

# ───────────────────────── Settings (raw) ─────────────────────────
CAT = "Settings (raw)"
NS = P("ns", "Namespace", "choice", "global", ["global", "system", "secure"])
C("settings_list", CAT, "List settings", "All key/values in a settings namespace.", "shell settings list {ns}", [NS])
C("settings_get", CAT, "Get setting", "Read one setting.", "shell settings get {ns} {key}", [NS, P("key", "Key", default="adb_wifi_enabled")])
C("settings_put", CAT, "Put setting", "Write one setting.", "shell settings put {ns} {key} {value}", [NS, P("key", "Key"), P("value", "Value")],
  danger="Writing wrong values to settings can change system behaviour.")
C("settings_delete", CAT, "Delete setting", "Remove a setting (reverts to default).", "shell settings delete {ns} {key}", [NS, P("key", "Key")])
C("dev_options", CAT, "Developer options on/off", "Show or hide Developer options.", "shell settings put global development_settings_enabled {v}",
  [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("time24", CAT, "24-hour clock", "Use 24h or 12h time format.", "shell settings put system time_12_24 {v}", [P("v", "Format", "choice", "24", ["24", "12"])])
C("auto_time", CAT, "Automatic time", "Use network-provided time.", "shell settings put global auto_time {v}", [P("v", "1=on 0=off", "choice", "1", ["1", "0"])])
C("keyboards", CAT, "List keyboards", "Installed input methods and the current one.", "shell ime list -s; echo; settings get secure default_input_method")
C("set_keyboard", CAT, "Set keyboard", "Switch the active input method (id from 'List keyboards').", "shell ime set {ime}", [P("ime", "IME id")])
C("accounts", CAT, "Accounts", "Accounts signed in on the device.", "shell dumpsys account | grep -E 'Account \\{' | sort -u")

# ───────────────────────── Logs & Debugging ─────────────────────────
CAT = "Logs & Debugging"
C("logcat_tail", CAT, "Recent log lines", "Last N lines of the system log.", "shell logcat -d -t {n}", [P("n", "Lines", "int", "300")])
C("logcat_live", CAT, "Live log (stream)", "Continuously stream the system log. Optional filter is a grep pattern. Press Stop to end.",
  "shell logcat -v time | grep --line-buffered -i -E {filter}", [P("filter", "Filter regex", default=".")], stream=True)
C("logcat_err", CAT, "Errors only", "Recent error-level log lines.", "shell logcat -d -t 2000 '*:E'")
C("logcat_pkg", CAT, "Log for one app", "Recent log lines from a running app's process.",
  "shell pid=$(pidof -s {pkg}); [ -n \"$pid\" ] && logcat -d -t 1000 --pid=$pid || echo 'App is not running'", [PKG])
C("logcat_crash", CAT, "Crash log", "Recent app crashes (crash buffer).", "shell logcat -d -b crash")
C("logcat_events", CAT, "Event log", "System events (activity starts, screen on/off...).", "shell logcat -d -b events -t 300")
C("logcat_clear", CAT, "Clear log", "Clear the log buffers.", "shell logcat -c && echo cleared")
C("bugreport", CAT, "Full bug report → PC", "Create a full diagnostic zip (takes 1-3 minutes).", "bugreport {dst}", [P("dst", "Save folder", "dir")])
C("anr", CAT, "ANR / app-not-responding history", "Recent ANRs and their reasons.", "shell dumpsys activity anr 2>/dev/null | head -100; dumpsys dropbox --print data_app_anr 2>/dev/null | head -100")
C("dropbox", CAT, "Dropbox crash entries", "System crash/ANR records stored by DropBoxManager.", "shell dumpsys dropbox | tail -60")
C("shell_cmd", CAT, "Run shell command", "Run any command on the phone's shell.", "shell {c}", [P("c", "Command", "raw", "ls /sdcard")])

# ───────────────────────── Performance ─────────────────────────
CAT = "Performance & Processes"
C("top", CAT, "Top processes", "Snapshot of the busiest processes.", "shell top -b -n 1 -m 25")
C("top_live", CAT, "Top (live)", "Live updating process list every 2s. Press Stop to end.", "shell top -b -d 2 -m 20", stream=True)
C("ps", CAT, "All processes", "Every running process.", "shell ps -A -o PID,USER,RSS,NAME")
C("cpu", CAT, "CPU usage by app", "Recent CPU load per process.", "shell dumpsys cpuinfo | head -50")
C("mem", CAT, "Memory overview", "System RAM usage summary, biggest apps.", "shell dumpsys meminfo | head -80")
C("gfx", CAT, "App frame stats (jank)", "Rendering performance of an app - janky frames, percentiles.", "shell dumpsys gfxinfo {pkg} | head -60", [PKG])
C("gfx_reset", CAT, "Reset frame stats", "Reset an app's gfxinfo counters before measuring.", "shell dumpsys gfxinfo {pkg} reset", [PKG])
C("procstats", CAT, "Process stats (3h)", "Memory/run time of processes over the last 3 hours.", "shell dumpsys procstats --hours 3 | head -120")
C("usage", CAT, "App usage stats", "Recent app usage events.", "shell dumpsys usagestats | grep -E 'package=' | head -100")
C("vmstat", CAT, "vmstat", "Virtual memory / CPU stats sampled 5 times.", "shell vmstat 1 5")
C("services_running", CAT, "Running services", "Background services currently running.", "shell dumpsys activity services | grep -E 'ServiceRecord' | head -100")
C("jobs", CAT, "Scheduled jobs", "JobScheduler jobs registered by apps.", "shell dumpsys jobscheduler | grep -E 'JOB #|Pending' | head -100")
C("alarms", CAT, "Pending alarms", "AlarmManager alarms that will wake apps.", "shell dumpsys alarm | head -100")

# ───────────────────────── Connection (ADB) ─────────────────────────
CAT = "ADB Connection"
C("devices", CAT, "Connected devices", "All devices adb currently sees.", "devices -l", noserial=True)
C("mdns", CAT, "Discover phones (mDNS)", "Phones on the network with Wireless debugging on. 'pairing' entries only appear while the pairing dialog is open.",
  "mdns services", noserial=True)
C("adb_version", CAT, "ADB version", "Version of the adb binary in use.", "version", noserial=True)
C("disconnect_all", CAT, "Disconnect all", "Drop all wireless connections.", "disconnect", noserial=True)
C("reconnect", CAT, "Reconnect", "Force adb to reconnect to the device.", "reconnect")
C("kill_server", CAT, "Restart adb server", "Kill the adb server (it restarts on next command). Fixes most weird connection issues.",
  ["kill-server", "start-server"], noserial=True)
C("tcpip", CAT, "Enable classic TCP mode (port 5555)", "Switch adbd to legacy TCP mode on a fixed port. Survives toggling Wireless debugging until reboot.",
  "tcpip {port}", [P("port", "Port", "int", "5555")])

# ───────────────────────── Reboot ─────────────────────────
CAT = "Reboot & Power"
C("reboot", CAT, "Reboot", "Restart the phone.", "reboot", danger="Phone will restart. Wireless debugging must be re-enabled manually after boot on most phones.")
C("reboot_recovery", CAT, "Reboot to recovery", "Restart into recovery mode.", "reboot recovery", danger="Phone will reboot into recovery.")
C("reboot_bootloader", CAT, "Reboot to bootloader", "Restart into the bootloader / fastboot.", "reboot bootloader", danger="Phone will reboot into the bootloader.")
C("shutdown", CAT, "Power off", "Shut the phone down.", "shell reboot -p", danger="Phone will power off.")

BY_ID = {c.id: c for c in COMMANDS}
assert len(BY_ID) == len(COMMANDS), "duplicate command ids"
CATEGORIES = list(dict.fromkeys(c.cat for c in COMMANDS))
