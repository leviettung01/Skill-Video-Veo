# -*- coding: utf-8 -*-
"""
Chặn trang web lạ gọi vào các server cục bộ của tool (Web Studio :8456/:8457, CaptchaBridge :4000).

Các server này chỉ nghe trên 127.0.0.1 nhưng trình duyệt của người dùng vẫn gọi tới được, nên một trang web
bất kỳ có thể bắn request vào `http://127.0.0.1:<port>/api/...` (CSRF) hoặc dùng DNS rebinding để đọc kết quả.
Module này quyết định một request có đáng tin hay không dựa trên 3 header mà trang web không giả được:

- `Host`            : phải là 127.0.0.1 / localhost / [::1]  → chặn DNS rebinding.
- `Origin`          : nếu có thì phải là chính tool (loopback) hoặc extension của trình duyệt.
- `Sec-Fetch-Site`  : `cross-site` mà không có Origin hợp lệ → chặn (vd `<img src>`/form từ trang lạ).

Client không phải trình duyệt (CLI, MCP stdio proxy, Python nội bộ) không gửi `Origin`/`Sec-Fetch-Site`
nên vẫn hoạt động bình thường.
"""
from __future__ import annotations

import urllib.parse
from typing import Mapping, Tuple

LOCAL_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1"})
EXTENSION_ORIGIN_PREFIXES = ("chrome-extension://", "moz-extension://", "extension://", "safari-web-extension://")


def _hostname_of_host_header(host_header: str) -> str:
    h = str(host_header or "").strip().lower()
    if not h:
        return ""
    if h.startswith("["):  # [::1]:8456
        return h[1:].split("]", 1)[0]
    return h.rsplit(":", 1)[0] if ":" in h else h


def is_local_hostname(hostname: str) -> bool:
    return str(hostname or "").strip().lower().strip("[]") in LOCAL_HOSTNAMES


def is_extension_origin(origin: str) -> bool:
    return str(origin or "").strip().lower().startswith(EXTENSION_ORIGIN_PREFIXES)


def is_trusted_origin(origin: str, allow_extension: bool = True) -> bool:
    o = str(origin or "").strip()
    if not o or o.lower() == "null":
        return False
    if is_extension_origin(o):
        return bool(allow_extension)
    try:
        parts = urllib.parse.urlsplit(o)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and is_local_hostname(parts.hostname or "")


def check_local_request(
    headers: Mapping[str, str],
    allow_extension_origin: bool = True,
    enforce_local_host: bool = True,
) -> Tuple[bool, str, str]:
    """Trả `(ok, lý_do_chặn, cors_origin)`.

    `cors_origin` là giá trị nên trả trong `Access-Control-Allow-Origin` (rỗng = không trả header CORS).
    """
    def _h(name: str) -> str:
        try:
            return str(headers.get(name) or "").strip()
        except Exception:
            return ""

    host = _h("Host")
    if enforce_local_host and host and not is_local_hostname(_hostname_of_host_header(host)):
        return False, f"host_not_local:{host}", ""

    origin = _h("Origin")
    if origin:
        if not is_trusted_origin(origin, allow_extension=allow_extension_origin):
            return False, f"origin_not_allowed:{origin}", ""
        return True, "", origin

    if _h("Sec-Fetch-Site").lower() == "cross-site":
        return False, "cross_site_request", ""
    return True, "", ""


# File có thể chạy/thực thi lệnh khi "mở" bằng `start` trên Windows → không bao giờ mở qua API.
EXECUTABLE_EXTS = frozenset({
    ".exe", ".bat", ".cmd", ".com", ".scr", ".pif", ".cpl", ".msi", ".msp", ".msc", ".ps1", ".psm1",
    ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".lnk", ".url", ".reg", ".jar", ".py", ".pyw",
    ".dll", ".sys", ".inf", ".application", ".gadget", ".scf", ".chm", ".appref-ms", ".sh",
})
