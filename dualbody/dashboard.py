"""Separate Mac and paired phone views. Neither endpoint can submit jobs."""

import ipaddress
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .demo import demo_task
from .phone import PhoneAccess, filtered
from .quotas import Quotas
from .store import DATA, ROOT, load_json, utc_now

FILES = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/app.js": ("app.js", "application/javascript"),
    "/style.css": ("style.css", "text/css"),
}
MAC = {
    "/phone": ("phone.html", "text/html"),
    "/phone.css": ("phone.css", "text/css"),
    "/phone.js": ("phone.js", "application/javascript"),
}
JOIN = {
    "/": ("join.html", "text/html"),
    "/join.css": ("join.css", "text/css"),
    "/join.js": ("join.js", "application/javascript"),
}


def state(home=DATA, quotas=None):
    tasks = [load_json(p) for p in (home / "monitor").glob("D-??????.json")]
    tasks = sorted(filter(bool, tasks), key=lambda t: t["started"], reverse=True)[:24]
    # The web process never opens the journal, profiles, task results or SSH settings.
    return dict(
        app="DualBody",
        version=2,
        now=utc_now(),
        tasks=tasks,
        mobile=False,
        demo=False,
        can_pair=sys.platform == "darwin",
        quotas=quotas.snapshot() if quotas is not None else {},
        can_refresh=quotas is not None,
        health=load_json(home / "health.json", {}),
        memory=load_json(home / "counts.json", {"topics": 0, "entries": 0}),
    )


class WebServer(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self):
        request, addr = super().get_request()
        request.settimeout(6)
        return request, addr


class Handler(BaseHTTPRequestHandler):
    server_version = "DualBody"
    sys_version = ""

    def log_message(self, *args):
        pass

    def reply(self, code, body=b"", mime="text/plain", cookie=None):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:",
        )
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def emit(self, value):
        return self.reply(200, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def static(self, files):
        if self.path not in files:
            return self.reply(404)
        name, mime = files[self.path]
        file = ROOT / "web" / name
        if file.is_symlink() or not file.is_file():
            return self.reply(404)
        return self.reply(200, file.read_bytes(), mime)

    def valid(self, hosts):
        host = self.headers.get("Host")
        if host not in hosts or len(self.headers.get_all("Host", [])) != 1:
            return False
        if self.command == "POST":
            # Never accept HTML form submissions, external origins or arbitrary verbs.
            return (
                self.headers.get("Origin") == "http://" + host
                and self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
                and self.headers.get("Transfer-Encoding") is None
            )
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.headers.get("Sec-Fetch-Mode") == "navigate" and self.path == "/"
        return True

    def local(self):
        return self.valid(
            {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        )

    def do_GET(self):
        if not self.local():
            return self.reply(403)
        if self.server.demo:
            if self.path == "/api/state":
                return self.emit(
                    dict(
                        app="DualBody",
                        version=2,
                        demo=True,
                        now=utc_now(),
                        tasks=[demo_task()],
                        can_refresh=False,
                        can_pair=False,
                        mobile=False,
                        health={},
                        memory={},
                        quotas={},
                    )
                )
            return self.static(FILES)
        if self.path == "/api/state":
            return self.emit(state(quotas=self.server.quotas))
        return self.static({**FILES, **MAC})

    def do_POST(self):
        if self.server.demo or not self.local() or self.headers.get("Content-Length", "0") != "0":
            return self.reply(403)
        if (
            self.server.quotas
            and self.path == "/api/refresh"
            and self.headers.get("X-DualBody-Refresh") == "1"
        ):
            return self.reply(202 if self.server.quotas.request(manual=True) else 429)
        if self.path == "/api/phone" and self.server.phone:
            action = self.headers.get("X-DualBody-Phone")
            if action in ("start", "status", "stop"):
                return self.emit(self.server.phone.action(action))
        return self.reply(404)

    def do_HEAD(self):
        return self.do_GET()


class MobileHandler(Handler):
    def member(self):
        peer = ipaddress.ip_address(self.client_address[0])
        address = f"{self.server.interface.ip}:{self.server.server_port}"
        return peer in self.server.interface.network and self.valid({address})

    def do_GET(self):
        if not self.member():
            return self.reply(403)
        paired = self.server.pairing.valid(self.client_address[0], self.headers.get("Cookie"))
        if not paired:
            if self.path in JOIN:
                return self.static(JOIN)
            return self.reply(401)
        if self.path == "/api/state":
            return self.emit(filtered(state(quotas=self.server.quotas)))
        return self.static(FILES)

    def do_POST(self):
        if not self.member() or self.path != "/pair" or self.headers.get("X-DualBody-Pair") != "1":
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 80:
                return self.reply(400)
            code = self.rfile.read(size).decode("ascii")
        except (ValueError, UnicodeError):
            return self.reply(400)
        cookie = self.server.pairing.pair(self.client_address[0], code)
        return self.reply(204, cookie=cookie) if cookie else self.reply(403)


def serve(port=8786, demo=False, no_quotas=False):
    with WebServer(("127.0.0.1", port), Handler) as http:
        http.demo = demo
        http.quotas = None if (demo or no_quotas) else Quotas()
        http.phone = None
        if not demo and sys.platform == "darwin":
            http.phone = PhoneAccess(WebServer, MobileHandler, http.quotas)
        print(f"http://127.0.0.1:{http.server_port}/", flush=True)
        try:
            http.serve_forever()
        finally:
            if http.phone:
                http.phone.stop()
