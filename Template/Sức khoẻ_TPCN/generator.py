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
    (r"\blàm\s+con\s+chó\b", "xin chịu trách nhiệm"),
    (r"\bvả\s+vào\s+mặt\b", "phản hồi thẳng cho em"),
    (r"\băn\s+cứt\b", "chịu phạt ngay"),
    (r"\bcứt\b", "phân"),
    (r"\bthuốc\s+tiên\b", "dòng thảo mộc quý"),
    (r"\bthuốc\s+chữa\b", "sản phẩm hỗ trợ"),
    (r"\bchữa\s+khỏi\b", "hỗ trợ cải thiện"),
    (r"\bchữa\s+bệnh\b", "hỗ trợ sức khoẻ"),
    (r"\bđặc\s+trị\b", "hỗ trợ chuyên sâu"),
    (r"\btrị\s+dứt\s+điểm\b", "hỗ trợ cải thiện rõ rệt"),
    (r"\bdứt\s+điểm\b", "cải thiện tốt"),
    (r"\bkhỏi\s+hẳn\s*100%\b", "cải thiện rõ"),
    (r"\bcam\s+kết\s*100%\b", "yên tâm sử dụng"),
    (r"\b100%\b", "trọn vẹn"),
    (r"\bsố\s*1\s*việt\s*nam\b", "rất được tin dùng"),
    (r"\btốt\s+nhất\s+thế\s+giới\b", "rất đáng tin cậy"),
)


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


