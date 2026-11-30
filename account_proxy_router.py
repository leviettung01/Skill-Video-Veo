# -*- coding: utf-8 -*-
"""
Per-Account Network Proxy Router & Local Authenticated Tunnel Forwarder for Google Flow.

Supports:
- 1:1 Static ISP / Residential Proxy binding per Google Flow profile (`http` / `socks5` with or without `user:pass`).
- Local loopback HTTP+CONNECT forwarder (`127.0.0.1:<ephemeral_port>`) translating Chrome unauthenticated local
  proxy traffic into authenticated upstream HTTP or SOCKS5 (remote DNS ATYP=0x03) connections with zero password popups.
- Playwright `per-context` proxy dictionaries, `curl_cffi` / `httpx` / `requests` proxy mappings, and WebRTC leak-prevention flags.
- Safe separation between `project_id` (UUID) and `network_proxy` in `data/google_flow_grok/accounts.json`.
"""
from __future__ import annotations

import base64
import json
import os
import re
import select
import socket
import socketserver
import struct
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent
AUTH_ROOT = ROOT_DIR / "data" / "google_flow_grok"
ACCOUNTS_JSON_PATHS = (
    AUTH_ROOT / "accounts.json",
    ROOT_DIR / "accounts.json",
)
PROXY_CONFIG_JSON = ROOT_DIR / "proxy_config.json"

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_LOCAL_CLIPROXY_HOSTS = {"127.0.0.1:8317", "localhost:8317"}

WEBRTC_PROTECTION_ARGS = [
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--enforce-webrtc-ip-permission-check",
]

_STORE_LOCK = threading.RLock()
_FORWARDER_LOCK = threading.RLock()
_ACTIVE_FORWARDERS: Dict[Tuple[str, str, int, str, str], "_LocalProxyForwarder"] = {}
_DIRECT_FORWARDER_BOX: List[Optional["_LocalDirectForwarder"]] = [None]


def is_uuid_like(val: str) -> bool:
    s = str(val or "").strip()
    return bool(_UUID_RE.match(s))


def extract_clean_project_id(row: dict, fallback: str = "") -> str:
    """Extract Flow Project UUID safely from `project_id` or legacy `proxy_url`."""
    if not isinstance(row, dict):
        return fallback
    for key in ("project_id", "project", "proxy_url"):
        cand = str(row.get(key) or "").strip()
        if is_uuid_like(cand):
            return cand
    return str(fallback or "").strip()


def extract_raw_network_proxy(row: dict) -> str:
    """Extract network proxy string from an account row without confusing UUIDs or CLIProxy endpoints."""
    if not isinstance(row, dict):
        return ""
    for key in ("network_proxy", "account_proxy"):
        val = str(row.get(key) or "").strip()
        if val and not is_uuid_like(val):
            return val
    # Backward fallback only if someone manually typed a non-UUID, non-CLIProxy proxy into proxy_url
    legacy = str(row.get("proxy_url") or "").strip()
    if legacy and not is_uuid_like(legacy):
        low = legacy.lower().removeprefix("http://").removeprefix("https://").strip("/")
        if low not in _LOCAL_CLIPROXY_HOSTS:
            name_low = str(row.get("name") or "").lower()
            if not name_low.startswith(("codex", "grok", "xai", "openai", "cliproxy")):
                return legacy
    return ""


