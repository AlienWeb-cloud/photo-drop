#!/usr/bin/env python3
"""Photo Drop window app: shows the phone link as a QR code, lets you pick the drop folder,
and lists photos as they arrive. Settings are remembered between runs."""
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
    return Path.home() / "Downloads"


def load_settings():
    try:
        return json.loads((config_dir() / "settings.json").read_text())
    except (OSError, ValueError):
        return {}


def save_settings(s):
    d = config_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "settings.json").write_text(json.dumps(s, indent=2))


def open_folder(path):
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


def main():
    if "--selftest" in sys.argv:
        server.selftest()
        sys.exit(0)

    import tkinter as tk
    from tkinter import filedialog, messagebox

    settings = load_settings()
    folder = Path(settings.get("folder") or default_folder())
    if not folder.is_dir():
        folder = default_folder()
    folder.mkdir(parents=True, exist_ok=True)
    events = queue.Queue()

    def on_saved(path, size, ip):
        events.put((path, size))

    key = server.load_key(config_dir())
    try:
        srv = server.start(int(settings.get("port", 8790)), folder, key, on_saved=on_saved)
    except OSError as e:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP, "Could not start: %s\nIs Photo Drop already open?" % e)
        return

    root = tk.Tk()
    root.title(APP)
    root.minsize(400, 680)
    BG, FG, MUTED, BLUE = "#ffffff", "#111111", "#666666", "#2563eb"
    root.configure(bg=BG, padx=20, pady=16)

    tk.Label(root, text="Scan with your phone camera", font=("Helvetica", 17, "bold"),
             bg=BG, fg=FG).pack()
    tk.Label(root, text="Phone and computer on the same Wi-Fi", font=("Helvetica", 11),
             bg=BG, fg=MUTED).pack(pady=(0, 8))

    qr_size = 240
    canvas = tk.Canvas(root, width=qr_size, height=qr_size, bg=BG, highlightthickness=0)
    canvas.pack()

    link_var = tk.StringVar()
    link_entry = tk.Entry(root, textvariable=link_var, font=("Helvetica", 12), justify="center",
                          relief="flat", bg="#f2f2f2", fg=FG, readonlybackground="#f2f2f2",
                          state="readonly")
    link_entry.pack(fill="x", pady=(10, 4), ipady=6)

    def draw_qr():
        link = srv.link()
        link_var.set(link)
        canvas.delete("all")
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
    btns.pack(fill="x", pady=(2, 10))

    def copy_link():
        root.clipboard_clear()
        root.clipboard_append(srv.link())
        status.set("Link copied")

    def new_link():
        if not messagebox.askyesno(APP, "Make a new link? The old link (and any home-screen "
                                        "shortcut made from it) will stop working."):
            return
        srv.key = server.load_key(config_dir(), new=True)
        draw_qr()
        status.set("New link made")

    tk.Button(btns, text="Copy link", command=copy_link).pack(side="left", expand=True, fill="x")
    tk.Button(btns, text="New link", command=new_link).pack(side="left", expand=True, fill="x")

    tk.Label(root, text="Photos are saved in:", font=("Helvetica", 11), bg=BG, fg=MUTED,
             anchor="w").pack(fill="x")
    folder_var = tk.StringVar(value=str(folder))
    tk.Label(root, textvariable=folder_var, font=("Helvetica", 12, "bold"), bg=BG, fg=FG,
             anchor="w", justify="left", wraplength=340).pack(fill="x")

    fbtns = tk.Frame(root, bg=BG)
    fbtns.pack(fill="x", pady=(4, 10))

    def change_folder():
        chosen = filedialog.askdirectory(initialdir=str(srv.dest), title="Save photos in…")
        if not chosen:
            return
        p = Path(chosen)
        srv.dest = p
        folder_var.set(str(p))
        settings["folder"] = str(p)
        save_settings(settings)
        status.set("Folder changed")

    tk.Button(fbtns, text="Change folder…", command=change_folder).pack(side="left", expand=True, fill="x")
    tk.Button(fbtns, text="Open folder", command=lambda: open_folder(srv.dest)).pack(side="left", expand=True, fill="x")

    tk.Label(root, text="Received", font=("Helvetica", 11), bg=BG, fg=MUTED, anchor="w").pack(fill="x")
    received = tk.Listbox(root, height=6, font=("Helvetica", 12), relief="flat", bg="#f7f7f7",
                          fg=FG, activestyle="none", highlightthickness=0)
    received.pack(fill="both", expand=True)

    status = tk.StringVar(value="Ready")
    tk.Label(root, textvariable=status, font=("Helvetica", 10), bg=BG, fg=MUTED,
             anchor="w").pack(fill="x", pady=(6, 0))

    def pump():
        while True:
            try:
                path, size = events.get_nowait()
            except queue.Empty:
                break
            received.insert(0, "%s   %s   %s" % (time.strftime("%H:%M"), path.name, human(size)))
            status.set("Saved %s" % path.name)
        root.after(300, pump)

    def watch_network():
        # Wi-Fi changes move the computer to a new address; keep the QR current.
        if srv.link() != link_var.get():
            draw_qr()
            status.set("Network changed, link updated")
        root.after(5000, watch_network)

    draw_qr()
    if srv.server_address[1] != int(settings.get("port", 8790)):
        status.set("Port %d was busy, using %d" % (settings.get("port", 8790), srv.server_address[1]))
    root.after(300, pump)
    root.after(5000, watch_network)
    close_after = os.environ.get("PHOTODROP_AUTOCLOSE")  # used by the build check only
    if close_after:
        root.after(int(float(close_after) * 1000), root.destroy)
    root.mainloop()
    srv.shutdown()


if __name__ == "__main__":
    main()