def sanitize_health_spoken_vn(text: str) -> str:
    s = html.unescape(str(text or ""))
    s = re.sub(r"[\u2600-\u27bf\ufe0f\u200d📌🔥💥✅🎁🚚✨⭐⚠️❤️👉👇💊🌿😊😂😭🙏👍💯]+", " ", s)
    for pat, repl in HEALTH_POLICY_REPL:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)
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
    Trả về `(spoken_promo_price, spoken_anchor_high_price)` ngắn gọn tự nhiên (3-4 âm tiết/cụm).
    """
    s = str(price_raw or "").strip()
    digits = re.sub(r"[^\d]", "", s)
    val = int(digits) if digits else 0
    if 0 < val < 1000:
        val *= 1000
    if val <= 0:
        return ("giá trợ giá hời", "giá ngoài khá cao")
    if val < 95_000:
        return (f"chỉ vài chục nghìn", "ngoài tiệm hơn trăm")
    if val <= 145_000:
        return ("chỉ hơn trăm nghìn", "ngoài quầy ba trăm")
    if val <= 199_000:
        return ("chưa tới hai trăm", "ngoài tiệm ba trăm")
    if val <= 299_000:
        return ("chỉ hơn hai trăm", "giá gốc bốn trăm")
    if val <= 450_000:
        return ("chỉ hơn ba trăm", "giá gốc sáu trăm")
    return ("giá ưu đãi sâu", "giá ngoài cao hơn")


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

    # 1. GAN / THANH LỌC / GIẢI ĐỘC (VD: DrVitality Liver Health 1738158146037843775)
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
            "challenge_l1": "Em đố bác nào hay thức khuya tiếp khách bia rượu thường xuyên",
            "challenge_l2": "mà sáng dậy vẫn uể oải đắng miệng khi chăm đều lọ này đấy,",
            "challenge_l3": "em tư vấn lâu năm dám khẳng định tự tin với các bác vậy luôn,",
            "reverse_cmt": "Mới uống nửa lọ mà chồng chị ăn ngon ngủ kỹ quá, tối chẳng thức khuya nữa em 😂",
            "reverse_l2": "Dạ cơ thể được thanh lọc nhẹ nhõm nên anh ngủ sâu đó chị,",
            "reverse_l3": "chứ trước nhiều bác cứ chủ quan để lá gan quá tải kéo dài,",
            "confession_cmt": "Anh bia rượu tiếp khách 5 năm nay, người cứ nóng bức nổi mẩn ngứa lưng quá em ạ.",
            "confession_l2": "Dạ rất nhiều anh trung niên bận rộn đang gặp đúng tình trạng này,",
            "confession_l3": "người bức bối mệt lừ chính là lúc lá gan lên tiếng cầu cứu,",
            "skeptic_cmt": "Anh uống đủ loại trà mát gan rồi người vẫn nóng hầm hập, lọ này ổn thật không em?",
            "skeptic_l2": "Dạ anh trải nghiệm đúng một lọ này sẽ thấy khác hẳn trà thường,",
            "skeptic_l3": "vì nước mát bên ngoài chỉ dịu tạm chứ chưa chăm sâu bên trong,",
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
            "sale_l2": f"ngàn khách khen năm sao, {anchor_price} nay kênh trợ giá {promo_price},",
            "sale_l3": "ưu đãi có hạn ở giỏ hàng góc trái, các bác bấm săn ngay nhé.",
        }

    # 2. MẤT NGỦ / TRÀ TÂM SEN / AN THẦN (Mẫu Video 08)
    if any(k in txt for k in ("mất ngủ", "tâm sen", "lạc tiên", "ngủ ngon", "an thần", "khó ngủ")):
        brand = _extract_clean_spoken_product_name(title, "trà thảo mộc tâm sen")
        return {
            "category": "sleep_herbal",
            "prod_spoken": brand,
            "challenge_l1": "Em đố cô bác nào cứ đặt lưng xuống giường là trằn trọc tới sáng",
            "challenge_l2": "mà uống đều tách trà ấm này buổi tối vẫn còn thao thức đấy,",
            "challenge_l3": "cơn buồn ngủ tự nhiên kéo đến êm ru lúc nào không hay luôn,",
            "reverse_cmt": "12 tiếng rồi chồng chị vẫn ngủ say chưa thèm dậy, trà nhạy thế hả em 😊",
            "reverse_l2": "Dạ lâu ngày anh mới có giấc ngủ sâu trọn vẹn bù sức đó chị,",
            "reverse_l3": "chứ cô bác nào mất ngủ kinh niên mới hiểu đêm dài khổ cỡ nào,",
            "confession_cmt": "Cô mất ngủ 4 năm nay, mắt nhắm mà đầu cứ nghĩ đến 3 giờ sáng cháu ơi.",
            "confession_l2": "Dạ thương cô quá, lớn tuổi thần kinh căng thẳng rất dễ gặp cảnh này,",
            "confession_l3": "càng nhắm mắt ép ngủ tim càng đập nhanh, sáng dậy đầu nặng trĩu,",
            "skeptic_cmt": "Chú uống bao loại lá sắc rồi đêm vẫn thức trắng, hộp này êm giấc thật không?",
            "skeptic_l2": "Dạ chú pha đúng một gói ấm trước khi đi ngủ bốn mươi phút,",
            "skeptic_l3": "thảo mộc phối chuẩn tỉ lệ nên thơm thanh chứ không gắt như tự đun,",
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
            "sale_l2": f"khách mua lại khen năm sao, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "cô bác bấm ngay vào giỏ hàng góc trái để lấy suất ưu đãi nhé.",
        }

    # 3. ĐẠI TRÀNG / TIÊU HOÁ / DẠ DÀY / LỢI KHUẨN (Mẫu Video 03)
    if any(k in txt for k in ("đại tràng", "tiêu hóa", "tiêu hoá", "lợi khuẩn", "men vi sinh", "bào tử", "dạ dày", "anvida")):
        brand = _extract_clean_spoken_product_name(title, "viên hỗ trợ đại tràng")
        return {
            "category": "digestion_colon",
            "prod_spoken": brand,
            "challenge_l1": "Em đố bác nào bụng yếu, cứ ăn đồ lạ hay uống cốc bia lạnh",
            "challenge_l2": "là ôm bụng chạy vội mà chăm đều liệu trình này không êm đấy,",
            "challenge_l3": "bụng dạ nhẹ tênh, đi ăn cỗ tiệc tùng thoải mái hơn hẳn luôn,",
            "reverse_cmt": "Uống chưa hết 1 hộp mà bụng êm ru nhẹ nhõm, sao không làm hộp to luôn em? 😊",
            "reverse_l2": "Dạ hãng đóng hộp chuẩn vậy để bảo quản hoạt chất tốt nhất anh ơi,",
            "reverse_l3": "chứ ai đại tràng nhạy cảm lâu năm đều ám ảnh cảnh ăn gì cũng sợ,",
            "confession_cmt": "Anh cứ ăn sáng phở bò hay đồ dầu mỡ là bụng sôi ùng ục khổ quá em.",
            "confession_l2": "Dạ nỗi khổ khó nói này làm nhiều anh chị mất tự tin khi đi làm,",
            "confession_l3": "nguyên nhân là niêm mạc đại tràng và hệ vi sinh đang suy yếu,",
            "skeptic_cmt": "Chị kiêng khem 6 năm mà bụng vẫn chướng hơi lắt nhắt, hộp này ổn không em?",
            "skeptic_l2": "Dạ chị kiểm chứng ngay hộp đầu tiên cùng chế độ ăn ấm sạch nhé,",
            "skeptic_l3": "đường ruột được bù đúng dưỡng chất thì bụng mới hết sôi chướng tức,",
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
            "sale_l2": f"ngàn đánh giá năm sao khen ngợi, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "các bác bấm vào giỏ hàng góc trái đặt ngay kẻo lỡ ưu đãi nhé.",
        }

    # 4. MŨI HỌNG / NGẠT MŨI / HÔ HẤP TRẺ EM & NGƯỜI LỚN (Mẫu Video 01, 04, 05)
    if any(k in txt for k in ("ngạt mũi", "sổ mũi", "viêm mũi", "xoang", "kem bôi mũi", "xịt mũi", "mũi họng", "khò khè")):
        brand = _extract_clean_spoken_product_name(title, "sáp thảo mộc mũi")
        return {
            "category": "nasal_respiratory",
            "prod_spoken": brand,
            "challenge_l1": "Em đố các mẹ có bé hay khụt khịt ngạt mũi khi nằm điều hoà",
            "challenge_l2": "mà thoa nhẹ lớp thảo mộc dịu êm này buổi tối không thoáng đấy,",
            "challenge_l3": "mũi êm thoáng dễ chịu nên cả nhà ngủ ngon giấc tới sáng luôn,",
            "reverse_cmt": "Dùng lọ này trộm vía con ngủ thẳng tới sáng, mẹ nhàn tênh chẳng thức canh nữa 😊",
            "reverse_l2": "Dạ nghe chị báo tin mà em mừng lây, mũi thoáng là bé ngủ ngoan,",
            "reverse_l3": "chứ mỗi đợt giao mùa bật điều hoà nhìn mũi khô rát thương lắm,",
            "confession_cmt": "Trở trời là mũi anh nghẹt cứng, đêm toàn thở bằng miệng khô rát họng quá em.",
            "confession_l2": "Dạ nghẹt mũi về đêm làm đứt giấc ngủ khiến sáng dậy mệt rã rời,",
            "confession_l3": "nhất là nằm phòng máy lạnh khô hanh niêm mạc mũi càng dễ kích ứng,",
            "skeptic_cmt": "Nhà chị đổi 4 loại xịt mũi rồi đêm vẫn khô nghẹt, lọ này dịu thật không?",
            "skeptic_l2": "Dạ khác hẳn kiểu xịt mạnh gây buốt, dòng này dưỡng ẩm mềm mại,",
            "skeptic_l3": "nên thoa buổi tối cực kỳ êm ái, không hề cay xót chút nào,",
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
            "sale_l2": f"các mẹ bỉm khen năm sao kín giỏ, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "các bác bấm vào giỏ hàng góc trái săn ngay lúc đang ưu đãi nhé.",
        }

    # 5. RĂNG MIỆNG / KEM ĐÁNH RĂNG / HÔI MIỆNG / Ố VÀNG (Mẫu Video 06, 07)
    if any(k in txt for k in ("đánh răng", "trắng răng", "răng miệng", "ố vàng", "mảng bám", "hôi miệng", "nướu", "lợi")):
        brand = _extract_clean_spoken_product_name(title, "kem đánh răng thảo mộc")
        return {
            "category": "oral_dental",
            "prod_spoken": brand,
            "challenge_l1": "Em đố anh nào hay uống trà đặc cà phê làm răng xỉn màu ố vàng",
            "challenge_l2": "mà chải đều dòng thảo mộc này hai tuần không mê hơi thở thơm đấy,",
            "challenge_l3": "khoang miệng sạch bong nhẹ bẫng, đứng gần nói chuyện tự tin hẳn luôn,",
            "reverse_cmt": "Đánh chưa hết 1 hộp ai cũng tưởng mới làm răng sứ, dùng tiếp hàng ngày được ko em? 😊",
            "reverse_l2": "Dạ đây là kem thảo mộc tự nhiên nên chị cứ chải đều sáng tối nhé,",
            "reverse_l3": "vì hàng ngày mình ăn đồ đậm màu hay uống cà phê rất dễ bám cặn,",
            "confession_cmt": "Anh hút thuốc cà phê gần 10 năm, răng ố vàng lại có mùi nên ngại cười lắm em.",
            "confession_l2": "Dạ rất nhiều anh làm văn phòng kinh doanh gặp đúng nỗi khổ này,",
            "confession_l3": "mảng bám trà thuốc tích tụ lâu ngày kem thường khó mà làm sạch kỹ,",
            "skeptic_cmt": "Đổi bao nhiêu tuýp ngoài siêu thị sáng dậy miệng vẫn hôi, hộp này sạch thật không em?",
            "skeptic_l2": "Dạ anh chải thử ngay tối nay sáng mai dậy thấy khoang miệng khác liền,",
            "skeptic_l3": "bọt mịn len sâu từng kẽ răng làm sạch cặn bám mà không ê buốt,",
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
            "sale_l2": f"khách khen năm sao tới tấp, {anchor_price} hôm nay trợ giá {promo_price},",
            "sale_l3": "anh chị bấm ngay giỏ hàng góc trái chốt liền kẻo hết suất ưu đãi nhé.",
        }

    # 6. NỘI TIẾT TỐ NỮ / NÁM SẠM / SẮC XUÂN / TRÀ MÂM XÔI (Mẫu Video 09)
    if any(k in txt for k in ("nội tiết", "nám", "tàn nhang", "bốc hỏa", "bốc hoả", "mâm xôi", "sắc xuân", "collagen", "phụ nữ")):
        brand = _extract_clean_spoken_product_name(title, "trà thảo mộc nữ")
        return {
            "category": "hormone_melasma",
            "prod_spoken": brand,
            "challenge_l1": "Em đố chị nào ngoài ba mươi da bắt đầu sạm khô hay cáu gắt",
            "challenge_l2": "mà chăm dưỡng từ trong bằng liệu trình này không thấy người dịu lại đấy,",
            "challenge_l3": "phụ nữ khoẻ đẹp từ gốc nội tiết nhìn thần sắc tươi tắn khác hẳn,",
            "reverse_cmt": "Mới hết hộp đầu mà ngủ ngon da hồng hào, mấy chị cùng phòng cứ hỏi đi spa nào 😊",
            "reverse_l2": "Dạ bên trong đủ dưỡng chất thì sắc diện tự khắc rạng rỡ đó chị,",
            "reverse_l3": "chứ phụ nữ sau sinh ngoài ba mươi rất hay quên chăm sóc bản thân,",
            "confession_cmt": "Sau sinh bé thứ hai da chị sạm nám hai gò má, đêm lại hay bốc hoả tủi thân lắm.",
            "confession_l2": "Dạ em rất thấu hiểu, chị em nào qua tuổi ba mươi cũng dễ chạnh lòng,",
            "confession_l3": "nội tiết suy giảm không chỉ làm da khô sạm mà người cũng bức bối,",
            "skeptic_cmt": "Chị thoa đủ kem đắt tiền mà vết sạm má vẫn còn, uống dòng này ổn không em?",
            "skeptic_l2": "Dạ thoa ngoài mà gốc bên trong thiếu hụt thì da vẫn sạm lại nhanh,",
            "skeptic_l3": "phải kết hợp bồi bổ từ bên trong thì nền da mới khoẻ đều màu,",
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
            "sale_l2": f"ngàn chị em phản hồi năm sao, {anchor_price} nay trợ giá {promo_price},",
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
                "Em đố chị nào có vết sẹo thâm sẹo lồi ngại không dám mặc váy ngắn"
                if is_scar
                else "Em đố bác nào đội mũ bảo hiểm bí bách làm da ngứa ngáy bong tróc"
            ),
            "challenge_l2": "mà kiên trì thoa lớp gel thảo dược mỏng nhẹ này không ưng ý đấy,",
            "challenge_l3": "thấm nhanh khô ráo êm ru, chăm đều bề mặt da mịn sáng rõ rệt,",
            "reverse_cmt": (
                "Thoa tuýp này mấy tuần vết sẹo chân mờ mịn hẳn, hè tự tin diện váy rồi em 😊"
                if is_scar
                else "Thoa tuýp này êm thật em ạ, hết cảnh ngồi họp phải lén gãi vì ngứa rát rồi 😂"
            ),
            "reverse_l2": "Dạ kiên trì thoa mỏng nhẹ mỗi ngày là bề mặt da phục hồi đẹp lắm,",
            "reverse_l3": "chứ để vết thâm sần hay ngứa rát kéo dài vừa xấu vừa bứt rứt,",
            "confession_cmt": (
                "Chị bị sẹo bỏng bô ở chân mấy năm thâm sậm, toàn phải mặc quần dài che kín."
                if is_scar
                else "Anh đội mũ bảo hiểm suốt ngày da đầu đóng vảy ngứa rụng trắng vai ngại quá."
            ),
            "confession_l2": "Dạ ai gặp tình trạng trên da thế này cũng cực kỳ tự ti ngại ngùng,",
            "confession_l3": "nhất là trời nóng đổ mồ hôi nhiều thì vùng da tổn thương càng bí,",
            "skeptic_cmt": (
                "Vết sẹo lâu năm cứng đầu mà làm mềm mờ được chị thưởng lớn cho shop luôn!"
                if is_scar
                else "Anh đổi đủ dầu gội kem bôi rồi ngưng vài hôm lại ngứa, tuýp này êm không em?"
            ),
            "skeptic_l2": "Dạ không cần thưởng lớn đâu ạ, chỉ cần thoa đúng hướng dẫn một tuýp,",
            "skeptic_l3": "anh chị mở giỏ đọc hàng loạt đánh giá kèm ảnh thật khách khen nhé,",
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
            "sale_l2": f"review năm sao kín giỏ hàng, {anchor_price} hôm nay trợ giá {promo_price},",
            "sale_l3": "anh chị bấm ngay giỏ hàng góc trái đặt sớm nhận suất ưu đãi nhé.",
        }

    # 8. XƯƠNG KHỚP / ĐAU MỎI VAI GÁY / TÊ BÌ CHÂN TAY
    if any(k in txt for k in ("xương khớp", "khớp", "glucosamine", "canxi", "vai gáy", "tê bì", "đau lưng", "mỏi gối")):
        brand = _extract_clean_spoken_product_name(title, "viên dưỡng xương khớp")
        return {
            "category": "joint_bone",
            "prod_spoken": brand,
            "challenge_l1": "Em đố cô bác nào cứ trái gió trở trời lại mỏi gối tê bì tay chân",
            "challenge_l2": "mà bồi bổ đều dòng dưỡng khớp này không thấy bước đi nhẹ nhàng đấy,",
            "challenge_l3": "chăm sụn khớp đúng cách từ trong vận động linh hoạt êm ái hơn hẳn,",
            "reverse_cmt": "Mẹ chị uống hợp quá, sáng nào bà cũng dậy đi bộ công viên khoẻ hơn thanh niên 😊",
            "reverse_l2": "Dạ nhìn ông bà đi lại dẻo dai phấn chấn là mừng nhất đó chị ơi,",
            "reverse_l3": "chứ qua tuổi bốn mươi dịch khớp khô dần nên leo cầu thang rất ngại,",
            "confession_cmt": "Bố anh ngoài 60 trở trời lạnh là hai đầu gối kêu lục cục nhức mỏi cả đêm.",
            "confession_l2": "Dạ lớn tuổi sụn khớp hao mòn tự nhiên nên gặp mưa lạnh là thấm ngay,",
            "confession_l3": "đứng lên ngồi xuống khó khăn làm các cụ ngại đi lại, ngủ chẳng yên,",
            "skeptic_cmt": "Cô ngồi văn phòng mỏi cứng vai gáy tê tay mấy năm, uống loại này đỡ khô khớp ko?",
            "skeptic_l2": "Dạ cô kết hợp vận động nhẹ và bổ sung đều dưỡng chất nuôi sụn khớp,",
            "skeptic_l3": "ổ khớp được bôi trơn từ trong sẽ đỡ hẳn cảnh khô cứng mỏi nhức,",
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
            "sale_l2": f"con cháu mua biếu khen năm sao, {anchor_price} nay trợ giá {promo_price},",
            "sale_l3": "anh chị bấm vào giỏ hàng góc trái đặt ngay dịp kênh ưu đãi nhé.",
        }

    # 9. BỒI BỔ TỔNG QUÁT / VITAMIN / OMEGA / HỒNG SÂM / ĐÔNG TRÙNG
    return {
        "category": "general_wellness",
        "prod_spoken": short_name,
        "challenge_l1": "Em đố bác nào làm việc căng thẳng hay hụt hơi uể oải buổi chiều",
        "challenge_l2": f"mà bồi bổ đều {short_name} này hàng ngày không thấy khoẻ khoắn đấy,",
        "challenge_l3": "chăm nền tảng thể lực từ sớm tinh thần minh mẫn dẻo dai khác hẳn,",
        "reverse_cmt": "Biếu bố mẹ hộp này mà giờ hai cụ đi tập thể dục đều hơn cả thanh niên em ạ 😊",
        "reverse_l2": "Dạ cơ thể bù đủ vi chất thiết yếu nên ăn ngon ngủ sâu đó anh,",
        "reverse_l3": "chứ nhịp sống bận rộn nhiều bác ăn vội thiếu chất mà không hay biết,",
        "confession_cmt": "Dạo này anh làm việc đầu óc quay cuồng, mới đầu chiều đã ngáp mệt rã rời em ơi.",
        "confession_l2": "Dạ ngoài ba mươi sức bền giảm xuống mà áp lực công việc lại tăng,",
        "confession_l3": "cứ uống cà phê gồng sức qua ngày thì cơ thể càng suy nhược nhanh,",
        "skeptic_cmt": "Chị ngại mấy loại bổ sung mùi nồng khó uống lắm, dòng này dễ dùng không em?",
        "skeptic_l2": "Dạ dòng này bào chế hiện đại nên rất dễ dùng không hề hắc nồng,",
        "skeptic_l3": "chị mở giỏ hàng xem hàng trăm đánh giá năm sao khách dùng đều nhé,",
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
        "sale_l2": f"đánh giá năm sao uy tín, {anchor_price} hôm nay trợ giá {promo_price},",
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
    if total_syl < 34 or total_syl > 54:
        return None

    if uses_cmt:
        slots = ["[0.0-4.9s]", "[4.9-7.5s]", "[7.5-10.0s]"]
    else:
        slots = ["[0.0-3.4s]", "[3.4-6.8s]", "[6.8-10.0s]"]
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
        f"   - `scene4` (BÁN HÀNG & CHỐT ĐƠN): Cách dùng ngắn gọn + nhắc phản hồi 5 sao thực tế + neo giá ({anchor_price} nay kênh trợ giá {promo_price}) + mời bấm giỏ hàng góc trái màn hình.\n"
        "2. NGÂN SÁCH ÂM TIẾT NGHIÊM NGẶT: Mỗi cảnh (`scene1`..`scene4`) gồm ĐÚNG 3 dòng, tổng cộng **39–47 âm tiết phát âm tiếng Việt/cảnh** (tuyệt đối không dưới 35 và không vượt 52 âm tiết). Viết số thành chữ tiếng Việt tự nhiên khi cần đọc chuẩn.\n"
        "3. NỐI MẠCH XUYÊN SUỐT: Cuối `scene1`, `scene2`, `scene3` kết bằng dấu phẩy `,` (câu mở tiếp diễn); chỉ dòng cuối `scene4` kết bằng dấu chấm `.`.\n"
        "4. TUÂN THỦ POLICY SỨC KHOẺ & VĂN MINH: CẤM từ thô tục ('làm con chó', 'vả vào mặt', 'ăn cứt'), CẤM 'chữa khỏi/đặc trị/dứt điểm/100%/thuốc chữa bệnh/TikTok/Shopee'."
    )

    user_prompt = (
        f"Tên sản phẩm: {pname}\n"
        f"Mức giá tham khảo: {price_raw} ({promo_price}, giá ngoài {anchor_price})\n"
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
    role_en = (
        "Vietnamese female pharmacist and health wellness consultant"
        if is_female
        else "middle-aged Vietnamese male health consultant"
    )
    pron_sub = "She" if is_female else "He"
    pron_pos = "her" if is_female else "his"
    skin_adj = "natural feminine skin texture" if is_female else "natural masculine skin texture"
    return (
        "Hyper-photorealistic vertical 9:16 medium close-up health consultation portrait (framed from top of head with natural headroom "
        "down to waist seated behind a consultation desk, front-facing eye-level camera at 1.15 meters distance): "
        f"the exact same {role_en} from the character reference ({appearance_en}, "
        f"preserving 100% of {pron_pos} identical facial features, hairline, warm approachable eyes, and {skin_adj} with visible pores), "
        f"{outfit_en}, {setting_en}. "
        f"{pron_sub} looks directly into the camera lens with a warm, calm, trustworthy reassuring smile, holding the exact {prod_type_en} "
        f"from the product reference image naturally in {pron_pos} right hand at lower-chest level above the consultation desk while {pron_pos} left hand "
        "rests/gestures gently in a calm advisor posture. "
        f"Keep the product 100% identical to the product reference image at realistic true-to-life hand-held scale relative to {pron_pos} hand "
        "(NOT oversized, preserve exact bottle/box/tube/jar shape, cap, label colors, and typography; do not redesign or alter the product in any way). "
        "Shot on Sony A7R V 50mm f/1.4 GM lens at f/2.8, soft clean natural indoor consultation lighting, 2K (1536x2752) resolution, zero AI plastic skin."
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
    actor_en = "female pharmacist consultant" if is_female else "male health consultant"
    sub_p = "she" if is_female else "he"
    pos_p = "her" if is_female else "his"

    if scene_num == 1:
        if enable_comment_hook and archetype_id == "reverse_complaint_cmt":
            action_en = (
                f"Starting directly from the neutral consultation pose in the reference image, from [0.0-4.9s] the {actor_en} glances "
                f"toward the front-left comment overlay with an amused, warm, charming smile as {sub_p} reads a happy customer's playful comment aloud "
                f"while holding the exact {prod_type_en} steady at lower-chest level. At [4.9s], {sub_p} looks straight into the camera lens with a "
                f"friendly reassuring nod and explains warmly with natural left-hand gestures until [10.0s], ending smoothly in the neutral upright "
                f"presenting posture looking directly at the camera."
            )
        elif enable_comment_hook and archetype_id == "skeptic_deal_cmt":
            action_en = (
                f"Starting directly from the neutral consultation pose in the reference image, from [0.0-4.9s] the {actor_en} reads "
                f"the skeptical customer's comment attentively with a calm, confident half-smile while holding the exact {prod_type_en} steady in {pos_p} "
                f"right hand. At [4.9s], {sub_p} looks straight into the camera lens with composed authority and gestures reassuringly with {pos_p} left palm "
                f"to make a trustworthy promise until [10.0s], settling smoothly back into the neutral presenting posture."
            )
        elif enable_comment_hook:
            action_en = (
                f"Starting directly from the neutral consultation pose in the reference image, from [0.0-4.9s] the {actor_en} looks "
                f"attentively toward the front-left comment card with a deeply empathetic, thoughtful expression as {sub_p} reads the customer's question "
                f"aloud while holding the exact {prod_type_en} steady at lower-chest level. At [4.9s], {sub_p} looks straight into the camera lens with "
                f"a warm, reassuring nod and explains empathetically until [10.0s], ending smoothly in the neutral upright presenting posture."
            )
        elif archetype_id == "challenge_dare":
            action_en = (
                f"Starting directly from the reference image pose, the {actor_en} looks straight into the camera lens with strong, "
                f"high-conviction confidence and a warm engaging expression, raising {pos_p} left index finger slightly in a friendly confident challenge "
                f"while holding the exact {prod_type_en} steady at lower-chest level in {pos_p} right hand, then nodding reassuringly and returning "
                f"smoothly to the neutral upright presenting posture at [10.0s]."
            )
        elif archetype_id == "mistake_warning":
            action_en = (
                f"Starting directly from the reference image pose, the {actor_en} looks directly into the camera with an earnest, "
                f"caring cautionary expression, giving a gentle stop-gesture and slight head-shake with {pos_p} left hand to warn viewers against a "
                f"common daily mistake while holding the exact {prod_type_en} steady in {pos_p} right hand, returning smoothly to the neutral upright "
                f"presenting posture at [10.0s]."
            )
        else:  # symptom_checklist or general direct hook
            action_en = (
                f"Starting directly from the reference image pose, the {actor_en} looks straight into the camera lens with an attentive, "
                f"empathetic pharmacist-advisor expression, calmly counting 1-2-3 key warning symptoms on {pos_p} left fingers while holding the exact "
                f"{prod_type_en} steady at lower-chest level in {pos_p} right hand, settling smoothly into the neutral upright presenting posture at [10.0s]."
            )
    elif scene_num == 2:
        action_en = (
            f"Seamless continuation from the previous shot's neutral presenting posture: the {actor_en} looks directly into the camera "
            f"with empathetic conviction that transitions into a confident, trustworthy smile as {sub_p} raises the exact {prod_type_en} slightly closer "
            f"to chest level and points gently toward its front label with {pos_p} left index finger to present the genuine solution, settling smoothly "
            f"back into the neutral presenting posture at [10.0s]."
        )
    elif scene_num == 3:
        action_en = (
            f"Seamless continuation from the previous shot's neutral presenting posture: the {actor_en} maintains warm eye contact with "
            f"the camera above the desk, holding the exact {prod_type_en} steady in {pos_p} right hand while calmly counting key herbal ingredients and "
            f"explaining their gentle safety with open, trustworthy left-hand gestures, returning smoothly to the neutral upright pose at [10.0s]."
        )
    else:
        action_en = (
            f"Seamless continuation from the previous shot's neutral presenting posture: the {actor_en} smiles warmly at the camera, "
            f"gesturing naturally with {pos_p} left hand to explain simple daily usage and positive customer reviews while holding the exact {prod_type_en} "
            f"clearly in {pos_p} right hand, then pointing politely downward toward the bottom-left shopping cart corner before holding a warm reassuring smile at [10.0s]."
        )

    voice_block = "\n".join(timed_lines)
    continuity_prosody = (
        "End the final clause with a natural mid-discourse continuation tone (not an abrupt full stop) so it flows directly into the next clip."
        if scene_num < 4
        else "Finish the closing call-to-action warmly and clearly by 9.8s, then stay silent."
    )

    return (
        "A hyper-photorealistic 10-second vertical 9:16 continuous talking-head consultation video starting directly from the provided 2K reference image, "
        f"one steady front-facing eye-level medium shot on tripod. Preserve 100% of the {actor_en}'s exact facial identity, natural skin pores, "
        f"hairline, outfit, clean hands, the exact product in {pos_p} hand, the consultation desk, and the background shelves from the reference image — "
        f"do not alter, smooth, or re-synthesize {pos_p} face, and do not redesign, resize, or alter the product's bottle/box/tube shape, cap, color, or label.\n\n"
        f"ACTION: {action_en}\n\n"
        f"VOICE ({voice_prompt_en}) — Speak immediately at 0.0s in one smooth, persuasive, continuous Northern Vietnamese health consultation monologue "
        f"with natural Vietnamese lip-sync. Read each timed segment at an even, engaging pace — strictly read every word once with zero stuttering, "
        f"zero word repetition, and zero looping. {continuity_prosody}\n"
        f"{voice_block}\n\n"
        "No background music, no on-screen text, no subtitles, no watermark.\n"
        "Negative: AI plastic skin, waxy face, altered face, tattoos on hands, warped fingers, changed product, altered label, oversized bottle, "
        "repeating voice, stuttering words, looping dialogue, second voice pass, long dead silence, background music"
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
    postproc_cont = bool(cfg.get("postprocess_speech_continuity", True))
    max_pause_sec = float(cfg.get("max_internal_pause_sec", 0.35))
    overlay_layout = str(cfg.get("overlay_layout") or "top_left_compact")
    overlay_box_size = int(cfg.get("overlay_box_size") or 320)
    cmt_style_cfg = str(info_data.get("comment_card_style") or cfg.get("comment_card_style") or "postfully_reply")
    cmt_lang = str(info_data.get("comment_header_lang") or cfg.get("comment_header_lang") or "vi")
    cmt_pos_x_cfg = str(info_data.get("comment_pos_x") or cfg.get("comment_pos_x") or "48")
    cmt_pos_y = int(info_data.get("comment_pos_y") or cfg.get("comment_pos_y") or 840)
    use_ai_llm = bool(info_data.get("use_ai_script", cfg.get("use_ai_script", True)))

    disclaimer_txt = (
        str(cfg.get("health_disclaimer_text") or "").strip()
        if cfg.get("enable_health_disclaimer", True)
        else ""
    )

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
    custom_script_override = info_data.get("custom_script_pack") if isinstance(info_data.get("custom_script_pack"), dict) else None
    videos_json = {}
    var_counter = 0
    used_engines = set()

    for ck, cval, char_vpc in char_vpc_map:
        voice_key = cval.get("default_voice") or "v11_nam_bac_trung_nien_suc_khoe"
        v_obj = voices_dict.get(voice_key, {})
        voice_id = cval.get("voice_id") or v_obj.get("voice_id") or ""
        voice_name = cval.get("voice_name") or v_obj.get("name") or voice_key
        voice_prompt_en = cval.get("voice_prompt_en") or v_obj.get("voice_prompt_en") or (
            "Middle-aged Northern Vietnamese male health consultant, warm calm trustworthy baritone voice, steady pace"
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

        for v_idx in range(1, char_vpc + 1):
            var_counter += 1
            vkey = f"{ck}_v{v_idx}"
            char_v = f"{ck}_v{v_idx}"
            bg = custom_bg_override or bg_presets[(var_counter - 1) % len(bg_presets)]
            style_label = bg.get("style", "Phòng Tư Vấn Sức Khoẻ")

            target_arch_id = archetype_plan[var_counter - 1]
            if custom_script_override and v_idx == 1:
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
                    "include_prod_uuid_in_video": True,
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

            spec_obj = {
                "character": ck,
                "char_v": char_v,
                "script_archetype": target_arch_id,
                "scene_duration_sec": 10,
                "skip_thumbnail": skip_thumbnail,
                "postprocess_speech_continuity": postproc_cont,
                "max_internal_pause_sec": max_pause_sec,
                "overlay_layout": overlay_layout,
                "overlay_box_size": overlay_box_size,
                "health_disclaimer_text": disclaimer_txt,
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
