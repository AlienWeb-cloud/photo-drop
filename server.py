#!/usr/bin/env python3
"""Photo Drop: a phone opens one page, takes or picks photos, they land on this computer.

Command line:  python3 server.py --dest ~/Downloads
Window app:    python3 app.py   (or the PhotoDrop download for Windows / Mac)

The page lives at http://<computer-ip>:<port>/<key>/ . The key is made on first run and
kept in key.txt; without it every path is a 404.
"""
import argparse
import ipaddress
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
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

__version__ = "1.2.2"

HERE = Path(__file__).resolve().parent
# Inside a PyInstaller build the page is unpacked next to the code in sys._MEIPASS.
RES = Path(getattr(sys, "_MEIPASS", HERE))
DEFAULT_PORT = 8790
MAX_BYTES = 200 * 1024 * 1024
MAX_PARALLEL_UPLOADS = 3          # each upload is held in memory once, so this caps memory use
MAX_CONNECTIONS = 32              # idle or slow connections beyond this are closed at once
IDLE_TIMEOUT = 20                 # seconds a connection may sit silent
DRAIN_LIMIT = 8 * 1024 * 1024     # read and discard a refused body up to this size first
BAD_KEY_LIMIT = 20                # wrong-key requests from one address ...
BAD_KEY_WINDOW = 600              # ... within this many seconds -> that address is refused
SAVED_IDS_KEPT = 5000             # upload ids remembered, so a resend is not saved twice
ALLOWED = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".avif", ".webp", ".gif", ".bmp",
           ".tif", ".tiff", ".dng", ".jxl",
           ".mp4", ".m4v", ".mov", ".3gp", ".3g2", ".webm", ".mkv", ".avi"}
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
                               "style-src 'unsafe-inline'; img-src blob:; connect-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}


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


def is_local_address(ip):
    """Only devices on this computer's own networks may connect: private LAN ranges,
    link-local, loopback, and Tailscale/CGNAT 100.64.0.0/10. Never the open internet."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback or a.is_private or a.is_link_local:
        return True
    return a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10")


def is_loopback(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_loopback


def looks_like_media(ext, head):
    """Check the first bytes really are a photo or video of a known kind."""
    if head[:3] == b"\xff\xd8\xff":
        return True                                   # JPEG
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return True                                   # PNG
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return True                                   # GIF
    if head[:4] == b"RIFF" and head[8:12] in (b"WEBP", b"AVI "):
        return True                                   # WebP, AVI
    if head[4:8] == b"ftyp":
        return True                                   # HEIC/HEIF/AVIF/MP4/M4V/MOV/3GP
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return True                                   # TIFF / DNG raw
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return True                                   # WebM / MKV
    if head[:2] == b"BM" and ext == ".bmp":
        return True                                   # BMP
    if head[:2] == b"\xff\x0a" or head[:12] == b"\x00\x00\x00\x0cJXL \r\n\x87\n":
        return True                                   # JPEG XL
    if ext == ".mov" and head[4:8] in (b"moov", b"mdat", b"wide", b"free", b"skip", b"pnot"):
        return True                                   # older QuickTime
    return False


def load_key(folder, new=False):
    """Return the link key kept in <folder>/key.txt, making one if needed (or if new=True)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "key.txt"
    if f.exists() and not new:
        k = f.read_text().strip()
        if k:
            return k
    k = secrets.token_urlsafe(12)
    f.write_text(k + "\n")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    return k


def lan_ip():
    """The address other devices on the network use to reach this computer, or None
    when it is not on a network. Asks the OS for its route; nothing is sent."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        return None
    if ip.startswith("127.") or ip == "0.0.0.0":
        return None
    return ip


def safe_name(raw):
    base = os.path.basename((raw or "").replace("\\", "/")).strip()
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")[:60] or "photo"
    return stem, ext


_save_lock = threading.Lock()


def save_bytes(dest, stem, ext, data):
    """Write data as <date-time>-<stem><ext> in dest, never overwriting. It is written as
    <name>.part first and renamed when complete, so a failed write never looks like a
    finished photo. Returns the final path."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = Path(dest)

    def pick(n):
        return dest / ("%s-%s%s%s" % (stamp, stem, "" if n == 0 else "-%d" % n, ext))

    with _save_lock:
        n = 0
        while pick(n).exists() or Path(str(pick(n)) + ".part").exists():
            n += 1
        part = Path(str(pick(n)) + ".part")
        fh = open(part, "xb")            # "x" = never overwrite; reserves the name
    with fh:
        fh.write(data)
    with _save_lock:
        while pick(n).exists():          # someone else took the name meanwhile
            n += 1
        final = pick(n)
        os.rename(part, final)
    return final


