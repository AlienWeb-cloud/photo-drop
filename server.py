#!/usr/bin/env python3
"""Photo Drop: a phone opens one page, takes or picks photos, they land on this computer.

Run:  python3 server.py --dest ~/Downloads
The page lives at http://<computer-ip>:<port>/<key>/ . The key is made on first run and
kept in key.txt beside this file; without it every path is a 404.
"""
import argparse
import os
import re
import secrets
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
MAX_BYTES = 200 * 1024 * 1024
ALLOWED = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".dng",
           ".mp4", ".mov", ".3gp", ".webm"}


def load_key():
    f = HERE / "key.txt"
    if f.exists():
        k = f.read_text().strip()
        if k:
            return k
    k = secrets.token_urlsafe(9)
    f.write_text(k + "\n")
    os.chmod(f, 0o600)
    return k


def lan_ip():
    # Ask the OS which local address it would use to reach the internet; nothing is sent.
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "<this-computer>"


def safe_name(raw):
    base = os.path.basename(raw or "").strip()
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._")[:60] or "photo"
    return stem, ext


class Handler(BaseHTTPRequestHandler):
    server_version = "PhotoDrop/1"
    timeout = 120

    def log_message(self, fmt, *args):
        print("%s %s %s" % (time.strftime("%H:%M:%S"), self.client_address[0], fmt % args), flush=True)

    def handle(self):
        # A phone browser often tries https:// first. Close a TLS hello at once so it
        # falls back to plain http instead of getting garbage back.
        try:
            first = self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return
        if first == b"\x16":
            print("%s %s TLS attempt closed (browser tried https)" % (time.strftime("%H:%M:%S"), self.client_address[0]), flush=True)
            return
        super().handle()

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
            if not self.path.endswith("/"):
                self.send_response(301)
                self.send_header("Location", "/%s/" % self.server.key)
                self.end_headers()
                return
            return self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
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
        data = b"".join(parts)
        dest = self.server.dest
        stamp = time.strftime("%Y%m%d-%H%M%S")
        n = 0
        try:
            while True:
                final = dest / ("%s-%s%s%s" % (stamp, stem, "" if n == 0 else "-%d" % n, ext))
                try:
                    with open(final, "xb") as fh:  # "x" = never overwrite an existing file
                        fh.write(data)
                    break
                except FileExistsError:
                    n += 1
        except OSError as e:
            return self.send(500, "could not save: %s" % (e.strerror or e))
        size = final.stat().st_size
        print("SAVED %s (%d bytes)" % (final, size), flush=True)
        return self.send(200, "saved %s %d" % (final.name, size))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default="~/Downloads")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--bind", default="0.0.0.0")
    a = ap.parse_args()
    dest = Path(os.path.expanduser(a.dest)).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer((a.bind, a.port), Handler)
    srv.key = load_key()
    srv.dest = dest
    print("Photo Drop on port %d, saving to %s" % (a.port, dest), flush=True)
    print("Open on your phone: http://%s:%d/%s/" % (lan_ip(), a.port, srv.key), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
