# -*- coding: utf-8 -*-
"""
🩺 Generator cho Template #007 "Sức khoẻ_TPCN" (`Template/Sức khoẻ_TPCN/generator.py` — v2.0 Multi-Archetype)
-------------------------------------------------------------------------------------------------------------
- Phân tích thông tin sản phẩm Sức khoẻ / Thực phẩm bảo vệ sức khoẻ (TPCN) / Trà thảo mộc / Dược mỹ phẩm (`info.json` + `product_images/`).
- Dùng OpenCV nhận diện khuôn mặt để TỰ ĐỘNG LOẠI BỎ các ảnh quảng cáo có mặt người mẫu khác khỏi `primary_product_refs`
  và `slide_overlay_files`, chọn đúng ảnh lọ/hộp đơn chiếc sạch nét làm khóa tham chiếu sản phẩm 100%.
- Hệ thống **6 Khung Kịch Bản Bán Hàng Chuyển Đổi Cao** (`Hook -> Nỗi đau -> Giải pháp & Thành phần -> Bán hàng & Chốt đơn`),
  học từ bộ 10 video viral thực chiến (`video mẫu/hook mới`), kết hợp AI LLM (`CLIProxy :8317` + `KICH_BAN.md`) và
  bộ quy tắc chuyên sâu 9 nhóm bệnh lý / chăm sóc sức khoẻ khi offline:
    1. `challenge_dare`        : 🔥 Thách đố tự tin & Khẳng định trải nghiệm (Không dùng CMT)
    2. `reverse_complaint_cmt` : 😂 Rep CMT Khách "trách yêu" vì cải thiện nhanh (Có Sticker CMT Postfully)
    3. `pain_confession_cmt`   : 💬 Rep CMT Khách tâm sự nỗi khổ khó nói (Có Sticker CMT Postfully)
    4. `skeptic_deal_cmt`      : 🤝 Rep CMT Khách bị lâu năm hoài nghi / chốt kèo uy tín (Có Sticker CMT Postfully)
    5. `mistake_warning`       : ⚠️ Cảnh báo sai lầm thói quen xử lý tạm bợ (Không dùng CMT)
    6. `symptom_checklist`     : 🩺 Điểm danh 3 triệu chứng báo động trúng tim đen (Không dùng CMT)
- Hỗ trợ chọn `script_mode` linh hoạt từ UI / `template_config.json` / `info.json`:
    + `"auto_diverse"` (Mặc định): Tự động xoay vòng đa dạng cả 6 khung kịch bản (xen kẽ cả Không CMT & Có CMT Postfully).
    + `"all_no_cmt"`             : Xoay vòng 3 khung Hook Trực Tiếp (Không chèn ảnh CMT).
    + `"all_with_cmt"`           : Xoay vòng 3 khung Rep CMT Sticker chuẩn `postfully.app`.
    + Hoặc chỉ định đích danh 1 trong 6 mã kịch bản trên.
- Render Sticker Bình Luận TikTok chuẩn 100% `https://postfully.app/tools/tiktok-comment-generator/` (`postfully_reply`).
- Viết kịch bản 4 phân cảnh × 10s nối câu xuyên suốt (40–46 âm tiết/cảnh, chuẩn Policy Sức khoẻ), khóa tư thế đầu-cuối
  (Anchor Pose) và kích hoạt hậu kỳ `postprocess_speech_continuity = True` trong `spec_*.json`.
"""

from __future__ import annotations

import glob
import html
import json
import os
import re
import socket
import sys
import urllib.request
from PIL import Image

TEMPLATE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(TEMPLATE_DIR, "template_config.json")
SKILL_KICH_BAN_PATH = os.path.join(TEMPLATE_DIR, "KICH_BAN.md")
WS_ROOT = os.path.abspath(os.path.join(TEMPLATE_DIR, "..", ".."))
SCRIPTS_DIR = os.path.join(WS_ROOT, "flow_final_pipeline", "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

try:
    from tiktok_comment_card import render_tiktok_comment_card
except Exception:
    render_tiktok_comment_card = None

try:
    import engine_settings_manager as _esm
except Exception:
    _esm = None


# ==============================================================================
# DANH MỤC 6 KHUNG KỊCH BẢN CHUẨN SỨC KHOẺ & CHẾ ĐỘ LỰA CHỌN (`script_mode`)
# ==============================================================================

HEALTH_SCRIPT_ARCHETYPES: dict[str, dict] = {
    "challenge_dare": {
        "id": "challenge_dare",
        "label": "🔥 Thách Đố Tự Tin & Khẳng Định Trải Nghiệm (Không CMT)",
        "short_tag": "Hook Thách Đố Tự Tin",
        "uses_comment_card": False,
        "default_card_style": "none",
        "summary": "Mở đầu bằng lời đố tự tin đầy sức nặng xoáy thẳng nỗi khổ -> Cảnh báo thói quen tạm bợ & đưa Giải pháp -> Bảng thành phần -> Đánh giá 5 sao + Trợ giá giỏ hàng.",
    },
    "reverse_complaint_cmt": {
        "id": "reverse_complaint_cmt",
        "label": "😂 Rep CMT Khách 'Trách Yêu' Cải Thiện Nhanh (Sticker Postfully)",
        "short_tag": "Rep CMT Trách Yêu",
        "uses_comment_card": True,
        "default_card_style": "postfully_reply",
        "summary": "Đọc CMT khách cũ giả vờ 'bóc phốt/trách yêu' vì dùng mới nửa hộp đã dễ chịu quá -> Đáp duyên dáng dẫn sang Nỗi đau -> Giải pháp & Thành phần -> Chốt deal hời.",
    },
    "pain_confession_cmt": {
        "id": "pain_confession_cmt",
        "label": "💬 Rep CMT Tâm Sự Nỗi Khổ Khó Nói (Sticker Postfully)",
        "short_tag": "Rep CMT Tâm Sự Nỗi Đau",
        "uses_comment_card": True,
        "default_card_style": "postfully_reply",
        "summary": "Đọc CMT khách tâm sự nỗi khổ âm ỉ lâu năm trên Sticker Postfully -> Đồng cảm trấn an ngay -> Giải pháp chăm sóc từ gốc & Thành phần -> Ưu đãi giỏ hàng góc trái.",
    },
    "skeptic_deal_cmt": {
        "id": "skeptic_deal_cmt",
        "label": "🤝 Rep CMT Hoài Nghi Lâu Năm & Chốt Kèo Uy Tín (Sticker Postfully)",
        "short_tag": "Rep CMT Hoài Nghi Lâu Năm",
        "uses_comment_card": True,
        "default_card_style": "postfully_reply",
        "summary": "Đọc CMT khách bị lâu năm hoài nghi/mặc cả -> Đáp tự tin đĩnh đạc -> Chứng minh bằng Giải pháp & Thành phần minh bạch -> Mời xem review 5 sao + Neo giá chốt đơn.",
    },
    "mistake_warning": {
        "id": "mistake_warning",
        "label": "⚠️ Cảnh Báo Sai Lầm Thói Quen Hằng Ngày (Không CMT)",
        "short_tag": "Hook Cảnh Báo Sai Lầm",
        "uses_comment_card": False,
        "default_card_style": "none",
        "summary": "Chặn đứng sai lầm tai hại khi tự xử lý tạm bợ hàng ngày -> Phân tích nỗi đau âm ỉ & trao Giải pháp an toàn -> Thành phần lành tính -> Trợ giá kênh chốt giỏ hàng.",
    },
    "symptom_checklist": {
        "id": "symptom_checklist",
        "label": "🩺 Điểm Danh 3 Triệu Chứng Báo Động Trúng Tim Đen (Không CMT)",
        "short_tag": "Hook 3 Triệu Chứng Báo Động",
        "uses_comment_card": False,
        "default_card_style": "none",
        "summary": "Điểm mặt chỉ tên đúng 3 dấu hiệu cơ thể đang quá tải -> Giải mã nguyên nhân & đưa Giải pháp bồi bổ -> Thành phần định lượng chuẩn -> Liệu trình tiết kiệm góc trái.",
    },
}

SCRIPT_MODE_PRESETS: dict[str, dict] = {
    "auto_diverse": {
        "id": "auto_diverse",
        "label": "🎲 Đa Dạng Tự Động (Xoay vòng đủ 6 kịch bản: Không CMT + Rep CMT Postfully)",
        "rotation": [
            "challenge_dare",
            "reverse_complaint_cmt",
            "mistake_warning",
            "pain_confession_cmt",
            "symptom_checklist",
            "skeptic_deal_cmt",
        ],
    },
    "heavy_raw_pair": {
        "id": "heavy_raw_pair",
        "label": "💥 Cặp Đôi Hook Nặng Thô Tự Tin (V1: Đố Cược Thẳng Mặt + V2: Rep CMT Đốp Chát Tự Tin)",
        "rotation": [
            "challenge_dare",
            "pain_confession_cmt",
        ],
    },
    "all_no_cmt": {
        "id": "all_no_cmt",
        "label": "🎯 Chỉ Hook Trực Tiếp — Không Dùng CMT (Thách đố / Sai lầm / 3 Triệu chứng)",
        "rotation": [
            "challenge_dare",
            "mistake_warning",
            "symptom_checklist",
        ],
    },
    "all_with_cmt": {
        "id": "all_with_cmt",
        "label": "💬 Chỉ Hook Rep CMT Postfully (Trách yêu / Tâm sự nỗi đau / Hoài nghi lâu năm)",
        "rotation": [
            "reverse_complaint_cmt",
            "pain_confession_cmt",
            "skeptic_deal_cmt",
        ],
    },
    "challenge_dare": {
        "id": "challenge_dare",
        "label": HEALTH_SCRIPT_ARCHETYPES["challenge_dare"]["label"],
        "rotation": ["challenge_dare"],
    },
    "reverse_complaint_cmt": {
        "id": "reverse_complaint_cmt",
        "label": HEALTH_SCRIPT_ARCHETYPES["reverse_complaint_cmt"]["label"],
        "rotation": ["reverse_complaint_cmt"],
    },
    "pain_confession_cmt": {
        "id": "pain_confession_cmt",
        "label": HEALTH_SCRIPT_ARCHETYPES["pain_confession_cmt"]["label"],
        "rotation": ["pain_confession_cmt"],
    },
    "skeptic_deal_cmt": {
        "id": "skeptic_deal_cmt",
        "label": HEALTH_SCRIPT_ARCHETYPES["skeptic_deal_cmt"]["label"],
        "rotation": ["skeptic_deal_cmt"],
    },
    "mistake_warning": {
        "id": "mistake_warning",
        "label": HEALTH_SCRIPT_ARCHETYPES["mistake_warning"]["label"],
        "rotation": ["mistake_warning"],
    },
    "symptom_checklist": {
        "id": "symptom_checklist",
        "label": HEALTH_SCRIPT_ARCHETYPES["symptom_checklist"]["label"],
        "rotation": ["symptom_checklist"],
    },
}


HEALTH_POLICY_REPL = (
    (r"\btiktok\s*shop\b", "kênh"),
    (r"\btiktok\b", "kênh"),
    (r"\bshopee\b", "cửa hàng"),
    (r"\blazada\b", "cửa hàng"),
    (r"\blàm\s+con\s+chó\b", "chịu phạt tới bến"),
    (r"\băn\s+cứt\b", "chịu phạt ngay"),
    (r"\bcứt\b", "phân"),
    (r"\b(?:toàn\s+|hàng\s+ngàn\s+|hàng\s+trăm\s+|ngàn\s+)?(?:lượt\s+mua\s+)?(?:đánh\s+giá|khen|phản\s+hồi|review)\s+(?:5|năm)\s*(?:sao|\*)\b", "khách phản hồi tích cực khen nức nở"),
    (r"\b(?:5|năm)\s*(?:sao|\*)\b", "khen nức nở"),
    (r"\bthuốc\s+tiên\b", "dòng thảo mộc quý"),
    (r"\bthuốc\s+chữa\b", "sản phẩm hỗ trợ"),
    (r"\bchữa\s+khỏi\b", "hỗ trợ cải thiện"),
    (r"\bchữa\s+bệnh\b", "hỗ trợ sức khoẻ"),
    (r"\bđặc\s+trị\b", "hỗ trợ chuyên sâu"),
    (r"\btrị\s+dứt\s+điểm\b", "bay bay êm ru"),
    (r"\bkhỏi\s+hẳn\s*100%\b", "bay bay rõ rệt"),
    (r"\bcam\s+kết\s*100%\b", "tự tin khẳng định"),
    (r"\b100%\b", "trọn vẹn"),
    (r"\bsố\s*1\s*việt\s*nam\b", "rất được tin dùng"),
    (r"\btốt\s+nhất\s+thế\s+giới\b", "rất đáng tin cậy"),
)

HEALTH_DISCLAIMERS_POOL = (
    "Tác dụng trải nghiệm sản phẩm là của chính tôi.\nKết quả với mỗi người dùng có thể khác nhau.",
    "Thực phẩm này không phải là thuốc,\nkhông có tác dụng thay thế thuốc chữa bệnh.",
    "Hiệu quả của sản phẩm phù hợp và tùy thuộc\nvào cơ địa của từng người sử dụng.",
    "Chia sẻ dựa trên cảm nhận cá nhân và thông tin bao bì.\nHiệu quả tùy thuộc vào cơ địa của mỗi người.",
    "Sản phẩm hỗ trợ chăm sóc sức khỏe hàng ngày,\nkhông có tác dụng thay thế thuốc chữa bệnh.",
    "Trải nghiệm thực tế từ cá nhân người dùng.\nKết quả nhanh hay chậm tùy cơ địa mỗi người.",
    "Đọc kỹ hướng dẫn sử dụng trên bao bì trước khi dùng.\nHiệu quả sản phẩm tùy thuộc cơ địa từng người.",
    "Sản phẩm không phải là thuốc chữa bệnh.\nKết quả sử dụng có thể khác nhau ở mỗi người.",
)


def pick_health_disclaimer(cfg: dict, info_data: dict, seed_key: str) -> str:
    if not bool((info_data or {}).get("enable_health_disclaimer", (cfg or {}).get("enable_health_disclaimer", True))):
        return ""
    explicit = str((info_data or {}).get("health_disclaimer_text") or "").strip()
    if explicit:
        return explicit
    pool = list((cfg or {}).get("health_disclaimer_pool") or HEALTH_DISCLAIMERS_POOL)
    if not pool:
        return HEALTH_DISCLAIMERS_POOL[0]
    if bool((cfg or {}).get("randomize_health_disclaimer", True)):
        import hashlib
        h = int(hashlib.md5(str(seed_key or "0").encode("utf-8")).hexdigest()[:8], 16)
        return str(pool[h % len(pool)]).strip()
    return str((cfg or {}).get("health_disclaimer_text") or pool[0]).strip()


_BANNED_MEDICAL_ATTIRE_RE = (
    (r"\b(?:white\s+)?(?:lab|doctor|medical|pharmacist|physician|clinical)\s+(?:coat|blouse|jacket|uniform|gown|smock)s?\b", "crisp casual short-sleeve collared shirt"),
    (r"\b(?:under\s+a\s+clean\s+open\s+white\s+[^\.,;]+)\b", "in everyday smart-casual civilian attire"),
    (r"\b(?:scrubs|stethoscope|medical\s+badge|name\s+badge)\b", "classic wristwatch"),
    (r"\b(?:pharmacy|hospital|clinic|dental\s+clinic|medical\s+office|dispensary)\b", "warm wooden tea and herbal room"),
    (r"\bpharmacist(?:-advisor)?\b", "wellness advisor"),
)


def sanitize_civilian_outfit_and_setting(outfit_en: str, setting_en: str) -> tuple[str, str]:
    """Ensure 100% TikTok compliance: strictly forbid doctor/pharmacist coats, scrubs, stethoscopes, or clinics."""
    o = str(outfit_en or "").strip() or "wearing a crisp neat light sky-blue short-sleeve collared button-down casual shirt and a classic silver wristwatch"
    st = str(setting_en or "").strip() or "seated behind a warm wooden tea table in a cozy Vietnamese herbal tea room with wooden shelves behind him"
    for pat, repl in _BANNED_MEDICAL_ATTIRE_RE:
        o = re.sub(pat, repl, o, flags=re.IGNORECASE)
        st = re.sub(pat, repl, st, flags=re.IGNORECASE)
    return o, st


def load_template_config(config_path: str = None) -> dict:
    p = config_path or CONFIG_PATH
    if p and os.path.isfile(p):
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _load_health_skill_guide() -> str:
    if os.path.isfile(SKILL_KICH_BAN_PATH):
        try:
            with open(SKILL_KICH_BAN_PATH, "r", encoding="utf-8") as f:
                return f.read()[:7000]
        except Exception:
            pass
    return ""


def _atomic_write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _sanitize_exact_spoken_prices(text: str) -> str:
    """Chuyển mọi cách đọc giá tiền lẻ chính xác (vd: 68k, 148 nghìn, sáu mươi tám nghìn...) sang khoảng ước lượng an toàn."""
    s = str(text or "")

    def _num_price_repl(m: re.Match) -> str:
        prefix = (m.group(1) or "").strip().lower()
        num_v = int(m.group(2))
        if prefix in ("hơn", "chưa tới", "dưới", "tầm", "khoảng") and num_v in (100, 200, 300):
            return m.group(0)
        if num_v < 100:
            return "chưa tới một trăm nghìn"
        if num_v < 175:
            return "hơn một trăm nghìn tí thôi"
        if num_v < 200:
            return "chưa tới hai trăm nghìn"
        if num_v < 300:
            return "hơn hai trăm nghìn tí thôi"
        return "hơn ba trăm nghìn tí thôi"

    s = re.sub(
        r"\b(hơn|chưa\s+tới|dưới|tầm|khoảng)?\s*(\d{2,3})\s*(?:k|ka|cành|nghìn|ngàn)\b",
        _num_price_repl,
        s,
        flags=re.IGNORECASE,
    )
    # Bắt số tiền bằng chữ lẻ dưới 100k: "sáu mươi tám nghìn", "bảy mươi tám nghìn", "chín mươi mốt nghìn"...
    s = re.sub(
        r"\b(?:chỉ\s+(?:có\s+)?|có\s+)?(?:hai|ba|bốn|năm|sáu|bảy|tám|chín)\s+mươi(?:\s+(?:mốt|một|hai|ba|tư|bốn|lăm|năm|sáu|bảy|tám|chín))?\s+(?:nghìn|ngàn|ka|cành)\b",
        "chưa tới một trăm nghìn",
        s,
        flags=re.IGNORECASE,
    )
    # Bắt số tiền bằng chữ lẻ 101k..199k: "một trăm bốn tám nghìn", "một trăm bảy mốt nghìn", "một trăm ba hai nghìn"...
    s = re.sub(
        r"\b(?:chỉ\s+(?:có\s+)?|có\s+)?một\s+trăm\s+(?:linh|lẻ|mười|hai|ba|bốn|năm|sáu)\s*(?:mươi)?(?:\s+(?:mốt|một|hai|ba|tư|bốn|lăm|năm|sáu|bảy|tám|chín))?\s+(?:nghìn|ngàn|ka|cành)\b",
        "hơn một trăm nghìn tí thôi",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\b(?:chỉ\s+(?:có\s+)?|có\s+)?một\s+trăm\s+(?:bảy|tám|chín)\s*(?:mươi)?(?:\s+(?:mốt|một|hai|ba|tư|bốn|lăm|năm|sáu|bảy|tám|chín))?\s+(?:nghìn|ngàn|ka|cành)\b",
        "chưa tới hai trăm nghìn",
        s,
        flags=re.IGNORECASE,
    )
    return s


def sanitize_health_spoken_vn(text: str) -> str:
    s = html.unescape(str(text or ""))
    s = re.sub(r"[\u2600-\u27bf\ufe0f\u200d📌🔥💥✅🎁🚚✨⭐⚠️❤️👉👇💊🌿😊😂😭🙏👍💯]+", " ", s)
    for pat, repl in HEALTH_POLICY_REPL:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)
    s = _sanitize_exact_spoken_prices(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def sanitize_comment_card_vn(text: str) -> str:
    """Làm sạch text hiển thị trên Sticker CMT Postfully (cho phép giữ tối đa 1-2 emoji cảm xúc tự nhiên, lọc từ vi phạm)."""
    s = html.unescape(str(text or "")).strip()
    for pat, repl in HEALTH_POLICY_REPL:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _extract_clean_spoken_product_name(pname: str, fallback: str = "sản phẩm chăm sóc sức khoẻ") -> str:
    raw = str(pname or "").strip()
    if not raw:
        return fallback
    # Bỏ ngoặc vuông/tròn đầu câu kiểu [CHÍNH HÃNG], 【MẪU MỚI】, (Hộp 60 viên)...
    raw = re.sub(r"^\s*(?:\[[^\]]*\]|【[^】]*】|\([^)]*\))\s*", "", raw)
    raw = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)", " ", raw)
    parts = [p.strip() for p in re.split(r"\s+[-–—|]\s+|[,;/]", raw) if len(p.strip()) >= 5]
    cand = parts[0] if parts else raw
    cand = sanitize_health_spoken_vn(cand)
    # Cắt bỏ phần nhồi từ khoá SEO dài phía sau nếu phần tên chính phía trước đã >= 2 từ
    m_seo = re.match(
        r"^(\S+(?:\s+\S+){1,5}?)\s+(?:hỗ\s+trợ|giúp|chuyên|dành\s+cho|giảm|ngừa|làm\s+sạch|dưỡng\s+nhan|bồi\s+bổ|hộp\s+\d+|lọ\s+\d+|chai\s+\d+|\d+\s*(?:viên|gói|ml|g|gram|ống))\b",
        cand,
        flags=re.IGNORECASE,
    )
    if m_seo:
        cand = m_seo.group(1).strip()
    words = cand.split()
    if len(words) > 5:
        cand = " ".join(words[:5])
    return cand or fallback