@dataclass(frozen=True)
class ParsedProxy:
    scheme: str          # "http" | "socks5"
    host: str
    port: int
    username: str = ""
    password: str = ""
    raw: str = ""

    @property
    def has_auth(self) -> bool:
        return bool(self.username or self.password)

    def to_playwright_dict(self) -> dict:
        """Playwright context `proxy` config."""
        d = {
            "server": f"{self.scheme}://{self.host}:{self.port}",
            "bypass": "127.0.0.1,localhost,::1",
        }
        if self.username:
            d["username"] = self.username
        if self.password:
            d["password"] = self.password
        return d

    def to_requests_url(self, remote_dns: bool = True) -> str:
        """URL for `curl_cffi`, `requests`, or `httpx`."""
        eff_scheme = ("socks5h" if (self.scheme == "socks5" and remote_dns) else self.scheme)
        if self.username or self.password:
            u_enc = urllib.parse.quote(self.username, safe="")
            p_enc = urllib.parse.quote(self.password, safe="")
            return f"{eff_scheme}://{u_enc}:{p_enc}@{self.host}:{self.port}"
        return f"{eff_scheme}://{self.host}:{self.port}"

    def to_httpx_url(self) -> str:
        """URL compatible with `httpx.Client(proxy=...)`."""
        return self.to_requests_url(remote_dns=False)

    def to_requests_dict(self, remote_dns: bool = True) -> Dict[str, str]:
        u = self.to_requests_url(remote_dns=remote_dns)
        return {"http": u, "https": u}

    def masked_label(self) -> str:
        auth_tag = " (Auth)" if self.has_auth else ""
        return f"{self.scheme}://{self.host}:{self.port}{auth_tag}"

    def canonical_string(self) -> str:
        if self.username or self.password:
            u_enc = urllib.parse.quote(self.username, safe="")
            p_enc = urllib.parse.quote(self.password, safe="")
            return f"{self.scheme}://{u_enc}:{p_enc}@{self.host}:{self.port}"
        return f"{self.scheme}://{self.host}:{self.port}"

    def rate_bucket_key(self) -> str:
        return f"proxy:{self.host.lower()}:{self.port}"


def _resolve_proxy_id_from_config(proxy_id: str) -> str:
    pid = str(proxy_id or "").strip()
    if not pid or not PROXY_CONFIG_JSON.is_file():
        return ""
    try:
        items = json.loads(PROXY_CONFIG_JSON.read_text(encoding="utf-8", errors="ignore"))
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict) and str(it.get("id") or "").strip() == pid:
                    if str(it.get("type") or "") == "static" and it.get("host") and it.get("port"):
                        proto = str(it.get("protocol") or "http").lower()
                        u = str(it.get("username") or "")
                        pw = str(it.get("password") or "")
                        if u or pw:
                            return f"{proto}://{urllib.parse.quote(u, safe='')}:{urllib.parse.quote(pw, safe='')}@{it['host']}:{it['port']}"
                        return f"{proto}://{it['host']}:{it['port']}"
    except Exception:
        pass
    return ""


def parse_proxy_spec(raw: str) -> Optional[ParsedProxy]:
    """
    Parse flexible proxy formats:
      - http://user:pass@ip:port
      - socks5://user:pass@ip:port
      - socks5://ip:port:user:pass
      - ip:port:user:pass
      - user:pass@ip:port
      - ip:port
      - proxy_id:<id>
    """
    s = str(raw or "").strip()
    if not s or s.lower() in ("none", "direct", "off", "local") or is_uuid_like(s):
        return None
    if s.lower().startswith("proxy_id:"):
        resolved = _resolve_proxy_id_from_config(s.split(":", 1)[1])
        if not resolved:
            return None
        s = resolved

    scheme = "http"
    rest = s
    if "://" in s:
         raw_scheme, rest = s.split("://", 1)
         sc_low = raw_scheme.strip().lower()
         if sc_low in ("socks5", "socks5h", "socks"):
             scheme = "socks5"
         elif sc_low in ("http", "https"):
             scheme = "http"
         else:
             raise ValueError(f"Unsupported proxy scheme: {raw_scheme}")

    rest = rest.strip().rstrip("/")
    if not rest:
        return None

    username = ""
    password = ""
    host = ""
    port = 0

    at_match = re.match(r"^(.+)@(\[[0-9a-fA-F:]+\]|[a-zA-Z0-9.\-_]+):(\d{1,5})$", rest)
    if at_match:
        userinfo, host_raw, port_s = at_match.group(1), at_match.group(2), at_match.group(3)
        if ":" in userinfo:
            u_raw, p_raw = userinfo.split(":", 1)
            username = urllib.parse.unquote(u_raw)
            password = urllib.parse.unquote(p_raw)
        else:
            username = urllib.parse.unquote(userinfo)
        host = host_raw.strip("[]")
        port = int(port_s)
    else:
        colon_match = re.match(r"^(\[[0-9a-fA-F:]+\]|[a-zA-Z0-9.\-_]+):(\d{1,5})(?::([^:]*):(.*))?$", rest)
        if not colon_match:
            raise ValueError(f"Invalid proxy format: {s} (use ip:port:user:pass or http://user:pass@ip:port)")
        host = colon_match.group(1).strip("[]")
        port = int(colon_match.group(2))
        if colon_match.group(3) is not None:
            username = colon_match.group(3)
            password = colon_match.group(4) or ""

    if not host or not (1 <= int(port) <= 65535):
        raise ValueError(f"Invalid proxy host/port: {host}:{port}")

    low_hp = f"{host.lower()}:{port}"
    if low_hp in _LOCAL_CLIPROXY_HOSTS:
        return None

    return ParsedProxy(
        scheme=scheme,
        host=host,
        port=int(port),
        username=username,
        password=password,
        raw=s,
    )