class Handler(BaseHTTPRequestHandler):
    server_version = "PhotoDrop/" + __version__
    timeout = IDLE_TIMEOUT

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
        ip = self.client_address[0]
        if not is_local_address(ip):
            log("%s refused: not on a local network" % ip)
            return
        if self.server.is_blocked(ip):
            log("%s refused: too many wrong links" % ip)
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
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def drain(self, length):
        """Read and discard a refused body (when small) so the phone sees the reply,
        not a dropped connection."""
        left = min(length, DRAIN_LIMIT)
        try:
            while left > 0:
                chunk = self.rfile.read(min(1 << 16, left))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass

    def route(self):
        u = urlparse(self.path)
        parts = [p for p in u.path.split("/") if p]
        if not parts or not secrets.compare_digest(parts[0].encode(), self.server.key.encode()):
            ip = self.client_address[0]
            # This computer's own checks (a second copy asking the first) never count.
            if parts and not is_loopback(ip) and parts[0] not in ("favicon.ico", "robots.txt") \
                    and not parts[0].startswith("apple-touch-icon"):
                self.server.strike(ip)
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
            self.server.notify("on_visit", self.client_address[0])
            return self.send(200, (RES / "index.html").read_bytes(), "text/html; charset=utf-8")
        if sub == "ping":
            return self.send(200, "photodrop " + __version__)
        return self.send(404, "not found")

    def do_POST(self):
        sub, q = self.route()
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if sub == "show" and is_loopback(self.client_address[0]):
            self.server.notify("on_show")
            return self.send(200, "shown")
        if sub != "upload":
            self.drain(max(length, 0))
            return self.send(404, "not found")
        if length < 0:
            return self.send(411, "length required")
        if length == 0 or length > MAX_BYTES:
            self.drain(length)
            return self.send(413, "file is empty or bigger than 200 MB")
        if self.server.paused:
            self.drain(length)
            return self.send(423, "Photo Drop is paused on the computer. Press Resume there.")
        stem, ext = safe_name(q.get("name", [""])[0])
        if ext not in ALLOWED:
            self.drain(length)
            return self.send(415, "not a photo or video: %s" % (ext or "no extension"))
        if not self.server.uploads.acquire(blocking=False):
            self.drain(length)
            return self.send(503, "busy, try again in a moment")
        try:
            # Hold the whole upload before saving, so a cut-off upload never leaves a file.
            # The buffer grows only as data really arrives: an announced size reserves nothing.
            buf = bytearray()
            try:
                while len(buf) < length:
                    chunk = self.rfile.read(min(1 << 20, length - len(buf)))
                    if not chunk:
                        break
                    buf += chunk
            except OSError:
                return
            got = len(buf)
            if got != length:
                return self.send(400, "upload cut short (%d of %d bytes)" % (got, length))
            if not looks_like_media(ext, bytes(buf[:16])):
                log("%s refused %s%s: content is not a photo or video" % (self.client_address[0], stem, ext))
                return self.send(415, "that file is not a photo or video")
            # The page sends one id for every try of a file. A resend after a lost reply
            # gets the first save's answer instead of a second copy.
            uid = q.get("id", [""])[0]
            if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", uid):
                uid = ""
            prev = self.server.saved_as(uid)
            if prev:
                log("%s resend of %s, already saved" % (self.client_address[0], prev[0]))
                return self.send(200, "saved %s %d" % prev)
            try:
                final = save_bytes(self.server.dest, stem, ext, buf)
            except OSError as e:
                return self.send(500, "could not save: %s" % (e.strerror or e))
            self.server.remember(uid, final.name, len(buf))
        finally:
            self.server.uploads.release()
        size = final.stat().st_size
        log("SAVED %s (%d bytes)" % (final, size))
        self.server.notify("on_saved", final, size, self.client_address[0])
        return self.send(200, "saved %s %d" % (final.name, size))


class PhotoDropServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second copy bind the same busy port; never allow that.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port, dest, key, bind="0.0.0.0", on_saved=None):
        super().__init__((bind, port), Handler)
        self.dest = Path(dest)
        self.key = key
        self.on_saved = on_saved
        self.on_visit = None
        self.on_show = None
        self.paused = False
        self.uploads = threading.BoundedSemaphore(MAX_PARALLEL_UPLOADS)
        self._strikes = {}
        self._saved = OrderedDict()       # upload id -> (file name, size), newest last
        self._lock = threading.Lock()
        self._conns = 0

    def notify(self, name, *args):
        cb = getattr(self, name, None)
        if cb:
            try:
                cb(*args)
            except Exception:
                pass

    def process_request(self, request, client_address):
        with self._lock:
            if self._conns >= MAX_CONNECTIONS:
                self.shutdown_request(request)
                return
            self._conns += 1
        try:
            super().process_request(request, client_address)
        except Exception:
            with self._lock:
                self._conns -= 1
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._lock:
                self._conns -= 1

    def saved_as(self, uid):
        if not uid:
            return None
        with self._lock:
            return self._saved.get(uid)

    def remember(self, uid, name, size):
        if not uid:
            return
        with self._lock:
            self._saved[uid] = (name, size)
            while len(self._saved) > SAVED_IDS_KEPT:
                self._saved.popitem(last=False)

    def strike(self, ip):
        now = time.time()
        with self._lock:
            hits = [t for t in self._strikes.get(ip, []) if now - t < BAD_KEY_WINDOW]
            hits.append(now)
            self._strikes[ip] = hits
            if len(self._strikes) > 1000:      # never grow without bound
                self._strikes = {k: v for k, v in self._strikes.items() if now - v[-1] < BAD_KEY_WINDOW}

    def is_blocked(self, ip):
        now = time.time()
        with self._lock:
            hits = [t for t in self._strikes.get(ip, []) if now - t < BAD_KEY_WINDOW]
            return len(hits) >= BAD_KEY_LIMIT

    def link(self, host=None):
        host = host or lan_ip()
        if not host:
            return None
        return "http://%s:%d/%s/" % (host, self.server_address[1], self.key)


START_TRIES = 10


def start(port, dest, key, bind="0.0.0.0", on_saved=None, tries=START_TRIES):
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


def ask_running_copy_to_show(port, key):
    """If Photo Drop is already running on this computer, ask it to bring its window
    forward and return True."""
    base = "http://127.0.0.1:%d/%s/" % (port, key)
    try:
        if not urllib.request.urlopen(base + "ping", timeout=2).read().startswith(b"photodrop"):
            return False
        urllib.request.urlopen(urllib.request.Request(base + "show", data=b"", method="POST"), timeout=2)
        return True
    except (OSError, ValueError):
        return False


def selftest():
    """Start on a free port, upload a file, check it landed byte-for-byte. Exit code 0 = pass."""
    with tempfile.TemporaryDirectory() as tmp:
        key = "selftest" + secrets.token_hex(4)
        srv = start(0, tmp, key, bind="127.0.0.1", tries=1)
        shown = []
        srv.on_show = lambda: shown.append(1)
        base = srv.link("127.0.0.1")
        resp = urllib.request.urlopen(base, timeout=10)
        assert b"Take photo" in resp.read(), "page did not load"
        assert "Content-Security-Policy" in str(resp.headers), "security headers missing"
        data = b"\xff\xd8\xff\xe0" + os.urandom(50000)
        req = urllib.request.Request(base + "upload?name=check.jpg", data=data, method="POST")
        reply = urllib.request.urlopen(req, timeout=10).read().decode()
        files = list(Path(tmp).iterdir())
        assert reply.startswith("saved "), reply
        assert len(files) == 1 and files[0].read_bytes() == data, "file not saved intact"
        fake = urllib.request.Request(base + "upload?name=evil.jpg", data=b"MZ" + os.urandom(100), method="POST")
        try:
            urllib.request.urlopen(fake, timeout=10)
            raise AssertionError("a non-photo was accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 415, e.code
        assert len(list(Path(tmp).iterdir())) == 1, "a refused file was written"
        for _ in range(2):           # the same upload id twice = one file (a resend after a lost reply)
            again = urllib.request.Request(base + "upload?name=twice.jpg&id=selftest-1-50004", data=data, method="POST")
            assert urllib.request.urlopen(again, timeout=10).read().decode().startswith("saved ")
        assert len(list(Path(tmp).iterdir())) == 2, "a resend was saved twice"
        try:
            urllib.request.urlopen(base.replace(key, "wrongkey"), timeout=10)
            raise AssertionError("wrong key was accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 404
        assert ask_running_copy_to_show(srv.server_address[1], key) and shown, "show request failed"
        srv.shutdown()
        srv.server_close()
    return 0


def main():
    ap = argparse.ArgumentParser(description="Photo Drop " + __version__)
    ap.add_argument("--dest", default="~/Downloads", help="folder to save into")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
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
    print("Photo Drop %s on port %d, saving to %s" % (__version__, a.port, dest), flush=True)
    print("Open on your phone: %s" % (srv.link() or "(not connected to a network)"), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
