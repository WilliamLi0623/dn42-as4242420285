#!/usr/bin/env python3
import datetime
import http.server
import json
import os
import socket
import subprocess

POP_CODE = os.environ.get("POP_CODE", "unknown")
POP_REGION = os.environ.get("POP_REGION", "unknown")
NODE_V4 = os.environ.get("NODE_LO_V4", "")
NODE_V6 = os.environ.get("NODE_LO_V6", "")
DRAIN_FILE = "/run/dn42-anycast/drain"
BIRD_CTL = "/run/bird-dn42/bird.ctl"


def birdc_ro(cmd: str) -> str:
    try:
        res = subprocess.run(
            ["/usr/sbin/birdc", "-r", "-s", BIRD_CTL, cmd],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return res.stdout.strip() or res.stderr.strip()
    except Exception as exc:
        return f"error: {exc}"


class DualStackHTTPServer(http.server.ThreadingHTTPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass

    def _send(self, code: int, ctype: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            if os.path.exists(DRAIN_FILE):
                self._send(503, "text/plain; charset=utf-8", b"draining\n")
            else:
                self._send(200, "text/plain; charset=utf-8", b"ok\n")
            return

        if path in ("/", "/json"):
            cip = self.client_address[0]
            if cip.startswith("::ffff:"):
                cip = cip[7:]
            payload = {
                "asn": "AS4242420285",
                "pop": POP_CODE,
                "region": POP_REGION,
                "node_v4": NODE_V4,
                "node_v6": NODE_V6,
                "anycast_v4": "172.21.114.254",
                "anycast_v6": "fd64:1031:4cf0:ffff::1",
                "client_ip": cip,
                "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            self._send(200, "application/json", (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
            return

        if path == "/lg":
            sections = [
                f"=== AS4242420285 Looking Glass ({POP_CODE} / {POP_REGION}) ===",
                "\n--- show protocols ---",
                birdc_ro("show protocols"),
                "\n--- show babel neighbors ---",
                birdc_ro("show babel neighbors"),
                "\n--- show route count ---",
                birdc_ro("show route count"),
            ]
            self._send(200, "text/plain; charset=utf-8", ("\n".join(sections) + "\n").encode("utf-8"))
            return

        self._send(404, "text/plain; charset=utf-8", b"not found\n")


if __name__ == "__main__":
    srv = DualStackHTTPServer(("::", 80), Handler)
    srv.serve_forever()