def _atomic_write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:10]}.tmp")
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _normalize_profile_key(profile_name: str) -> str:
    raw = str(profile_name or "").strip()
    if "@" in raw and not raw.lower().startswith("google_"):
        return raw.split("@", 1)[0].strip()
    return raw


def get_account_proxy_raw(profile_name: str, auth_root: Optional[Path] = None) -> str:
    """Return raw proxy string configured for `profile_name` (or empty string if direct connection)."""
    prof = _normalize_profile_key(profile_name)
    if not prof:
        return ""
    prof_low = prof.lower()
    root = Path(auth_root).resolve() if auth_root else AUTH_ROOT

    cand_files = [root / "accounts.json"] + [p for p in ACCOUNTS_JSON_PATHS if p.resolve() != (root / "accounts.json").resolve()]
    for acc_fp in cand_files:
        if not acc_fp.is_file():
            continue
        try:
            rows = json.loads(acc_fp.read_text(encoding="utf-8", errors="ignore"))
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                r_prof = _normalize_profile_key(row.get("profile_name") or "")
                if not r_prof:
                    r_name = str(row.get("name") or "").strip()
                    if r_name.lower().startswith(("google_", "flow_", "veo_")):
                        r_prof = _normalize_profile_key(re.sub(r"^(?:google|flow|veo)[_:\-\s]*", "", r_name, flags=re.I))
                if r_prof.lower() == prof_low:
                    raw_px = extract_raw_network_proxy(row)
                    if raw_px:
                        return raw_px
        except Exception:
            pass

    # Fallback check in browser_settings/<profile>.json
    bset_fp = root / "browser_settings" / f"{prof}.json"
    if bset_fp.is_file():
        try:
            bset = json.loads(bset_fp.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(bset, dict):
                raw_px = str(bset.get("network_proxy") or "").strip()
                if raw_px and not is_uuid_like(raw_px):
                    return raw_px
        except Exception:
            pass
    return ""


def get_account_proxy(profile_name: str, auth_root: Optional[Path] = None) -> Optional[ParsedProxy]:
    raw = get_account_proxy_raw(profile_name, auth_root=auth_root)
    if not raw:
        return None
    try:
        return parse_proxy_spec(raw)
    except Exception:
        return None


def set_account_proxy(
    profile_name: str,
    proxy_str: str,
    auth_root: Optional[Path] = None,
    exit_ip: str = "",
    country: str = "",
) -> Optional[ParsedProxy]:
    """Save or clear (`proxy_str=''`) the dedicated proxy for `profile_name` across account stores."""
    prof = _normalize_profile_key(profile_name)
    if not prof:
        raise ValueError("Missing profile_name")
    clean_input = str(proxy_str or "").strip()
    parsed: Optional[ParsedProxy] = None
    if clean_input and clean_input.lower() not in ("none", "direct", "off", "local"):
        parsed = parse_proxy_spec(clean_input)
    canonical = parsed.canonical_string() if parsed else ""

    root = Path(auth_root).resolve() if auth_root else AUTH_ROOT
    with _STORE_LOCK:
        # 1. Mirror into browser_settings/<prof>.json so manual Chrome login immediately sees it
        bset_fp = root / "browser_settings" / f"{prof}.json"
        prev_bset = {}
        if bset_fp.is_file():
            try:
                loaded = json.loads(bset_fp.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(loaded, dict):
                    prev_bset = loaded
            except Exception:
                pass
        prev_bset.setdefault("channel", "chrome")
        prev_bset.setdefault("login_mode", "system_chrome")
        prev_bset["network_proxy"] = canonical
        if exit_ip:
            prev_bset["proxy_exit_ip"] = exit_ip
        elif not canonical:
            prev_bset.pop("proxy_exit_ip", None)
        if country:
            prev_bset["proxy_country"] = country
        elif not canonical:
            prev_bset.pop("proxy_country", None)
        _atomic_write_json(bset_fp, prev_bset)

        # 2. Update accounts.json files safely while separating project_id from network_proxy
        prof_low = prof.lower()
        target_files = [root / "accounts.json"]
        if (ROOT_DIR / "accounts.json").is_file() and (ROOT_DIR / "accounts.json").resolve() != (root / "accounts.json").resolve():
            target_files.append(ROOT_DIR / "accounts.json")

        for acc_fp in target_files:
            rows = []
            if acc_fp.is_file():
                try:
                    loaded_rows = json.loads(acc_fp.read_text(encoding="utf-8", errors="ignore"))
                    if isinstance(loaded_rows, list):
                        rows = [r for r in loaded_rows if isinstance(r, dict)]
                except Exception:
                    rows = []
            matched = False
            for row in rows:
                r_prof = _normalize_profile_key(row.get("profile_name") or "")
                if not r_prof:
                    r_name = str(row.get("name") or "").strip()
                    if r_name.lower().startswith(("google_", "flow_", "veo_")):
                        r_prof = _normalize_profile_key(re.sub(r"^(?:google|flow|veo)[_:\-\s]*", "", r_name, flags=re.I))
                if r_prof.lower() == prof_low:
                    proj = extract_clean_project_id(row)
                    if proj:
                        row["project_id"] = proj
                        row["proxy_url"] = proj
                    row["network_proxy"] = canonical
                    if exit_ip or not canonical:
                        row["proxy_exit_ip"] = exit_ip if canonical else ""
                    if country or not canonical:
                        row["proxy_country"] = country if canonical else ""
                    matched = True
            if matched:
                _atomic_write_json(acc_fp, rows)

    return parsed


def bulk_assign_proxies_to_accounts(
    proxy_lines: List[str],
    target_profiles: Optional[List[str]] = None,
    auth_root: Optional[Path] = None,
) -> Dict[str, dict]:
    """Assign a list of proxy lines 1:1 across Google Flow accounts in order."""
    root = Path(auth_root).resolve() if auth_root else AUTH_ROOT
    valid_specs: List[ParsedProxy] = []
    for ln in proxy_lines:
        s = str(ln or "").strip()
        if not s or s.startswith("#"):
            continue
        p = parse_proxy_spec(s)
        if p:
            valid_specs.append(p)
    if not valid_specs:
        raise ValueError("Danh sách Proxy trống hoặc sai định dạng")

    if target_profiles:
        profs = [_normalize_profile_key(x) for x in target_profiles if _normalize_profile_key(x)]
    else:
        profs = []
        acc_fp = root / "accounts.json"
        if acc_fp.is_file():
            rows = json.loads(acc_fp.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(rows, list):
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    nm = str(r.get("name") or "").lower()
                    if nm.startswith(("codex", "grok", "xai", "openai", "cliproxy")):
                        continue
                    pr = _normalize_profile_key(r.get("profile_name") or "")
                    if pr and pr not in profs:
                        profs.append(pr)

    assigned = {}
    for idx, prof in enumerate(profs):
        if idx >= len(valid_specs):
            break
        px = valid_specs[idx]
        set_account_proxy(prof, px.canonical_string(), auth_root=root)
        assigned[prof] = {
            "proxy": px.masked_label(),
            "canonical": px.canonical_string(),
        }
    return assigned


# ══════════════════════════════════════════════════════════════════════════════
# LOCAL LOOPBACK AUTHENTICATED HTTP / SOCKS5 FORWARDER FOR SYSTEM CHROME
# ══════════════════════════════════════════════════════════════════════════════

def _socks5_connect(upstream: ParsedProxy, target_host: str, target_port: int, timeout: float = 20.0) -> socket.socket:
    """Connect to `(target_host, target_port)` via an upstream SOCKS5 proxy using ATYP=0x03 (remote DNS)."""
    sock = socket.create_connection((upstream.host, upstream.port), timeout=timeout)
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass
    try:
        if upstream.has_auth:
            sock.sendall(b"\x05\x02\x00\x02")
        else:
            sock.sendall(b"\x05\x01\x00")
        ver_method = _recv_exact(sock, 2)
        if len(ver_method) < 2 or ver_method[0] != 0x05:
            raise ConnectionError("Invalid SOCKS5 greeting")
        method = ver_method[1]
        if method == 0x02:
            u_bytes = upstream.username.encode("utf-8")
            p_bytes = upstream.password.encode("utf-8")
            sock.sendall(bytes([0x01, len(u_bytes)]) + u_bytes + bytes([len(p_bytes)]) + p_bytes)
            auth_resp = _recv_exact(sock, 2)
            if len(auth_resp) < 2 or auth_resp[1] != 0x00:
                raise PermissionError("SOCKS5 proxy authentication failed")
        elif method != 0x00:
            raise PermissionError(f"Unsupported SOCKS5 auth method: {method}")

        host_bytes = target_host.encode("idna")
        req = b"\x05\x01\x00\x03" + bytes([len(host_bytes)]) + host_bytes + struct.pack("!H", int(target_port))
        sock.sendall(req)
        hdr = _recv_exact(sock, 4)
        if len(hdr) < 4 or hdr[1] != 0x00:
            code = hdr[1] if len(hdr) >= 2 else -1
            raise ConnectionError(f"SOCKS5 connect failed (code={code})")
        atyp = hdr[3]
        if atyp == 0x01:
            _recv_exact(sock, 4 + 2)
        elif atyp == 0x03:
            dlen = _recv_exact(sock, 1)[0]
            _recv_exact(sock, dlen + 2)
        elif atyp == 0x04:
            _recv_exact(sock, 16 + 2)
        return sock
    except Exception:
        try:
            sock.close()
        except OSError:
            pass
        raise


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _pump_bidirectional(sock_a: socket.socket, sock_b: socket.socket, idle_timeout: float = 180.0) -> None:
    sockets = [sock_a, sock_b]
    try:
        while True:
            rlist, _, xlist = select.select(sockets, [], sockets, idle_timeout)
            if xlist or not rlist:
                break
            for src in rlist:
                data = src.recv(65536)
                if not data:
                    return
                dst = sock_b if src is sock_a else sock_a
                dst.sendall(data)
    except OSError:
        pass
    finally:
        for s in sockets:
            try:
                s.close()
            except OSError:
                pass


class _ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class _LocalProxyForwarder:
    """Loopback `127.0.0.1:<port>` HTTP proxy forwarding traffic to an authenticated HTTP or SOCKS5 upstream."""

    def __init__(self, upstream: ParsedProxy):
        self.upstream = upstream
        outer = self

        class _Handler(socketserver.BaseRequestHandler):
            def handle(self):
                client = self.request
                client.settimeout(30.0)
                try:
                    client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
                try:
                    head_buf = bytearray()
                    while b"\r\n\r\n" not in head_buf and len(head_buf) < 65536:
                        chunk = client.recv(4096)
                        if not chunk:
                            return
                        head_buf.extend(chunk)
                    if b"\r\n\r\n" not in head_buf:
                        return
                    hdr_bytes, body_rem = bytes(head_buf).split(b"\r\n\r\n", 1)
                    lines = hdr_bytes.decode("latin-1", errors="replace").split("\r\n")
                    if not lines or not lines[0]:
                        return
                    parts = lines[0].split(" ")
                    if len(parts) < 2:
                        return
                    method = parts[0].upper()
                    target = parts[1]
                    up = outer.upstream

                    if method == "CONNECT":
                        if ":" in target:
                            t_host, t_port_s = target.rsplit(":", 1)
                            t_port = int(t_port_s)
                        else:
                            t_host, t_port = target, 443
                        t_host = t_host.strip("[]")

                        if up.scheme == "socks5":
                            remote = _socks5_connect(up, t_host, t_port, timeout=25.0)
                        else:
                            remote = socket.create_connection((up.host, up.port), timeout=25.0)
                            try:
                                remote.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                            except OSError:
                                pass
                            auth_hdr = ""
                            if up.has_auth:
                                b64 = base64.b64encode(f"{up.username}:{up.password}".encode("utf-8")).decode("ascii")
                                auth_hdr = f"Proxy-Authorization: Basic {b64}\r\n"
                            connect_req = (
                                f"CONNECT {t_host}:{t_port} HTTP/1.1\r\n"
                                f"Host: {t_host}:{t_port}\r\n"
                                f"{auth_hdr}"
                                f"Proxy-Connection: keep-alive\r\n\r\n"
                            ).encode("latin-1")
                            remote.sendall(connect_req)
                            up_resp = bytearray()
                            while b"\r\n\r\n" not in up_resp and len(up_resp) < 32768:
                                rc = remote.recv(4096)
                                if not rc:
                                    break
                                up_resp.extend(rc)
                            status_line = bytes(up_resp).split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
                            if " 200 " not in status_line and not status_line.endswith(" 200"):
                                remote.close()
                                client.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                                return

                        client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                        if body_rem:
                            remote.sendall(body_rem)
                        client.settimeout(None)
                        remote.settimeout(None)
                        _pump_bidirectional(client, remote)
                        return

                    # Plain HTTP forward
                    if up.scheme == "socks5":
                        parsed_u = urllib.parse.urlsplit(target)
                        t_host = parsed_u.hostname or ""
                        t_port = parsed_u.port or (443 if parsed_u.scheme == "https" else 80)
                        rel_path = (parsed_u.path or "/") + (f"?{parsed_u.query}" if parsed_u.query else "")
                        if not t_host:
                            return
                        remote = _socks5_connect(up, t_host, t_port, timeout=25.0)
                        rewritten_first = f"{method} {rel_path} {parts[2] if len(parts) > 2 else 'HTTP/1.1'}"
                        clean_hdrs = [
                            ln for ln in lines[1:]
                            if not ln.lower().startswith(("proxy-authorization:", "proxy-connection:"))
                        ]
                        out_pkt = ("\r\n".join([rewritten_first] + clean_hdrs) + "\r\n\r\n").encode("latin-1") + body_rem
                        remote.sendall(out_pkt)
                    else:
                        remote = socket.create_connection((up.host, up.port), timeout=25.0)
                        clean_hdrs = [
                            ln for ln in lines[1:]
                            if not ln.lower().startswith("proxy-authorization:")
                        ]
                        if up.has_auth:
                            b64 = base64.b64encode(f"{up.username}:{up.password}".encode("utf-8")).decode("ascii")
                            clean_hdrs.insert(0, f"Proxy-Authorization: Basic {b64}")
                        out_pkt = ("\r\n".join([lines[0]] + clean_hdrs) + "\r\n\r\n").encode("latin-1") + body_rem
                        remote.sendall(out_pkt)

                    client.settimeout(None)
                    remote.settimeout(None)
                    _pump_bidirectional(client, remote)
                except Exception:
                    try:
                        client.close()
                    except OSError:
                        pass

        self._server = _ThreadingTCPServer(("127.0.0.1", 0), _Handler)
        self.local_port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name=f"ProxyFwd-{self.local_port}",
            daemon=True,
        )
        self._thread.start()

    @property
    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.local_port}"

    def close(self) -> None:
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass


def ensure_local_proxy_forwarder(proxy_or_profile: str | ParsedProxy, auth_root: Optional[Path] = None) -> str:
    """
    Start (or reuse) a local loopback proxy `http://127.0.0.1:<port>` for `proxy_or_profile`.
    Returns empty string if no proxy is configured.
    """
    if isinstance(proxy_or_profile, ParsedProxy):
        parsed = proxy_or_profile
    else:
        s = str(proxy_or_profile or "").strip()
        if not s:
            return ""
        # Check if it's a profile name first, otherwise parse directly
        by_prof = get_account_proxy(s, auth_root=auth_root)
        parsed = by_prof if by_prof is not None else parse_proxy_spec(s)
    if parsed is None:
        return ""

    key = (parsed.scheme, parsed.host.lower(), int(parsed.port), parsed.username, parsed.password)
    with _FORWARDER_LOCK:
        existing = _ACTIVE_FORWARDERS.get(key)
        if existing is not None and existing._thread.is_alive():
            return existing.local_url
        fwd = _LocalProxyForwarder(parsed)
        _ACTIVE_FORWARDERS[key] = fwd
        return fwd.local_url


def chrome_proxy_cli_args(profile_name: str, auth_root: Optional[Path] = None) -> List[str]:
    """Return Chrome CLI flags (`--proxy-server=...` + WebRTC protection) for `profile_name`."""
    parsed = get_account_proxy(profile_name, auth_root=auth_root)
    if parsed is None:
        return []
    local_url = ensure_local_proxy_forwarder(parsed, auth_root=auth_root)
    if not local_url:
        return []
    return [
        f"--proxy-server={local_url}",
        "--proxy-bypass-list=127.0.0.1;localhost;<local>",
        *WEBRTC_PROTECTION_ARGS,
    ]


class _LocalDirectForwarder:
    """Loopback passthrough proxy so unproxied accounts work seamlessly inside a `per-context` Chromium browser."""

    def __init__(self):
        class _DirectHandler(socketserver.BaseRequestHandler):
            def handle(self):
                client = self.request
                client.settimeout(30.0)
                try:
                    head_buf = bytearray()
                    while b"\r\n\r\n" not in head_buf and len(head_buf) < 65536:
                        chunk = client.recv(4096)
                        if not chunk:
                            return
                        head_buf.extend(chunk)
                    if b"\r\n\r\n" not in head_buf:
                        return
                    hdr_bytes, body_rem = bytes(head_buf).split(b"\r\n\r\n", 1)
                    lines = hdr_bytes.decode("latin-1", errors="replace").split("\r\n")
                    if not lines or not lines[0]:
                        return
                    parts = lines[0].split(" ")
                    if len(parts) < 2:
                        return
                    method, target = parts[0].upper(), parts[1]
                    if method == "CONNECT":
                        t_host, t_port_s = target.rsplit(":", 1) if ":" in target else (target, "443")
                        remote = socket.create_connection((t_host.strip("[]"), int(t_port_s)), timeout=25.0)
                        client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                        if body_rem:
                            remote.sendall(body_rem)
                        client.settimeout(None)
                        remote.settimeout(None)
                        _pump_bidirectional(client, remote)
                        return
                    parsed_u = urllib.parse.urlsplit(target)
                    t_host = parsed_u.hostname or ""
                    t_port = parsed_u.port or (443 if parsed_u.scheme == "https" else 80)
                    rel_path = (parsed_u.path or "/") + (f"?{parsed_u.query}" if parsed_u.query else "")
                    if not t_host:
                        return
                    remote = socket.create_connection((t_host, t_port), timeout=25.0)
                    rewritten = f"{method} {rel_path} {parts[2] if len(parts) > 2 else 'HTTP/1.1'}"
                    clean_hdrs = [ln for ln in lines[1:] if not ln.lower().startswith("proxy-connection:")]
                    remote.sendall(("\r\n".join([rewritten] + clean_hdrs) + "\r\n\r\n").encode("latin-1") + body_rem)
                    client.settimeout(None)
                    remote.settimeout(None)
                    _pump_bidirectional(client, remote)
                except Exception:
                    try:
                        client.close()
                    except OSError:
                        pass

        self._server = _ThreadingTCPServer(("127.0.0.1", 0), _DirectHandler)
        self.local_port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, name=f"DirectFwd-{self.local_port}", daemon=True)
        self._thread.start()

    @property
    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.local_port}"


