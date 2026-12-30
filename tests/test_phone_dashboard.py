import http.client
import ipaddress
import json
import time
import unittest
from unittest.mock import Mock, patch

from dualbody import dashboard as ui
from dualbody import phone
from dualbody.quotas import Quotas


class AccessTests(unittest.TestCase):
    def test_one_time_secret_and_session(self):
        now = [1.0]
        session = phone.Pairing(lambda: now[0])
        session.start("http://192.168.1.2:8767/")
        self.assertTrue(
            session.qr.startswith("data:image/png;base64,") if phone.segno else not session.qr
        )
        sec = session.ticket
        ip = "192.168.1.4"
        self.assertIsNone(session.pair(ip, "x"))
        cookie = session.pair(ip, sec).split(";")[0]
        self.assertFalse(session.pair(ip, sec))
        self.assertTrue(session.valid(ip, cookie))
        self.assertFalse(session.valid("192.168.1.6", cookie))
        self.assertNotIn("pin", session.details())
        now[0] += phone.SESSION_SECONDS
        self.assertFalse(session.valid(ip, cookie))
        session.start("http://192.168.1.2:8767/")
        new = session.pin
        now[0] += phone.PAIR_SECONDS
        self.assertIsNone(session.pair(ip, new))

    def test_too_many_bad_codes_disarms(self):
        s = phone.Pairing()
        s.start("http://192.168.1.2:8767/")
        good = s.pin
        for _ in range(6):
            self.assertIsNone(s.pair("192.168.1.3", "bogus"))
        self.assertIsNone(s.pair("192.168.1.3", good))
        self.assertEqual(s.details()["state"], "off")

    def test_no_public_or_vpn_binding(self):
        with patch.object(
            phone.subprocess,
            "check_output",
            side_effect=[
                "Hardware Port: Wi-Fi\nDevice: en0\n",
                "inet 198.51.100.1 netmask 0xffffff00\nstatus: active",
            ],
        ):
            with self.assertRaises(ValueError):
                phone.wifi()
        with patch.object(
            phone.subprocess, "check_output", return_value="Hardware Port: VPN\nDevice: utun3\n"
        ):
            with self.assertRaises(ValueError):
                phone.wifi()

    def test_phone_only_allows_masked_get_after_pairing(self):
        quotas = Mock()
        quotas.snapshot.return_value = {"codex": {"status": "ok", "windows": []}}
        address = ipaddress.IPv4Interface("127.0.0.1/32")
        remote = phone.PhoneAccess(ui.WebServer, ui.MobileHandler, quotas, lambda: address, 0)
        self.addCleanup(remote.stop)
        start = remote.action("start")
        self.assertEqual(start["state"], "pairing")

        def call(path="/", code=None, cookie="", outside=False):
            port = remote.server.server_port
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            headers = {"Cookie": cookie}
            if code is not None:
                headers.update(
                    {
                        "Origin": "http://other.invalid" if outside else f"http://127.0.0.1:{port}",
                        "X-DualBody-Pair": "1",
                    }
                )
            c.request("POST" if code is not None else "GET", path, body=code, headers=headers)
            r = c.getresponse()
            result = (r.status, r.getheader("set-cookie", "").split(";")[0], r.read())
            c.close()
            return result

        self.assertEqual(call()[0], 200)
        self.assertEqual(call("/api/state")[0], 401)
        self.assertEqual(call("/pair", start["pin"], outside=True)[0], 403)
        status, cookie, _ = call("/pair", start["pin"])
        self.assertTrue(cookie)
        self.assertEqual(status, 204)
        self.assertEqual(call("/pair", start["pin"])[0], 403)
        self.assertEqual(call("/api/phone", cookie=cookie)[0], 404)
        self.assertEqual(call("/api/refresh", "", cookie=cookie)[0], 403)
        self.assertEqual(call("/data/remote.json", cookie=cookie)[0], 404)
        self.assertEqual(call("/phone", cookie=cookie)[0], 404)
        sample = dict(
            app="DualBody",
            version=2,
            now="t",
            health={},
            memory={},
            quotas={},
            tasks=[
                dict(
                    id="D-111111",
                    status="done",
                    started=0,
                    finished=10,
                    saved=1,
                    mode="duo",
                    title="sensitive title",
                    models={"claude": "claude-opus-5-5"},
                    events=[
                        dict(
                            actor="claude",
                            text="sensitive answer",
                            label="Review",
                            references=["sensitive history"],
                            status="done",
                            started=0,
                            finished=1,
                            verdict="PASS",
                        )
                    ],
                )
            ],
        )
        with patch.object(ui, "state", return_value=sample):
            code, _, body = call("/api/state", cookie=cookie)
        self.assertEqual(code, 200)
        self.assertNotIn(b"sensitive", body)
        self.assertEqual(json.loads(body)["tasks"][0]["models"], sample["tasks"][0]["models"])
        self.assertFalse(json.loads(body)["can_refresh"])
        self.assertTrue(json.loads(body)["mobile"])
        self.assertEqual(remote.action("status")["state"], "paired")
        remote.action("start")
        self.assertEqual(call("/api/state", cookie=cookie)[0], 401)
        self.assertEqual(remote.action("stop")["state"], "off")

    def test_quota_cooldown_does_not_invent_values(self):
        sample = dict(source="example", windows=[dict(key="7d", used_percent=37, reset_at=1000)])
        reader = Mock(side_effect=[sample, RuntimeError("private marker")])
        now = [0.0]
        q = Quotas({"codex": reader}, lambda: now[0])

        def current():
            q.snapshot()
            for _ in range(100):
                if not q.running:
                    break
                time.sleep(0.01)
            return q.snapshot()["codex"]

        self.assertEqual(current()["status"], "ok")
        now[0] += 15
        self.assertFalse(q.request(manual=True))
        now[0] += 290
        value = current()
        self.assertEqual(value["status"], "stale")
        self.assertNotIn("private marker", str(value))
        self.assertEqual(value["windows"], sample["windows"])
        self.assertEqual(reader.call_count, 2)
