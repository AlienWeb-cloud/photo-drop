#!/usr/bin/env python3
"""Photo Drop: a phone opens one page, takes or picks photos, they land on this computer.

Command line:  python3 server.py --dest ~/Downloads
Window app:    python3 app.py   (or the PhotoDrop download for Windows / Mac)

The page lives at http://<computer-ip>:<port>/<key>/ . The key is made on first run and
kept in key.txt; without it every path is a 404.
"""
import argparse
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

__version__ = "1.1.0"

HERE = Path(__file__).resolve().parent
# Inside a PyInstaller build the page is unpacked next to the code in sys._MEIPASS.
RES = Path(getattr(sys, "_MEIPASS", HERE))
MAX_BYTES = 200 * 1024 * 1024
ALLOWED = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".dng",
           ".mp4", ".mov", ".3gp", ".webm"}


def log(msg):
    # A windowed Windows build has no console: sys.stdout is None there.
    out = sys.stdout
    if out is None:
        return
    try:
        out.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
        out.flush()
    except (OSError, ValueError):
        pass


def load_key(folder, new=False):
    """Return the link key kept in <folder>/key.txt, making one if needed (or if new=True)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "key.txt"
    if f.exists() and not new:
        k = f.read_text().strip()
        if k:
            return k
    k = secrets.token_urlsafe(9)
    f.write_text(k + "\n")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return k


def lan_ip():
    # Ask the OS which local address it would use to reach another network; nothing is sent.
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def safe_name(raw):
    base = os.path.basename((raw or "").replace("\\", "/")).strip()
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")[:60] or "photo"
    return stem, ext


def save_bytes(dest, stem, ext, data):
    """Write data as <date-time>-<stem><ext> in dest, never overwriting. Returns the path."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    n = 0
    while True:
        final = Path(dest) / ("%s-%s%s%s" % (stamp, stem, "" if n == 0 else "-%d" % n, ext))
        try:
            with open(final, "xb") as fh:  # "x" = never overwrite an existing file
                fh.write(data)
            return final
        except FileExistsError:
            n += 1


class Handler(BaseHTTPRequestHandler):
    server_version = "PhotoDrop/" + __version__
    timeout = 120

    def log_message(self, fmt, *args):
        log("%s %s" % (self.client_address[0], fmt % args))

    def handle(self):
        # A phone browser often tries https:// first. Close a TLS hello at once so it
        # falls back to plain http instead of getting garbage back.
        try:
            first = self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return
        if first == b"\x16":
            log("%s TLS attempt closed (browser tried https)" % self.client_address[0])
            return
        try:
            super().handle()
        except OSError:
            pass

    def send(self, code, body, ctype="text/plain; charset=utf-8"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        u = urlparse(self.path)
        parts = [p for p in u.path.split("/") if p]
        if not parts or not secrets.compare_digest(parts[0].encode(), self.server.key.encode()):
            return None, None
        return "/".join(parts[1:]), parse_qs(u.query)

    def do_GET(self):
        sub, _ = self.route()
        if sub is None:
            return self.send(404, "not found")
        if sub == "":
            if not urlparse(self.path).path.endswith("/"):
                self.send_response(301)
                self.send_header("Location", "/%s/" % self.server.key)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self.send(200, (RES / "index.html").read_bytes(), "text/html; charset=utf-8")
        return self.send(404, "not found")

    def do_POST(self):
        sub, q = self.route()
        if sub != "upload":
            return self.send(404, "not found")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.send(411, "length required")
        if length <= 0 or length > MAX_BYTES:
            return self.send(413, "file empty or over 200 MB")
        stem, ext = safe_name(q.get("name", [""])[0])
        if ext not in ALLOWED:
            return self.send(415, "not a photo or video: %s" % (ext or "no extension"))
        # Read the whole upload first, so a cut-off upload never leaves a half file behind.
        parts, got = [], 0
        try:
            while got < length:
                chunk = self.rfile.read(min(1 << 20, length - got))
                if not chunk:
                    break
                parts.append(chunk)
                got += len(chunk)
        except OSError:
            return
        if got != length:
            return self.send(400, "upload cut short (%d of %d bytes)" % (got, length))
        try:
            final = save_bytes(self.server.dest, stem, ext, b"".join(parts))
        except OSError as e:
            return self.send(500, "could not save: %s" % (e.strerror or e))
        size = final.stat().st_size
        log("SAVED %s (%d bytes)" % (final, size))
        cb = getattr(self.server, "on_saved", None)
        if cb:
            try:
                cb(final, size, self.client_address[0])
            except Exception:
                pass
        return self.send(200, "saved %s %d" % (final.name, size))


class PhotoDropServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, dest, key, bind="0.0.0.0", on_saved=None):
        super().__init__((bind, port), Handler)
        self.dest = Path(dest)
        self.key = key
        self.on_saved = on_saved

    def link(self, host=None):
        return "http://%s:%d/%s/" % (host or lan_ip(), self.server_address[1], self.key)


def start(port, dest, key, bind="0.0.0.0", on_saved=None, tries=10):
    """Start serving in a background thread. If the port is taken, try the next ones."""
    last = None
    for p in range(port, port + tries):
        try:
            srv = PhotoDropServer(p, dest, key, bind, on_saved)
        except OSError as e:
            last = e
            continue
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
    raise last


def selftest():
    """Start on a free port, upload a file, check it landed byte-for-byte. Exit code 0 = pass."""
    with tempfile.TemporaryDirectory() as tmp:
        key = "selftest" + secrets.token_hex(4)
        srv = start(0, tmp, key, bind="127.0.0.1", tries=1)
        base = srv.link("127.0.0.1")
        page = urllib.request.urlopen(base, timeout=10).read()
        assert b"Take photo" in page, "page did not load"
        data = os.urandom(50000)
        req = urllib.request.Request(base + "upload?name=check.jpg", data=data, method="POST")
        reply = urllib.request.urlopen(req, timeout=10).read().decode()
        files = list(Path(tmp).iterdir())
        assert reply.startswith("saved "), reply
        assert len(files) == 1 and files[0].read_bytes() == data, "file not saved intact"
        try:
            urllib.request.urlopen(base.replace(key, "wrongkey"), timeout=10)
            raise AssertionError("wrong key was accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 404
        srv.shutdown()
        srv.server_close()
    return 0


def main():
    ap = argparse.ArgumentParser(description="Photo Drop " + __version__)
    ap.add_argument("--dest", default="~/Downloads", help="folder to save into")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--selftest", action="store_true", help="run a quick self check and exit")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        print("selftest passed")
        return
    dest = Path(os.path.expanduser(a.dest)).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    srv = PhotoDropServer(a.port, dest, load_key(HERE), a.bind)
    print("Photo Drop on port %d, saving to %s" % (a.port, dest), flush=True)
    print("Open on your phone: %s" % srv.link(), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