def _format_spoken_price_vn(price_raw) -> tuple[str, str]:
    """
    Trả về `(spoken_promo_price, spoken_anchor_high_price)` ước lượng an toàn (KHÔNG đọc đúng giá tiền cụ thể).
    """
    s = str(price_raw or "").strip()
    digits = re.sub(r"[^\d]", "", s)
    val = int(digits) if digits else 0
    if 0 < val < 1000:
        val *= 1000
    if val <= 0:
        return ("giá trợ giá êm lắm", "mua ngoài khá cao")
    if val < 100_000:
        return ("chưa tới một trăm nghìn", "mua ngoài đắt hơn")
    if val < 175_000:
        return ("hơn một trăm nghìn tí thôi", "mua ngoài đắt lắm")
    if val < 200_000:
        return ("chưa tới hai trăm nghìn", "mua ngoài khá cao")
    if val < 300_000:
        return ("hơn hai trăm nghìn tí thôi", "mua ngoài cao lắm")
    if val < 450_000:
        return ("hơn ba trăm nghìn tí thôi", "mua ngoài khá đắt")
    return ("giá ưu đãi rất êm", "mua ngoài cao hơn")


def _count_token_syllables(w: str) -> int:
    wu = str(w or "").strip().upper().strip(",.;:!?\"'()[]“”")
    if not wu:
        return 0
    if wu in ("DRVITALITY", "DR.VITALITY"):
        return 5
    if wu in ("LYCOPENE", "ORNITHINE", "METHIONINE", "ASPARTATE", "NIACINAMIDE", "GLUCOSAMINE"):
        return 4
    if wu in ("OMEGA", "BIOTIN", "COLYTIS", "LIVESPO", "ANVIDA", "COLLAGEN", "VITAMIN"):
        return 3
    if wu == "MG":
        return 3
    if wu == "ML":
        return 2
    if re.match(r"^\d+K$", wu):
        return 3
    if re.match(r"^\d+$", wu):
        n = int(wu)
        if n >= 100:
            return 3
        if n >= 10:
            return 2
        return 1
    return 1


def count_spoken_syllables(text: str) -> int:
    clean = re.sub(r"\[[^\]]+\]\s*", " ", str(text or ""))
    clean = sanitize_health_spoken_vn(clean)
    clean = re.sub(r"[,.;:!?\–—\"“”()]+", " ", clean)
    tokens = [t for t in clean.split() if t]
    return sum(_count_token_syllables(t) for t in tokens)


