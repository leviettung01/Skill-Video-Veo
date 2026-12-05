# -*- coding: utf-8 -*-
r"""
Tự sinh `CLIProxy/config.yaml` cho từng máy ở lần chạy đầu.

`config.yaml` KHÔNG còn nằm trong git / gói phát hành vì nó chứa thứ riêng của từng máy:
- `auth-dir`  : trước đây ghi cứng thư mục người dùng của máy dev → máy khác không đăng nhập Grok được.
- `secret-key`: khoá trang quản trị CLIProxy → mỗi máy phải có khoá riêng, sinh ngẫu nhiên.

File đã tồn tại thì giữ nguyên (không bao giờ ghi đè cấu hình người dùng đang chạy).
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

DEFAULT_LOCAL_API_KEY = "grok-video-key-001"  # khoá nội bộ giữa tool ↔ CLIProxy (CLIProxy chỉ nghe 127.0.0.1)
MANAGEMENT_KEY_FILENAME = "management_key.txt"

_TEMPLATE = """# Tự sinh bởi cliproxy_config.py ở lần chạy đầu — cấu hình riêng của máy này, không chia sẻ / không commit.
host: "127.0.0.1"
port: 8317
remote-management:
  allow-remote: false
  secret-key: "{secret_key}"
  disable-control-panel: false
  disable-auto-update-panel: true
  panel-github-repository: "https://github.com/router-for-me/Cli-Proxy-API-Management-Center"
auth-dir: "~/.cli-proxy-api"
api-keys:
  - "{api_key}"
routing:
  strategy: "round-robin"
  session-affinity: false
request-retry: 3
max-retry-credentials: 0
disable-cooling: false
video-result-auth-cache-ttl: "3h"
debug: false
logging-to-file: false
disable-image-generation: false
plugins:
  configs:
    codex-invite:
      enabled: false
redis-usage-queue-retention-seconds: 60
"""


def ensure_cliproxy_config(cliproxy_dir) -> Path:
    """Trả đường dẫn `config.yaml`; tạo mới (khoá quản trị ngẫu nhiên) nếu máy này chưa có."""
    cdir = Path(cliproxy_dir)
    cfg = cdir / "config.yaml"
    if cfg.is_file() and cfg.stat().st_size > 0:
        return cfg
    cdir.mkdir(parents=True, exist_ok=True)
    secret_key = secrets.token_urlsafe(24)
    tmp = cfg.with_name(cfg.name + ".tmp")
    tmp.write_text(_TEMPLATE.format(secret_key=secret_key, api_key=DEFAULT_LOCAL_API_KEY), encoding="utf-8")
    os.replace(tmp, cfg)
    try:
        # CLIProxy sẽ băm secret-key trong config.yaml sau lần chạy đầu → lưu bản gốc để người dùng mở trang quản trị.
        (cdir / MANAGEMENT_KEY_FILENAME).write_text(
            "Khoá đăng nhập trang quản trị CLIProxy (http://127.0.0.1:8317/management.html) của máy này:\n"
            f"{secret_key}\n",
            encoding="utf-8",
        )
    except OSError:
        pass
    return cfg
