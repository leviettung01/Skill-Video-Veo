# -*- coding: utf-8 -*-
"""
Zero-Runtime.enable Native Chrome CDP Session for Google Flow.

Why this exists:
- Playwright (`launch_persistent_context` AND `connect_over_cdp`) unconditionally sends `Runtime.enable`
  to every V8 target. Modern `recaptcha/enterprise.js` detects V8's `Runtime.enable` stack-serialization
  side effect (`console.debug(errWithStackGetter)`), penalizing the passive token score after ~30 requests
  with `403 PUBLIC_ERROR_UNUSUAL_ACTIVITY` (`[7]`).
- Talking directly to Chrome's loopback DevTools WebSocket with `Runtime.evaluate` (NEVER calling
  `Runtime.enable` or `Log.enable`) + minting tokens on a clean same-origin `/about?ext_pool=1` tab
  with pre/post `_grecaptcha` `localStorage` hygiene keeps `Runtime.enable` detection 100% `False`
  while preserving per-account profile & per-account proxy isolation without any browser extension.
"""

from __future__ import annotations

import base64
import json
import os
import random
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_NO_ARG = object()

_ABOUT_POOL_URLS = (
    "https://flow.google.com/about?ext_pool=1#overview",
    "https://flow.google.com/about?ext_pool=1#features",
    "https://flow.google.com/about?ext_pool=1#tools",
    "https://flow.google.com/about?ext_pool=1#models",
    "https://flow.google.com/about?ext_pool=1#showcase",
    "https://flow.google.com/about?ext_pool=1#community",
)

_PROACTIVE_ROTATE_EVERY = 20


def _load_injected_mint_js() -> str:
    here = Path(__file__).resolve().parent
    cand = here / "Extension Recapcha" / "LeVietTung_autoveo" / "injected.js"
    if cand.is_file():
        return cand.read_text(encoding="utf-8")
    raise FileNotFoundError(f"Missing injected.js at {cand}")


class RawCdpSocket:
    """Thread-safe RFC6455 loopback WebSocket client for CDP that NEVER enables Runtime/Log domains."""

    def __init__(self, ws_url: str, timeout: float = 90.0):
        u = urllib.parse.urlsplit(ws_url)
        self.ws_url = ws_url
        self._lock = threading.RLock()
        self._closed = False
        self.sock = socket.create_connection((u.hostname or "127.0.0.1", int(u.port)), timeout=timeout)
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        path_q = (u.path or "/") + (f"?{u.query}" if u.query else "")
        req = (
            f"GET {path_q} HTTP/1.1\r\n"
            f"Host: {u.netloc}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {sec_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        self.sock.sendall(req)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP WebSocket handshake closed unexpectedly")
            buf += chunk
        hdr_raw, rem = buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in hdr_raw.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"CDP WebSocket upgrade rejected: {hdr_raw[:120]!r}")
        self._buf = rem
        self._next_id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("CDP WebSocket EOF")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send_frame(self, payload: bytes, opcode: int = 0x1) -> None:
        mask_key = os.urandom(4)
        n = len(payload)
        hdr = bytearray([0x80 | opcode])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", n))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", n))
        hdr.extend(mask_key)
        masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_frame_text(self) -> str:
        while True:
            b0, b1 = self._recv_exact(2)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask_key = self._recv_exact(4) if masked else b""
            data = self._recv_exact(length)
            if masked:
                data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))
            if opcode == 0x8:
                self._closed = True
                raise RuntimeError("CDP WebSocket closed by Chrome")
            if opcode == 0x9:  # Ping -> Pong
                self._send_frame(data, opcode=0xA)
                continue
            if opcode in (0x1, 0x2):
                return data.decode("utf-8", errors="replace")

    def call(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        # Guardrail: NEVER allow Runtime.enable or Log.enable on this socket!
        if method in ("Runtime.enable", "Log.enable", "Console.enable"):
            raise ValueError(f"Forbidden CDP method {method} (leaks stack serialization)")
        with self._lock:
            if self._closed:
                raise RuntimeError("CDP WebSocket already closed")
            self._next_id += 1
            cid = self._next_id
            pkt = json.dumps({"id": cid, "method": method, "params": params or {}}, separators=(",", ":")).encode("utf-8")
            self._send_frame(pkt)
            while True:
                raw = self._recv_frame_text()
                msg = json.loads(raw)
                if msg.get("id") == cid:
                    if "error" in msg:
                        raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                    return msg.get("result") or {}

    def eval_raw(self, expression: str, await_promise: bool = True) -> Any:
        res = self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": bool(await_promise),
                "returnByValue": True,
            },
        )
        if "exceptionDetails" in res:
            exc_d = res["exceptionDetails"]
            txt = str((exc_d.get("exception") or {}).get("description") or exc_d.get("text") or exc_d)[:320]
            raise RuntimeError(f"JS evaluation error: {txt}")
        return (res.get("result") or {}).get("value")

    @property
    def is_closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        with self._lock:
            self._closed = True
            try:
                self.sock.close()
            except Exception:
                pass


