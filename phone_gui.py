"""Tkinter GUI for phonectl. Launch with `./phone` (no arguments)."""
import json
import queue
import re
import shlex
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

import commands as catalog
import phonectl as pc

BG, PANEL, FG, MUTED, ACCENT, OK, BAD, WARN = "#1e1f24", "#26282e", "#e6e6e6", "#9aa0a6", "#4f8cff", "#3ec46d", "#ff5c5c", "#ffb347"
MONO = ("DejaVu Sans Mono", 10)
QUICK = [("⌂ Home", "home"), ("◀ Back", "back"), ("▢ Recents", "recents"), ("☀ Wake", "wake"), ("☾ Sleep", "sleep"),
         ("Vol +", "vol_up"), ("Vol −", "vol_down"), ("▶‖", "play_pause"), ("Shade", "notif_open"),
         ("Screenshot", "screenshot"), ("Snapshot view", None), ("UI list", "ui_dump")]


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.serial = None
        self.packages = []
        self.stop = None
        self.current = None
        self.param_widgets = {}
        self.history, self.hist_i = [], 0
        root.title("Phone Control - wireless ADB")
        root.geometry("1280x820")
        root.configure(bg=BG)
        self._style()
        self._build()
        self._fill_tree()
        root.after(50, self._pump)
        self.bg(self._connect_job, quiet=True)
        root.after(6000, self._poll_status)

    # ───────── styling ─────────
    def _style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, bordercolor="#3a3d45", lightcolor=BG, darkcolor=BG)
        s.configure("TButton", background="#33363e", foreground=FG, padding=(8, 4))
        s.map("TButton", background=[("active", "#41454f"), ("disabled", "#2a2c31")], foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background=ACCENT, foreground="white")
        s.map("Accent.TButton", background=[("active", "#6a9eff")])
        s.configure("Danger.TButton", background="#7a2e2e", foreground="white")
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24, borderwidth=0)
        s.map("Treeview", background=[("selected", "#34507f")])
        s.configure("TEntry", foreground=FG, insertcolor=FG)
        s.configure("TCombobox", foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Title.TLabel", font=("TkDefaultFont", 15, "bold"))
        s.configure("Warn.TLabel", foreground=WARN)
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.configure("TPanedwindow", background=BG)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    # ───────── layout ─────────
    def _build(self):
        r = self.root
        top = ttk.Frame(r, padding=(10, 8))
        top.pack(fill="x")
        self.dot = tk.Label(top, text="●", fg=BAD, bg=BG, font=("TkDefaultFont", 16))
        self.dot.pack(side="left")
        self.status = ttk.Label(top, text="Not connected", width=46)
        self.status.pack(side="left", padx=(4, 12))
        ttk.Label(top, text="Device:", style="Muted.TLabel").pack(side="left")
        self.dev_var = tk.StringVar()
        self.dev_box = ttk.Combobox(top, textvariable=self.dev_var, width=34, state="readonly")
        self.dev_box.pack(side="left", padx=4)
        self.dev_box.bind("<<ComboboxSelected>>", lambda e: self._select_device())
        ttk.Button(top, text="⚡ Connect", style="Accent.TButton", command=lambda: self.bg(self._connect_job)).pack(side="left", padx=3)
        ttk.Button(top, text="Pair new phone…", command=self._pair_dialog).pack(side="left", padx=3)
        ttk.Button(top, text="Disconnect", command=lambda: self.bg(self._disconnect_job)).pack(side="left", padx=3)
        ttk.Button(top, text="↻", width=3, command=lambda: self.bg(self._refresh_job)).pack(side="left", padx=3)

        quick = ttk.Frame(r, padding=(10, 0, 10, 6))
        quick.pack(fill="x")
        ttk.Button(quick, text="▶ Live screen", style="Accent.TButton", padding=(10, 3),
                   command=lambda: self.run_cmd(catalog.BY_ID["mirror"], quick=True)).pack(side="left")
        ttk.Button(quick, text="⚙", width=-2, padding=(6, 3),
                   command=lambda: self.goto("mirror")).pack(side="left", padx=(1, 2))
        ttk.Button(quick, text="⌨ Key mapper", padding=(6, 3), command=self.open_keymapper).pack(side="left", padx=(0, 8))
        for label, cid in QUICK:
            cmd = self._remote_view if cid is None else (lambda c=cid: self.run_cmd(catalog.BY_ID[c], quick=True))
            ttk.Button(quick, text=label, command=cmd, padding=(6, 3), width=-len(label)).pack(side="left", padx=1)

        cust = ttk.Frame(r, padding=(10, 6))
        cust.pack(fill="x", side="bottom")
        main = ttk.Panedwindow(r, orient="horizontal")
        main.pack(fill="both", expand=True, padx=10)

        left = ttk.Frame(main)
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._fill_tree())
        se = ttk.Entry(left, textvariable=self.search)
        se.pack(fill="x", pady=(0, 4))
        se.insert(0, "")
        ttk.Label(left, text=f"search {len(catalog.COMMANDS)} commands  ·  orange = asks first", style="Muted.TLabel").pack(anchor="w")
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, show="tree", selectmode="browse")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("cat", foreground=ACCENT, font=("TkDefaultFont", 10, "bold"))
        self.tree.tag_configure("danger", foreground=WARN)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self.tree.bind("<Double-1>", lambda e: self._run_current())
        self.tree.bind("<Return>", lambda e: self._run_current())
        main.add(left, weight=1)

        right = ttk.Frame(main)
        self.detail = ttk.Frame(right, padding=(12, 4))
        self.detail.pack(fill="x")
        outf = ttk.Frame(right, padding=(12, 4))
        bar = ttk.Frame(outf)
        bar.pack(fill="x")
        ttk.Label(bar, text="Output", style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Clear", command=lambda: self.out.delete("1.0", "end")).pack(side="right", padx=2)
        ttk.Button(bar, text="Save…", command=self._save_output).pack(side="right", padx=2)
        ttk.Button(bar, text="Copy all", command=self._copy_output).pack(side="right", padx=2)
        self.find_var = tk.StringVar()
        fe = ttk.Entry(bar, textvariable=self.find_var, width=22)
        fe.pack(side="right", padx=6)
        fe.bind("<Return>", lambda e: self._find())
        ttk.Label(bar, text="find:", style="Muted.TLabel").pack(side="right")
        self.autoscroll = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="autoscroll", variable=self.autoscroll).pack(side="right", padx=6)
        self.out = ScrolledText(outf, bg="#121316", fg=FG, insertbackground=FG, font=MONO, wrap="none", relief="flat", padx=8, pady=6)
        self.out.pack(fill="both", expand=True, pady=(4, 0))
        self.out.tag_configure("cmd", foreground=ACCENT)
        self.out.tag_configure("err", foreground=BAD)
        self.out.tag_configure("ok", foreground=OK)
        self.out.tag_configure("find", background="#665500")
        outf.pack(fill="both", expand=True)
        main.add(right, weight=3)

        ttk.Label(cust, text="adb", style="Muted.TLabel").pack(side="left")
        self.custom = ttk.Entry(cust, font=MONO)
        self.custom.pack(side="left", fill="x", expand=True, padx=6)
        self.custom.bind("<Return>", lambda e: self._run_custom())
        self.custom.bind("<Up>", lambda e: self._hist(-1))
        self.custom.bind("<Down>", lambda e: self._hist(1))
        ttk.Button(cust, text="Run", style="Accent.TButton", command=self._run_custom).pack(side="left")
        ttk.Label(cust, text="e.g.  shell ls /sdcard   ·   install app.apk   ·   shell dumpsys battery",
                  style="Muted.TLabel").pack(side="left", padx=8)
        self._show_welcome()

    # ───────── command tree ─────────
    def _fill_tree(self):
        q = self.search.get().lower().strip()
        self.tree.delete(*self.tree.get_children())
        for cat in catalog.CATEGORIES:
            items = [c for c in catalog.COMMANDS if c.cat == cat and (not q or q in (c.name + " " + c.desc + " " + c.id + " " + c.cat).lower())]
            if not items:
                continue
            node = self.tree.insert("", "end", iid="cat:" + cat, text=f"{cat}  ({len(items)})", open=bool(q), tags=("cat",))
            for c in items:
                self.tree.insert(node, "end", iid=c.id, text=("⚠ " if c.danger else "") + c.name, tags=("danger",) if c.danger else ())

    def _on_select(self):
        sel = self.tree.selection()
        if not sel:
            return
        if sel[0].startswith("cat:"):
            item = sel[0]
            self.tree.item(item, open=not self.tree.item(item, "open"))
            return
        self._show_detail(catalog.BY_ID[sel[0]])

    def _clear_detail(self):
        for w in self.detail.winfo_children():
            w.destroy()
        self.param_widgets = {}

    def _show_welcome(self):
        self._clear_detail()
        ttk.Label(self.detail, text="Phone Control", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.detail, style="Muted.TLabel", justify="left", wraplength=760, text=(
            "Pick a command on the left to see what it does, fill in any fields and press Run (or double-click it).\n"
            "First time with a phone? Click 'Pair new phone…'. After that the app finds and connects to the phone automatically "
            "whenever Wireless debugging is on.\n"
            "You can also type any adb command in the bar at the bottom.")).pack(anchor="w", pady=6)

    def _show_detail(self, c):
        self.current = c
        self._clear_detail()
        d = self.detail
        ttk.Label(d, text=c.name, style="Title.TLabel").pack(anchor="w")
        ttk.Label(d, text=f"{c.cat}  ·  id: {c.id}", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(d, text=c.desc, wraplength=760, justify="left").pack(anchor="w", pady=(6, 4))
        if c.danger:
            ttk.Label(d, text="⚠ " + c.danger, style="Warn.TLabel", wraplength=760).pack(anchor="w", pady=(0, 4))
        saved = pc.saved_values(c.id)
        if c.params:
            g = ttk.Frame(d)
            g.pack(anchor="w", fill="x", pady=4)
            for i, p in enumerate(c.params):
                ttk.Label(g, text=p.label + ":").grid(row=i, column=0, sticky="e", padx=(0, 6), pady=2)
                var = tk.StringVar(value=saved.get(p.name, p.default))
                var.trace_add("write", lambda *a: self._update_preview())
                if p.kind == "choice":
                    w = ttk.Combobox(g, textvariable=var, values=p.choices, width=48)
                elif p.kind == "package":
                    w = ttk.Combobox(g, textvariable=var, values=self.packages, width=48)
                    w.bind("<KeyRelease>", lambda e, w=w, v=var: w.configure(values=[x for x in self.packages if v.get().lower() in x.lower()]))
                    w.bind("<Button-1>", lambda e: self._ensure_packages())
                else:
                    w = ttk.Entry(g, textvariable=var, width=50)
                w.grid(row=i, column=1, sticky="w", pady=2)
                w.bind("<Return>", lambda e: self._run_current())
                if p.kind in ("file_open", "file_save", "dir"):
                    ttk.Button(g, text="Browse…", command=lambda p=p, v=var: self._browse(p, v)).grid(row=i, column=2, padx=4)
                if p.kind == "package":
                    ttk.Button(g, text="↻ apps", command=lambda: self.bg(self._load_packages_job, True)).grid(row=i, column=2, padx=4)
                    if i == 0:
                        w.focus_set()
                self.param_widgets[p.name] = var
            self._ensure_packages()
        self.preview = tk.Text(d, height=2, bg="#121316", fg=MUTED, font=MONO, relief="flat", wrap="word", padx=6, pady=4)
        self.preview.pack(fill="x", pady=(6, 4))
        self._update_preview()
        b = ttk.Frame(d)
        b.pack(anchor="w", pady=(2, 6))
        ttk.Button(b, text="▶ Run", style="Danger.TButton" if c.danger else "Accent.TButton", command=self._run_current).pack(side="left")
        self.stop_btn = ttk.Button(b, text="■ Stop", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        ttk.Button(b, text="Copy command", command=self._copy_cmd).pack(side="left")
        ttk.Button(b, text="Copy CLI", command=self._copy_cli).pack(side="left", padx=6)
        if c.params:
            ttk.Button(b, text="Reset to defaults", command=self._reset_params).pack(side="left")
            ttk.Label(d, text="Your choices are remembered" + (" and used by the ▶ Live screen button." if c.id == "mirror" else "."),
                      style="Muted.TLabel").pack(anchor="w")

    def _reset_params(self):
        for p in self.current.params:
            if p.name in self.param_widgets:
                self.param_widgets[p.name].set(p.default)

    def open_keymapper(self):
        if getattr(self, "keymap_win", None) and self.keymap_win.w.winfo_exists():
            self.keymap_win.w.lift()
        else:
            self.keymap_win = KeymapEditor(self)

    def goto(self, cmd_id):
        """Show a command's details/options, e.g. the ⚙ button next to Live screen."""
        self.search.set("")
        c = catalog.BY_ID[cmd_id]
        self.tree.item("cat:" + c.cat, open=True)
        self.tree.selection_set(cmd_id)
        self.tree.see(cmd_id)
        self._show_detail(c)

    def _values(self):
        return {k: v.get() for k, v in self.param_widgets.items()}

    def _update_preview(self):
        if not self.current or not hasattr(self, "preview"):
            return
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", pc.preview(self.current, self._values()))
        self.preview.configure(state="disabled")

    def _browse(self, p, var):
        if p.kind == "file_open":
            v = filedialog.askopenfilename(parent=self.root)
        elif p.kind == "file_save":
            v = filedialog.asksaveasfilename(parent=self.root, initialdir=str(pc.CAPTURES))
        else:
            v = filedialog.askdirectory(parent=self.root)
        if v:
            var.set(v)

    def _copy_cmd(self):
        self._clip(pc.preview(self.current, self._values()))

    def _copy_cli(self):
        c = self.current
        kv = " ".join(f"{k}={shlex.quote(v)}" for k, v in self._values().items() if v)
        self._clip(f"{pc.HERE / 'phone'} run {c.id} {kv}".strip())

    def _clip(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_status_msg("Copied to clipboard")

    # ───────── running ─────────
    def _run_current(self):
        if self.current:
            self.run_cmd(self.current, self._values())

    def run_cmd(self, c, values=None, quick=False):
        if not values and quick:
            values = pc.saved_values(c.id)  # quick buttons use the last options you picked
        values = values or {}
        if not quick and c.params:
            pc.remember_values(c, values)
        if c.danger and not messagebox.askyesno("Are you sure?", f"{c.name}\n\n⚠ {c.danger}\n\nRun it?", parent=self.root):
            return
        if not quick:
            if self.stop is not None:
                self.stop.set()
            self.stop = threading.Event()
            stop = self.stop
            if hasattr(self, "stop_btn"):
                try:
                    self.stop_btn.configure(state="normal")
                except tk.TclError:
                    pass
        else:
            stop = threading.Event()
        header = pc.preview(c, values) if not c.special else f"[{c.name}]"
        self.emit(f"\n$ {header}\n", "cmd")

        def job():
            t0 = time.time()
            try:
                rc = pc.execute(c, values, serial=self.serial, emit=self.emit, stop=stop)
                self.emit(f"[exit {rc} · {time.time() - t0:.1f}s]\n", "ok" if rc == 0 else "err")
                if c.special == "screenshot" and rc == 0:
                    self.q.put(("call", self._open_latest_capture))
            except pc.AdbError as e:
                self.emit(f"{e}\n", "err")
            except Exception as e:  # keep GUI alive
                self.emit(f"error: {e!r}\n", "err")
            finally:
                if not quick:
                    self.q.put(("call", lambda: self._done(stop)))
        threading.Thread(target=job, daemon=True).start()

    def _done(self, stop):
        if stop is self.stop and hasattr(self, "stop_btn"):
            try:
                self.stop_btn.configure(state="disabled")
            except tk.TclError:
                pass

    def _stop(self):
        if self.stop:
            self.stop.set()

    def _run_custom(self):
        text = self.custom.get().strip()
        if not text:
            return
        if text.startswith("adb "):
            text = text[4:]
        self.history.append(text)
        self.hist_i = len(self.history)
        self.custom.delete(0, "end")
        try:
            args = shlex.split(text)
        except ValueError as e:
            self.emit(f"{e}\n", "err")
            return
        if args[0] == "shell" and len(args) > 1:
            args = ["shell", text.split(None, 1)[1]]
        c = catalog.Cmd("custom", "", "custom", "", "", noserial=args[0] in pc.NOSERIAL_ADB)
        stop = self.stop = threading.Event()
        self.emit(f"\n$ adb {text}\n", "cmd")

        def job():
            try:
                serial = None if c.noserial else (self.serial or pc.ensure_connected(self.emit))
                full = [pc.adb_path()] + ([] if c.noserial else ["-s", serial]) + args
                rc = pc.stream(full, self.emit, stop)
                self.emit(f"[exit {rc}]\n", "ok" if rc == 0 else "err")
            except pc.AdbError as e:
                self.emit(f"{e}\n", "err")
        threading.Thread(target=job, daemon=True).start()

    def _hist(self, d):
        if not self.history:
            return "break"
        self.hist_i = max(0, min(len(self.history), self.hist_i + d))
        self.custom.delete(0, "end")
        if self.hist_i < len(self.history):
            self.custom.insert(0, self.history[self.hist_i])
        return "break"

    # ───────── output ─────────
    def emit(self, text, tag=None):
        self.q.put(("out", text, tag))

    def _pump(self):
        try:
            for _ in range(500):
                item = self.q.get_nowait()
                if item[0] == "out":
                    self.out.insert("end", item[1], item[2] or ())
                    if self.autoscroll.get():
                        self.out.see("end")
                elif item[0] == "call":
                    item[1]()
        except queue.Empty:
            pass
        lines = int(self.out.index("end-1c").split(".")[0])
        if lines > 20000:
            self.out.delete("1.0", f"{lines - 15000}.0")
        self.root.after(50, self._pump)

    def _find(self):
        self.out.tag_remove("find", "1.0", "end")
        q = self.find_var.get()
        if not q:
            return
        idx, first = "1.0", None
        while True:
            idx = self.out.search(q, idx, nocase=True, stopindex="end")
            if not idx:
                break
            end = f"{idx}+{len(q)}c"
            self.out.tag_add("find", idx, end)
            first = first or idx
            idx = end
        if first:
            self.out.see(first)

    def _save_output(self):
        p = filedialog.asksaveasfilename(parent=self.root, defaultextension=".txt")
        if p:
            Path(p).write_text(self.out.get("1.0", "end"))

    def _copy_output(self):
        self._clip(self.out.get("1.0", "end"))

    # ───────── connection ─────────
    def bg(self, fn, *a, quiet=False):
        def job():
            try:
                fn(*a)
            except pc.AdbError as e:
                if not quiet:
                    self.emit(f"{e}\n", "err")
                self.q.put(("call", lambda: self._set_status(None, "Not connected - turn on Wireless debugging, then Connect")))
            except Exception as e:
                self.emit(f"error: {e!r}\n", "err")
        threading.Thread(target=job, daemon=True).start()

    def _connect_job(self):
        self.q.put(("call", lambda: self._set_status("busy", "Connecting…")))
        self.serial = pc.ensure_connected(lambda m: self.emit(m + "\n"))
        self._refresh_job()
        self._load_packages_job(False)

    def _disconnect_job(self):
        self.emit(pc.disconnect_all() + "\n")
        self.serial = None
        self._refresh_job()

    def _refresh_job(self):
        devs = pc.devices()
        online = [d for d in devs if d["state"] == "device"]
        if self.serial not in [d["serial"] for d in online]:
            self.serial = pc._pick(online)
        model = next((d["model"].replace("_", " ") for d in online if d["serial"] == self.serial), "")

        def ui():
            self.dev_box.configure(values=[f"{d['serial']}  ({d['state']})" for d in devs])
            if self.serial:
                self.dev_var.set(f"{self.serial}  (device)")
                self._set_status(True, f"Connected: {model or self.serial}")
            else:
                self.dev_var.set("")
                self._set_status(False, "Not connected")
        self.q.put(("call", ui))

    def _select_device(self):
        s = self.dev_var.get().split()[0] if self.dev_var.get() else None
        if s:
            self.serial = s
            pc.save_state(serial=s)
            self.packages = []
            self.bg(self._refresh_job)

    def _poll_status(self):
        def job():
            try:
                online = [d["serial"] for d in pc.devices() if d["state"] == "device"]
                if (self.serial in online) != (self.dot.cget("fg") == OK) or (not online and self.serial):
                    self._refresh_job()
            except Exception:
                pass
        threading.Thread(target=job, daemon=True).start()
        self.root.after(6000, self._poll_status)

    def _set_status(self, ok, text):
        self.dot.configure(fg={True: OK, False: BAD, None: BAD, "busy": WARN}[ok])
        self.status.configure(text=text)

    def set_status_msg(self, text):
        old = self.status.cget("text")
        self.status.configure(text=text)
        self.root.after(1500, lambda: self.status.configure(text=old))

    def _ensure_packages(self):
        if not self.packages and self.serial:
            self.bg(self._load_packages_job, False)

    def _load_packages_job(self, announce=True):
        if not self.serial:
            return
        user = sorted(l[8:] for l in pc.shell("pm list packages -3", self.serial).split() if l.startswith("package:"))
        allp = sorted(l[8:] for l in pc.shell("pm list packages", self.serial).split() if l.startswith("package:"))
        self.packages = user + [p for p in allp if p not in set(user)]
        if announce:
            self.emit(f"Loaded {len(user)} user apps + {len(allp) - len(user)} system packages (user apps listed first)\n", "ok")

        def ui():  # re-render so package dropdowns get the new list
            if self.current and any(p.kind == "package" for p in self.current.params):
                self._show_detail_keep()
        self.q.put(("call", ui))

    def _show_detail_keep(self):
        vals = self._values()
        self._show_detail(self.current)
        for k, v in vals.items():
            if k in self.param_widgets:
                self.param_widgets[k].set(v)

    # ───────── pairing ─────────
    def _pair_dialog(self):
        w = tk.Toplevel(self.root, bg=BG, padx=16, pady=12)
        w.title("Pair a phone")
        w.transient(self.root)
        ttk.Label(w, text="Pair a phone (only needed once)", style="Title.TLabel").pack(anchor="w")
        ttk.Label(w, justify="left", style="Muted.TLabel", text=(
            "On the phone:\n"
            "  1. Settings › About phone › tap 'Build number' 7× (enables Developer options)\n"
            "  2. Settings › System › Developer options › Wireless debugging → ON\n"
            "  3. Tap 'Pair device with pairing code' and keep that screen open\n"
            "  4. Enter the 6-digit code below (the address is found automatically)")).pack(anchor="w", pady=8)
        f = ttk.Frame(w)
        f.pack(fill="x")
        ttk.Label(f, text="Pairing code:").grid(row=0, column=0, sticky="e", padx=4, pady=3)
        code = ttk.Entry(f, width=12, font=("TkDefaultFont", 14))
        code.grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="IP:port (pairing):").grid(row=1, column=0, sticky="e", padx=4, pady=3)
        addr = ttk.Combobox(f, width=28)
        addr.grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="leave blank = auto-detect", style="Muted.TLabel").grid(row=1, column=2, padx=6)
        msg = ttk.Label(w, text="", wraplength=480)
        msg.pack(anchor="w", pady=6)

        def discover():
            def job():
                svcs = [s for s in pc.mdns_services() if s["kind"] == "pairing"]

                def ui():
                    if not w.winfo_exists():
                        return
                    addr.configure(values=[s["addr"] for s in svcs])
                    if svcs and not addr.get():
                        addr.set(svcs[0]["addr"])
                    msg.configure(text=f"Found pairing service: {svcs[0]['addr']}" if svcs else
                                  "No phone in pairing mode found yet - open the pairing dialog on the phone, then ↻.")
                self.q.put(("call", ui))
            threading.Thread(target=job, daemon=True).start()

        def do_pair():
            c, a = code.get().strip(), addr.get().strip() or None
            if not c.isdigit():
                msg.configure(text="Enter the 6-digit code shown on the phone.")
                return
            msg.configure(text="Pairing…")

            def job():
                try:
                    self.serial = pc.pair(c, a, lambda m: self.emit(m + "\n"))
                    self._refresh_job()
                    self._load_packages_job(False)
                    self.q.put(("call", lambda: (messagebox.showinfo("Paired", "Paired and connected! From now on just click Connect.", parent=self.root), w.destroy())))
                except pc.AdbError as e:
                    self.q.put(("call", lambda e=e: msg.configure(text=str(e))))
            threading.Thread(target=job, daemon=True).start()

        b = ttk.Frame(w)
        b.pack(anchor="e", pady=(6, 0))
        ttk.Button(b, text="↻ Find phone", command=discover).pack(side="left", padx=4)
        ttk.Button(b, text="Pair", style="Accent.TButton", command=do_pair).pack(side="left")
        code.bind("<Return>", lambda e: do_pair())
        code.focus_set()
        discover()

    # ───────── screenshot viewer / remote view ─────────
    def _open_latest_capture(self):
        shots = sorted(pc.CAPTURES.glob("screenshot_*.png"), key=lambda p: p.stat().st_mtime)
        if shots:
            self._remote_view(shots[-1], live=False)

    def _remote_view(self, path=None, live=True):
        w = tk.Toplevel(self.root, bg=BG)
        w.title("Snapshot view (slow fallback; use Live screen for real-time) - click to tap, drag to swipe" if live else f"Screenshot - {path}")
        lbl = tk.Label(w, bg=BG, fg=MUTED, cursor="hand2" if live else "", text="Loading screen… (a few seconds over Wi-Fi)", width=60, height=20)
        lbl.pack(padx=6, pady=6)
        info = ttk.Label(w, style="Muted.TLabel", text="Click = tap · drag = swipe · auto-refreshes after each action" if live else str(path))
        info.pack()
        busy = ttk.Label(w, style="Muted.TLabel", text="")
        busy.pack()
        st = {"scale": 1, "img": None, "down": None}

        def show(p):
            img = tk.PhotoImage(file=str(p))
            scale = max(1, -(-img.height() // max(400, self.root.winfo_screenheight() - 200)))
            st["scale"], st["img"] = scale, img.subsample(scale, scale)
            lbl.configure(image=st["img"], text="", width=0, height=0)
            busy.configure(text="")

        def refresh():
            busy.configure(text="refreshing…")

            def job():
                try:
                    p = pc.screenshot(pc.CAPTURES / "remote_view.png", self.serial)
                    self.q.put(("call", lambda: w.winfo_exists() and show(p)))
                except Exception as e:
                    self.emit(f"remote view: {e}\n", "err")
            threading.Thread(target=job, daemon=True).start()

        def act(cmd):
            def job():
                try:
                    pc.shell(cmd, self.serial)
                    time.sleep(0.7)
                    refresh()
                except Exception as e:
                    self.emit(f"remote view: {e}\n", "err")
            threading.Thread(target=job, daemon=True).start()

        if live:
            lbl.bind("<ButtonPress-1>", lambda e: st.update(down=(e.x, e.y)))

            def up(e):
                if not st["down"]:
                    return
                s, (x0, y0) = st["scale"], st["down"]
                if abs(e.x - x0) + abs(e.y - y0) < 8:
                    act(f"input tap {x0 * s} {y0 * s}")
                else:
                    act(f"input swipe {x0 * s} {y0 * s} {e.x * s} {e.y * s} 250")
                st["down"] = None
            lbl.bind("<ButtonRelease-1>", up)
            bb = ttk.Frame(w)
            bb.pack(pady=4)
            for t, k in (("◀", "KEYCODE_BACK"), ("⌂", "KEYCODE_HOME"), ("▢", "KEYCODE_APP_SWITCH"), ("⏻", "KEYCODE_POWER")):
                ttk.Button(bb, text=t, width=3, command=lambda k=k: act(f"input keyevent {k}")).pack(side="left", padx=2)
            ttk.Button(bb, text="↻ Refresh", command=refresh).pack(side="left", padx=6)
            te = ttk.Entry(bb, width=24)
            te.pack(side="left")
            te.bind("<Return>", lambda e: (act("input text " + shlex.quote(te.get().replace(" ", "%s"))), te.delete(0, "end")))
            ttk.Label(bb, text="⏎ types", style="Muted.TLabel").pack(side="left", padx=4)
            refresh()
        else:
            show(path)


class KeymapEditor:
    """BlueStacks-style key mapping editor: click a spot on a phone screenshot, press a key."""
    R = 15  # marker radius (canvas px)

    def __init__(self, app):
        self.app, self.root = app, app.root
        self.name, self.data, self.img = None, None, None
        self.scale, self.pending, self.selected, self.drag = 1, None, None, None
        self.grid_step, self.grid_pts = 0, []
        w = self.w = tk.Toplevel(self.root, bg=BG, padx=10, pady=8)
        w.title("Key mapper")
        top = ttk.Frame(w)
        top.pack(fill="x")
        ttk.Label(top, text="Preset:").pack(side="left")
        self.pvar = tk.StringVar()
        self.pbox = ttk.Combobox(top, textvariable=self.pvar, state="readonly", width=22)
        self.pbox.pack(side="left", padx=4)
        self.pbox.bind("<<ComboboxSelected>>", lambda e: self.load(self.pvar.get()))
        for text, cmd in (("New…", self.new), ("Rename…", self.rename), ("Delete", self.delete),
                          ("Clear keys", self.clear), ("📷 New screenshot", self.capture), ("▦ Board grid…", self.start_grid)):
            ttk.Button(top, text=text, command=cmd).pack(side="left", padx=2)
        live = ttk.Frame(w)
        live.pack(fill="x", pady=(6, 0))
        ttk.Button(live, text="▶ Use this preset", style="Accent.TButton", command=self.activate).pack(side="left")
        ttk.Button(live, text="■ Mapping off", command=self.deactivate).pack(side="left", padx=4)
        self.active_lbl = ttk.Label(live, style="Muted.TLabel")
        self.active_lbl.pack(side="left", padx=8)
        self.status = ttk.Label(w, style="Warn.TLabel", wraplength=560, justify="left")
        self.status.pack(anchor="w", pady=4)
        self.canvas = tk.Canvas(w, bg="#000", highlightthickness=0, width=420, height=700, cursor="crosshair")
        self.canvas.pack()
        ttk.Label(w, style="Muted.TLabel", justify="left", wraplength=560, text=(
            "Click a spot, then press the key for it.  Drag a marker to move it · click a marker, then press a key to change it · "
            "right-click or Delete removes it.  Works while ▶ Live screen is open: press F12 in the mirror window to toggle "
            "mapping (so you can type normally). Mapped keys tap only when pressed without Ctrl/Alt/Shift.")).pack(anchor="w", pady=(6, 0))
        self.canvas.bind("<ButtonPress-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        self.canvas.bind("<Button-3>", self.on_right)
        w.bind("<KeyPress>", self.on_key)
        w.focus_set()
        self.refresh_presets()
        act = pc.load_keymap_active().get("name")
        presets = pc.keymap_presets()
        if act in presets:
            self.load(act)
        elif presets:
            self.load(presets[0])
        else:
            self.say("No presets yet: click New… (it takes a screenshot of the phone to map on).")
        self.update_active()

    # ── presets ──
    def path(self, name, ext="json"):
        return pc.KEYMAPS / f"{name}.{ext}"

    def refresh_presets(self):
        self.pbox.configure(values=pc.keymap_presets())

    def say(self, text):
        self.status.configure(text=text)

    def update_active(self):
        a = pc.load_keymap_active()
        self.active_lbl.configure(text=f"Live: '{a['name']}' ({'on' if a.get('enabled') else 'off'})" if a.get("name") else "Live: no preset (mapping off)")

    def load(self, name):
        self.name, self.pending, self.selected = name, None, None
        self.pvar.set(name)
        self.data = json.loads(self.path(name).read_text())
        self.data.setdefault("keys", {})
        self.show_image()
        self.say(f"{len(self.data['keys'])} keys mapped ({self.data.get('orientation', 'portrait')}).")

    def save(self):
        pc.KEYMAPS.mkdir(exist_ok=True)
        self.path(self.name).write_text(json.dumps(self.data, indent=1))
        if pc.load_keymap_active().get("name") == self.name:  # running mapper reloads on this file's change
            a = pc.load_keymap_active()
            pc.set_keymap_active(self.name, a.get("enabled", True))

    def new(self):
        name = simpledialog.askstring("New preset", "Name (e.g. CodyCross):", parent=self.w)
        name = re.sub(r"[^\w .-]", "", name or "").strip()
        if not name:
            return
        if self.path(name).exists():
            messagebox.showerror("Exists", f"A preset called '{name}' already exists.", parent=self.w)
            return
        self.name, self.data = name, {"orientation": "portrait", "keys": {}}
        self.save()
        self.refresh_presets()
        self.pvar.set(name)
        self.say("Taking a screenshot of the phone… open the app/screen you want to map first.")
        self.capture()

    def rename(self):
        if not self.name:
            return
        new = simpledialog.askstring("Rename preset", "New name:", initialvalue=self.name, parent=self.w)
        new = re.sub(r"[^\w .-]", "", new or "").strip()
        if not new or new == self.name or self.path(new).exists():
            return
        for ext in ("json", "png"):
            if self.path(self.name, ext).exists():
                self.path(self.name, ext).rename(self.path(new, ext))
        if pc.load_keymap_active().get("name") == self.name:
            pc.set_keymap_active(new, pc.load_keymap_active().get("enabled", True))
        self.refresh_presets()
        self.load(new)
        self.update_active()

    def delete(self):
        if not self.name or not messagebox.askyesno("Delete preset", f"Delete preset '{self.name}'?", parent=self.w):
            return
        for ext in ("json", "png"):
            self.path(self.name, ext).unlink(missing_ok=True)
        if pc.load_keymap_active().get("name") == self.name:
            pc.set_keymap_active(None)
        self.name, self.data = None, None
        self.canvas.delete("all")
        self.refresh_presets()
        self.pvar.set("")
        self.update_active()
        self.say("Deleted.")

    def clear(self):
        if self.name and self.data["keys"] and messagebox.askyesno("Clear", f"Remove all {len(self.data['keys'])} keys from '{self.name}'?", parent=self.w):
            self.data["keys"] = {}
            self.save()
            self.draw()

    def activate(self):
        if not self.name:
            self.say("Pick or create a preset first.")
            return
        pc.set_keymap_active(self.name, True)
        self.update_active()
        self.say(f"'{self.name}' is live. Open ▶ Live screen (or use the one already open) and press the mapped keys there.")

    def deactivate(self):
        pc.set_keymap_active(None)
        self.update_active()
        self.say("Mapping off: all keys type normally in the mirror window.")

    # ── screenshot / canvas ──
    def capture(self):
        if not self.name:
            self.say("Create a preset first (New…).")
            return
        name = self.name

        def job():
            try:
                pc.screenshot(self.path(name, "png"), self.app.serial)
                self.app.q.put(("call", lambda: self.w.winfo_exists() and self.name == name and self.after_capture()))
            except Exception as e:
                self.app.q.put(("call", lambda e=e: self.say(f"Screenshot failed: {e}")))
        self.say("Taking screenshot (a few seconds)…")
        threading.Thread(target=job, daemon=True).start()

    def after_capture(self):
        img = tk.PhotoImage(file=str(self.path(self.name, "png")))
        orient = "landscape" if img.width() > img.height() else "portrait"
        if self.data.get("orientation") != orient and self.data["keys"]:
            self.say(f"Note: this preset was mapped in {self.data['orientation']}; the new screenshot is {orient}. "
                     "Marker positions are kept as fractions of the screen.")
        self.data["orientation"] = orient
        self.save()
        self.show_image()
        if not self.data["keys"]:
            self.say("Click a spot on the screenshot, then press the key you want for it.")

    def show_image(self):
        self.canvas.delete("all")
        png = self.path(self.name, "png")
        if not png.exists():
            self.img = None
            self.canvas.configure(width=420, height=700)
            self.canvas.create_text(210, 350, text="No screenshot yet.\nClick 📷 New screenshot.", fill=MUTED, justify="center")
            return
        full = tk.PhotoImage(file=str(png))
        max_h, max_w = max(400, self.root.winfo_screenheight() - 300), 1300
        target = min(1.0, max_h / full.height(), max_w / full.width())
        z, sub = max(((z, sb) for z in (1, 2, 3) for sb in range(z, 13) if z / sb <= target), key=lambda t: t[0] / t[1])
        self.img = full.zoom(z, z).subsample(sub, sub) if z > 1 else full.subsample(sub, sub)  # fractional fit
        self.canvas.configure(width=self.img.width(), height=self.img.height())
        self.canvas.create_image(0, 0, anchor="nw", image=self.img)
        self.draw()

    def draw(self):
        self.canvas.delete("marker")
        if not self.img:
            return
        W, H = self.img.width(), self.img.height()
        g = self.data.get("grid")
        if g:
            for r in range(g["rows"]):
                for c in range(g["cols"]):
                    fx = c / (g["cols"] - 1) if g["cols"] > 1 else 0
                    fy = r / (g["rows"] - 1) if g["rows"] > 1 else 0
                    x = (g["x0"] + fx * (g["x1"] - g["x0"])) * W
                    y = (g["y0"] + fy * (g["y1"] - g["y0"])) * H
                    self.canvas.create_rectangle(x - 3, y - 3, x + 3, y + 3, outline=OK, width=2, tags="marker")
        items = list(self.data["keys"].items()) + ([("?", self.pending)] if self.pending else [])
        for key, (nx, ny) in items:
            x, y = nx * W, ny * H
            sel = key == self.selected or key == "?"
            self.canvas.create_oval(x - self.R, y - self.R, x + self.R, y + self.R, fill="#1e1f24", stipple="gray50",
                                    outline=WARN if sel else ACCENT, width=3, tags=("marker", "k:" + key))
            label = key.upper() if len(key) == 1 else key[:5]
            self.canvas.create_text(x, y, text=label, fill="white", font=("TkDefaultFont", 10, "bold"), tags=("marker", "k:" + key))

    # ── board grid (arrow keys move a cursor over the cells) ──
    def start_grid(self):
        if not self.img:
            self.say("Take a screenshot first (with the game board visible).")
            return
        self.pending = self.selected = None
        self.grid_step, self.grid_pts = 1, []
        self.say("Board grid: click the CENTRE of the TOP-LEFT cell of the board (Esc cancels).")
        self.draw()

    def grid_dialog(self):
        old = self.data.get("grid", {})
        d = tk.Toplevel(self.w, bg=BG, padx=14, pady=10)
        d.title("Board grid")
        d.transient(self.w)
        ttk.Label(d, text="How many cells across and down, counting from the top-left cell to the bottom-right one\n"
                          "(include gaps/blank cells so the spacing is right).", justify="left").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        cols, rows = tk.StringVar(value=str(old.get("cols", 12))), tk.StringVar(value=str(old.get("rows", 10)))
        adv, back = tk.StringVar(value=old.get("advance", "right")), tk.StringVar(value=old.get("backspace", "left"))
        fields = (("Columns:", ttk.Spinbox(d, from_=1, to=40, textvariable=cols, width=6)),
                  ("Rows:", ttk.Spinbox(d, from_=1, to=40, textvariable=rows, width=6)),
                  ("After typing a letter the game moves:", ttk.Combobox(d, textvariable=adv, values=["right", "down", "none"], state="readonly", width=8)),
                  ("Backspace moves:", ttk.Combobox(d, textvariable=back, values=["left", "up", "none"], state="readonly", width=8)))
        for i, (label, wdg) in enumerate(fields, start=1):
            ttk.Label(d, text=label).grid(row=i, column=0, sticky="e", padx=4, pady=3)
            wdg.grid(row=i, column=1, sticky="w")

        def ok():
            try:
                c, r = int(cols.get()), int(rows.get())
                assert 1 <= c <= 40 and 1 <= r <= 40
            except (ValueError, AssertionError):
                messagebox.showerror("Board grid", "Columns and rows must be whole numbers 1-40.", parent=d)
                return
            (x0, y0), (x1, y1) = self.grid_pts
            self.data["grid"] = {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "cols": c, "rows": r,
                                 "advance": adv.get(), "backspace": back.get()}
            self.save()
            d.destroy()
            self.draw()
            self.say(f"Board grid saved ({c}×{r}). Check the green dots sit on the cells; redo ▦ Board grid… if not. "
                     "In the mirror window: arrows move, letters advance, clicking a cell re-syncs.")
        b = ttk.Frame(d)
        b.grid(row=6, column=0, columnspan=2, sticky="e", pady=(10, 0))
        if old:
            ttk.Button(b, text="Remove grid", command=lambda: (self.data.pop("grid", None), self.save(), d.destroy(), self.draw(),
                                                               self.say("Board grid removed."))).pack(side="left", padx=4)
        ttk.Button(b, text="Cancel", command=d.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Save", style="Accent.TButton", command=ok).pack(side="left")

    def key_at(self, x, y):
        if not self.img:
            return None
        W, H = self.img.width(), self.img.height()
        for key, (nx, ny) in self.data["keys"].items():
            if (nx * W - x) ** 2 + (ny * H - y) ** 2 <= (self.R + 3) ** 2:
                return key
        return None

    def on_down(self, e):
        self.w.focus_set()
        if not self.img:
            return
        if self.grid_step:
            self.grid_pts.append((e.x / self.img.width(), e.y / self.img.height()))
            if self.grid_step == 1:
                self.grid_step = 2
                self.say("Now click the CENTRE of the BOTTOM-RIGHT cell of the board (Esc cancels).")
            else:
                self.grid_step = 0
                self.grid_dialog()
            return
        key = self.key_at(e.x, e.y)
        self.drag = (key, e.x, e.y, False) if key else None
        if not key:
            self.selected = None
            self.pending = (e.x / self.img.width(), e.y / self.img.height())
            self.say("Now press the key for this spot (Esc cancels).")
            self.draw()

    def on_drag(self, e):
        if self.drag:
            key, x0, y0, _ = self.drag
            if abs(e.x - x0) + abs(e.y - y0) > 4:
                self.drag = (key, x0, y0, True)
                self.data["keys"][key] = [min(1, max(0, e.x / self.img.width())), min(1, max(0, e.y / self.img.height()))]
                self.draw()

    def on_up(self, e):
        if self.drag:
            key, _, _, moved = self.drag
            self.drag = None
            if moved:
                self.save()
                self.say(f"Moved '{key}'.")
            else:
                self.selected, self.pending = key, None
                self.say(f"Selected '{key}': press a new key to reassign, Delete to remove.")
            self.draw()

    def on_right(self, e):
        key = self.key_at(e.x, e.y)
        if key:
            del self.data["keys"][key]
            self.save()
            self.say(f"Removed '{key}'.")
            self.draw()

    def on_key(self, e):
        if not self.data or e.keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R"):
            return
        k = e.keysym if len(e.keysym) > 1 else e.keysym.lower()
        if k == "Escape":
            self.pending = self.selected = None
            self.grid_step, self.grid_pts = 0, []
            self.say("Cancelled.")
        elif k in ("Delete", "BackSpace") and self.selected:
            del self.data["keys"][self.selected]
            self.save()
            self.say(f"Removed '{self.selected}'.")
            self.selected = None
        elif k == "F12":
            self.say("F12 is reserved for toggling mapping on/off in the mirror window.")
        elif self.pending or self.selected:
            pos = self.pending or self.data["keys"].pop(self.selected)
            replaced = k in self.data["keys"]
            self.data["keys"][k] = list(pos)
            self.pending, self.selected = None, None
            self.save()
            self.say(f"'{k}' → spot saved" + (" (moved from its old spot)" if replaced else "") + f". {len(self.data['keys'])} keys mapped.")
        else:
            return
        self.draw()


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.3)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