def ensure_local_direct_forwarder() -> str:
    with _FORWARDER_LOCK:
        cur = _DIRECT_FORWARDER_BOX[0]
        if cur is not None and cur._thread.is_alive():
            return cur.local_url
        cur = _LocalDirectForwarder()
        _DIRECT_FORWARDER_BOX[0] = cur
        return cur.local_url


def get_playwright_proxy_for_profile(
    profile_name: str,
    auth_root: Optional[Path] = None,
    for_per_context_browser: bool = False,
) -> Optional[dict]:
    """Return Playwright `proxy` dict for `profile_name` (including safe direct passthrough for `per-context` browsers)."""
    parsed = get_account_proxy(profile_name, auth_root=auth_root)
    if parsed is None:
        if for_per_context_browser:
            return {"server": ensure_local_direct_forwarder()}
        return None
    if parsed.scheme == "socks5" and parsed.has_auth:
        local_url = ensure_local_proxy_forwarder(parsed, auth_root=auth_root)
        return {"server": local_url, "bypass": "127.0.0.1,localhost,::1"}
    return parsed.to_playwright_dict()


def get_requests_proxies_for_profile(profile_name: str, auth_root: Optional[Path] = None) -> Optional[Dict[str, str]]:
    """Return `proxies={'http': ..., 'https': ...}` dict for `curl_cffi` / `requests`."""
    parsed = get_account_proxy(profile_name, auth_root=auth_root)
    if parsed is None:
        return None
    return parsed.to_requests_dict(remote_dns=True)


