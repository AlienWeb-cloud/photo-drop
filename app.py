#!/usr/bin/env python3
"""Photo Drop window app: shows the phone link as a QR code, lets you pick the drop folder,
and lists photos as they arrive. Settings are remembered between runs. On a Mac it also
puts a camera icon in the menu bar and keeps running when the window is closed."""
import json
import os
import queue
import subprocess
import sys
import time
from pathlib import Path

import server

try:
    import segno  # QR codes; optional when running from source
except ImportError:
    segno = None

APP = "Photo Drop"


def config_dir():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "PhotoDrop"


def default_folder():
    """The user's real Downloads folder (on Windows it may have been moved, e.g. to OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                            ("d", ctypes.c_ubyte * 8)]

            # FOLDERID_Downloads {374DE290-123F-4565-9164-39C4925E467B}
            fid = GUID(0x374DE290, 0x123F, 0x4565,
                       (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if path:
                    return Path(path)
        except Exception:
            pass
    return Path.home() / "Downloads"


def load_settings():
    try:
        s = json.loads((config_dir() / "settings.json").read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(s, dict):
        return {}
    clean = {}
    if isinstance(s.get("folder"), str) and s["folder"]:
        clean["folder"] = s["folder"]
    if isinstance(s.get("port"), int) and 1024 <= s["port"] <= 65000:
        clean["port"] = s["port"]
    return clean


def save_settings(s):
    d = config_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "settings.json").write_text(json.dumps(s, indent=2))


def folder_ok(path):
    p = Path(path)
    return p.is_dir() and os.access(str(p), os.W_OK)


def open_path(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1024.0


_MENU_BAR = {}  # keeps the Mac menu-bar objects alive while the app runs


def add_mac_menu_bar(actions):
    """Put a camera icon in the Mac menu bar. actions: list of (label, function), "-" for a
    separator. Returns a function set_status(lines) that rewrites the info lines, or None."""
    if sys.platform != "darwin":
        return None
    try:
        from AppKit import NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength
        from Foundation import NSObject
    except ImportError:
        return None

    class PhotoDropMenuTarget(NSObject):
        def act_(self, sender):
            fn = _MENU_BAR["actions"].get(sender.tag())
            if fn:
                fn()

    item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
    item.button().setTitle_("📷")
    target = PhotoDropMenuTarget.alloc().init()
    menu = NSMenu.alloc().init()
    menu.setAutoenablesItems_(False)
    _MENU_BAR.update(actions={}, item=item, target=target, menu=menu)

    def add(title, fn=None):
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, "act:" if fn else None, "")
        if fn:
            mi.setTarget_(target)
            mi.setTag_(len(_MENU_BAR["actions"]) + 1)
            _MENU_BAR["actions"][mi.tag()] = fn
        else:
            mi.setEnabled_(False)
        menu.addItem_(mi)
        return mi

    info = [add(""), add("")]
    menu.addItem_(NSMenuItem.separatorItem())
    for label, fn in actions:
        if label == "-":
            menu.addItem_(NSMenuItem.separatorItem())
        else:
            add(label, fn)
    item.setMenu_(menu)

    def set_status(state, link):
        info[0].setTitle_(state)
        info[1].setTitle_(link or "Not connected to a network")
        item.button().setToolTip_("Photo Drop: %s\n%s" % (state, link or ""))
        item.button().setTitle_("📷" if state.startswith("●") else "📷⏸")

    server.log("menu bar icon ready")
    return set_status


def main():
    if "--selftest" in sys.argv:
        server.selftest()
        sys.exit(0)

    import tkinter as tk
    from tkinter import filedialog, messagebox

    settings = load_settings()
    port = settings.get("port", server.DEFAULT_PORT)
    key = server.load_key(config_dir())

    # One copy at a time: if Photo Drop is already running, bring its window forward.
    # Check every port start() may have moved to when the first one was busy.
    for p in range(port, port + server.START_TRIES):
        if server.ask_running_copy_to_show(p, key):
            return

    folder = Path(settings.get("folder") or default_folder())
    if not folder_ok(folder):
        folder = default_folder()
        folder.mkdir(parents=True, exist_ok=True)
    events = queue.Queue()

    try:
        srv = server.start(port, folder, key, on_saved=lambda p, s, ip: events.put(("saved", p, s)))
    except OSError as e:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP, "Photo Drop could not start: %s" % e)
        return
    srv.on_visit = lambda ip: events.put(("visit", ip))
    srv.on_show = lambda: events.put(("show",))
    srv.paused = False

    root = tk.Tk()
    root.title("%s %s" % (APP, server.__version__))
    root.minsize(400, 720)
    BG, FG, MUTED, GREEN, AMBER = "#ffffff", "#111111", "#666666", "#15803d", "#b45309"
    root.configure(bg=BG, padx=20, pady=14)

    tk.Label(root, text="Scan with your phone camera", font=("Helvetica", 17, "bold"),
             bg=BG, fg=FG).pack()
    tk.Label(root, text="Phone and computer on the same Wi-Fi", font=("Helvetica", 11),
             bg=BG, fg=MUTED).pack(pady=(0, 6))

    qr_size = 230
    canvas = tk.Canvas(root, width=qr_size, height=qr_size, bg=BG, highlightthickness=0)
    canvas.pack()

    phone_var = tk.StringVar(value="Waiting for your phone…")
    phone_label = tk.Label(root, textvariable=phone_var, font=("Helvetica", 12, "bold"), bg=BG, fg=MUTED)
    phone_label.pack(pady=(6, 0))

    link_var = tk.StringVar()
    tk.Entry(root, textvariable=link_var, font=("Helvetica", 12), justify="center",
             relief="flat", bg="#f2f2f2", fg=FG, readonlybackground="#f2f2f2",
             state="readonly").pack(fill="x", pady=(6, 4), ipady=6)

    status = tk.StringVar(value="Ready")
    menu_bar = None

    def state_text():
        return "⏸ Paused, not receiving" if srv.paused else "● Running, receiving photos"

    def refresh_menu_bar():
        if menu_bar:
            menu_bar(state_text(), srv.link())

    def draw_qr():
        link = srv.link()
        link_var.set(link or "Not connected to a network")
        refresh_menu_bar()
        canvas.delete("all")
        if not link:
            canvas.create_text(qr_size / 2, qr_size / 2, justify="center", fill=AMBER,
                               font=("Helvetica", 13),
                               text="This computer is not on a network.\nConnect it to Wi-Fi\n(the same one as your phone).")
            return
        if segno is None:
            canvas.create_text(qr_size / 2, qr_size / 2, text="Type the link below\ninto your phone",
                               justify="center", fill=MUTED, font=("Helvetica", 13))
            return
        matrix = list(segno.make(link, error="m", boost_error=False).matrix_iter(border=2))
        cell = qr_size / len(matrix)
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    canvas.create_rectangle(x * cell, y * cell, (x + 1) * cell, (y + 1) * cell,
                                            fill="#000000", outline="")

    btns = tk.Frame(root, bg=BG)
    btns.pack(fill="x", pady=(2, 8))

    def copy_link():
        link = srv.link()
        if not link:
            status.set("Not connected to a network")
            return
        root.clipboard_clear()
        root.clipboard_append(link)
        status.set("Link copied")

    def new_link():
        if not messagebox.askyesno(APP, "Make a new link? The old link (and any home-screen "
                                        "shortcut made from it) will stop working."):
            return
        srv.key = server.load_key(config_dir(), new=True)
        draw_qr()
        phone_var.set("Waiting for your phone…")
        phone_label.configure(fg=MUTED)
        status.set("New link made. Scan the QR code again.")

    pause_text = tk.StringVar(value="Pause")

    def toggle_pause():
        srv.paused = not srv.paused
        pause_text.set("Resume" if srv.paused else "Pause")
        status.set(state_text())
        refresh_menu_bar()

    tk.Button(btns, text="Copy link", command=copy_link).pack(side="left", expand=True, fill="x")
    tk.Button(btns, text="New link", command=new_link).pack(side="left", expand=True, fill="x")
    tk.Button(btns, textvariable=pause_text, command=toggle_pause).pack(side="left", expand=True, fill="x")

    tk.Label(root, text="Photos are saved in:", font=("Helvetica", 11), bg=BG, fg=MUTED,
             anchor="w").pack(fill="x")
    folder_var = tk.StringVar(value=str(folder))
    tk.Label(root, textvariable=folder_var, font=("Helvetica", 12, "bold"), bg=BG, fg=FG,
             anchor="w", justify="left", wraplength=350).pack(fill="x")

    fbtns = tk.Frame(root, bg=BG)
    fbtns.pack(fill="x", pady=(4, 8))

    def change_folder():
        chosen = filedialog.askdirectory(initialdir=str(srv.dest), title="Save photos in…")
        if not chosen:
            return
        p = Path(chosen)
        if not folder_ok(p):
            messagebox.showerror(APP, "Photo Drop can't save into that folder.\n\n%s\n\n"
                                      "Pick a folder you can write to." % p)
            return
        srv.dest = p
        folder_var.set(str(p))
        settings["folder"] = str(p)
        save_settings(settings)
        status.set("Folder changed")

    tk.Button(fbtns, text="Change folder…", command=change_folder).pack(side="left", expand=True, fill="x")
    tk.Button(fbtns, text="Open folder", command=lambda: open_path(srv.dest)).pack(side="left", expand=True, fill="x")

    tk.Label(root, text="Received (double-click to open)", font=("Helvetica", 11), bg=BG, fg=MUTED,
             anchor="w").pack(fill="x")
    received = tk.Listbox(root, height=6, font=("Helvetica", 12), relief="flat", bg="#f7f7f7",
                          fg=FG, activestyle="none", highlightthickness=0)
    received.pack(fill="both", expand=True)
    received_paths = []

    def open_selected(_event=None):
        sel = received.curselection()
        if sel and received_paths[sel[0]].exists():
            open_path(received_paths[sel[0]])

    received.bind("<Double-Button-1>", open_selected)

    tk.Label(root, textvariable=status, font=("Helvetica", 10), bg=BG, fg=MUTED,
             anchor="w").pack(fill="x", pady=(6, 0))

    def show_window():
        root.deiconify()
        root.lift()
        root.focus_force()

    def pump():
        while True:
            try:
                ev = events.get_nowait()
            except queue.Empty:
                break
            if ev[0] == "saved":
                path, size = ev[1], ev[2]
                received.insert(0, "%s   %s   %s" % (time.strftime("%H:%M"), path.name, human(size)))
                received_paths.insert(0, path)
                status.set("Saved %s" % path.name)
            elif ev[0] == "visit":
                phone_var.set("✓ Phone connected (%s)" % ev[1])
                phone_label.configure(fg=GREEN)
            elif ev[0] == "show":
                show_window()
        root.after(300, pump)

    def watch_network():
        # Wi-Fi changes move the computer to a new address; keep the QR current.
        if (srv.link() or "Not connected to a network") != link_var.get():
            draw_qr()
            status.set("Network changed, link updated. Scan the QR code again.")
        root.after(5000, watch_network)

    menu_bar = add_mac_menu_bar([
        ("Copy link", copy_link),
        ("Show window", show_window),
        ("Open folder", lambda: open_path(srv.dest)),
        ("Pause / Resume", toggle_pause),
        ("-", None),
        ("Quit Photo Drop", root.destroy),
    ])
    if menu_bar:
        # On a Mac, closing the window keeps Photo Drop running in the menu bar.
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        root.createcommand("tk::mac::ReopenApplication", show_window)
        tk.Label(root, text="Closing this window keeps Photo Drop running (📷 in the menu bar).",
                 font=("Helvetica", 10), bg=BG, fg=MUTED, wraplength=350).pack(fill="x")

    draw_qr()
    if srv.server_address[1] != port:
        status.set("Port %d was busy, using %d" % (port, srv.server_address[1]))
    root.after(300, pump)
    root.after(5000, watch_network)
    close_after = os.environ.get("PHOTODROP_AUTOCLOSE")  # used by the build check only
    if close_after:
        root.after(int(float(close_after) * 1000), root.destroy)
    root.mainloop()
    srv.shutdown()


if __name__ == "__main__":
    main()