def _split_into_karaoke_phrases(dialogue: str, max_chars: int = 28) -> list[list]:
    clean = sanitize_health_spoken_vn(dialogue)
    clean = re.sub(r"[\"“”]", "", clean)
    clean = re.sub(r"[,.;:!?\–—]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return [["CHĂM SÓC SỨC KHOẺ MỖI NGÀY", 6]]

    words = clean.split()
    phrases = []
    cur: list[str] = []

    for w in words:
        wu = w.upper()
        cand = " ".join(cur + [wu])
        if len(cand) <= max_chars and len(cur) < 6:
            cur.append(wu)
        else:
            if cur:
                phrases.append([" ".join(cur), max(1, sum(_count_token_syllables(x) for x in cur))])
            cur = [wu[:max_chars]]
    if cur:
        phrases.append([" ".join(cur), max(1, sum(_count_token_syllables(x) for x in cur))])
    return phrases


def _has_human_face_cv2(img_path: str) -> bool:
    """Kiểm tra xem ảnh sản phẩm có chứa khuôn mặt người mẫu quảng cáo hay không để tránh làm nhiễu AI."""
    try:
        import cv2
        import numpy as np
        cascade_p = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        if not os.path.isfile(cascade_p):
            return False
        raw = np.fromfile(img_path, dtype=np.uint8)
        im = cv2.imdecode(raw, cv2.IMREAD_GRAYSCALE)
        if im is None:
            return False
        h, w = im.shape[:2]
        faces = cv2.CascadeClassifier(cascade_p).detectMultiScale(
            im,
            scaleFactor=1.12,
            minNeighbors=5,
            minSize=(max(48, w // 12), max(48, h // 12)),
        )
        return len(faces) > 0
    except Exception:
        return False


def select_health_product_images(prod_img_dir: str) -> tuple[list[str], list[str]]:
    """
    Chọn:
      1. `primary_product_refs` (1 ảnh chai/hộp đơn chiếc KHÔNG có mặt người mẫu khác làm nhiễu Character Sheet).
      2. `slide_overlay_files` (tối đa 4 ảnh Infographic thành phần/công dụng/liều dùng KHÔNG có mặt người mẫu khác).
    """
    jpgs = sorted(
        glob.glob(os.path.join(prod_img_dir, "prod_*.jpg")),
        key=lambda p: int(re.findall(r"prod_(\d+)", os.path.basename(p))[0]) if re.findall(r"prod_(\d+)", os.path.basename(p)) else 999,
    )
    if not jpgs:
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
            jpgs.extend(sorted(glob.glob(os.path.join(prod_img_dir, ext))))
    valid = [
        os.path.basename(p)
        for p in jpgs
        if os.path.isfile(p) and os.path.getsize(p) > 2500 and "clean" not in os.path.basename(p).lower()
    ]
    if not valid:
        return (["prod_1.jpg"], ["prod_1.jpg"])

    face_free = []
    for bn in valid:
        if not _has_human_face_cv2(os.path.join(prod_img_dir, bn)):
            face_free.append(bn)

    pool = face_free if face_free else valid
    primary_pick = pool[0]
    for cand_hero in pool:
        if cand_hero in ("prod_7.jpg", "prod_1.jpg"):
            primary_pick = cand_hero
            if cand_hero == "prod_1.jpg":
                break

    overlays = [bn for bn in pool if bn != primary_pick][:4]
    if len(overlays) < 3:
        for bn in pool:
            if bn not in overlays:
                overlays.append(bn)
            if len(overlays) >= 4:
                break
    return ([primary_pick], overlays[:4])


def _infer_health_product_type_en(title: str, desc: str) -> str:
    txt = f"{title or ''} {desc or ''}".lower()
    if any(k in txt for k in ("trà", "túi lọc", "mộc trà", "hồng trà", "mâm xôi")):
        return "herbal wellness tea box"
    if any(k in txt for k in ("kem đánh răng", "trắng răng", "bàn chải")):
        return "whitening herbal toothpaste tube and box"
    if any(k in txt for k in ("gel", "mờ sẹo", "tuýp", "kem bôi mũi", "bôi da", "hũ kem")):
        return "compact topical herbal care tube or jar"
    if any(k in txt for k in ("xịt mũi", "xịt họng", "chai xịt")):
        return "compact nasal or throat herbal spray bottle"
    if any(k in txt for k in ("serum", "tinh chất", "nhỏ giọt")):
        return "dropper serum bottle"
    if any(k in txt for k in ("ống uống", "bào tử", "colytis", "livespo", "men vi sinh")):
        return "probiotic supplement box"
    if any(k in txt for k in ("viên nén", "viên uống", "60 viên", "30 viên", "chai", "lọ", "liver", "omega", "anvida")):
        return "compact supplement bottle or box with clean health label"
    return "authentic health supplement package"


def resolve_script_mode_and_archetype(
    script_mode: str = None,
    enable_comment_hook: bool = None,
    variant_idx: int = 1,
) -> tuple[str, dict]:
    """
    Xác định `(resolved_mode_key, archetype_meta)` cho biến thể thứ `variant_idx` (1-based).
    """
    raw_mode = str(script_mode or "").strip().lower()
    if not raw_mode:
        if enable_comment_hook is False:
            raw_mode = "all_no_cmt"
        else:
            raw_mode = "auto_diverse"

    # Tương thích ngược nếu truyền giá trị cũ
    if raw_mode in ("no_cmt", "direct", "hook_direct", "false", "0"):
        raw_mode = "all_no_cmt"
    elif raw_mode in ("cmt", "comment", "tokcomment", "postfully", "true", "1"):
        raw_mode = "all_with_cmt"

    preset = SCRIPT_MODE_PRESETS.get(raw_mode) or SCRIPT_MODE_PRESETS["auto_diverse"]
    rotation = preset["rotation"]
    arch_id = rotation[(max(1, int(variant_idx)) - 1) % len(rotation)]
    return preset["id"], HEALTH_SCRIPT_ARCHETYPES[arch_id]


# ==============================================================================
# HỒ SƠ CHUYÊN SÂU 9 NHÓM NGÀNH SỨC KHOẺ / TPCN / ĐÔNG Y / CHĂM SÓC CÁ NHÂN
# (Đảm bảo đủ 4 tầng: Hook -> Nỗi đau -> Giải pháp & Thành phần -> Bán hàng)
# ==============================================================================

def _build_domain_profile(title: str, desc: str, price_raw) -> dict:
    txt = f"{title or ''} {desc or ''}".lower()
    short_name = _extract_clean_spoken_product_name(title, "viên uống sức khoẻ")
    promo_price, anchor_price = _format_spoken_price_vn(price_raw)

    # 0A. TRÀO NGƯỢC & VIÊM LOÉT DẠ DÀY (VD: Hỗn Dịch Thảo Dược Anvitra 1735495653312989086)
    if any(k in txt for k in ("trào ngược", "viêm loét", "anvitra", "ợ chua", "ợ hơi", "thực quản", "hỗn dịch dạ dày")):
        brand = _extract_clean_spoken_product_name(title, "hỗn dịch dạ dày thảo dược")
        return {
            "category": "stomach_reflux",
            "prod_spoken": brand,
            "challenge_l1": "Bác nào trào ngược ợ chua nóng rát tận cổ mà uống gói này",
            "challenge_l2": "không êm nhá anh chị cứ đến vả thẳng vào mặt em luôn đi,",
            "challenge_l3": "em tự tin vậy luôn đấy uống vào dịu ngay vùng thượng vị nhá,",
            "reverse_cmt": "Uống chưa hết 1 hộp dạ dày đã êm ru ngủ thẳng giấc, sao ko bán thùng to em?",
            "reverse_l2": "Dạ chưa hết hộp đầu đã êm ru rồi mua thùng to làm gì anh,",
            "reverse_l3": "chứ đêm nằm dịch chua trào lên cổ rát cháy họng khổ tâm lắm,",
            "confession_cmt": "Anh trào ngược 5 năm tối nằm dịch chua trào rát cổ, uống gói này êm thật ko em?",
            "confession_l2": "Uống ngay cho em không hiệu quả anh cứ đến vả thẳng vào mặt em,",
            "confession_l3": "em tự tin vậy luôn chứ để viêm loét âm ỉ bụng xót không ngủ nổi,",
            "skeptic_cmt": "Đau thượng vị ợ chua lâu năm rồi, dịu được anh thưởng mày 1 tỷ!",
            "skeptic_l2": "Không cần một tỷ đâu anh ơi anh lấy đúng một hộp này dùng thử,",
            "skeptic_l3": "không êm anh cứ đến vả thẳng vào mặt em tự tin vậy luôn nhá,",
            "mistake_l1": "Bác nào ợ chua đau rát thượng vị đừng nhịn ăn sáng uống cà phê,",
            "mistake_l2": "dư axit bào mòn niêm mạc làm cơn đau quặn thắt càng dữ dội hơn,",
            "mistake_l3": "phải tráng phủ làm dịu niêm mạc dạ dày bằng hỗn dịch thảo dược ngay,",
            "symptom_l1": "Ai đang gặp ba cảnh là ăn xong đầy hơi ợ chua nóng rát cổ,",
            "symptom_l2": "đói cũng đau no cũng tức vùng thượng vị và đêm trào dịch khó ngủ,",
            "symptom_l3": "đừng chủ quan để lâu hại dạ dày lắm phải chăm lại từ sớm nhá,",
            "pain_bridge": "cứ để axit trào ngược đêm nào cũng nghẹn cổ đắng miệng rất hại sức,",
            "solution_intro": f"mỗi ngày các bác cắt gói {brand} uống trực tiếp trước bữa ăn đi,",
            "solution_mech": "dạng hỗn dịch sánh mịn tráng đều làm dịu êm vùng niêm mạc cực nhanh,",
            "ing_l1": "trong đây quy tụ bạch truật bạch linh hoàng liên mộc hương với cam thảo,",
            "ing_l2": "chiết xuất công nghệ hiện đại từ Đức giữ trọn tinh chất thảo dược quý,",
            "ing_l3": "vị dịu dễ uống vô cùng không hề đắng gắt dùng lâu dài rất lành,",
            "sale_l1": "hộp mười lăm gói nhỏ gọn xé ra uống liền đi làm mang theo tiện,",
            "sale_l2": f"khách phản hồi tích cực khen nức nở nay trợ giá {promo_price},",
            "sale_l3": "anh chị muốn êm dạ dày bấm ngay giỏ hàng góc trái săn sớm nhá.",
        }

    # 0B. SỎI THẬN / SỎI MẬT / KIM TIỀN THẢO (VD: 1730676203739122611)
    if any(k in txt for k in ("sỏi thận", "sỏi mật", "sỏi túi mật", "kim tiền thảo", "bài thạch", "tiểu buốt", "tiểu rắt")):
        brand = _extract_clean_spoken_product_name(title, "viên kim tiền thảo râu mèo")
        return {
            "category": "kidney_stone",
            "prod_spoken": brand,
            "challenge_l1": "Bác nào tiểu buốt tiểu rắt đau tức thắt lưng do cặn sỏi hành",
            "challenge_l2": "dùng hộp này không nhẹ người anh chị cứ đến vả thẳng vào mặt em,",
            "challenge_l3": "em tự tin vậy luôn đấy thảo dược bài thạch uống vào thông thoáng liền,",
            "reverse_cmt": "Mới uống hết 1 lọ đi tiểu thông thoáng lưng nhẹ tênh rồi, nhạy thế hả em?",
            "reverse_l2": "Dạ kim tiền thảo kết hợp râu mèo lợi tiểu mát thận nhạy lắm anh,",
            "reverse_l3": "chứ để cặn lắng làm đau quặn lưng dưới mỗi lần đi tiểu phát sợ,",
            "confession_cmt": "Anh đau âm ỉ thắt lưng tiểu buốt tiểu rắt từng giọt khổ sở quá uống đỡ ko em?",
            "confession_l2": "Anh dùng đều cho em không cải thiện cứ đến vả thẳng vào mặt em,",
            "confession_l3": "em tự tin vậy luôn chứ để cặn sỏi tích lâu ngày biến chứng mệt lắm,",
            "skeptic_cmt": "Cặn thận tiểu buốt mấy năm rồi, uống êm được chú thưởng mày 1 tỷ!",
            "skeptic_l2": "Không cần một tỷ đâu chú ơi chú dùng đều đúng liệu trình lọ này,",
            "skeptic_l3": "kéo vào giỏ hàng đọc khách phản hồi khen nức nở biết cháu nói thật,",
            "mistake_l1": "Bác nào hay nhịn tiểu lười uống nước lọc lại ngồi lì cả ngày dài,",
            "mistake_l2": "cặn khoáng lắng đọng trong thận lâu ngày gây đau quặn thắt lưng dữ dội,",
            "mistake_l3": "phải uống nhiều nước kết hợp thảo dược lợi tiểu đào thải cặn ra sớm,",
            "symptom_l1": "Cô bác nào đang đau tức âm ỉ vùng thắt lưng lan xuống bụng dưới,",
            "symptom_l2": "đi tiểu buốt rắt nước tiểu vàng đục và đêm phải dậy đi nhiều lần,",
            "symptom_l3": "đó là dấu hiệu đường tiết niệu lắng cặn cần chăm sóc ngay lập tức,",
            "pain_bridge": "để cơn đau quặn hành hạ mỗi lần đi vệ sinh đều ám ảnh vô cùng,",
            "solution_intro": f"sáng hai viên chiều hai viên sau ăn cùng lọ {brand} này nhá,",
            "solution_mech": "hỗ trợ lợi tiểu lợi mật tăng đào thải cặn lắng giúp nhẹ lưng êm bụng,",
            "ing_l1": "công thức kết hợp cao kim tiền thảo đậm đặc cùng chiết xuất râu mèo,",
            "ing_l2": "toàn vị thảo mộc Đông y lành tính chuyên hỗ trợ thanh nhiệt đường tiết niệu,",
            "ing_l3": "viên gọn dễ uống kết hợp uống đủ hai lít nước lọc mỗi ngày nhá,",
            "sale_l1": "hộp ba mươi viên đóng lọ kín đáo mang theo đi làm uống rất tiện,",
            "sale_l2": f"khách phản hồi tích cực khen nức nở nay trợ giá {promo_price},",
            "sale_l3": "cô bác bấm ngay giỏ hàng góc trái lấy liệu trình ưu đãi hôm nay nhá.",
        }

    # 0C. HO ĐỜM / ĐAU RÁT HỌNG / VIÊN NGẬM THẢO MỘC (VD: Viên Ngậm Gừng Dòi Tím 1737541916833449803)
    if any(k in txt for k in ("giảm ho", "dịu họng", "đau họng", "viên ngậm", "dòi tím", "tiêu đờm", "khản tiếng")):
        brand = _extract_clean_spoken_product_name(title, "viên ngậm gừng dòi tím")
        return {
            "category": "throat_cough",
            "prod_spoken": brand,
            "challenge_l1": "Bác nào ho khù khụ ngứa rát cổ họng cả đêm ngậm viên này vào",
            "challenge_l2": "mà không dịu êm nhá anh chị cứ đến vả thẳng vào mặt em luôn,",
            "challenge_l3": "em tự tin vậy luôn đấy ấm họng thông cổ ngay từ viên đầu tiên,",
            "reverse_cmt": "Ngậm có mấy viên mà cổ họng êm ru ngủ thẳng tới sáng luôn, cay gắt ko em?",
            "reverse_l2": "Dạ vị gừng quyện thảo mộc ấm thanh dịu ngọt dễ ngậm lắm chị ơi,",
            "reverse_l3": "chứ trở trời nằm điều hoà ngứa cổ ho sù sụ mất ngủ cả nhà,",
            "confession_cmt": "Trở trời anh ho có đờm rát cổ nói chuyện hụt hơi, ngậm hũ này ăn thua ko em?",
            "confession_l2": "Ngậm ngay cho em không dịu họng anh cứ đến vả thẳng vào mặt em,",
            "confession_l3": "em tự tin vậy luôn chứ ho kéo dài rát cháy niêm mạc họng khổ lắm,",
            "skeptic_cmt": "Ho ngứa cổ mấy tuần đổi đủ kẹo ngậm ko ăn thua, êm được cho 1 tỷ!",
            "skeptic_l2": "Không cần một tỷ đâu bác ơi bác ngậm từ từ đúng viên gừng này,",
            "skeptic_l3": "tinh chất gừng già với dòi tím thấm tới đâu cổ họng dịu tới đấy,",
            "mistake_l1": "Bác nào đang ngứa họng ho đờm dừng ngay việc uống nước đá lạnh đi,",
            "mistake_l2": "hơi lạnh làm cổ họng co thắt khiến cơn ho đêm kéo dài dai dẳng,",
            "mistake_l3": "cần giữ ấm cổ họng liên tục bằng thảo mộc gừng già với dòi tím,",
            "symptom_l1": "Ai cứ nằm xuống là ngứa cổ ho từng cơn vướng đờm đặc trong họng,",
            "symptom_l2": "sáng dậy rát cổ khản đặc tiếng nói chuyện một lúc là hụt hơi ngay,",
            "symptom_l3": "thì để sẵn ngay một hũ viên ngậm thảo mộc này trong túi áo nhá,",
            "pain_bridge": "để cổ họng khô rát ho sù sụ suốt đêm vừa mất ngủ vừa rạc người,",
            "solution_intro": f"mỗi ngày ngậm từ từ ba đến năm viên {brand} này cho em,",
            "solution_mech": "vị ấm thảo mộc lan đều làm dịu họng giảm ngứa cổ nhẹ đờm êm ái,",
            "ing_l1": "nấu cô đặc từ gừng sẻ già ấm nóng kết hợp lá dòi tím dân gian,",
            "ing_l2": "thảo mộc thiên nhiên lành tính không phẩm màu hoá học gắt cổ chút nào,",
            "ing_l3": "người lớn hay làm nghề nói nhiều giáo viên tài xế ngậm đều rất hợp,",
            "sale_l1": "hũ một trăm gam nhiều viên ngậm dôi lắm đang có ưu đãi tặng kèm,",
            "sale_l2": f"khách phản hồi tích cực khen nức nở giá chỉ {promo_price},",
            "sale_l3": "các bác bấm ngay giỏ hàng góc trái đặt sẵn trong nhà phòng ho nhá.",
        }

    # 1. GAN / THANH LỌC / GIẢI ĐỘC (VD: Cà Gai Leo Xạ Đen 1736988441412339468 / DrVitality 1738158146037843775)
    if any(k in txt for k in ("gan", "liver", "kế sữa", "thanh lọc", "mát gan", "milk thistle", "giải độc")):
        brand = "viên hỗ trợ gan DrVitality" if "vitality" in txt else f"lọ {short_name}"
        has_kessua = any(k in txt for k in ("kế sữa", "milk thistle", "chiết xuất sữa"))
        ing_a = (
            "chiết xuất kế sữa hai trăm năm mươi mi li gam, nghệ vàng,"
            if has_kessua
            else "các chiết xuất thảo mộc mát gan thanh nhiệt định lượng chuẩn xác,"
        )
        ing_b = (
            "kết hợp sắn dây, lycopene và bộ ba axit amin thiết yếu,"
            if has_kessua
            else "cùng nhóm hoạt chất chống oxy hoá tự nhiên bảo vệ tế bào gan,"
        )
        return {
            "category": "liver_detox",
            "prod_spoken": brand,
            "challenge_l1": "Em đố bác nào bia rượu nóng trong nổi mẩn ngứa khắp lưng",
            "challenge_l2": "mà uống đều lọ này vẫn đắng miệng đấy cứ đến vả thẳng mặt em,",
            "challenge_l3": "em nói thật sự uống đều nó không bay bay nóng bức mới chuyện lạ,",
            "reverse_cmt": "Mới uống nửa lọ mà gan mát ngủ kỹ quá, sáng sao không bán hộp to luôn em? 😂",
            "reverse_l2": "Dạ chưa hết một lọ người đã nhẹ tênh thì mua lọ to làm gì chị,",
            "reverse_l3": "chứ bác nào tiếp khách bia rượu người nóng hầm hập mới thấy khổ,",
            "confession_cmt": "Anh bia rượu tiếp khách 5 năm nay, người nóng mẩn ngứa đắng miệng khổ tâm lắm em ạ.",
            "confession_l2": "Dùng ngay và luôn cho em anh nhá không êm đến vả thẳng mặt em,",
            "confession_l3": "người bức bối mệt lừ chính là lúc lá gan đang kêu cứu dữ dội,",
            "skeptic_cmt": "Uống đủ loại mát gan rồi vẫn nóng rát, làm dịu được anh thưởng mày 1 tỷ!",
            "skeptic_l2": "Không cần cho em một tỷ đâu anh ơi chỉ cần lấy đúng một lọ này,",
            "skeptic_l3": "kéo vào giỏ hàng đọc phản hồi khách khen nức nở là biết em nói thật,",
            "mistake_l1": "Bác nào hay bia rượu nóng trong dừng ngay việc chỉ uống nước đá",
            "mistake_l2": "hoặc pha nước ngọt giải nhiệt cho đỡ khát lúc nửa đêm đi nhé,",
            "mistake_l3": "làm vậy chỉ mát họng tức thời chứ lá gan vẫn đang quá tải,",
            "symptom_l1": "Bác nào đang có ba dấu hiệu là sáng dậy hay đắng khô miệng,",
            "symptom_l2": "ăn đồ dầu mỡ đầy bụng và lưng hay nổi mẩn ngứa nóng rát,",
            "symptom_l3": "đừng chủ quan vì đó là tín hiệu lá gan đang mệt nhoài rồi,",
            "pain_bridge": "để độc tố tích tụ lâu ngày cơ thể lúc nào cũng lừ đừ xuống sức,",
            "solution_intro": f"các bác chủ động bồi bổ ngay bằng {brand} chính hãng này,",
            "solution_mech": "hỗ trợ thanh lọc, bảo vệ chức năng gan để người nhẹ nhõm khoẻ khoắn,",
            "ing_l1": f"bảng thành phần minh bạch gồm {ing_a}",
            "ing_l2": ing_b,
            "ing_l3": "hỗ trợ chống oxy hoá êm dịu, người lớn dùng đều rất lành tính,",
            "sale_l1": "ngày uống hai viên nén, lọ sáu mươi viên dùng trọn vẹn một tháng,",
            "sale_l2": f"khách phản hồi khen nức nở, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "ưu đãi có hạn ở giỏ hàng góc trái, các bác bấm săn ngay nhé.",
        }

    # 2. MẤT NGỦ / TRÀ TÂM SEN / AN THẦN (Mẫu Video 08)
    if any(k in txt for k in ("mất ngủ", "tâm sen", "lạc tiên", "ngủ ngon", "an thần", "khó ngủ")):
        brand = _extract_clean_spoken_product_name(title, "trà thảo mộc tâm sen")
        return {
            "category": "sleep_herbal",
            "prod_spoken": brand,
            "challenge_l1": "Em đố cô bác nào đặt lưng xuống giường là trằn trọc tới sáng",
            "challenge_l2": "mà tối uống tách trà này vẫn thức đấy cứ đến vả thẳng mặt em,",
            "challenge_l3": "uống đều mỗi tối cơn buồn ngủ không kéo đến êm ru mới chuyện lạ,",
            "reverse_cmt": "14 tiếng rồi chồng chị chưa thèm dậy chết dở thật em ạ, ngủ ly bì mãi ko em?",
            "reverse_l2": "Không đâu chị ơi uống vào ngủ ngon quá nên anh ngủ quên báo thức,",
            "reverse_l3": "nhiều bác lỡ uống buổi trưa còn ngủ quên cả giờ làm luôn đấy ạ,",
            "confession_cmt": "Cô mất ngủ 5 năm nay, đêm nằm lướt điện thoại nửa tỉnh nửa mơ đến sáng cháu ơi.",
            "confession_l2": "Cô pha ngay một gói trà tâm sen ấm trước khi ngủ cho cháu nhá,",
            "confession_l3": "không êm giấc sáng dậy khoẻ khoắn cháu đến chịu phạt thẳng mặt luôn,",
            "skeptic_cmt": "Mất ngủ 10 năm uống đủ loại lá vẫn thức trắng, ngủ ngon được chú cho mày 1 tỷ!",
            "skeptic_l2": "Không cần cho em một tỷ đâu chú ơi chỉ cần lấy đúng một hộp này,",
            "skeptic_l3": "kéo vào giỏ hàng đọc phản hồi khách khen nức nở là biết em nói thật,",
            "mistake_l1": "Cô bác khó ngủ đừng cố lướt điện thoại cho mỏi mắt rồi ngủ gật,",
            "mistake_l2": "ánh sáng xanh làm thần kinh căng cứng khiến đêm giật mình liên tục,",
            "mistake_l3": "muốn ngủ sâu tự nhiên phải làm dịu thần kinh từ bên trong trước,",
            "symptom_l1": "Ai đang gặp ba cảnh là nằm cả tiếng mới chợp mắt được chút,",
            "symptom_l2": "đêm hơi động tiếng là tỉnh và sáng dậy người uể oải nhức đầu,",
            "symptom_l3": "thì cơ thể đang suy nhược vì thiếu ngủ cần chăm sóc lại ngay,",
            "pain_bridge": "mất ngủ kéo dài vừa giảm trí nhớ vừa làm cơ thể xuống sức nhanh,",
            "solution_intro": f"cô bác thưởng thức đều đặn hộp {brand} tự nhiên này mỗi tối,",
            "solution_mech": "hỗ trợ thư giãn thần kinh, đưa cơ thể vào giấc ngủ êm nhẹ nhàng,",
            "ing_l1": "mỗi túi lọc quy tụ các thảo mộc quý như tâm sen, lạc tiên,",
            "ing_l2": "kết hợp thảo quyết minh, đinh lăng và vị thanh mát từ cỏ ngọt,",
            "ing_l3": "không đường tinh luyện, sáng dậy tỉnh táo khoan khoái không mệt người,",
            "sale_l1": "chỉ hãm nước sôi năm phút buổi tối, hộp lớn dùng dôi cả tháng,",
            "sale_l2": f"khách mua lại khen nức nở, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "cô bác bấm ngay vào giỏ hàng góc trái để lấy suất ưu đãi nhé.",
        }

    # 3. ĐẠI TRÀNG / TIÊU HOÁ / DẠ DÀY / LỢI KHUẨN (Mẫu Video 03)
    if any(k in txt for k in ("đại tràng", "tiêu hóa", "tiêu hoá", "lợi khuẩn", "men vi sinh", "bào tử", "dạ dày", "anvida")):
        brand = _extract_clean_spoken_product_name(title, "viên hỗ trợ đại tràng")
        return {
            "category": "digestion_colon",
            "prod_spoken": brand,
            "challenge_l1": "Em đố bác nào bụng yếu ăn đồ lạ đồ lạnh là ôm bụng chạy vội",
            "challenge_l2": "mà uống bốn viên này mỗi ngày vẫn nát đấy cứ vả thẳng mặt em,",
            "challenge_l3": "phân thành khuôn đẹp ngay dứt cảnh đánh rắm bùm bụp cực nhạy luôn,",
            "reverse_cmt": "Phân anh nát bét chưa hết 1 hộp giờ đẹp như gạch đỏ xây nhà, sao ko bán hộp to em?",
            "reverse_l2": "Dạ chưa cần hộp thứ hai đã thành khuôn rồi mua hộp to làm gì anh,",
            "reverse_l3": "bác nào phân sống phân nát ăn đồ lạ ôm bụng chạy nhà vệ sinh liền,",
            "confession_cmt": "Anh ăn sáng phở bò hay bia lạnh là bụng sôi đánh rắm bùm bụp khổ tâm quá em.",
            "confession_l2": "Dùng ngay và luôn cho em anh nhá không êm đến vả thẳng mặt em,",
            "confession_l3": "đại tràng yếu nhu động ruột kém trơn tru để lâu người gầy rộc đi,",
            "skeptic_cmt": "Kiêng khem 10 năm bụng vẫn nát bét, êm được đại tràng anh cho mày 1 tỷ!",
            "skeptic_l2": "Không cần cho em một tỷ đâu anh ơi chỉ cần mua đúng một hộp này,",
            "skeptic_l3": "nhấn vào giỏ hàng đọc phản hồi khách khen nức nở biết em nói thật,",
            "mistake_l1": "Bác nào hay đau quặn đi ngoài đừng tự ý mua viên cầm tạm bợ,",
            "mistake_l2": "cầm ép tức thời làm hụt lợi khuẩn khiến tuần sau lại bị nặng hơn,",
            "mistake_l3": "cần nhất là làm dịu niêm mạc và cân bằng đường ruột từ gốc,",
            "symptom_l1": "Ba dấu hiệu báo động đại tràng yếu là bụng hay sôi đầy chướng hơi,",
            "symptom_l2": "ăn đồ tanh mỡ là đau âm ỉ và đi ngoài nhiều lần trong ngày,",
            "symptom_l3": "ai có hai biểu hiện trên thì phải chăm lại hệ tiêu hoá sớm,",
            "pain_bridge": "để bụng dạ bất ổn lâu ngày cơ thể kém hấp thu người rất gầy yếu,",
            "solution_intro": f"các bác kết hợp ngay hộp {brand} chuyên biệt đường ruột này,",
            "solution_mech": "hỗ trợ làm dịu co thắt, cân bằng tiêu hoá để bụng êm mỗi ngày,",
            "ing_l1": "công thức kết hợp thảo dược kiện tỳ như mộc hương, bạch truật, hoàng liên,",
            "ing_l2": "cùng hoạt chất hỗ trợ bảo vệ niêm mạc ruột định lượng chuẩn chỉnh,",
            "ing_l3": "êm dịu tự nhiên, dễ hấp thu và hợp cho người bụng yếu lâu năm,",
            "sale_l1": "dùng đều hàng ngày sau bữa ăn cực tiện, mang đi làm gọn gàng,",
            "sale_l2": f"khách phản hồi khen nức nở, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "các bác bấm vào giỏ hàng góc trái đặt ngay kẻo lỡ ưu đãi nhé.",
        }

    # 4. MŨI HỌNG / NGẠT MŨI / HÔ HẤP TRẺ EM & NGƯỜI LỚN (Mẫu Video 01, 04, 05)
    if any(k in txt for k in ("ngạt mũi", "sổ mũi", "viêm mũi", "xoang", "kem bôi mũi", "xịt mũi", "mũi họng", "khò khè")):
        brand = _extract_clean_spoken_product_name(title, "sáp thảo mộc mũi")
        return {
            "category": "nasal_respiratory",
            "prod_spoken": brand,
            "challenge_l1": "Em đố bác nào buổi đêm còn nghe tiếng bé sụt sịt há mồm thở",
            "challenge_l2": "khi bôi kem này quanh mũi con đấy còn bị đến vả thẳng mặt em,",
            "challenge_l3": "riêng dòng thảo mộc này em nói thật tự tin với các mẹ vậy luôn,",
            "reverse_cmt": "Bôi kem này con ngủ một mạch tới sáng quên dậy ăn đêm luôn, nhạy thế hả em? 😊",
            "reverse_l2": "Dạ mũi thông thoáng mát dịu nên bạn nhỏ ngủ sâu ngon giấc đó chị,",
            "reverse_l3": "chứ các mẹ đừng lấy khăn giấy thô ráp vắt mũi làm xước đỏ xót con,",
            "confession_cmt": "Giao mùa nằm điều hoà là con chị khụt khịt chảy nước mũi quấy khóc suốt đêm em ơi.",
            "confession_l2": "Chị lăn ngay con kem dưỡng mũi thảo dược này lên vành mũi bé nhá,",
            "confession_l3": "còn chảy dịch sụt sịt em đến tận nhà chăm con hộ chị hàng ngày luôn,",
            "skeptic_cmt": "Đổi 5 loại xịt mũi con vẫn tịt mũi há mồm thở, êm được chị cho mày 1 tỷ!",
            "skeptic_l2": "Không cần cho em một tỷ đâu chị ơi chỉ cần đúng một tuýp kem này,",
            "skeptic_l3": "lăn êm mát dịu niêm mạc chứ không cay xốc làm các bạn nhỏ sợ đâu,",
            "mistake_l1": "Đừng bác nào lúc sổ mũi ngạt mũi lại lấy giấy khô quệt liên tục,",
            "mistake_l2": "chà xát nhiều làm cánh mũi đỏ ửng đau rát mà trong vẫn bít tắc,",
            "mistake_l3": "vệ sinh nhẹ xong cần làm mềm và thoáng mũi bằng tinh dầu ấm,",
            "symptom_l1": "Ai gặp ba cảnh là tối nằm điều hoà mũi cứ nghẹt cứng một bên,",
            "symptom_l2": "sáng dậy hắt hơi khụt khịt liên hồi và cánh mũi khô rát đỏ,",
            "symptom_l3": "thì sắm sẵn ngay một lọ thảo mộc chăm sóc mũi đầu giường nhé,",
            "pain_bridge": "để mũi bít tắc suốt đêm vừa trằn trọc mất ngủ vừa khô rát cổ họng,",
            "solution_intro": f"mình chăm sóc nhẹ nhàng mỗi tối với {brand} thiên nhiên này,",
            "solution_mech": "hỗ trợ làm dịu niêm mạc, giữ ẩm mềm và tạo cảm giác thông thoáng,",
            "ing_l1": "chưng cất từ các tinh dầu thảo dược sạch như khuynh diệp, bạc hà,",
            "ing_l2": "kết hợp tràm gió, sáp dưỡng tự nhiên hương thơm thoang thoảng dễ chịu,",
            "ing_l3": "không cay xốc, thấm êm không nhờn rít, cả gia đình dùng rất an tâm,",
            "sale_l1": "lọ nhỏ gọn bỏ túi tiện lợi, mỗi lần chỉ dùng một lượng nhỏ,",
            "sale_l2": f"các mẹ bỉm khen nức nở, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "các bác bấm vào giỏ hàng góc trái săn ngay lúc đang ưu đãi nhé.",
        }

    # 5. RĂNG MIỆNG / KEM ĐÁNH RĂNG / HÔI MIỆNG / Ố VÀNG (Mẫu Video 06, 07)
    if any(k in txt for k in ("đánh răng", "trắng răng", "răng miệng", "ố vàng", "mảng bám", "hôi miệng", "nướu", "lợi")):
        brand = _extract_clean_spoken_product_name(title, "kem đánh răng thảo mộc")
        return {
            "category": "oral_dental",
            "prod_spoken": brand,
            "challenge_l1": "Em đố bác nào răng vàng sâu ăn ê buốt tận đỉnh đầu mồm thối",
            "challenge_l2": "mà đánh tuýp này không bay bay đấy cứ đến vả thẳng mặt em luôn,",
            "challenge_l3": "chỉ cần răng chưa rời khỏi lợi thôi chải đều là thơm phức ngay,",
            "reverse_cmt": "Răng chị vàng khè đánh chưa hết 1 hộp ai cũng tưởng bọc răng sứ, ngưng hay dùng tiếp em?",
            "reverse_l2": "Chị cứ dùng tiếp dùng ngay và luôn cho em dòng kem chuyên biệt này,",
            "reverse_l3": "bác nào chảy siro chân răng ê buốt đêm nhức không ngủ nổi lưu ý nhá,",
            "confession_cmt": "Anh hút thuốc 10 năm răng vàng mòn nhiều, mấy năm vợ ko cho hôn kiểu lốc xoáy khổ lắm em.",
            "confession_l2": "Dùng ngay và luôn cho em anh nhá không cải thiện đến vả thẳng mặt em,",
            "confession_l3": "riêng mảng bám ố vàng lâu năm với hôi miệng cực kỳ sợ tuýp kem này,",
            "skeptic_cmt": "Răng ố vàng hút thuốc 15 năm làm sáng thơm được anh cho mày 1 tỷ luôn!",
            "skeptic_l2": "Không cần cho em một tỷ đâu anh ơi chỉ cần chải đúng một tuýp này,",
            "skeptic_l3": "kéo vào giỏ hàng đọc phản hồi khách khen nức nở biết em nói thật,",
            "mistake_l1": "Nhiều bác thấy răng ố vàng lại lấy chanh muối chà mạnh mòn men răng,",
            "mistake_l2": "răng chưa kịp sáng đã ê buốt chân răng mỗi khi uống ngụm nước đá,",
            "mistake_l3": "muốn răng sáng sạch bền thì phải làm sạch mảng bám êm dịu chuẩn cách,",
            "symptom_l1": "Ai đang ngại ba chuyện là kẽ răng bám vệt ố vàng do trà thuốc,",
            "symptom_l2": "sáng dậy hơi thở nặng mùi và đánh răng hay bị nhạy cảm nướu lợi,",
            "symptom_l3": "thì đổi ngay sang dòng kem đánh răng thảo mộc cô đặc này nhé,",
            "pain_bridge": "hàm răng xỉn màu kém thơm làm mình mất tự tin hẳn khi giao tiếp,",
            "solution_intro": f"giải pháp gọn nhẹ mỗi sáng tối là dùng {brand} chính hãng này,",
            "solution_mech": "hỗ trợ làm sạch mảng bám ố màu, khử mùi cho hơi thở thơm mát lâu,",
            "ing_l1": "công thức giàu chiết xuất thảo dược tự nhiên như đinh hương, bạc hà,",
            "ing_l2": "kết hợp tinh chất lá ổi, muối khoáng mịn giúp nướu lợi chắc khoẻ,",
            "ing_l3": "không chất tẩy bào mòn men răng nên dùng lâu dài vẫn êm bóng sạch,",
            "sale_l1": "mỗi lần chỉ lấy bằng hạt đậu bọt mịn ngập miệng, dùng vài tháng,",
            "sale_l2": f"khách phản hồi khen nức nở, {anchor_price} hôm nay trợ giá {promo_price},",
            "sale_l3": "anh chị bấm ngay giỏ hàng góc trái chốt liền kẻo hết suất ưu đãi nhé.",
        }

    # 6. NỘI TIẾT TỐ NỮ / NÁM SẠM / SẮC XUÂN / TRÀ MÂM XÔI (Mẫu Video 09)
    if any(k in txt for k in ("nội tiết", "nám", "tàn nhang", "bốc hỏa", "bốc hoả", "mâm xôi", "sắc xuân", "collagen", "phụ nữ")):
        brand = _extract_clean_spoken_product_name(title, "trà thảo mộc nữ")
        return {
            "category": "hormone_melasma",
            "prod_spoken": brand,
            "challenge_l1": "Mỗi ngày một ly trà này mà nám sạm không mờ đi thì tính sao,",
            "challenge_l2": "em nói thật em đến tận nơi cho các chị vả thẳng mặt thoải mái,",
            "challenge_l3": "uống đều mỗi ngày nó không bay bay nám sạm mới là chuyện lạ đấy,",
            "reverse_cmt": "Mới hết hộp đầu da mướt hồng hào quá, chồng cứ ngỡ chị lén đi thẩm mỹ em ạ 😂",
            "reverse_l2": "Dạ đẹp cả bên trong lẫn bên ngoài luôn nên chị cứ uống tiếp nhá,",
            "reverse_l3": "chị nào dâu ra không đều tháng có tháng không tính tình nóng nảy,",
            "confession_cmt": "Sau sinh da chị nám sạm khắp mặt, dâu ra thất thường lại khô hạn khổ tâm lắm em.",
            "confession_l2": "Dùng ngay và luôn cho em chị nhá không êm đến vả thẳng mặt em,",
            "confession_l3": "nội tiết suy giảm để lâu gò má càng sạm xỉn nhìn già đi chục tuổi,",
            "skeptic_cmt": "Nám sạm chân sâu 10 năm tốn bao tiền rồi, mờ được chị cho mày 1 tỷ luôn!",
            "skeptic_l2": "Không cần cho em một tỷ đâu chị ơi chỉ cần lấy hai hộp uống thử,",
            "skeptic_l3": "nhấn giỏ hàng đọc phản hồi khách khen nức nở là biết em nói thật,",
            "mistake_l1": "Chị em thấy da sạm khô đừng vội tìm kem lột tẩy cấp tốc bên ngoài,",
            "mistake_l2": "bào mỏng chỉ làm gò má yếu đi, ra nắng chút là sạm đậm hơn trước,",
            "mistake_l3": "gốc rễ sắc xuân phụ nữ nằm ở việc nuôi dưỡng khí huyết nội tiết,",
            "symptom_l1": "Chị nào đang có ba dấu hiệu là gò má xuất hiện đốm sạm khô ráp,",
            "symptom_l2": "đêm ngủ hay nóng bừng trằn trọc và người mệt mỏi dễ cáu gắt,",
            "symptom_l3": "đó là lời nhắc chị em cần bồi bổ lại dưỡng chất bên trong ngay,",
            "pain_bridge": "càng để lâu nền da càng kém sắc khiến chị em ngại soi gương hẳn,",
            "solution_intro": f"chị em dành hai phút mỗi ngày chăm bản thân với {brand} này nhé,",
            "solution_mech": "hỗ trợ bồi bổ khí huyết, điều hoà từ trong để da tươi nhuận êm giấc,",
            "ing_l1": "chắt lọc từ các thảo mộc quý cho phái đẹp như quả mâm xôi, kỷ tử,",
            "ing_l2": "hồng hoa, đương quy, táo đỏ cùng nhóm dưỡng chất chống oxy hoá,",
            "ing_l3": "vị thơm thanh dễ uống, lành tính và không gây tích nước tăng cân,",
            "sale_l1": "đóng gói chia liều sẵn cực tiện, mang tới văn phòng dùng mỗi ngày,",
            "sale_l2": f"chị em phản hồi khen nức nở, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "các chị bấm ngay giỏ hàng góc trái màn hình nhận ưu đãi hôm nay nhé.",
        }

    # 7. DA ĐẦU NẤM NGỨA / DA LIỄU / MỜ SẸO LÂU NĂM (Mẫu Video 02, 10)
    if any(k in txt for k in ("sẹo", "nấm ngứa", "gàu", "da đầu", "viêm da", "hắc lào", "á sừng", "tổ đỉa", "kem bôi da")):
        brand = _extract_clean_spoken_product_name(title, "gel thảo dược da")
        is_scar = "sẹo" in txt
        return {
            "category": "scalp_derma_scar",
            "prod_spoken": brand,
            "challenge_l1": (
                "Em đố chị nào sẹo lồi sẹo thâm lâu năm không dám mặc váy ngắn"
                if is_scar
                else "Em đố bác nào da khô nấm ngứa gãi xoành xoạch rụng vảy trắng"
            ),
            "challenge_l2": "mà bôi tuýp này không bay bay đấy cứ đến vả thẳng mặt em luôn,",
            "challenge_l3": "bôi đều vài tuần nhìn thấy da mềm mịn khác biệt bằng mắt thường,",
            "reverse_cmt": (
                "Bôi chưa hết 1 tuýp sẹo mờ tịt luôn, sao shop ko bán tuýp to đùng lên em? 😊"
                if is_scar
                else "Bôi tuýp này êm ru dứt cảnh ngồi họp gãi xoành xoạch rồi, nhạy thế hả em? 😂"
            ),
            "reverse_l2": "Dạ chưa hết một tuýp da đã mịn rồi thì mua tuýp to làm gì chị,",
            "reverse_l3": "chứ để vết thâm sần hay ngứa rát kéo dài vừa xấu vừa khổ tâm,",
            "confession_cmt": (
                "Chị bị sẹo lồi ở chân mấy năm thâm sậm, chồng chê không dám mặc váy ngắn em ơi."
                if is_scar
                else "Anh đội mũ bảo hiểm da đầu đóng vảy ngứa gãi rớm siro rụng trắng vai khổ lắm."
            ),
            "confession_l2": "Bôi ngay và luôn cho em anh chị nhá không êm đến vả thẳng mặt em,",
            "confession_l3": "nhất là trời nóng mồ hôi hay hanh khô vùng da tổn thương càng rát,",
            "skeptic_cmt": (
                "Nếu mà làm mờ được vết sẹo 20 năm này chị cho mày 1 tỷ luôn!"
                if is_scar
                else "Da nứt nẻ bong vảy 10 năm làm êm mịn được chị cho mày 1 tỷ!"
            ),
            "skeptic_l2": "Không cần cho em một tỷ đâu chị ơi chỉ cần mua đúng một tuýp này,",
            "skeptic_l3": "nhấn giỏ hàng kéo đọc phản hồi khách khen nức nở biết em nói thật,",
            "mistake_l1": "Bác nào vùng da đang ngứa sần hay lên mô sẹo đừng lấy tay cào gãi,",
            "mistake_l2": "cào xước làm da tổn thương sâu khiến vết thâm sần càng lan rộng hơn,",
            "mistake_l3": "vệ sinh sạch khô rồi thoa lớp dưỡng phục hồi chuyên biệt ngay lên đó,",
            "symptom_l1": "Ai khổ sở vì vùng da khô sần bong vảy trắng, ngứa khi đổ mồ hôi,",
            "symptom_l2": "hoặc có vết thâm sẹo gồ ghề lâu ngày làm mất tự tin diện đồ đẹp,",
            "symptom_l3": "thì bỏ túi ngay tuýp chăm sóc da chuyên sâu nhỏ gọn có võ này,",
            "pain_bridge": "càng chần chừ để mô da chai cứng thì thời gian chăm lại càng lâu,",
            "solution_intro": f"mỗi ngày hai lần thoa nhẹ lớp {brand} chính hãng này lên vùng da,",
            "solution_mech": "hỗ trợ làm mềm mô sần, dịu ngứa rát và dưỡng bề mặt da đều màu,",
            "ing_l1": "chiết xuất cô đặc từ nghệ tươi, hành tây đỏ, rau má và nha đam,",
            "ing_l2": "kết hợp hoạt chất dưỡng ẩm phục hồi thấm nhanh không hề bết dính,",
            "ing_l3": "lành tính êm dịu, thoa xong khô thoáng không lo lem bẩn quần áo,",
            "sale_l1": "tuýp cô đặc chỉ chấm nhỏ bằng hạt đậu dùng dôi suốt cả tháng,",
            "sale_l2": f"khách phản hồi khen nức nở, {anchor_price} hôm nay trợ giá {promo_price},",
            "sale_l3": "anh chị bấm ngay giỏ hàng góc trái đặt sớm nhận suất ưu đãi nhé.",
        }

    # 8. XƯƠNG KHỚP / ĐAU MỎI VAI GÁY / TÊ BÌ CHÂN TAY
    if any(k in txt for k in ("xương khớp", "khớp", "glucosamine", "canxi", "vai gáy", "tê bì", "đau lưng", "mỏi gối")):
        brand = _extract_clean_spoken_product_name(title, "viên dưỡng xương khớp")
        return {
            "category": "joint_bone",
            "prod_spoken": brand,
            "challenge_l1": "Em đố cô bác nào trở trời đau lưng mỏi gối tê bì tay chân",
            "challenge_l2": "mà uống đều dòng này không êm đấy cứ đến vả thẳng mặt em nhá,",
            "challenge_l3": "uống đều mỗi ngày cái ê ẩm lục cục không bay bay mới chuyện lạ,",
            "reverse_cmt": "Bố chị đau gối mấy năm mới uống nửa hộp sáng nay đòi vác cuốc ra vườn có sao ko em?",
            "reverse_l2": "Không sao đâu chị ơi gân cốt êm nhẹ người nên bác muốn vận động,",
            "reverse_l3": "chứ cô bác qua tuổi bốn mươi đầu gối kêu lục cục leo thang khổ lắm,",
            "confession_cmt": "Bố anh ngoài 60 trở trời lạnh là hai đầu gối kêu lục cục nhức buốt trắng đêm.",
            "confession_l2": "Bác dùng ngay và luôn cho em dòng thảo dược dưỡng khớp này nhá,",
            "confession_l3": "không êm dịu nhẹ bước chân anh ở đâu em đến chịu phạt thẳng mặt,",
            "skeptic_cmt": "Đau mỏi vai gáy tê tay 10 năm rồi, uống êm được cô cho mày 1 tỷ!",
            "skeptic_l2": "Không cần cho cháu một tỷ đâu cô ơi chỉ cần lấy đúng một hộp này,",
            "skeptic_l3": "kéo vào giỏ hàng đọc phản hồi khách khen nức nở biết cháu nói thật,",
            "mistake_l1": "Cô bác đau mỏi gối vai gáy đừng chỉ dán cao nóng cho tê qua ngày,",
            "mistake_l2": "nóng ngoài da chỉ đánh lừa cảm giác chứ sụn khớp bên trong vẫn khô,",
            "mistake_l3": "muốn đi lại bền bỉ phải bù dưỡng chất bôi trơn ổ khớp từ gốc,",
            "symptom_l1": "Cô bác nào có ba dấu hiệu là leo cầu thang đầu gối kêu lạo xạo,",
            "symptom_l2": "ngồi lâu đứng dậy tê cứng lưng gối và đêm hay tê bì bàn tay,",
            "symptom_l3": "đó là tín hiệu hệ xương khớp lão hoá cần được bồi bổ kịp thời,",
            "pain_bridge": "để khớp khô mòn kéo dài mỗi bước đi đều nặng nề rất khổ sinh hoạt,",
            "solution_intro": f"cô bác bổ sung đều lọ {brand} chăm sức khoẻ cho mình và cha mẹ,",
            "solution_mech": "hỗ trợ nuôi dưỡng sụn khớp, tăng dịch nhờn giúp vận động dẻo dai,",
            "ing_l1": "thành phần chuẩn chỉnh kết hợp hoạt chất nuôi sụn cùng thảo dược quý,",
            "ing_l2": "bổ sung khoáng chất và vitamin thiết yếu giúp hệ xương chắc khoẻ,",
            "ing_l3": "êm dịu dạ dày, dễ hấp thu nên người trung niên cao tuổi rất hợp,",
            "sale_l1": "uống sau bữa ăn hàng ngày cực tiện, lọ đóng kín bảo quản rất tốt,",
            "sale_l2": f"con cháu mua biếu khen nức nở, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "anh chị bấm vào giỏ hàng góc trái đặt ngay dịp kênh ưu đãi nhé.",
        }

    # 9. BỒI BỔ TỔNG QUÁT / VITAMIN / OMEGA / HỒNG SÂM / ĐÔNG TRÙNG
    return {
        "category": "general_wellness",
        "prod_spoken": short_name,
        "challenge_l1": "Em đố bác nào người mệt rã rời hay bốc mùi uể oải cả ngày",
        "challenge_l2": f"mà dùng đều {short_name} này không êm đấy cứ đến vả thẳng mặt em,",
        "challenge_l3": "em nói thật sự dùng đều nó không bay bay mệt mỏi mới chuyện lạ,",
        "reverse_cmt": "Dùng chưa hết 1 hộp mà người khoẻ re thơm tho quá, sao ko làm hộp to em? 😊",
        "reverse_l2": "Dạ chưa hết hộp đầu đã ngon lành rồi mua hộp to làm gì bác ơi,",
        "reverse_l3": "chứ để cơ thể mệt mỏi khó chịu kéo dài sinh hoạt mất tự tin lắm,",
        "confession_cmt": "Dạo này anh đi làm người cứ bứt rứt mệt nhoài mất tự tin giao tiếp quá em ơi.",
        "confession_l2": "Dùng ngay và luôn cho em anh nhá không ưng đến vả thẳng mặt em,",
        "confession_l3": "cứ để tình trạng kéo dài ngày qua ngày vừa khổ tâm vừa xuống sức,",
        "skeptic_cmt": "Đổi đủ loại rồi vẫn thế, dùng hộp này mà êm được anh cho mày 1 tỷ!",
        "skeptic_l2": "Không cần cho em một tỷ đâu anh ơi chỉ cần lấy đúng một hộp này,",
        "skeptic_l3": "kéo vào giỏ hàng đọc phản hồi khách khen nức nở biết em nói thật,",
        "mistake_l1": "Đừng bác nào đợi cơ thể kiệt sức mệt nhoài mới cuống cuồng đi tẩm bổ,",
        "mistake_l2": "lúc đề kháng sụt giảm thì ăn uống thường rất lâu mới lại sức bền,",
        "mistake_l3": "người thông thái luôn chủ động bồi dưỡng nhẹ nhàng đều đặn từ sớm,",
        "symptom_l1": "Bác nào có ba biểu hiện là sáng thức dậy người vẫn nặng nề mệt,",
        "symptom_l2": "làm việc chút đã mỏi mắt kém tập trung và giao mùa dễ ốm vặt,",
        "symptom_l3": "thì cơ thể đang thiếu dưỡng chất nền tảng cần được bù đắp ngay,",
        "pain_bridge": "để suy giảm thể lực kéo dài vừa tụt hiệu suất vừa nhanh lão hoá,",
        "solution_intro": f"giải pháp đơn giản tại nhà là dùng đều {short_name} chính hãng này,",
        "solution_mech": "hỗ trợ bồi bổ sức khoẻ, nâng cao đề kháng và duy trì sức bền bỉ,",
        "ing_l1": "công thức chắt lọc chiết xuất thảo mộc tự nhiên và dưỡng chất quý,",
        "ing_l2": "hàm lượng từng thành phần đều in công khai minh bạch trên vỏ hộp,",
        "ing_l3": "đạt chuẩn kiểm định nghiêm ngặt, lành tính và dễ hấp thu vào người,",
        "sale_l1": "mỗi ngày dùng đúng liều cùng nước ấm, hộp lớn dùng trọn cả tháng,",
        "sale_l2": f"khách phản hồi khen nức nở, {anchor_price} hôm nay trợ giá {promo_price},",
        "sale_l3": "các bác bấm ngay giỏ hàng góc trái màn hình nhận ưu đãi tốt nhất nhé.",
    }


def _build_fallback_health_variant(
    title: str,
    desc: str,
    price_raw,
    archetype_id: str,
) -> dict:
    """
    Dựng kịch bản 4 cảnh × 10s liền mạch (`Hook -> Nỗi đau -> Giải pháp & Thành phần -> Bán hàng`)
    theo đúng `archetype_id` trong 6 khung chuẩn.
    """
    prof = _build_domain_profile(title, desc, price_raw)
    arch = HEALTH_SCRIPT_ARCHETYPES.get(archetype_id) or HEALTH_SCRIPT_ARCHETYPES["challenge_dare"]
    cmt_txt = ""
    cmt_end_sec = 0.0

    if archetype_id == "challenge_dare":
        s1 = [
            f'[0.0-3.4s] "{prof["challenge_l1"]}"',
            f'[3.4-6.9s] "{prof["challenge_l2"]}"',
            f'[6.9-10.0s] "{prof["challenge_l3"]}"',
        ]
    elif archetype_id == "reverse_complaint_cmt":
        cmt_txt = prof["reverse_cmt"]
        spoken_cmt = sanitize_health_spoken_vn(cmt_txt).rstrip(".!?") + ","
        cmt_end_sec = 4.9
        s1 = [
            f'[0.0-4.9s] "{spoken_cmt}"',
            f'[4.9-7.5s] "{prof["reverse_l2"]}"',
            f'[7.5-10.0s] "{prof["reverse_l3"]}"',
        ]
    elif archetype_id == "pain_confession_cmt":
        cmt_txt = prof["confession_cmt"]
        spoken_cmt = sanitize_health_spoken_vn(cmt_txt).rstrip(".!?") + ","
        cmt_end_sec = 4.9
        s1 = [
            f'[0.0-4.9s] "{spoken_cmt}"',
            f'[4.9-7.5s] "{prof["confession_l2"]}"',
            f'[7.5-10.0s] "{prof["confession_l3"]}"',
        ]
    elif archetype_id == "skeptic_deal_cmt":
        cmt_txt = prof["skeptic_cmt"]
        spoken_cmt = sanitize_health_spoken_vn(cmt_txt).rstrip(".!?") + ","
        cmt_end_sec = 4.9
        s1 = [
            f'[0.0-4.9s] "{spoken_cmt}"',
            f'[4.9-7.5s] "{prof["skeptic_l2"]}"',
            f'[7.5-10.0s] "{prof["skeptic_l3"]}"',
        ]
    elif archetype_id == "mistake_warning":
        s1 = [
            f'[0.0-3.5s] "{prof["mistake_l1"]}"',
            f'[3.5-6.9s] "{prof["mistake_l2"]}"',
            f'[6.9-10.0s] "{prof["mistake_l3"]}"',
        ]
    else:  # symptom_checklist
        s1 = [
            f'[0.0-3.5s] "{prof["symptom_l1"]}"',
            f'[3.5-7.0s] "{prof["symptom_l2"]}"',
            f'[7.0-10.0s] "{prof["symptom_l3"]}"',
        ]

    # Cảnh 2: Đào sâu Nỗi đau + Chuyển mượt sang Giải pháp chính hãng
    s2 = [
        f'[0.0-3.4s] "{prof["pain_bridge"]}"',
        f'[3.4-6.8s] "{prof["solution_intro"]}"',
        f'[6.8-10.0s] "{prof["solution_mech"]}"',
    ]

    # Cảnh 3: Phân tích Thành phần Vàng & Độ lành tính an toàn
    s3 = [
        f'[0.0-3.5s] "{prof["ing_l1"]}"',
        f'[3.5-7.0s] "{prof["ing_l2"]}"',
        f'[7.0-10.0s] "{prof["ing_l3"]}"',
    ]

    # Cảnh 4: Bán hàng (Cách dùng + Đánh giá 5 sao + Neo giá trợ giá + Chốt giỏ hàng góc trái)
    s4 = [
        f'[0.0-3.3s] "{prof["sale_l1"]}"',
        f'[3.3-6.9s] "{prof["sale_l2"]}"',
        f'[6.9-10.0s] "{prof["sale_l3"]}"',
    ]

    return {
        "category": prof["category"],
        "archetype_id": arch["id"],
        "archetype_label": arch["label"],
        "archetype_short_tag": arch["short_tag"],
        "uses_comment_card": bool(arch["uses_comment_card"]),
        "comment_text": sanitize_comment_card_vn(cmt_txt) if cmt_txt else "",
        "comment_username": "",
        "comment_end_sec": cmt_end_sec,
        "scene1": s1,
        "scene2": s2,
        "scene3": s3,
        "scene4": s4,
        "script_engine": "deterministic_9domain_v2",
    }


# ==============================================================================
# ENGINE AI LLM (`CLIProxy :8317`) BÁM SÁT CẤU TRÚC CHUẨN `KICH_BAN.md`
# ==============================================================================

def _normalize_ai_timed_scene(lines_raw, is_last_scene: bool = False, uses_cmt: bool = False) -> list[str] | None:
    if not isinstance(lines_raw, list) or len(lines_raw) < 2:
        return None
    cleaned_texts = []
    for raw_ln in lines_raw[:3]:
        s = str(raw_ln or "").strip()
        s = re.sub(r"^\[[^\]]+\]\s*", "", s).strip().strip('"').strip("“”")
        s = sanitize_health_spoken_vn(s)
        if not s:
            continue
        cleaned_texts.append(s)
    if len(cleaned_texts) != 3:
        return None

    # Chuẩn hoá dấu câu nối mạch liên tục
    for idx in range(3):
        t = cleaned_texts[idx].rstrip(" ,.;:!?")
        if is_last_scene and idx == 2:
            cleaned_texts[idx] = t + "."
        else:
            cleaned_texts[idx] = t + ","

    total_syl = sum(count_spoken_syllables(x) for x in cleaned_texts)
    if total_syl < 36 or total_syl > 51:
        return None

    if uses_cmt:
        slots = ["[0.0-4.5s]", "[4.5-7.0s]", "[7.0-9.4s]"]
    else:
        slots = ["[0.0-3.2s]", "[3.2-6.4s]", "[6.4-9.4s]"]
    return [f'{slots[i]} "{cleaned_texts[i]}"' for i in range(3)]


def _generate_ai_health_scripts_via_cliproxy(
    pname: str,
    desc: str,
    price_raw,
    archetype_plan: list[str],
) -> list[dict] | None:
    """
    Gọi AI LLM qua `CLIProxy (:8317)` dựa trên `KICH_BAN.md` để viết kịch bản đo ni đóng giày
    cho từng sản phẩm theo đúng danh sách `archetype_plan`. Tự động fallback nếu offline.
    """
    if os.environ.get("HEALTH_DISABLE_AI_SCRIPT", "").strip() in ("1", "true", "yes"):
        return None
    if _esm is None or not hasattr(_esm, "get_cliproxy_config") or not hasattr(_esm, "resolve_cliproxy_chat_models"):
        return None
    try:
        with socket.create_connection(("127.0.0.1", 8317), timeout=0.45):
            pass
    except OSError:
        return None

    cp_cfg = _esm.get_cliproxy_config()
    clip_url = f"{cp_cfg['url'].rstrip('/')}/v1/chat/completions"
    api_key = cp_cfg["api_key"]
    skill_md = _load_health_skill_guide()
    promo_price, anchor_price = _format_spoken_price_vn(price_raw)

    plan_desc_lines = []
    for i, aid in enumerate(archetype_plan, 1):
        ameta = HEALTH_SCRIPT_ARCHETYPES.get(aid) or HEALTH_SCRIPT_ARCHETYPES["challenge_dare"]
        plan_desc_lines.append(
            f"- Biến thể {i}: archetype_id=\"{aid}\" | uses_comment_card={str(ameta['uses_comment_card']).lower()} | Yêu cầu: {ameta['summary']}"
        )

    sys_prompt = (
        "Bạn là Giám Đốc Sáng Tạo & Chuyên Gia Kịch Bản Video Chuyển Đổi Ngành Sức Khoẻ / TPCN / Đông Y (40s = 4 cảnh × 10s nói liền mạch).\n"
        "BÁM SÁT CẤU TRÚC CHUẨN TRONG SKILL SAU:\n"
        f"{skill_md}\n\n"
        "NHIỆM VỤ: Trả về DUY NHẤT 1 JSON object hợp lệ (KHÔNG markdown fence, KHÔNG giải thích ngoài JSON):\n"
        "{\n"
        '  "variants": [\n'
        "    {\n"
        '      "archetype_id": "mã archetype theo yêu cầu",\n'
        '      "comment_username": "username viết liền không dấu tự nhiên (nếu uses_comment_card=true, ngược lại để rỗng)",\n'
        '      "comment_text": "Nội dung bình luận 16-24 âm tiết hiện trên Sticker Postfully (nếu uses_comment_card=true; phải KHỚP dòng 1 của scene1)",\n'
        '      "scene1": ["dòng 1", "dòng 2", "dòng 3"],\n'
        '      "scene2": ["dòng 1", "dòng 2", "dòng 3"],\n'
        '      "scene3": ["dòng 1", "dòng 2", "dòng 3"],\n'
        '      "scene4": ["dòng 1", "dòng 2", "dòng 3"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "LUẬT THÉP BẮT BUỘC:\n"
        "1. ĐỦ 4 MẮT XÍCH BÁN HÀNG XUYÊN SUỐT:\n"
        "   - `scene1` (HOOK + MỞ NỖI ĐAU): Nếu `uses_comment_card=true` thì dòng 1 đọc nguyên văn `comment_text` (16-21 âm tiết), dòng 2-3 trả lời duyên dáng/đồng cảm và dẫn sang nỗi đau. Nếu `uses_comment_card=false` thì cả 3 dòng xoáy thẳng Hook thách đố / cảnh báo sai lầm / 3 triệu chứng.\n"
        "   - `scene2` (ĐÀO SÂU NỖI ĐAU -> TRAO GIẢI PHÁP): Nối tiếp câu cuối scene1 về hậu quả nếu để lâu -> giới thiệu sản phẩm chính hãng và cơ chế hỗ trợ cốt lõi.\n"
        "   - `scene3` (BẢNG THÀNH PHẦN VÀNG & ĐỘ LÀNH TÍNH): Kể cụ thể tên các chiết xuất thảo dược/hoạt chất thật từ mô tả SP, hàm lượng minh bạch, êm dịu lành tính.\n"
        f"   - `scene4` (BÁN HÀNG & CHỐT ĐƠN): Cách dùng ngắn gọn + nhắc khách hàng phản hồi tích cực khen nức nở (TUYỆT ĐỐI KHÔNG nói đánh giá 5 sao / năm sao) + chỉ nói khoảng giá ước lượng ({anchor_price} nay trợ giá {promo_price} — TUYỆT ĐỐI KHÔNG đọc con số giá tiền cụ thể như 68k, 148k để tránh vi phạm khi đổi giá) + mời bấm giỏ hàng góc trái màn hình.\n"
        "2. NGÂN SÁCH ÂM TIẾT AN TOÀN KHÔNG HỤT CHỮ: Mỗi cảnh (`scene1`..`scene4`) gồm ĐÚNG 3 dòng, tổng cộng **42–49 âm tiết phát âm tiếng Việt/cảnh** (tuyệt đối không dưới 38 và không vượt 50 âm tiết để nhân vật đọc tròn vành rõ chữ, dứt câu trước 9.4s không bao giờ hụt từ cuối). Viết số thành chữ tiếng Việt tự nhiên.\n"
        "3. NỐI MẠCH XUYÊN SUỐT: Cuối `scene1`, `scene2`, `scene3` kết bằng dấu phẩy `,` (câu mở tiếp diễn); chỉ dòng cuối `scene4` kết bằng dấu chấm `.`.\n"
        "4. BẮT BUỘC DÙNG KHẨU NGỮ ĐỜI THƯỜNG MỘC MẠC & CÂU THÔ TỰ TIN HOOK NẶNG THỰC CHIẾN NHƯ MẪU (`nếu không hiệu quả thì anh chị cứ đến vả thẳng vào mặt em, em tự tin vậy luôn`, `dùng mà không êm các bác cứ đến đây vả thẳng mặt em thoải mái đi`, `mỗi ngày một ly không bay bay mới là chuyện lạ đấy`, `đẹp như gạch đỏ xây nhà sao không bán hộp to`, `vợ không cho hôn kiểu lốc xoáy`, `chảy siro chân răng`, `chị cho mày một tỷ`, `dứt tình trạng này bùm bụp`, `khách phản hồi tích cực khen nức nở`). CẤM TUYỆT ĐỐI: đọc giá tiền chính xác, '5 sao/năm sao/5*/chữa khỏi/đặc trị/trị dứt điểm/100%/thuốc chữa bệnh/TikTok/Shopee/làm con chó/cứt'."
    )

    user_prompt = (
        f"Tên sản phẩm: {pname}\n"
        f"Khoảng giá ước lượng khi nói trên video: {promo_price} ({anchor_price}; TUYỆT ĐỐI KHÔNG nói giá số cụ thể)\n"
        f"Mô tả chi tiết sản phẩm:\n{str(desc or '')[:2000]}\n\n"
        f"Hãy sinh ĐÚNG {len(archetype_plan)} biến thể theo thứ tự sau:\n" + "\n".join(plan_desc_lines)
    )

    preferred_models = (
        "gpt-6.1-terra",
        "gemini-3-flash",
        "gpt-5.6-terra",
        "gemini-3.5-flash-lite",
    )
    cand_models = _esm.resolve_cliproxy_chat_models(preferred=preferred_models)[:3]
    for model_name in cand_models:
        try:
            payload = {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.65,
                "max_tokens": 6000,
            }
            req = urllib.request.Request(
                clip_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=65) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
            content = (((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE).strip()
            m_json = re.search(r"\{[\s\S]*\}", content)
            parsed = json.loads(m_json.group(0) if m_json else content)
            raw_vars = parsed.get("variants") or []
            if not isinstance(raw_vars, list) or len(raw_vars) < len(archetype_plan):
                continue

            validated_list = []
            ok_all = True
            for idx, target_aid in enumerate(archetype_plan):
                rv = raw_vars[idx] if idx < len(raw_vars) else {}
                ameta = HEALTH_SCRIPT_ARCHETYPES.get(target_aid) or HEALTH_SCRIPT_ARCHETYPES["challenge_dare"]
                uses_cmt = bool(ameta["uses_comment_card"])
                s1 = _normalize_ai_timed_scene(rv.get("scene1"), is_last_scene=False, uses_cmt=uses_cmt)
                s2 = _normalize_ai_timed_scene(rv.get("scene2"), is_last_scene=False, uses_cmt=False)
                s3 = _normalize_ai_timed_scene(rv.get("scene3"), is_last_scene=False, uses_cmt=False)
                s4 = _normalize_ai_timed_scene(rv.get("scene4"), is_last_scene=True, uses_cmt=False)
                if not (s1 and s2 and s3 and s4):
                    ok_all = False
                    break
                cmt_text = sanitize_comment_card_vn(rv.get("comment_text") or "")
                if uses_cmt and not cmt_text:
                    cmt_text = re.sub(r"^\[[^\]]+\]\s*", "", s1[0]).strip().strip('"').rstrip(",")
                validated_list.append({
                    "category": _build_domain_profile(pname, desc, price_raw)["category"],
                    "archetype_id": target_aid,
                    "archetype_label": ameta["label"],
                    "archetype_short_tag": ameta["short_tag"],
                    "uses_comment_card": uses_cmt,
                    "comment_text": cmt_text if uses_cmt else "",
                    "comment_username": re.sub(r"[^a-zA-Z0-9._]", "", str(rv.get("comment_username") or ""))[:22],
                    "comment_end_sec": 4.9 if uses_cmt else 0.0,
                    "scene1": s1,
                    "scene2": s2,
                    "scene3": s3,
                    "scene4": s4,
                    "script_engine": f"cliproxy:{model_name}",
                })
            if ok_all and validated_list:
                return validated_list
        except Exception:
            continue
    return None


def build_health_continuous_script(
    title: str,
    desc: str,
    price_raw,
    enable_comment_hook: bool = None,
    variant_idx: int = 1,
    script_mode: str = None,
) -> dict:
    """
    Hàm đơn lẻ tương thích ngược & sinh kịch bản theo 6 khung chuẩn (`script_mode` + `variant_idx`).
    """
    _, arch = resolve_script_mode_and_archetype(
        script_mode=script_mode,
        enable_comment_hook=enable_comment_hook,
        variant_idx=variant_idx,
    )
    return _build_fallback_health_variant(
        title=title,
        desc=desc,
        price_raw=price_raw,
        archetype_id=arch["id"],
    )


# ==============================================================================
# XÂY DỰNG PROMPT ẢNH THAM CHIẾU 2K & PROMPT VIDEO DIỄN XUẤT THEO KHUNG KỊCH BẢN
# ==============================================================================

def build_health_ref_image_prompt(
    appearance_en: str,
    outfit_en: str,
    setting_en: str,
    prod_type_en: str,
    is_female: bool = False,
) -> str:
    safe_outfit_en, safe_setting_en = sanitize_civilian_outfit_and_setting(outfit_en, setting_en)
    role_en = (
        "Vietnamese female herbal wellness advisor"
        if is_female
        else "middle-aged Vietnamese male wellness advisor"
    )
    pron_sub = "She" if is_female else "He"
    pron_pos = "her" if is_female else "his"
    skin_adj = "natural feminine skin texture" if is_female else "natural masculine skin texture"
    return (
        "Hyper-photorealistic vertical 9:16 medium close-up everyday home wellness portrait (framed from top of head with natural headroom "
        "down to waist seated behind a wooden tea table, front-facing eye-level camera at 1.15 meters distance): "
        f"the exact same {role_en} from the character reference ({appearance_en}, "
        f"preserving 100% of {pron_pos} identical facial features, hairline, warm approachable eyes, and {skin_adj} with visible pores), "
        f"{safe_outfit_en} (strictly everyday civilian attire — NO doctor coat, NO white lab coat, NO pharmacist blouse, NO medical scrubs, NO stethoscope), {safe_setting_en}. "
        f"{pron_sub} looks directly into the camera lens with a warm, calm, trustworthy reassuring smile, holding the exact {prod_type_en} "
        f"from the product reference image firmly with fingers clearly wrapped around its body in {pron_pos} right hand at lower-chest level above the wooden table while {pron_pos} left hand "
        "rests naturally on the wooden table in a calm advisor posture. "
        "Keep the product 100% identical to the product reference image at realistic true-to-life hand-held scale relative to "
        f"{pron_pos} hand (NOT oversized, fingers physically gripping the product with zero floating gap; preserve exact bottle/box/tube/jar shape, cap, label colors, and typography; do not redesign or alter the product in any way). "
        "Keep the wooden table surface clean and uncluttered — strictly NO tripods, NO cameras, NO microphones, NO miniature carts, and NO floating UI boxes. "
        "Shot on Sony A7R V 50mm f/1.4 GM lens at f/2.8, soft clean natural indoor lighting, 2K (1536x2752) resolution, zero AI plastic skin."
    )


def build_health_continuous_video_prompt(
    scene_num: int,
    timed_lines: list[str],
    voice_prompt_en: str,
    prod_type_en: str,
    enable_comment_hook: bool = True,
    archetype_id: str = "pain_confession_cmt",
    is_female: bool = False,
) -> str:
    actor_en = "female wellness advisor" if is_female else "male wellness advisor"
    sub_p = "she" if is_female else "he"
    pos_p = "her" if is_female else "his"
    region_accent_en = (
        "Southern Vietnamese"
        if any(k in str(voice_prompt_en or "").lower() for k in ("southern", "saigon"))
        else "Northern Vietnamese"
    )

    grip_lock_en = (
        f"STRICT PHYSICAL HAND-GRIP LOCK: Whichever hand is already holding the {prod_type_en} in the first frame MUST keep its fingers "
        f"firmly and continuously wrapped around the {prod_type_en} in that EXACT SAME hand at the steady lower-chest position from [0.0s] to [10.0s] — "
        f"NEVER switch, pass, or teleport the {prod_type_en} to the other hand, NEVER open the gripping hand or release the product, and NEVER allow "
        f"the {prod_type_en} to float, hover, or stand upright unsupported without fingers physically gripping it. Perform all conversational hand gestures "
        f"EXCLUSIVELY with {pos_p} OTHER empty free hand."
    )

    if scene_num == 1:
        if enable_comment_hook and archetype_id == "reverse_complaint_cmt":
            action_en = (
                f"Starting directly from the first-frame pose, from [0.0-4.2s] the {actor_en} glances slightly downward-left "
                f"with an amused, lively, good-humored grin while keeping the exact {prod_type_en} firmly gripped and stationary in the exact same product-holding hand from the first frame. "
                f"At [4.2s], {sub_p} snaps eye contact straight into the camera lens with brisk, candid energy and expressive gestures using ONLY {pos_p} other empty free hand until [10.0s]. {grip_lock_en}"
            )
        elif enable_comment_hook and archetype_id == "skeptic_deal_cmt":
            action_en = (
                f"Starting directly from the first-frame pose, from [0.0-4.2s] the {actor_en} glances slightly downward-left "
                f"with a confident, knowing smile while keeping the exact {prod_type_en} firmly gripped and stationary in the exact same product-holding hand from the first frame. "
                f"At [4.2s], {sub_p} looks straight into the camera lens with punchy conviction and emphatic gestures using ONLY {pos_p} other empty free hand until [10.0s]. {grip_lock_en}"
            )
        elif enable_comment_hook:
            action_en = (
                f"Starting directly from the first-frame pose, from [0.0-4.2s] the {actor_en} glances slightly downward-left "
                f"with a warm, amused, relatable expression while keeping the exact {prod_type_en} firmly gripped and stationary in the exact same product-holding hand from the first frame. "
                f"At [4.2s], {sub_p} looks straight into the camera lens with lively, reassuring energy and crisp gestures using ONLY {pos_p} other empty free hand until [10.0s]. {grip_lock_en}"
            )
        elif archetype_id == "challenge_dare":
            action_en = (
                f"Starting directly from the first-frame pose, the {actor_en} looks straight into the camera lens with bold, "
                f"lively high-conviction energy, pointing and gesturing expressively with ONLY {pos_p} empty free hand and nodding emphatically "
                f"while keeping the exact {prod_type_en} locked firmly and steadily in the exact same product-holding hand from the first frame through [10.0s]. {grip_lock_en}"
            )
        elif archetype_id == "mistake_warning":
            action_en = (
                f"Starting directly from the first-frame pose, the {actor_en} looks directly into the camera with an animated, "
                f"earnest expression, giving a brisk stop-gesture with ONLY {pos_p} empty free hand while keeping the exact {prod_type_en} "
                f"locked firmly and steadily in the exact same product-holding hand from the first frame through [10.0s]. {grip_lock_en}"
            )
        else:
            action_en = (
                f"Starting directly from the first-frame pose, the {actor_en} looks straight into the camera lens with lively, "
                f"relatable energy, briskly counting 1-2-3 on the fingers of ONLY {pos_p} empty free hand while keeping the exact {prod_type_en} "
                f"locked firmly and steadily in the exact same product-holding hand from the first frame through [10.0s]. {grip_lock_en}"
            )
    elif scene_num == 2:
        action_en = (
            f"Seamless continuation from the first-frame presenting posture: the {actor_en} looks directly into the camera "
            f"with lively, candid enthusiasm, keeping the exact {prod_type_en} firmly gripped in the exact same product-holding hand from the first frame "
            f"(holding it steady at lower-chest level with fingers continuously wrapped around its body) while {pos_p} other empty free hand gestures openly "
            f"toward the camera to explain the solution through [10.0s]. {grip_lock_en}"
        )
    elif scene_num == 3:
        action_en = (
            f"Seamless continuation from the first-frame presenting posture: the {actor_en} maintains bright, engaging eye contact "
            f"with the camera, keeping the exact {prod_type_en} locked firmly in the exact same product-holding hand from the first frame while briskly "
            f"counting key natural ingredients on the fingers of ONLY {pos_p} other empty free hand through [10.0s]. {grip_lock_en}"
        )
    else:
        action_en = (
            f"Seamless continuation from the first-frame presenting posture: the {actor_en} smiles warmly and energetically at the camera, "
            f"keeping the exact {prod_type_en} locked firmly in the exact same product-holding hand from the first frame while {pos_p} other empty free hand "
            f"gestures briskly and points decisively downward toward the lower-left shopping-cart corner before holding a confident smile at [10.0s]. {grip_lock_en}"
        )

    voice_block = "\n".join(timed_lines)
    continuity_prosody = (
        "Finish speaking all words cleanly by 9.3s with a natural mid-sentence continuation inflection so it cuts smoothly into the next clip."
        if scene_num < 4
        else "Finish the closing call-to-action clearly and completely by 9.3s, then hold a warm reassuring smile in silence."
    )

    return (
        "A hyper-photorealistic 10-second vertical 9:16 continuous talking-head consultation video animated directly from the exact first frame, "
        f"one locked-off stationary front-facing eye-level medium shot (zero camera pan, zero zoom; keep the wooden table surface and background shelves 100% identical to the first frame with zero added objects). "
        f"Preserve 100% of the {actor_en}'s exact facial identity, natural skin pores, hairline, exact shirt color and casual outfit, clean hands, "
        f"the exact product anchored firmly inside the same gripping hand from the first frame, the wooden table, and the background shelves — "
        f"do not alter, smooth, or re-synthesize {pos_p} face or shirt color, and do not redesign, resize, or alter the product's bottle/box/tube shape, cap, color, or label.\n\n"
        f"ACTION: {action_en}\n\n"
        f"VOICE ({voice_prompt_en}) — Speak immediately at 0.0s in one brisk, smooth, candid {region_accent_en} everyday consultation delivery "
        f"with crisp natural Vietnamese lip-sync (~4.7 words/sec). Read every word clearly once without rushing or dragging — zero stuttering, "
        f"zero word repetition, zero looping, and zero cut-off words. {continuity_prosody}\n"
        f"{voice_block}\n\n"
        "No background music, no on-screen text, no subtitles, no watermark, no floating UI bubbles, no objects added onto the desk.\n"
        "Negative: switching product between hands, passing product to other hand, product jumping hands, floating product, levitating bottle, hovering box, "
        "unsupported product standing in mid-air with no hand holding it, releasing grip on product, two products, duplicated bottle, "
        "doctor coat, white lab coat, pharmacist coat, medical scrubs, stethoscope, hospital badge, tripod on table, mini tripod, camera on desk, "
        "microphone on desk, miniature shopping cart, toy cart, floating comment bubble, speech bubble, chat box, UI overlay card, text box, "
        "slow sleepy voice, high-pitched synthetic voice, AI plastic skin, waxy face, altered face, changed shirt color, tattoos on hands, warped fingers, changed product, altered label, oversized bottle, "
        "repeating voice, stuttering words, looping dialogue, cut-off speech, second voice pass, long dead silence, background music"
    )


# ==============================================================================
# PIPELINE TẠO PROJECT `prompts.json` + `spec_*.json` + STICKER CMT POSTFULLY
# ==============================================================================

def generate_project_from_template(
    pid: str,
    pdir: str,
    info_data: dict,
    characters_data: dict = None,
    videos_per_character: int = None,
    primary_product_refs: list = None,
    slide_overlay_files: list = None,
    config_path_override: str = None,
) -> dict:
    cfg = load_template_config(config_path_override or CONFIG_PATH)
    os.makedirs(pdir, exist_ok=True)
    prod_img_dir = os.path.join(pdir, "product_images")
    os.makedirs(prod_img_dir, exist_ok=True)

    disk_info = {}
    for cand_info in (os.path.join(pdir, "info.json"), os.path.join(prod_img_dir, "info.json")):
        if os.path.isfile(cand_info):
            try:
                with open(cand_info, "r", encoding="utf-8") as f:
                    disk_info = json.load(f)
                if disk_info:
                    break
            except Exception:
                pass
    merged_info = dict(disk_info or {})
    if isinstance(info_data, dict):
        merged_info.update(info_data)
    info_data = merged_info

    if characters_data is None:
        vc_path = os.path.join(WS_ROOT, "flow_final_pipeline", "voices_and_characters.json")
        if os.path.isfile(vc_path):
            with open(vc_path, "r", encoding="utf-8") as f:
                characters_data = json.load(f)
        else:
            characters_data = {}

    pname = info_data.get("name") or info_data.get("title") or f"Sản phẩm Sức khoẻ {pid}"
    desc = info_data.get("description") or ""
    price_raw = info_data.get("price") or info_data.get("price_str") or "110000"

    auto_primary, auto_slides = select_health_product_images(prod_img_dir)
    eff_primary = list(primary_product_refs) if primary_product_refs else auto_primary
    eff_slides = list(slide_overlay_files) if slide_overlay_files else auto_slides

    # 1. Xác định `enable_comment_hook` (tương thích ngược) & `script_mode` mới (6 khung kịch bản)
    env_cmt = os.environ.get("HEALTH_ENABLE_COMMENT_HOOK", "").strip().lower()
    explicit_cmt_flag = None
    if env_cmt in ("1", "true", "yes", "on"):
        explicit_cmt_flag = True
    elif env_cmt in ("0", "false", "no", "off"):
        explicit_cmt_flag = False
    elif "enable_comment_hook" in info_data and info_data["enable_comment_hook"] is not None:
        explicit_cmt_flag = bool(info_data["enable_comment_hook"])

    raw_script_mode = (
        os.environ.get("HEALTH_SCRIPT_MODE", "").strip()
        or str(info_data.get("script_mode") or "").strip()
        or (
            "all_no_cmt"
            if explicit_cmt_flag is False
            else ("all_with_cmt" if explicit_cmt_flag is True and not info_data.get("script_mode") and env_cmt else "")
        )
        or str(cfg.get("script_mode") or "auto_diverse").strip()
    )

    skip_thumbnail = bool(cfg.get("skip_thumbnail", True))
    use_first_frame_i2v = bool(info_data.get("use_first_frame_i2v", cfg.get("use_first_frame_i2v", True)))
    postproc_cont = bool(cfg.get("postprocess_speech_continuity", True))
    max_pause_sec = float(info_data.get("max_internal_pause_sec") or cfg.get("max_internal_pause_sec", 0.25))
    speech_tempo = float(info_data.get("speech_tempo") or cfg.get("speech_tempo", 1.0))
    overlay_layout = str(info_data.get("overlay_layout") or cfg.get("overlay_layout") or "top_left_compact")
    overlay_box_size = int(info_data.get("overlay_box_size") or cfg.get("overlay_box_size") or 310)
    cmt_style_cfg = str(info_data.get("comment_card_style") or cfg.get("comment_card_style") or "postfully_reply")
    cmt_lang = str(info_data.get("comment_header_lang") or cfg.get("comment_header_lang") or "vi")
    cmt_pos_x_cfg = str(info_data.get("comment_pos_x") or cfg.get("comment_pos_x") or "48")
    cmt_pos_y = int(info_data.get("comment_pos_y") or cfg.get("comment_pos_y") or 950)
    use_ai_llm = bool(info_data.get("use_ai_script", cfg.get("use_ai_script", True)))

    chars_dict = (characters_data or {}).get("characters", {})
    voices_dict = (characters_data or {}).get("voices", {})
    raw_pref_keys = info_data.get("preferred_character_keys") or cfg.get("preferred_character_keys") or ["nv8"]
    pref_keys = [str(k).lower() for k in raw_pref_keys]
    only_pref = bool(info_data.get("only_preferred_characters", cfg.get("only_preferred_characters", True)))

    selected_chars = []
    if only_pref:
        for pk in pref_keys:
            if pk in chars_dict:
                selected_chars.append((pk, chars_dict[pk]))
    if not selected_chars:
        for ck, cv in chars_dict.items():
            if cv.get("enabled", True):
                selected_chars.append((ck, cv))
    if not selected_chars and chars_dict:
        first_k = next(iter(chars_dict.keys()))
        selected_chars.append((first_k, chars_dict[first_k]))

    default_vpc = int(videos_per_character or cfg.get("default_videos_per_character", 3))
    bg_presets = cfg.get("background_presets") or [
        {
            "id": "ke_thao_duoc_dong_y",
            "style": "Phòng Tư Vấn Kệ Thảo Dược & TPCN Đông - Tây Y",
            "outfit_en": "wearing a crisp neat light sky-blue short-sleeve collared button-down shirt and a classic silver wristwatch",
            "setting_en": "seated comfortably behind a clean natural oak consultation table in a bright Vietnamese herbal and health supplement consultation room with wooden shelves of herbal boxes behind him",
        }
    ]

    # Tính trước danh sách `archetype_plan` cho toàn bộ các video sẽ tạo để gọi AI LLM 1 lần gọn nhẹ
    total_planned_videos = 0
    char_vpc_map: list[tuple[str, dict, int]] = []
    for ck, cval in selected_chars:
        cvpc = int(videos_per_character or cval.get("videos_per_character") or default_vpc)
        cvpc = max(1, min(6, cvpc))
        char_vpc_map.append((ck, cval, cvpc))
        total_planned_videos += cvpc

    resolved_mode_id = "auto_diverse"
    archetype_plan: list[str] = []
    for idx_global in range(1, total_planned_videos + 1):
        rmode, arch_obj = resolve_script_mode_and_archetype(
            script_mode=raw_script_mode,
            enable_comment_hook=explicit_cmt_flag,
            variant_idx=idx_global,
        )
        resolved_mode_id = rmode
        archetype_plan.append(arch_obj["id"])

    ai_variants = None
    if use_ai_llm and archetype_plan:
        ai_variants = _generate_ai_health_scripts_via_cliproxy(
            pname=pname,
            desc=desc,
            price_raw=price_raw,
            archetype_plan=archetype_plan,
        )

    prod_type_en = str(info_data.get("prod_type_en_override") or "").strip() or _infer_health_product_type_en(pname, desc)
    custom_bg_override = info_data.get("custom_background") if isinstance(info_data.get("custom_background"), dict) else None
    custom_bgs_list = info_data.get("custom_backgrounds_list") if isinstance(info_data.get("custom_backgrounds_list"), list) else None
    custom_script_override = info_data.get("custom_script_pack") if isinstance(info_data.get("custom_script_pack"), dict) else None
    custom_scripts_list = info_data.get("custom_scripts_list") if isinstance(info_data.get("custom_scripts_list"), list) else None
    preserve_existing = bool(info_data.get("preserve_existing_variants", False))
    target_variant_key = str(info_data.get("target_variant_key") or "").strip()
    videos_json = {}
    if preserve_existing:
        existing_p_path = os.path.join(pdir, "prompts.json")
        if os.path.isfile(existing_p_path):
            try:
                with open(existing_p_path, "r", encoding="utf-8") as f_ep:
                    ep_data = json.load(f_ep)
                if isinstance(ep_data.get("videos"), dict):
                    videos_json.update(ep_data["videos"])
            except Exception:
                pass
    var_counter = 0
    used_engines = set()

    for ck, cval, char_vpc in char_vpc_map:
        voice_key = cval.get("default_voice") or "v03_nv8_tu_nhien_mau003"
        v_obj = voices_dict.get(voice_key, {})
        is_native_omni_v = bool(cval.get("native_omni_voice") or v_obj.get("native_omni_voice"))
        voice_id = "" if is_native_omni_v else (cval.get("voice_id") or v_obj.get("voice_id") or "")
        voice_name = cval.get("voice_name") or v_obj.get("name") or voice_key
        voice_prompt_en = cval.get("voice_prompt_en") or v_obj.get("voice_prompt_en") or (
            "Middle-aged Vietnamese male health and herbal wellness consultant (around 45-48 years old), warm, calm, authoritative and deeply trustworthy mid-low baritone chest voice, clear natural Northern Vietnamese (Hanoi accent) pronunciation, brisk engaging speaking pace (46-50 syllables per 10 seconds)"
        )
        appearance_en = cval.get("appearance_en") or (
            "trustworthy 46-year-old Vietnamese male health consultant, neat side-parted short black hair, warm approachable eyes, clean hands"
        )
        is_female_char = (
            str(cval.get("voice_gender") or v_obj.get("gender") or "").strip().lower() == "female"
            or "female" in appearance_en.lower()
            or "woman" in appearance_en.lower()
        )
        char_id = cval.get("character_id") or ""
        proj_id = cval.get("project_id") or ""

        start_v_idx = max(1, int(info_data.get("start_variant_idx") or 1))
        for v_offset in range(char_vpc):
            var_counter += 1
            v_idx = start_v_idx + v_offset
            vkey = target_variant_key if (target_variant_key and char_vpc == 1 and len(char_vpc_map) == 1) else f"{ck}_v{v_idx}"
            char_v = vkey
            if custom_bgs_list and (var_counter - 1) < len(custom_bgs_list) and isinstance(custom_bgs_list[var_counter - 1], dict):
                bg = custom_bgs_list[var_counter - 1]
            else:
                bg = custom_bg_override or bg_presets[(var_counter - 1) % len(bg_presets)]
            style_label = bg.get("style", "Phòng Tư Vấn Sức Khoẻ")

            target_arch_id = archetype_plan[var_counter - 1]
            if custom_scripts_list and (var_counter - 1) < len(custom_scripts_list) and isinstance(custom_scripts_list[var_counter - 1], dict):
                script_pack = dict(custom_scripts_list[var_counter - 1])
                target_arch_id = str(script_pack.get("archetype_id") or target_arch_id)
            elif custom_script_override and v_idx == 1:
                script_pack = dict(custom_script_override)
                target_arch_id = str(script_pack.get("archetype_id") or target_arch_id)
            elif ai_variants and (var_counter - 1) < len(ai_variants):
                script_pack = ai_variants[var_counter - 1]
            else:
                script_pack = _build_fallback_health_variant(
                    title=pname,
                    desc=desc,
                    price_raw=price_raw,
                    archetype_id=target_arch_id,
                )

            used_engines.add(script_pack.get("script_engine", "deterministic_9domain_v2"))
            uses_cmt_card = bool(script_pack.get("uses_comment_card", False))
            arch_short_tag = script_pack.get("archetype_short_tag") or ("Rep CMT Postfully" if uses_cmt_card else "Hook Trực Tiếp")

            ref_img_prompt = build_health_ref_image_prompt(
                appearance_en=appearance_en,
                outfit_en=bg.get("outfit_en", ""),
                setting_en=bg.get("setting_en", ""),
                prod_type_en=prod_type_en,
                is_female=is_female_char,
            )

            # Nếu khung kịch bản dùng Comment -> sinh ngay PNG Sticker chuẩn Postfully trong thư mục dự án
            cmt_card_meta = {"enabled": False}
            if uses_cmt_card and script_pack.get("comment_text"):
                cmt_png_rel = f"{vkey}_tokcomment_card.png"
                cmt_png_abs = os.path.join(pdir, cmt_png_rel)
                cmt_txt = script_pack["comment_text"]
                eff_cmt_style = cmt_style_cfg if cmt_style_cfg != "none" else "postfully_reply"
                eff_pos_x = "center" if eff_cmt_style == "tiktok_white_clean" else cmt_pos_x_cfg
                rendered_info = {}
                if render_tiktok_comment_card is not None:
                    try:
                        rendered_info = render_tiktok_comment_card(
                            comment_text=cmt_txt,
                            out_png_path=cmt_png_abs,
                            username=script_pack.get("comment_username") or None,
                            style=eff_cmt_style,
                            header_lang=cmt_lang,
                            seed=f"{pid}_{vkey}_{target_arch_id}",
                        )
                    except Exception:
                        rendered_info = {}
                cmt_card_meta = {
                    "enabled": True,
                    "card_file": cmt_png_rel,
                    "username": rendered_info.get("username") or script_pack.get("comment_username") or "",
                    "comment_text": cmt_txt,
                    "spoken_text": sanitize_health_spoken_vn(cmt_txt),
                    "style": eff_cmt_style,
                    "header_lang": cmt_lang,
                    "start_sec": 0.0,
                    "end_sec": float(script_pack.get("comment_end_sec") or 4.9),
                    "pos_x": eff_pos_x,
                    "pos_y": cmt_pos_y,
                    "seed": f"{pid}_{vkey}_{target_arch_id}",
                }
            else:
                # Xoá file card cũ của biến thể này nếu trước đó từng tạo chế độ có CMT để tránh nhầm lẫn
                stale_png = os.path.join(pdir, f"{vkey}_tokcomment_card.png")
                if os.path.isfile(stale_png):
                    try:
                        os.remove(stale_png)
                    except OSError:
                        pass

            raw_scenes = [
                (1, f"{vkey}_s1", f"{vkey}_s1.mp4", script_pack["scene1"]),
                (2, f"{vkey}_s2", f"{vkey}_s2.mp4", script_pack["scene2"]),
                (3, f"{vkey}_s3", f"{vkey}_s3.mp4", script_pack["scene3"]),
                (4, f"{vkey}_s4", f"{vkey}_s4.mp4", script_pack["scene4"]),
            ]

            scenes_list = []
            spec_scenes = []
            for sc_num, sc_id, sc_file, timed_lines in raw_scenes:
                joined_dialogue = " ".join(
                    re.sub(r"^\[[^\]]+\]\s*", "", ln).strip().strip('"')
                    for ln in timed_lines
                )
                phrases = _split_into_karaoke_phrases(joined_dialogue, max_chars=28)
                total_w = sum(w for _, w in phrases)
                v_prompt = build_health_continuous_video_prompt(
                    scene_num=sc_num,
                    timed_lines=timed_lines,
                    voice_prompt_en=voice_prompt_en,
                    prod_type_en=prod_type_en,
                    enable_comment_hook=(uses_cmt_card and sc_num == 1),
                    archetype_id=target_arch_id,
                    is_female=is_female_char,
                )
                scenes_list.append({
                    "id": sc_id,
                    "file": sc_file,
                    "duration_sec": 10,
                    "words": total_w,
                    "expected_text": joined_dialogue,
                    "prompt": v_prompt,
                    "use_first_frame_i2v": use_first_frame_i2v,
                    "include_prod_uuid_in_video": not use_first_frame_i2v,
                })
                spec_scenes.append({
                    "file": sc_file,
                    "words": total_w,
                    "expected_text": joined_dialogue,
                    "phrases": phrases,
                })

            ref_img_name = f"{vkey}-refimg.jpg"
            videos_json[vkey] = {
                "char_v": char_v,
                "character": ck,
                "hook_title": f"{ck.upper()} - [{arch_short_tag}] • {style_label}",
                "script_archetype": target_arch_id,
                "script_archetype_label": script_pack.get("archetype_label", arch_short_tag),
                "script_engine": script_pack.get("script_engine", ""),
                "health_category": script_pack.get("category", "general_wellness"),
                "style": style_label,
                "background_preset_id": bg.get("id", ""),
                "enable_comment_hook": uses_cmt_card,
                "skip_thumbnail": skip_thumbnail,
                "use_first_frame_i2v": use_first_frame_i2v,
                "scene_duration_sec": 10,
                "template_id": cfg.get("id", "suc_khoe_tpcn"),
                "template_code": cfg.get("code", "007"),
                "template_name": cfg.get("folder_name", "Sức khoẻ_TPCN"),
                "character_id": char_id,
                "project_id": proj_id,
                "voice_id": voice_id,
                "voice_name": voice_name,
                "ref_image": ref_img_name,
                "ref_image_prompt": ref_img_prompt,
                "primary_product_refs": eff_primary,
                "slide_overlay_files": eff_slides,
                "comment_card": cmt_card_meta,
                "scenes": scenes_list,
            }

            var_disclaimer = pick_health_disclaimer(cfg, info_data, seed_key=f"{pid}_{vkey}_{target_arch_id}")
            spec_obj = {
                "character": ck,
                "char_v": char_v,
                "script_archetype": target_arch_id,
                "scene_duration_sec": 10,
                "skip_thumbnail": skip_thumbnail,
                "postprocess_speech_continuity": postproc_cont,
                "max_internal_pause_sec": max_pause_sec,
                "speech_tempo": speech_tempo,
                "overlay_layout": overlay_layout,
                "overlay_box_size": overlay_box_size,
                "health_disclaimer_text": var_disclaimer,
                "comment_card": cmt_card_meta,
                "scenes": spec_scenes,
                "overlays": [os.path.join("product_images", f) for f in eff_slides],
                "output": f"{pid}_{char_v}.mp4",
            }
            _atomic_write_json(os.path.join(pdir, f"spec_{vkey}.json"), spec_obj)

    any_cmt_used = any(bool(v.get("enable_comment_hook")) for v in videos_json.values())
    prompts_obj = {
        "product_id": pid,
        "product_name": pname,
        "clean_spoken_name": _extract_clean_spoken_product_name(pname),
        "script_source": "+".join(sorted(used_engines)) if used_engines else "health_multi_archetype_v2",
        "script_mode": resolved_mode_id,
        "archetype_plan": archetype_plan,
        "template_code": cfg.get("code", "007"),
        "template_id": cfg.get("id", "suc_khoe_tpcn"),
        "template_name": cfg.get("folder_name", "Sức khoẻ_TPCN"),
        "scene_duration_sec": 10,
        "skip_thumbnail": skip_thumbnail,
        "use_first_frame_i2v": use_first_frame_i2v,
        "enable_comment_hook": any_cmt_used,
        "comment_card_style": cmt_style_cfg,
        "comment_header_lang": cmt_lang,
        "postprocess_speech_continuity": postproc_cont,
        "videos_per_character": default_vpc,
        "primary_product_refs": eff_primary,
        "slide_overlay_files": eff_slides,
        "videos": videos_json,
    }
    _atomic_write_json(os.path.join(pdir, "prompts.json"), prompts_obj)
    return prompts_obj
