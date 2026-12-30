"""Opt-in, private-subnet-only, single-phone access to a filtered dashboard."""

import base64
import hmac
import io
import ipaddress
import re
import secrets
import subprocess
import threading
import time
from http.cookies import CookieError, SimpleCookie

# PIN entry works without additional packages. QR codes are generated locally.
try:
    import segno
except ImportError:
    segno = None

WIFI_PORT = 8767
PAIR_SECONDS = 600
SESSION_SECONDS = 12 * 3600
COOKIE = "db_mobile"
HOME_NETS = tuple(
    ipaddress.ip_network(p) for p in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def wifi():
    """Choose only the Mac Wi-Fi adapter, never a VPN/default/global interface."""

    def out(*args):
        return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=4, text=True)

    ports = out("/usr/sbin/networksetup", "-listallhardwareports")
    match = re.search(r"Hardware Port: (?:Wi-Fi|AirPort)\nDevice: (en\d+)\b", ports)
    if not match:
        raise ValueError()
    info = out("/sbin/ifconfig", match[1])
    found = re.search(r"\binet ([\d.]+) netmask (0x[\da-fA-F]+)", info)
    if not found or "status: active" not in info:
        raise ValueError()
    mask = str(ipaddress.IPv4Address(int(found[2], 16)))
    address = ipaddress.IPv4Interface(f"{found[1]}/{mask}")
    if not any(address.network.subnet_of(net) for net in HOME_NETS):
        raise ValueError()
    return address


def qr_png(value):
    if segno is None:
        return ""
    buffer = io.BytesIO()
    segno.make_qr(value, error="m").save(buffer, kind="png", scale=7, border=4)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


class Pairing:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.RLock()
        self.clear()

    def clear(self):
        with self.lock:
            self.pin = self.ticket = self.qr = self.session = self.peer = ""
            self.expires = 0
            self.attempts = 0

    def start(self, url):
        with self.lock:
            self.clear()
            self.ticket = secrets.token_urlsafe(28)
            self.pin = f"{secrets.randbelow(10**8):08d}"
            self.qr = qr_png(url + "#pair=" + self.ticket)
            self.expires = int(self.clock()) + PAIR_SECONDS

    def details(self):
        with self.lock:
            if self.expires <= self.clock():
                self.clear()
                return {"state": "off"}
            result = {"state": "paired" if self.session else "pairing", "expires_at": self.expires}
            if not self.session:
                result.update(pin=self.pin, qr=self.qr)
            return result

    def pair(self, ip, code):
        with self.lock:
            if (
                self.session
                or not self.ticket
                or self.expires <= self.clock()
                or not code
                or not code.isascii()
                or len(code) > 80
            ):
                return None
            if not (hmac.compare_digest(code, self.ticket) or hmac.compare_digest(code, self.pin)):
                self.attempts += 1
                if self.attempts >= 6:
                    self.clear()
                return None
            self.clear()
            self.session = secrets.token_urlsafe(32)
            self.peer = ip
            self.expires = int(self.clock()) + SESSION_SECONDS
            return f"{COOKIE}={self.session}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECONDS}"

    def valid(self, ip, header):
        if not header or not header.isascii() or len(header) > 4096:
            return False
        try:
            jar = SimpleCookie(header)
            value = jar[COOKIE].value
            if not value.isascii():
                return False
        except (CookieError, KeyError, ValueError):
            return False
        with self.lock:
            return bool(
                self.session
                and self.peer == ip
                and self.expires > self.clock()
                and hmac.compare_digest(self.session, value)
            )


def filtered(info):
    """Whitelist phone fields. Do not forward Mac titles, answers, SSH output or memory."""

    def only(item, keys):
        return {k: item[k] for k in keys if k in item}

    data = only(info, ("app", "version", "now"))
    data["health"] = only(info["health"], ("codex", "claude", "remote", "checked_at"))
    data["memory"] = only(info["memory"], ("topics", "entries"))
    data["quotas"] = {}
    for provider, sample in only(info["quotas"], ("codex", "claude")).items():
        view = only(sample, ("status", "checked_at"))
        view["windows"] = [
            only(w, ("key", "used_percent", "reset_at")) for w in sample.get("windows", [])
        ]
        data["quotas"][provider] = view
    data.update(mobile=True, can_refresh=False, tasks=[])
    for task in info["tasks"]:
        row = {k: task[k] for k in ("id", "mode", "started", "finished", "status", "saved")}
        row.update(
            title="Task " + row["id"],
            events=[],
            models=only(task.get("models", {}), ("codex", "claude")),
        )
        for e in task["events"]:
            step = {k: e[k] for k in ("actor", "label", "started", "finished", "status", "verdict")}
            step["text"] = (
                "Review status only. See the full record on your computer."
                if e["status"] != "running"
                else ""
            )
            row["events"].append(step)
        data["tasks"].append(row)
    return data


class PhoneAccess:
    def __init__(self, server_class, handler, quota, interface=wifi, port=WIFI_PORT):
        self.server_class = server_class
        self.handler = handler
        self.quota = quota
        self.interface = interface
        self.port = port
        self.lock = threading.RLock()
        self.server = None

    def stop(self):
        with self.lock:
            if self.server:
                old, self.server = self.server, None
                old.pairing.clear()
                old.shutdown()
                old.server_close()

    def watch(self, server):
        while True:
            time.sleep(8)
            with self.lock:
                if self.server is not server:
                    return
                if server.pairing.details()["state"] == "off":
                    self.stop()
                    return
                # Also refuse a reused IP after the Mac moves to a different subnet.
                try:
                    current = self.interface()
                except (OSError, ValueError, subprocess.SubprocessError):
                    current = None
                if current != server.interface:
                    self.stop()
                    return

    def action(self, action):
        with self.lock:
            if action == "stop":
                self.stop()
            elif action == "start":
                self.stop()
                try:
                    nic = self.interface()
                    server = self.server_class((str(nic.ip), self.port), self.handler)
                except (OSError, ValueError, subprocess.SubprocessError):
                    return dict(
                        state="off",
                        error="Connect this Mac to a private Wi-Fi network and check that port 8767 is available.",
                    )
                server.interface = nic
                server.quotas = self.quota
                server.pairing = Pairing()
                server.url = f"http://{nic.ip}:{server.server_port}/"
                server.pairing.start(server.url)
                self.server = server
                threading.Thread(target=server.serve_forever, args=(0.2,), daemon=True).start()
                threading.Thread(target=self.watch, args=(server,), daemon=True).start()
            if not self.server:
                return dict(state="off")
            return dict(self.server.pairing.details(), url=self.server.url)