class _RawMouseStub:
    def __init__(self, cdp: RawCdpSocket):
        self._cdp = cdp

    def move(self, x: float, y: float, steps: int = 1) -> None:
        try:
            self._cdp.call(
                "Input.dispatchMouseEvent",
                {"type": "mouseMoved", "x": float(x), "y": float(y)},
            )
        except Exception:
            pass


class RawCdpPage:
    """Playwright-compatible Page backed by RawCdpSocket + clean `/about` reCAPTCHA minting tab."""

    def __init__(self, context: "RawCdpContext", target_id: str, cdp: RawCdpSocket):
        self.context = context
        self.target_id = target_id
        self._cdp = cdp
        self.mouse = _RawMouseStub(cdp)
        self.profile_name: str = context.profile_name
        self._init_scripts: List[str] = []
        self._registered_scripts: set = set()  # đã đăng ký qua Page.addScriptToEvaluateOnNewDocument
        self._solver_lock = threading.RLock()
        self._solver_tid: Optional[str] = None
        self._solver_cdp: Optional[RawCdpSocket] = None
        self._solver_mints: int = 0
        self._pool_idx: int = random.randint(0, len(_ABOUT_POOL_URLS) - 1)
        self._injected_js: str = _load_injected_mint_js()

    def is_closed(self) -> bool:
        return self._cdp.is_closed or self.context.is_closed()

    @property
    def url(self) -> str:
        try:
            return str(self._cdp.eval_raw("location.href", await_promise=False) or "")
        except Exception:
            return ""

    def _register_init_script(self, script: str) -> bool:
        """Đăng ký script chạy ở ĐẦU mọi document mới (kể cả sau reload), giống Playwright `add_init_script`.

        `Page.addScriptToEvaluateOnNewDocument` không cần `Runtime.enable`/`Page.enable` nên không lộ dấu vết CDP.
        """
        if not script:
            return False
        if script in self._registered_scripts:
            return True
        try:
            res = self._cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            if isinstance(res, dict) and res.get("error"):
                return False
            self._registered_scripts.add(script)
            return True
        except Exception:
            return False

    def _prepare_init_scripts(self) -> List[str]:
        """Đăng ký mọi init script trước khi điều hướng; trả về các script KHÔNG đăng ký được (cần eval thủ công)."""
        pending = []
        for s in list(self._init_scripts) + list(self.context._init_scripts):
            if not self._register_init_script(s):
                pending.append(s)
        return pending

    def _eval_fallback_scripts(self, scripts: List[str]) -> None:
        for s in scripts:
            try:
                self._cdp.eval_raw(s, await_promise=False)
            except Exception:
                pass

    def add_init_script(self, script: str) -> None:
        if script and script not in self._init_scripts:
            self._init_scripts.append(script)
        self._register_init_script(script)

    def wait_for_timeout(self, ms: float) -> None:
        time.sleep(max(0.0, float(ms) / 1000.0))

    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: float = 45000) -> None:
        fallback_scripts = self._prepare_init_scripts()
        self._cdp.call("Page.navigate", {"url": str(url)})
        deadline = time.monotonic() + max(5.0, float(timeout) / 1000.0)
        time.sleep(0.35)
        while time.monotonic() < deadline:
            try:
                rs = self._cdp.eval_raw("document.readyState", await_promise=False)
                cur = self._cdp.eval_raw("location.href", await_promise=False) or ""
                if wait_until == "load":
                    if rs == "complete" and cur != "about:blank":
                        break
                else:
                    if rs in ("interactive", "complete") and cur != "about:blank":
                        break
            except Exception:
                pass
            time.sleep(0.25)
        self._eval_fallback_scripts(fallback_scripts)

    def reload(self, wait_until: str = "domcontentloaded", timeout: float = 35000) -> None:
        fallback_scripts = self._prepare_init_scripts()
        self._cdp.call("Page.reload", {"ignoreCache": False})
        deadline = time.monotonic() + max(5.0, float(timeout) / 1000.0)
        time.sleep(0.5)
        while time.monotonic() < deadline:
            try:
                rs = self._cdp.eval_raw("document.readyState", await_promise=False)
                if rs in ("interactive", "complete"):
                    break
            except Exception:
                pass
            time.sleep(0.25)
        self._eval_fallback_scripts(fallback_scripts)

    def wait_for_function(self, expression: str, timeout: float = 60000) -> None:
        deadline = time.monotonic() + max(2.0, float(timeout) / 1000.0)
        last_exc = None
        while time.monotonic() < deadline:
            try:
                ok = self.evaluate(expression)
                if ok:
                    return
            except Exception as exc:
                last_exc = exc
            time.sleep(0.35)
        raise TimeoutError(f"wait_for_function timed out ({last_exc}): {expression[:120]}")

    def evaluate(self, expression: str, arg: Any = _NO_ARG) -> Any:
        raw_s = str(expression or "").strip()
        trimmed_s = raw_s.rstrip("; \t\r\n")
        has_arg = arg is not _NO_ARG
        arg_json = json.dumps(arg) if has_arg else "undefined"
        wrapped = (
            "(async () => {"
            f"const __raw = {json.dumps(raw_s)};"
            f"const __trim = {json.dumps(trimmed_s)};"
            f"const __hasArg = {'true' if has_arg else 'false'};"
            f"const __arg = {arg_json};"
            "let __v;"
            "try { __v = (0, eval)('(' + __trim + ')'); }"
            "catch (_e) { return await (0, eval)(__raw); }"
            "return (typeof __v === 'function') ? (__hasArg ? await __v(__arg) : await __v()) : await __v;"
            "})()"
        )
        return self._cdp.eval_raw(wrapped, await_promise=True)

    # ── Dedicated clean /about solver tab (Zero Runtime.enable) ─────────
    def _close_solver_tab(self) -> None:
        if self._solver_cdp is not None:
            try:
                self._solver_cdp.close()
            except Exception:
                pass
            self._solver_cdp = None
        if self._solver_tid:
            try:
                self._cdp.call("Target.closeTarget", {"targetId": self._solver_tid})
            except Exception:
                pass
            self._solver_tid = None
        self._solver_mints = 0

    def _ensure_solver_tab(self) -> RawCdpSocket:
        if self._solver_cdp is not None and not self._solver_cdp.is_closed and self._solver_mints < _PROACTIVE_ROTATE_EVERY:
            return self._solver_cdp
        self._close_solver_tab()
        pool_url = _ABOUT_POOL_URLS[self._pool_idx % len(_ABOUT_POOL_URLS)]
        self._pool_idx += 1
        tid = self._cdp.call("Target.createTarget", {"url": pool_url}).get("targetId")
        if not tid:
            raise RuntimeError("Target.createTarget failed to open /about solver tab")
        self._solver_tid = tid
        time.sleep(1.2)
        ws_u = self.context._find_target_ws_url(tid, timeout_sec=10.0)
        s_cdp = RawCdpSocket(ws_u)
        t0 = time.monotonic()
        ready_ctx = False
        while time.monotonic() - t0 < 20.0:
            try:
                rs = s_cdp.eval_raw("document.readyState", await_promise=False)
                cur = s_cdp.eval_raw("location.href", await_promise=False) or ""
                if rs == "complete" and "flow.google.com" in str(cur):
                    ready_ctx = True
                    break
            except Exception:
                pass
            time.sleep(0.3)
        if not ready_ctx:
            s_cdp.close()
            raise RuntimeError("Solver /about tab execution context did not become ready")
        s_cdp.eval_raw(self._injected_js, await_promise=False)
        self._solver_cdp = s_cdp
        self._solver_mints = 0
        return s_cdp

    def purge_recaptcha_anchors(self) -> int:
        """Delete all _GRECAPTCHA anchor cookies (including CHIPS partitionKey) and cache_storage without touching Google login cookies."""
        removed = 0
        try:
            all_ck = self._cdp.call("Network.getAllCookies").get("cookies") or []
            for c in all_ck:
                if "grecaptcha" in str(c.get("name") or "").lower():
                    params: Dict[str, Any] = {
                        "name": c["name"],
                        "domain": c["domain"],
                        "path": c.get("path") or "/",
                    }
                    if c.get("partitionKey"):
                        params["partitionKey"] = c["partitionKey"]
                    try:
                        self._cdp.call("Network.deleteCookies", params)
                        removed += 1
                    except Exception:
                        pass
            for origin in ("https://www.recaptcha.net", "https://flow.google.com", "https://labs.google"):
                try:
                    self._cdp.call("Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "cache_storage"})
                except Exception:
                    pass
        except Exception:
            pass
        return removed

    def hard_reset_recaptcha(self) -> None:
        with self._solver_lock:
            self._close_solver_tab()
            self.purge_recaptcha_anchors()

    def mint_flow_recaptcha(self, action: str) -> Tuple[Optional[str], Optional[str]]:
        with self._solver_lock:
            last_err = None
            for attempt in range(2):
                try:
                    s_cdp = self._ensure_solver_tab()
                    tok = s_cdp.eval_raw(
                        f"window.__upprojectMintRecaptchaToken({json.dumps(str(action))})",
                        await_promise=True,
                    )
                    if isinstance(tok, str) and len(tok) >= 80:
                        self._solver_mints += 1
                        return tok, None
                    last_err = f"Short/empty reCAPTCHA token (len={len(str(tok or ''))})"
                except Exception as exc:
                    last_err = str(exc)
                self._close_solver_tab()
                if attempt == 0:
                    self.purge_recaptcha_anchors()
                    time.sleep(0.5)
            return None, last_err or "mint_flow_recaptcha failed"

    def close(self) -> None:
        with self._solver_lock:
            self._close_solver_tab()
        self._cdp.close()


class RawCdpContext:
    """Playwright-compatible BrowserContext wrapping a native Chrome process over zero-Runtime.enable CDP."""

    def __init__(self, prof_name: str, profile_dir: Path, cdp_port: int, proc: Any):
        self.profile_name = prof_name
        self.profile_dir = Path(profile_dir).resolve()
        self.cdp_port = int(cdp_port)
        self.proc = proc
        self._closed = False
        self._init_scripts: List[str] = []
        self.pages: List[RawCdpPage] = []

        tid, ws_u = self._wait_first_page_target(timeout_sec=15.0)
        pg_cdp = RawCdpSocket(ws_u)
        pg = RawCdpPage(self, tid, pg_cdp)
        pg.purge_recaptcha_anchors()
        self.pages.append(pg)

    def _list_targets(self) -> List[Dict[str, Any]]:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.cdp_port}/json", timeout=2.5) as r:
            return json.loads(r.read().decode("utf-8", errors="replace"))

    def _wait_first_page_target(self, timeout_sec: float = 15.0) -> Tuple[str, str]:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout_sec:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError("Native Chrome process exited prematurely")
            try:
                for t in self._list_targets():
                    if t.get("type") == "page" and t.get("webSocketDebuggerUrl") and t.get("id"):
                        return str(t["id"]), str(t["webSocketDebuggerUrl"])
            except Exception:
                pass
            time.sleep(0.25)
        raise TimeoutError(f"No CDP page target became ready on port {self.cdp_port}")

    def _find_target_ws_url(self, target_id: str, timeout_sec: float = 10.0) -> str:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout_sec:
            try:
                for t in self._list_targets():
                    if str(t.get("id") or "") == str(target_id) and t.get("webSocketDebuggerUrl"):
                        return str(t["webSocketDebuggerUrl"])
            except Exception:
                pass
            time.sleep(0.2)
        raise TimeoutError(f"CDP target {target_id} WebSocket URL not found")

    def is_closed(self) -> bool:
        return self._closed or (self.proc is not None and self.proc.poll() is not None)

    def add_init_script(self, script: str) -> None:
        if script and script not in self._init_scripts:
            self._init_scripts.append(script)
        for pg in list(self.pages):
            try:
                pg._register_init_script(script)
            except Exception:
                pass

    def add_cookies(self, cookies: List[Dict[str, Any]]) -> None:
        if not self.pages or not cookies:
            return
        try:
            self.pages[0]._cdp.call("Network.setCookies", {"cookies": cookies})
        except Exception:
            pass

    def cookies(self, urls: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        if not self.pages:
            return []
        params: Dict[str, Any] = {}
        if urls:
            params["urls"] = list(urls)
        res = self.pages[0]._cdp.call("Network.getCookies", params)
        return list(res.get("cookies") or [])

    def clear_cookies(self, name: Optional[str] = None) -> None:
        if not self.pages:
            return
        if name and "grecaptcha" in name.lower():
            self.pages[0].purge_recaptcha_anchors()

    def new_page(self) -> RawCdpPage:
        if not self.pages:
            raise RuntimeError("No base CDP page available")
        tid = self.pages[0]._cdp.call("Target.createTarget", {"url": "about:blank"}).get("targetId")
        ws_u = self._find_target_ws_url(tid, timeout_sec=10.0)
        pg = RawCdpPage(self, tid, RawCdpSocket(ws_u))
        self.pages.append(pg)
        return pg

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for p in list(self.pages):
            try:
                p.close()
            except Exception:
                pass
        self.pages.clear()
        try:
            import google_flow_auth as gfa
            gfa.close_chrome_profile_processes(self.profile_dir, timeout_sec=3.0)
        except Exception:
            pass
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
            except Exception:
                pass


def launch_zero_runtime_enable_chrome_context(prof_name: str, profile_dir: str | Path) -> RawCdpContext:
    """Launch installed Google Chrome on `profile_dir` (with per-account proxy if configured) and return a RawCdpContext."""
    import google_flow_auth as gfa
    try:
        import account_proxy_router as _apr
    except Exception:
        _apr = None

    chrome_exe = gfa.find_system_chrome()
    pdir_abs = Path(profile_dir).resolve()
    if gfa._is_chrome_profile_open(pdir_abs):
        if hasattr(gfa, "has_visible_chrome_profile_window") and not gfa.has_visible_chrome_profile_window(pdir_abs):
            gfa.close_chrome_profile_processes(pdir_abs, timeout_sec=3.5)
        if gfa._is_chrome_profile_open(pdir_abs):
            raise RuntimeError(f"Profile directory currently open in another window: {pdir_abs}")

    if hasattr(gfa, "_ensure_chrome_profile_display_name"):
        gfa._ensure_chrome_profile_display_name(pdir_abs)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s_port:
        s_port.bind(("127.0.0.1", 0))
        cdp_port = int(s_port.getsockname()[1])

    cmd = [
        chrome_exe,
        f"--user-data-dir={pdir_abs}",
        "--profile-directory=Default",
        f"--remote-debugging-port={cdp_port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--hide-crash-restore-bubble",
        "--disable-background-mode",
        "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--mute-audio",
        "--new-window",
        "--window-size=1260,840",
        "--window-position=110,65",
    ]
    if _apr is not None and prof_name:
        # Fail-closed: proxy đã gán mà hỏng → ProxyConfigError lan ra, không mở Chrome bằng IP thật.
        px_args = _apr.chrome_proxy_cli_args(prof_name)
        if px_args:
            cmd.extend(px_args)
    cmd.append("about:blank")

    clean_env = os.environ.copy()
    for pk in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        clean_env.pop(pk, None)

    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 4  # SW_SHOWNOACTIVATE
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=clean_env,
            startupinfo=si,
        )
    else:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=clean_env)

    t0 = time.monotonic()
    ready = False
    while time.monotonic() - t0 < 14.0:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/version", timeout=1.2) as rv:
                if rv.status == 200:
                    ready = True
                    break
        except Exception:
            time.sleep(0.25)
    if not ready:
        try:
            proc.terminate()
        except Exception:
            pass
        raise RuntimeError(f"Zero-Runtime.enable Chrome CDP port {cdp_port} failed to start")

    try:
        return RawCdpContext(prof_name=prof_name, profile_dir=pdir_abs, cdp_port=cdp_port, proc=proc)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
        raise
