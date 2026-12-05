# -*- coding: utf-8 -*-
"""Kiểm thử cho đợt Big Update 2026-12: proxy fail-closed, lưu trữ an toàn, bảo mật server cục bộ."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "flow_final_pipeline" / "scripts"
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import account_proxy_router as apr
import local_request_guard as lrg
import proxy_manager as pm
import storage_paths as sp


def _write_accounts(root: Path, rows: list) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "accounts.json").write_text(json.dumps(rows), encoding="utf-8")


class ProxyManagerLockTests(unittest.TestCase):
    def test_add_and_remove_do_not_deadlock_and_persist(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "proxy_config.json"
            with mock.patch.object(pm, "PROXY_CONFIG_FILE", cfg):
                mgr = pm.ProxyManager(log_func=lambda m: None)
                done = {}

                def _work():
                    pc = mgr.add_static("t1", "10.0.0.1", 8080, "u", "p")
                    mgr.add_rotating("r1", "KEY12345678")
                    mgr.remove(pc.id)
                    done["ok"] = True

                th = threading.Thread(target=_work, daemon=True)
                th.start()
                th.join(timeout=10)
                self.assertTrue(done.get("ok"), "add/remove bị treo (deadlock khoá)")
                saved = json.loads(cfg.read_text(encoding="utf-8"))
                self.assertEqual([p["name"] for p in saved["proxies"]], ["r1"])


class ProxyRouterFailClosedTests(unittest.TestCase):
    def test_proxy_id_resolves_from_dict_shaped_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "proxy_config.json"
            cfg.write_text(json.dumps({
                "proxies": [{"id": "abc123", "type": "static", "host": "10.1.2.3", "port": 3128,
                             "username": "u", "password": "p", "protocol": "http"}],
                "round_robin_idx": 0,
            }), encoding="utf-8")
            with mock.patch.object(apr, "PROXY_CONFIG_JSON", cfg):
                px = apr.parse_proxy_spec("proxy_id:abc123")
                self.assertEqual((px.host, px.port, px.username), ("10.1.2.3", 3128, "u"))
                with self.assertRaises(ValueError):
                    apr.parse_proxy_spec("proxy_id:does_not_exist")

    def test_set_account_proxy_rejects_unresolvable_instead_of_clearing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "auth"
            _write_accounts(root, [{"name": "Google_acc1", "profile_name": "acc1", "network_proxy": "1.2.3.4:8080"}])
            with mock.patch.object(apr, "PROXY_CONFIG_JSON", Path(tmp) / "missing.json"), \
                 mock.patch.object(apr, "ROOT_DIR", Path(tmp)):
                with self.assertRaises(ValueError):
                    apr.set_account_proxy("acc1", "proxy_id:nope", auth_root=root)
                rows = json.loads((root / "accounts.json").read_text(encoding="utf-8"))
                self.assertEqual(rows[0]["network_proxy"], "1.2.3.4:8080", "proxy cũ không được bị gỡ âm thầm")

    def test_configured_but_broken_proxy_raises_not_direct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "auth"
            _write_accounts(root, [
                {"name": "Google_bad", "profile_name": "bad", "network_proxy": "not a proxy !!"},
                {"name": "Google_direct", "profile_name": "direct", "network_proxy": ""},
                {"name": "Google_good", "profile_name": "good", "network_proxy": "socks5://u:p@5.6.7.8:1080"},
            ])
            with mock.patch.object(apr, "ACCOUNTS_JSON_PATHS", (root / "accounts.json",)):
                with self.assertRaises(apr.ProxyConfigError):
                    apr.get_account_proxy("bad", auth_root=root)
                with self.assertRaises(apr.ProxyConfigError):
                    apr.chrome_proxy_cli_args("bad", auth_root=root)
                with self.assertRaises(apr.ProxyConfigError):
                    apr.get_requests_proxies_for_profile("bad", auth_root=root)
                with self.assertRaises(apr.ProxyConfigError):
                    apr.get_playwright_proxy_for_profile("bad", auth_root=root)
                self.assertTrue(apr.is_proxy_required("bad", auth_root=root))

                self.assertIsNone(apr.get_account_proxy("direct", auth_root=root))
                self.assertEqual(apr.chrome_proxy_cli_args("direct", auth_root=root), [])
                self.assertFalse(apr.is_proxy_required("direct", auth_root=root))
                # Tên profile không có proxy không được bị hiểu nhầm là chuỗi proxy sai.
                self.assertEqual(apr.ensure_local_proxy_forwarder("direct", auth_root=root), "")

                good = apr.get_account_proxy("good", auth_root=root)
                self.assertEqual((good.scheme, good.host, good.port), ("socks5", "5.6.7.8", 1080))

                px, err = apr.describe_account_proxy("bad", auth_root=root)
                self.assertIsNone(px)
                self.assertIn("bad", err)

    def test_unsafe_profile_names_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "auth"
            root.mkdir()
            for bad in ("..\\..\\evil", "../evil", "a/b", "c:evil", ".."):
                with self.assertRaises(ValueError, msg=bad):
                    apr.set_account_proxy(bad, "1.2.3.4:8080", auth_root=root)
            self.assertFalse((Path(tmp) / "evil.json").exists())


class StorageSafetyTests(unittest.TestCase):
    def test_dedup_keeps_newer_and_backs_up_the_other(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flat = root / "final_videos" / "123_nv2_v1.mp4"
            sub = root / "final_videos" / "nv2" / "123_nv2_v1.mp4"
            sub.parent.mkdir(parents=True)
            flat.write_bytes(b"OLD" * 1000)          # cũ hơn nhưng LỚN hơn
            sub.write_bytes(b"NEW" * 10)             # bản render mới, nhỏ hơn
            old_t = time.time() - 3600
            os.utime(flat, (old_t, old_t))

            sp._safe_move_or_dedup(str(flat), str(sub))

            self.assertEqual(sub.read_bytes(), b"NEW" * 10, "bản render mới hơn phải được giữ lại")
            self.assertFalse(flat.exists())
            backups = list((root / "_duplicates_backup").rglob("*.mp4"))
            self.assertEqual(len(backups), 1, "bản còn lại phải được cất vào backup, không bị xoá")
            self.assertEqual(backups[0].read_bytes(), b"OLD" * 1000)

    def test_dedup_newer_source_replaces_and_backs_up_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "final_videos" / "a_nv1_v1.mp4"
            dst = root / "final_videos" / "nv1" / "a_nv1_v1.mp4"
            dst.parent.mkdir(parents=True)
            dst.write_bytes(b"OLD-DEST")
            old_t = time.time() - 3600
            os.utime(dst, (old_t, old_t))
            src.write_bytes(b"NEW-SRC")
            sp._safe_move_or_dedup(str(src), str(dst))
            self.assertEqual(dst.read_bytes(), b"NEW-SRC")
            backups = list((root / "_duplicates_backup").rglob("*.mp4"))
            self.assertEqual([b.read_bytes() for b in backups], [b"OLD-DEST"])

    def test_identical_duplicate_is_simply_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "final_videos" / "x.mp4"
            dst = root / "final_videos" / "nv1" / "x.mp4"
            dst.parent.mkdir(parents=True)
            src.write_bytes(b"SAME")
            dst.write_bytes(b"SAME")
            sp._safe_move_or_dedup(str(src), str(dst))
            self.assertFalse(src.exists())
            self.assertFalse((root / "_duplicates_backup").exists())

    def test_output_root_on_missing_drive_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "engine_settings.json"
            missing = None
            for letter in "QXYZWVUT":
                if not os.path.exists(f"{letter}:\\"):
                    missing = f"{letter}:\\Video OutPut SkillAutoVeo"
                    break
            if missing is None or os.name != "nt":
                self.skipTest("không tìm được ổ đĩa không tồn tại để thử")
            cfg.write_text(json.dumps({"output_root_dir": missing}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"SKILL_OUTPUT_ROOT_DIR": ""}):
                self.assertEqual(sp.get_configured_output_root(str(cfg)), "")
            usable = Path(tmp) / "out" / "deep"
            cfg.write_text(json.dumps({"output_root_dir": str(usable)}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"SKILL_OUTPUT_ROOT_DIR": ""}):
                self.assertEqual(
                    os.path.normcase(sp.get_configured_output_root(str(cfg))),
                    os.path.normcase(str(usable)),
                )


class LocalRequestGuardTests(unittest.TestCase):
    def test_guard_rules(self):
        chk = lrg.check_local_request
        self.assertTrue(chk({"Host": "127.0.0.1:8456"})[0])                                   # CLI / Python
        self.assertTrue(chk({"Host": "localhost:8456", "Origin": "http://localhost:8456"})[0])  # giao diện tool
        ok, _why, cors = chk({"Host": "127.0.0.1:4000", "Origin": "chrome-extension://abcdefgh"})
        self.assertTrue(ok)
        self.assertEqual(cors, "chrome-extension://abcdefgh")
        self.assertFalse(chk({"Host": "127.0.0.1:8456", "Origin": "https://evil.example"})[0])
        self.assertFalse(chk({"Host": "127.0.0.1:8456", "Origin": "null"})[0])
        self.assertFalse(chk({"Host": "evil.example:8456"})[0])                               # DNS rebinding
        self.assertFalse(chk({"Host": "127.0.0.1:8456", "Sec-Fetch-Site": "cross-site"})[0])  # <img>/form trang lạ
        self.assertTrue(chk({"Host": "127.0.0.1:8456", "Sec-Fetch-Site": "same-origin"})[0])
        self.assertFalse(chk({"Host": "127.0.0.1", "Origin": "http://127.0.0.1.evil.example"})[0])
        self.assertTrue(chk({"Host": "[::1]:8456"})[0])


class WebServerSecurityTests(unittest.TestCase):
    """Chạy handler thật trên cổng tạm (không gọi main() nên không bật dịch vụ nền)."""

    @classmethod
    def setUpClass(cls):
        import server as srv
        from http.server import ThreadingHTTPServer
        cls.srv = srv
        # Bản thương mại chặn POST khi máy chưa kích hoạt bản quyền; ở đây chỉ kiểm tra lớp bảo vệ request cục bộ.
        _cloud_mod = getattr(srv, "_cloud", None)
        if _cloud_mod is not None:
            _gate = mock.patch.object(_cloud_mod, "require_auth_response", return_value=(True, 200, ""))
            _gate.start()
            cls.addClassCleanup(_gate.stop)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.SkillWebHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        hdrs = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {}
        return resp.status, payload, dict(resp.getheaders())

    def test_foreign_origin_is_blocked_and_no_wildcard_cors(self):
        st, _p, hd = self._req("GET", "/api/mcp/status", headers={"Origin": "https://evil.example"})
        self.assertEqual(st, 403)
        self.assertNotIn("Access-Control-Allow-Origin", hd)

        st, _p, hd = self._req("POST", "/api/mcp/rotate-token", body={}, headers={"Origin": "https://evil.example"})
        self.assertEqual(st, 403)

        st, _p, _hd = self._req("GET", "/api/mcp/status", headers={"Host": "attacker.example"})
        self.assertEqual(st, 403)

        st, _p, _hd = self._req("OPTIONS", "/api/open-file", headers={"Origin": "https://evil.example"})
        self.assertEqual(st, 403)

    def test_same_origin_and_non_browser_clients_still_work(self):
        st, _p, hd = self._req("GET", "/api/mcp/status")
        self.assertEqual(st, 200)
        self.assertNotEqual(hd.get("Access-Control-Allow-Origin"), "*")
        own = f"http://127.0.0.1:{self.port}"
        st, _p, hd = self._req("GET", "/api/mcp/status", headers={"Origin": own})
        self.assertEqual(st, 200)
        self.assertEqual(hd.get("Access-Control-Allow-Origin"), own)

    def test_open_file_refuses_outside_paths_and_executables(self):
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        outside = os.path.join(sysroot, "System32", "cmd.exe")
        if os.path.exists(outside):
            st, payload, _ = self._req("POST", "/api/open-file", body={"path": outside, "dry_run": True})
            self.assertEqual(st, 403, payload)
        # File chạy được ngay trong thư mục tool cũng không được mở.
        st, payload, _ = self._req("POST", "/api/open-file", body={"path": str(ROOT / "Chay_Skill_Web.bat"), "dry_run": True})
        self.assertEqual(st, 403, payload)
        # Tài liệu trong thư mục tool thì mở được (dry_run: không mở thật).
        st, payload, _ = self._req("POST", "/api/open-file", body={"path": str(ROOT / "README.md"), "dry_run": True})
        self.assertEqual(st, 200, payload)
        self.assertTrue(payload.get("ok"))




class CliproxyConfigTests(unittest.TestCase):
    def test_generates_per_machine_config_and_never_overwrites(self):
        import tempfile
        import cliproxy_config as cpc

        with tempfile.TemporaryDirectory() as tmp:
            cfg = cpc.ensure_cliproxy_config(tmp)
            text = cfg.read_text(encoding="utf-8")
            self.assertIn('host: "127.0.0.1"', text)
            self.assertIn('auth-dir: "~/.cli-proxy-api"', text)
            self.assertNotIn("C:\\Users", text)
            self.assertNotIn('secret-key: ""', text)
            self.assertIn(cpc.DEFAULT_LOCAL_API_KEY, text)
            # Khoá quản trị mỗi máy một khác
            with tempfile.TemporaryDirectory() as tmp2:
                self.assertNotEqual(text, cpc.ensure_cliproxy_config(tmp2).read_text(encoding="utf-8"))
            # Đã có file thì giữ nguyên
            cfg.write_text("host: \"127.0.0.1\"\n# user edited\n", encoding="utf-8")
            self.assertIn("# user edited", cpc.ensure_cliproxy_config(tmp).read_text(encoding="utf-8"))

    def test_config_yaml_is_not_tracked(self):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.path.isdir(os.path.join(root, ".git")):
            self.skipTest("không phải git checkout")
        res = subprocess.run(["git", "ls-files", "CLIProxy/config.yaml"], cwd=root, capture_output=True, text=True)
        self.assertEqual(res.stdout.strip(), "")


class TemplateCodeUniquenessTests(unittest.TestCase):
    def test_every_template_config_code_is_unique(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Template")
        seen = {}
        for entry in sorted(os.listdir(root)):
            cfg_path = os.path.join(root, entry, "template_config.json")
            if not os.path.isfile(cfg_path):
                continue
            with open(cfg_path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            code = str(cfg.get("code") or cfg.get("template_code") or "").strip()
            if not code:
                continue
            self.assertNotIn(code, seen, f"Mã template {code} bị trùng: {seen.get(code)} và {entry}")
            seen[code] = entry
        self.assertGreaterEqual(len(seen), 7)


class ProjectLookupIsReadOnlyTests(unittest.TestCase):
    """Tra cứu dự án không được tạo thư mục rác và không được đọc ra ngoài thư mục dự án."""

    def setUp(self):
        import veo_skill_cli as core

        self.core = core
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.projects = self.root / "projects"
        self.projects.mkdir()
        patches = [
            mock.patch.object(core, "PROJECTS_DIR", self.projects),
            mock.patch.object(core, "PROJECTS_INDEX_FILE", self.projects / "projects_index.json"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_unknown_id_creates_no_folder(self):
        self.assertIsNone(self.core.load_project("proj_khong_ton_tai"))
        self.assertEqual([p.name for p in self.projects.iterdir()], [])

    def test_traversal_id_is_refused(self):
        outside = self.root / "ngoai"
        outside.mkdir()
        (outside / "project.json").write_text(json.dumps({"id": "x", "name": "bi mat"}), encoding="utf-8")
        for bad in ("../ngoai", "..\\ngoai", str(outside), "..", "."):
            self.assertIsNone(self.core.load_project(bad), bad)
        self.assertEqual([p.name for p in self.projects.iterdir()], [])

    def test_existing_project_still_loads_by_id_and_name(self):
        pdir = self.projects / "proj_a1"
        pdir.mkdir()
        (pdir / "project.json").write_text(json.dumps({"id": "proj_a1", "name": "Du an A"}), encoding="utf-8")
        (self.projects / "projects_index.json").write_text(
            json.dumps([{"id": "proj_a1", "name": "Du an A"}]), encoding="utf-8")
        self.assertEqual(self.core.load_project("proj_a1")["name"], "Du an A")
        self.assertEqual(self.core.load_project("du an a")["id"], "proj_a1")


if __name__ == "__main__":
    unittest.main()