def get_rate_bucket_for_profile(profile_name: str, auth_root: Optional[Path] = None) -> str:
    """Return independent rate-limit bucket key per exit proxy (or shared `_direct_ip` when unproxied)."""
    parsed = get_account_proxy(profile_name, auth_root=auth_root)
    if parsed is None:
        return "_direct_ip"
    return parsed.rate_bucket_key()


def test_proxy_connectivity(
    proxy_or_profile: str | ParsedProxy,
    auth_root: Optional[Path] = None,
    check_flow: bool = True,
    timeout: float = 10.0,
) -> dict:
    """
    Verify proxy exit IP, geolocation/country, ISP, latency (ms), and `flow.google.com` reachability.
    """
    t0 = time.perf_counter()
    try:
        if isinstance(proxy_or_profile, ParsedProxy):
            parsed = proxy_or_profile
        else:
            raw = str(proxy_or_profile or "").strip()
            parsed = get_account_proxy(raw, auth_root=auth_root) or parse_proxy_spec(raw)
    except Exception as exc_p:
        return {"ok": False, "error": f"Sai định dạng Proxy: {exc_p}"}

    if parsed is None:
        return {"ok": False, "error": "Chưa cấu hình Proxy cho tài khoản này"}

    proxies = parsed.to_requests_dict(remote_dns=True)
    exit_ip = ""
    country = ""
    isp = ""
    city = ""
    flow_ok = False
    flow_status = 0

    try:
        from curl_cffi import requests as cffi_requests
        with cffi_requests.Session(impersonate="chrome131", proxies=proxies) as sess:
            for geo_url in ("https://ipinfo.io/json", "https://api.ipify.org?format=json"):
                try:
                    r = sess.get(geo_url, timeout=timeout)
                    if r.status_code == 200:
                        data = r.json()
                        exit_ip = str(data.get("ip") or "").strip()
                        country = str(data.get("country") or "").strip().upper()
                        isp = str(data.get("org") or "").strip()
                        city = str(data.get("city") or "").strip()
                        if exit_ip:
                            break
                except Exception:
                    continue
            if not exit_ip:
                return {
                    "ok": False,
                    "proxy": parsed.masked_label(),
                    "error": "Không kết nối được qua Proxy (timeout hoặc sai user/pass)",
                }
            if check_flow:
                rf = sess.get("https://flow.google.com/about", timeout=timeout, allow_redirects=True)
                flow_status = int(rf.status_code)
                flow_ok = 200 <= flow_status < 400
    except Exception as exc:
        return {
            "ok": False,
            "proxy": parsed.masked_label(),
            "error": f"Lỗi kết nối Proxy: {exc}",
        }

    latency_ms = int((time.perf_counter() - t0) * 1000)
    country_warn = ""
    if country and country != "VN":
        country_warn = (
            f"Proxy đang ở quốc gia '{country}' (không phải VN). "
            "Nếu tài khoản Gmail đăng nhập gốc ở Việt Nam, nên ưu tiên Proxy tĩnh VN để tránh bị hỏi xác minh lại."
        )

    return {
        "ok": bool(exit_ip and (flow_ok or not check_flow)),
        "proxy": parsed.masked_label(),
        "canonical": parsed.canonical_string(),
        "exit_ip": exit_ip,
        "country": country,
        "city": city,
        "isp": isp,
        "flow_reachable": flow_ok,
        "flow_http_status": flow_status,
        "latency_ms": latency_ms,
        "country_warning": country_warn,
        "error": "" if (flow_ok or not check_flow) else f"flow.google.com trả HTTP {flow_status}",
    }
