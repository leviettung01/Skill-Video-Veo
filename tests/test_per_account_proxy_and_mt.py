# -*- coding: utf-8 -*-
"""Automated verification for per-account proxy routing, HTTP/SOCKS5 authenticated forwarder,
account schema isolation, and Playwright per-context proxy routing."""
import base64
import json
import os
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "flow_final_pipeline" / "scripts"
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import account_proxy_router as apr
import google_flow_auth as gfa


class _ThreadingServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class TestPerAccountProxyAndMultiAccount(unittest.TestCase):
    def test_01_proxy_parser_formats_and_safety(self):
        # 1. ip:port:user:pass
        p1 = apr.parse_proxy_spec("113.161.42.10:8080:myuser:p@ss:word#1")
        self.assertIsNotNone(p1)
        self.assertEqual(p1.scheme, "http")
        self.assertEqual(p1.host, "113.161.42.10")
        self.assertEqual(p1.port, 8080)
        self.assertEqual(p1.username, "myuser")
        self.assertEqual(p1.password, "p@ss:word#1")
        self.assertIn("http://myuser:p%40ss%3Aword%231@113.161.42.10:8080", p1.to_requests_url())

        # 2. socks5://user:pass@ip:port -> socks5h:// for remote DNS
        p2 = apr.parse_proxy_spec("socks5://vnuser:vnpass@14.232.10.20:1080")
        self.assertEqual(p2.scheme, "socks5")
        self.assertEqual(p2.to_requests_url(remote_dns=True), "socks5h://vnuser:vnpass@14.232.10.20:1080")
        self.assertEqual(p2.rate_bucket_key(), "proxy:14.232.10.20:1080")

        # 3. UUIDs and local CLIProxy must NEVER be parsed as account network proxies
        self.assertIsNone(apr.parse_proxy_spec("866b476d-5baa-46a5-8ead-47fc8c874a9c"))
        self.assertIsNone(apr.parse_proxy_spec("http://127.0.0.1:8317"))
        self.assertIsNone(apr.parse_proxy_spec(""))

    def test_02_schema_separation_and_commit_login_preservation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "native_profiles" / "flow_acc_test").mkdir(parents=True, exist_ok=True)
            (root / "browser_settings").mkdir(parents=True, exist_ok=True)
            gfa.save_browser_settings(root, "flow_acc_test", {"channel": "chrome", "login_mode": "system_chrome"})

            seed_rows = [{
                "name": "Google_test@gmail.com",
                "proxy_url": "ab780d26-84e2-4c3c-929f-a1094d91f84d",
                "api_key": "flow_cookie:SID=abc",
                "profile_name": "flow_acc_test",
                "google_email": "test@gmail.com",
                "active": True,
            }]
            apr._atomic_write_json(root / "accounts.json", seed_rows)

            apr.set_account_proxy(
                "flow_acc_test",
                "113.161.10.20:8888:u1:p1",
                auth_root=root,
                exit_ip="113.161.10.20",
                country="VN",
            )
            rows_after = json.loads((root / "accounts.json").read_text(encoding="utf-8"))
            self.assertEqual(rows_after[0]["project_id"], "ab780d26-84e2-4c3c-929f-a1094d91f84d")
            self.assertEqual(rows_after[0]["proxy_url"], "ab780d26-84e2-4c3c-929f-a1094d91f84d")
            self.assertEqual(rows_after[0]["network_proxy"], "http://u1:p1@113.161.10.20:8888")
            self.assertEqual(rows_after[0]["proxy_country"], "VN")

            # Verify commit_login preserves network_proxy when updating project_id & token!
            new_proj = "11111111-2222-3333-4444-555555555555"
            updated_row = gfa.commit_login(root, "flow_acc_test", "test@gmail.com", "flow_cookie:SID=xyz", new_proj)
            self.assertEqual(updated_row["project_id"], new_proj)
            self.assertEqual(updated_row["network_proxy"], "http://u1:p1@113.161.10.20:8888")

            # Verify native_login_command injects loopback proxy + WebRTC protection flags
            cmd = gfa.native_login_command("chrome.exe", root / "native_profiles" / "flow_acc_test", auth_root=root)
            joined = " ".join(cmd)
            self.assertIn("--proxy-server=http://127.0.0.1:", joined)
            self.assertIn("--force-webrtc-ip-handling-policy=disable_non_proxied_udp", joined)

    def test_03_authenticated_http_and_socks5_local_forwarder(self):
        # Target HTTP origin server
        class TargetHandler(socketserver.BaseRequestHandler):
            def handle(self):
                _ = self.request.recv(4096)
                body = b'{"origin":"mock-target-ok"}'
                resp = (
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                    + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
                    + body
                )
                self.request.sendall(resp)

        # Mock authenticated HTTP upstream proxy supporting both plain HTTP and CONNECT
        expected_b64 = base64.b64encode(b"pxuser:pxpass").decode("ascii")
        http_auth_seen = []

        class UpstreamHttpProxyHandler(socketserver.BaseRequestHandler):
            def handle(self):
                raw = self.request.recv(8192).decode("latin-1", errors="replace")
                if f"Proxy-Authorization: Basic {expected_b64}" not in raw:
                    self.request.sendall(b"HTTP/1.1 407 Proxy Auth Required\r\n\r\n")
                    return
                http_auth_seen.append(True)
                first = raw.split("\r\n", 1)[0]
                method, target, _ = first.split(" ", 2)
                if method == "CONNECT":
                    h, p = target.rsplit(":", 1)
                    up_s = socket.create_connection((h, int(p)), timeout=5)
                    self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    apr._pump_bidirectional(self.request, up_s, idle_timeout=5.0)
                else:
                    u = urllib.parse.urlsplit(target)
                    eff_h = "127.0.0.1" if u.hostname in ("mock.local", "127.0.0.1") else u.hostname
                    up_s = socket.create_connection((eff_h, u.port), timeout=5)
                    up_s.sendall(f"GET {u.path or '/'} HTTP/1.1\r\nHost: {u.hostname}\r\n\r\n".encode("latin-1"))
                    self.request.sendall(up_s.recv(8192))
                    up_s.close()

        # Mock authenticated SOCKS5 upstream proxy (RFC 1928 + RFC 1929)
        socks_auth_seen = []

        class UpstreamSocks5Handler(socketserver.BaseRequestHandler):
            def handle(slf):
                greet = apr._recv_exact(slf.request, 2)
                methods = apr._recv_exact(slf.request, greet[1])
                self.assertIn(0x02, methods)
                slf.request.sendall(b"\x05\x02")
                ver = apr._recv_exact(slf.request, 1)[0]
                ulen = apr._recv_exact(slf.request, 1)[0]
                uname = apr._recv_exact(slf.request, ulen).decode("utf-8")
                plen = apr._recv_exact(slf.request, 1)[0]
                pw = apr._recv_exact(slf.request, plen).decode("utf-8")
                if (ver, uname, pw) != (1, "skuser", "skpass"):
                    slf.request.sendall(b"\x01\x01")
                    return
                socks_auth_seen.append(True)
                slf.request.sendall(b"\x01\x00")
                hdr = apr._recv_exact(slf.request, 4)
                self.assertEqual(hdr[3], 0x03)  # Must use remote DNS ATYP=0x03
                dlen = apr._recv_exact(slf.request, 1)[0]
                dhost = apr._recv_exact(slf.request, dlen).decode("ascii")
                dport = struct.unpack("!H", apr._recv_exact(slf.request, 2))[0]
                eff_h = "127.0.0.1" if dhost in ("mock.local", "127.0.0.1") else dhost
                up_s = socket.create_connection((eff_h, dport), timeout=5)
                slf.request.sendall(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x00")
                apr._pump_bidirectional(slf.request, up_s, idle_timeout=5.0)

        target_srv = _ThreadingServer(("127.0.0.1", 0), TargetHandler)
        http_px_srv = _ThreadingServer(("127.0.0.1", 0), UpstreamHttpProxyHandler)
        socks_px_srv = _ThreadingServer(("127.0.0.1", 0), UpstreamSocks5Handler)
        for srv in (target_srv, http_px_srv, socks_px_srv):
            threading.Thread(target=srv.serve_forever, daemon=True).start()

        try:
            t_port = target_srv.server_address[1]
            hp_port = http_px_srv.server_address[1]
            sp_port = socks_px_srv.server_address[1]

            # Test HTTP+Auth via Local Forwarder (using non-loopback hostname mock.local so urllib doesn't bypass proxy!)
            p_http = apr.ParsedProxy("http", "127.0.0.1", hp_port, "pxuser", "pxpass")
            fwd_http_url = apr.ensure_local_proxy_forwarder(p_http)
            op1 = urllib.request.build_opener(urllib.request.ProxyHandler({"http": fwd_http_url}))
            with op1.open(f"http://mock.local:{t_port}/check", timeout=5) as r1:
                self.assertEqual(json.loads(r1.read().decode())["origin"], "mock-target-ok")
            self.assertTrue(http_auth_seen)

            # Test SOCKS5+Auth via Local Forwarder (verifies remote DNS ATYP=0x03 for mock.local without local DNS!)
            p_socks = apr.ParsedProxy("socks5", "127.0.0.1", sp_port, "skuser", "skpass")
            fwd_socks_url = apr.ensure_local_proxy_forwarder(p_socks)
            op2 = urllib.request.build_opener(urllib.request.ProxyHandler({"http": fwd_socks_url}))
            with op2.open(f"http://mock.local:{t_port}/check", timeout=5) as r2:
                self.assertEqual(json.loads(r2.read().decode())["origin"], "mock-target-ok")
            self.assertTrue(socks_auth_seen)
        finally:
            for srv in (target_srv, http_px_srv, socks_px_srv):
                srv.shutdown()
                srv.server_close()

    def test_04_engine_settings_proxied_concurrency_profile(self):
        import engine_settings_manager as esm
        prof = esm.compute_flow_concurrency_profile(
            num_accounts=7,
            ready_tabs=1,
            multi_account_enabled=True,
            proxied_accounts=7,
            isolate_per_account_context=True,
        )
        self.assertEqual(prof["effective_accounts"], 7)
        self.assertEqual(prof["proxied_accounts"], 7)
        self.assertEqual(prof["optimal"]["max_inflight_per_account"], 3)
        self.assertEqual(prof["optimal"]["submit_delay_sec"], 10.0)
        # Throughput scales across all 7 independent proxy lanes without being throttled by 1 extension tab!
        self.assertGreaterEqual(prof["optimal"]["est_requests_per_min"], 35.0)

    def test_05_playwright_per_context_proxy_isolation(self):
        """Verify Chromium `proxy={'server': 'per-context'}` routes Context A -> Proxy A, Context B -> Proxy B, Context C -> Direct."""
        from playwright.sync_api import sync_playwright

        hits = []

        def _make_proxy_handler(tag_name: str):
            class _PxHandler(socketserver.BaseRequestHandler):
                def handle(slf):
                    raw = slf.request.recv(4096).decode("latin-1", errors="replace")
                    hits.append(tag_name)
                    body = f"<html><body>via-{tag_name}</body></html>".encode("utf-8")
                    slf.request.sendall(
                        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n"
                        + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
                        + body
                    )
            return _PxHandler

        class _DirectTargetHandler(socketserver.BaseRequestHandler):
            def handle(slf):
                _ = slf.request.recv(4096)
                hits.append("direct")
                body = b"<html><body>via-direct</body></html>"
                slf.request.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n"
                    + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
                    + body
                )

        px_a = _ThreadingServer(("127.0.0.1", 0), _make_proxy_handler("proxy_A"))
        px_b = _ThreadingServer(("127.0.0.1", 0), _make_proxy_handler("proxy_B"))
        direct_srv = _ThreadingServer(("127.0.0.1", 0), _DirectTargetHandler)
        for s in (px_a, px_b, direct_srv):
            threading.Thread(target=s.serve_forever, daemon=True).start()

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    headless=True,
                    proxy={"server": "per-context"},
                    args=list(apr.WEBRTC_PROTECTION_ARGS),
                )
                ctx_a = browser.new_context(proxy={"server": f"http://127.0.0.1:{px_a.server_address[1]}"})
                ctx_b = browser.new_context(proxy={"server": f"http://127.0.0.1:{px_b.server_address[1]}"})
                ctx_direct = browser.new_context(proxy={"server": apr.ensure_local_direct_forwarder()})

                pg_a = ctx_a.new_page()
                pg_a.goto("http://acc-a.example/flow", wait_until="domcontentloaded", timeout=10000)
                self.assertIn("via-proxy_A", pg_a.content())

                pg_b = ctx_b.new_page()
                pg_b.goto("http://acc-b.example/flow", wait_until="domcontentloaded", timeout=10000)
                self.assertIn("via-proxy_B", pg_b.content())

                pg_d = ctx_direct.new_page()
                pg_d.goto(f"http://127.0.0.1:{direct_srv.server_address[1]}/local", wait_until="domcontentloaded", timeout=10000)
                self.assertIn("via-direct", pg_d.content())

                for c in (ctx_a, ctx_b, ctx_direct):
                    c.close()
                browser.close()

            self.assertIn("proxy_A", hits)
            self.assertIn("proxy_B", hits)
            self.assertIn("direct", hits)
        finally:
            for s in (px_a, px_b, direct_srv):
                s.shutdown()
                s.server_close()

    def test_06_zero_runtime_enable_cdp_guardrails(self):
        """Verify raw_cdp_flow_session loads injected.js and strictly blocks Runtime.enable / Log.enable."""
        import raw_cdp_flow_session as rcfs

        js = rcfs._load_injected_mint_js()
        self.assertIn("__upprojectMintRecaptchaToken", js)
        dummy = object.__new__(rcfs.RawCdpSocket)
        for forbidden in ("Runtime.enable", "Log.enable", "Console.enable"):
            with self.assertRaises(ValueError):
                dummy.call(forbidden, {})


if __name__ == "__main__":
    unittest.main()
