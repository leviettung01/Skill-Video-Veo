# -*- coding: utf-8 -*-
"""
Generator cho Template "Nhà Xưởng" (Template/Nhà Xưởng/generator.py)
Tự động phân tích thông tin sản phẩm (info.json + ảnh trong product_images/)
và sinh ra prompts.json + spec_v*.json chuẩn Hyper-Photorealistic 2K Ref Image & 1080p Video.
"""
import os
import re
import sys
import glob
import json
import math
import html
import socket
import urllib.request
from PIL import Image

TEMPLATE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(TEMPLATE_DIR, "template_config.json")
WS_ROOT = os.path.abspath(os.path.join(TEMPLATE_DIR, "..", ".."))
SCRIPTS_DIR = os.path.join(WS_ROOT, "flow_final_pipeline", "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

try:
    import engine_settings_manager as _esm
    from video_fx_and_broll_engine import (
        build_credible_environment_ref_prompt,
        build_scene_video_prompt_with_broll,
        DEFAULT_CAMERA_BROLL_SETTINGS,
        DEFAULT_VIDEO_EDIT_FX_SETTINGS,
    )
except Exception:
    _esm = None
    build_credible_environment_ref_prompt = None
    build_scene_video_prompt_with_broll = None
    DEFAULT_CAMERA_BROLL_SETTINGS = {}
    DEFAULT_VIDEO_EDIT_FX_SETTINGS = {}


def _load_cam_broll_settings() -> dict:
    if _esm is not None:
        try:
            cfg = _esm.load_engine_settings()
            if isinstance(cfg.get("camera_broll_settings"), dict):
                return cfg["camera_broll_settings"]
        except Exception:
            pass
    return dict(DEFAULT_CAMERA_BROLL_SETTINGS) if DEFAULT_CAMERA_BROLL_SETTINGS else {}


def _load_video_fx_settings() -> dict:
    if _esm is not None:
        try:
            cfg = _esm.load_engine_settings()
            if isinstance(cfg.get("video_edit_fx_settings"), dict):
                return cfg["video_edit_fx_settings"]
        except Exception:
            pass
    return dict(DEFAULT_VIDEO_EDIT_FX_SETTINGS) if DEFAULT_VIDEO_EDIT_FX_SETTINGS else {}


def load_template_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _format_vn_million(k_int: int) -> str:
    """Định dạng mức giá >= 1000K sang văn nói tiếng Việt tự nhiên (VD: 2500 -> '2 triệu rưỡi')."""
    k_int = int(round(k_int))
    mil = k_int // 1000
    rem = k_int % 1000
    if rem == 0:
        return f"{mil} triệu"
    if rem == 500:
        return f"{mil} triệu rưỡi"
    if rem % 100 == 0:
        return f"{mil} triệu {rem // 100}"
    return f"{mil} triệu {rem}"


def _format_vn_price_spoken(k_val: int) -> str:
    """Định dạng mức giá (đơn vị nghìn) thành chuỗi đọc tự nhiên ('69K', '1 triệu 7', '2 triệu rưỡi')."""
    k_int = int(round(k_val))
    if k_int >= 1000:
        return _format_vn_million(k_int)
    return f"{k_int}K"


def _parse_price_k(price_raw) -> tuple:
    """Trả về (price_k_str, ceil_anchor_k_str, high1_str, high2_str) giảm dần tự nhiên.

    VD:
      - 69000 -> ('69K', '70K', '200', '150')
      - 1641226 -> ('1 triệu 6', '1 triệu 7', '2 triệu rưỡi', '2 triệu')
    """
    s = str(price_raw or "").strip()
    digits = re.sub(r"[^\d]", "", s)
    if not digits:
        return ("69K", "70K", "200", "150")
    val = int(digits)
    if val >= 1000:
        k = max(10, round(val / 1000))
    else:
        k = max(10, val)
    if k >= 1000:
        ceil_100 = int(math.ceil((k + 1) / 100.0) * 100)
        high2_k = ceil_100 + 300
        high1_k = high2_k + 500
        near_100 = int(round(k / 100.0) * 100)
        price_num = near_100 if abs(k - near_100) <= 45 else int(round(k / 50.0) * 50)
        price_num = max(1000, price_num)
        return (
            _format_vn_million(price_num),
            _format_vn_million(ceil_100),
            _format_vn_million(high1_k),
            _format_vn_million(high2_k),
        )
    if k < 100:
        ceil_k = int(math.ceil((k + 1) / 10.0) * 10)
        high2 = max(ceil_k + 50, 150)
        high1 = max(high2 + 50, 200)
        return (f"{k}K", f"{ceil_k}K", str(high1), str(high2))
    ceil_k = int(math.ceil((k + 1) / 10.0) * 10)
    high2 = int(math.ceil((ceil_k + 50) / 100.0) * 100)
    high1 = high2 + 100
    return (f"{k}K", f"{ceil_k}K", str(high1), str(high2))


_POLICY_REPL = (
    (r"\btiktok\s*shop\b", "sàn"),
    (r"\btiktok\b", "sàn"),
    (r"\bshopee\b", "cửa hàng"),
    (r"\blazada\b", "cửa hàng"),
    (r"\bnhất thế giới\b", "rất đáng mua"),
    (r"\bsố\s*1\s*việt\s*nam\b", "được ưa chuộng"),
    (r"\bsố\s*1\b", "hàng đầu"),
    (r"\bcam kết 100%\b", "yên tâm"),
    (r"\b100%\b", "chuẩn chỉnh"),
    (r"\bchữa bệnh\b", "hỗ trợ"),
    (r"\bđặc trị\b", "chăm sóc"),
    (r"\brẻ nhất\b", "giá cực hời"),
)


def _clean_spoken_vn_text(text: str) -> str:
    """Chuẩn hóa câu thoại tiếng Việt tự nhiên: bỏ ký tự rác/emoji/lỗi đánh máy/từ cấm Policy."""
    s = html.unescape(str(text or ""))
    s = re.sub(r"[\u2600-\u27bf\ufe0f\u200d📌🔥💥✅🎁🚚✨⭐⚠️❤️👉👇]+", " ", s)
    s = re.sub(r"\b3\s*-?\s*in\s*-?\s*1\b", "3 trong 1", s, flags=re.I)
    s = re.sub(r"\b2\s*-?\s*in\s*-?\s*1\b", "2 trong 1", s, flags=re.I)
    s = re.sub(r"\b8\s*in\s*1\b", "8 trong 1", s, flags=re.I)
    s = re.sub(r"\bmaxel\b|\bmaexl\b", "Maxell", s, flags=re.I)
    s = re.sub(r"\bbin\b", "pin", s, flags=re.I)
    s = re.sub(r"\bmiro\b|\bmíc\b", "mic", s, flags=re.I)
    s = re.sub(r"\bremos\b", "điều khiển", s, flags=re.I)
    s = re.sub(r"\binox\s*304\b", "inox ba lẻ tư", s, flags=re.I)
    s = re.sub(r"\b304\b", "ba lẻ tư", s, flags=re.I)
    s = re.sub(r"\b316\b", "ba một sáu", s, flags=re.I)
    s = re.sub(r"\b3A\b", "ba A", s)
    s = re.sub(r"\b2A\b", "hai A", s)
    s = re.sub(r"\b5kg\b", "năm ký", s, flags=re.I)
    s = re.sub(r"\b10kg\b", "mười ký", s, flags=re.I)
    for pat, repl in _POLICY_REPL:
        s = re.sub(pat, repl, s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _count_token_spoken_words(w: str) -> int:
    """Đếm số âm tiết thực tế khi đọc thành tiếng cho 1 token (kể cả giá tiền/đơn vị)."""
    wu = str(w or "").strip().upper()
    if not wu:
        return 0
    m_k = re.match(r"^(\d+)K$", wu)
    if m_k:
        n = int(m_k.group(1))
        if n < 10:
            return 2  # "5 nghìn"
        if n == 10 or (11 <= n <= 19):
            return 2 if n == 10 else 3  # "mười nghìn", "mười lăm nghìn"
        if n < 100:
            return 3 if (n % 10 == 0) else 4  # "70K"="bảy mươi nghìn"(3), "89K"="tám mươi chín nghìn"(4)
        if n % 100 == 0:
            return 3  # "100K"="một trăm nghìn"(3)
        return 4 if (n % 10 == 0) else 5
    m_num = re.match(r"^(\d+)$", wu)
    if m_num:
        n = int(m_num.group(1))
        if 100 <= n < 1000:
            if n % 100 == 0:
                return 2  # "200"="hai trăm"
            if n % 10 == 0:
                return 4 if (n // 10) % 10 != 1 else 3  # "150"="một trăm năm mươi"(4)
            return 4
        if 20 <= n < 100 and n % 10 != 0:
            return 3  # "25"="hai mươi lăm"
        if 10 <= n < 100:
            return 2
        return 1
    m_unit = re.match(r"^(\d+)(KG|L|LIT|LÍT|ML|CM|MM|M)$", wu)
    if m_unit:
        n_w = _count_token_spoken_words(m_unit.group(1))
        unit = m_unit.group(2)
        u_w = 3 if unit == "KG" else (2 if unit in ("ML", "CM", "MM") else 1)
        return n_w + u_w
    return 1


def _count_spoken_words_vn(text: str) -> int:
    clean = re.sub(r"[\"“”]", "", str(text or ""))
    clean = re.sub(r"(\d+)\s*-\s*(\d+)", r"\1 đến \2", clean)
    clean = re.sub(r"[,.;:!?\-]+", " ", clean)
    words = [w for w in clean.split() if w.strip()]
    return sum(_count_token_spoken_words(w) for w in words)


def _extract_short_vn_name(title: str) -> str:
    """Rút gọn tên sản phẩm cốt lõi (4-9 từ) tự nhiên cho Cảnh 1; chi tiết/SKU để Cảnh 3."""
    t = html.unescape(str(title or "")).strip()
    t = re.sub(r"【[^】]*】|\[[^\]]*\]|\([^\)]*\)", " ", t)
    t = re.sub(r"\([^)]*$", " ", t)
    t = re.sub(r"^(?:u\d+|qc\s+kho\s+[^-–:|]+|size\s+lớn\s+hơn\s+\d+\s+size)\s*[-–:|]\s*", " ", t, flags=re.I)
    # Bỏ mã SKU / model dạng DKL-C15G1, XY-2025 hoặc mã gạch nối cuối tiêu đề
    t = re.sub(r"\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]{2,6}-[A-Za-z0-9-]{2,14}\b", " ", t)
    t = re.sub(r"-\s*[A-Za-z0-9_]+$", " ", t)
    t = re.sub(r"\b\d+\s*[xX×]\s*\d+\s*(cm|mm|m)\b", " ", t)
    t = re.sub(r"[=|+()\[\]【】]+", " ", t)
    t = re.sub(r"[\u2600-\u27bf\ufe0f\u200d]+", " ", t)
    t = _clean_spoken_vn_text(t)

    # Ghi nhận cụm định danh X trong 1 nếu có ở bất kỳ đoạn nào để không bao giờ bị mất
    m_xin1 = re.search(r"\b(\d+\s+trong\s+1)\b", t, flags=re.I)
    xin1_phrase = m_xin1.group(1).lower() if m_xin1 else ""

    clauses = [
        re.sub(r"\s+", " ", c).strip(" ,.-–—")
        for c in re.split(r"[,;/|•]+|\s+[-–—]\s+|(?<!\d)\.(?!\d)", t)
        if c.strip(" ,.-–—")
    ]
    if clauses:
        cl0 = re.sub(
            r"\s+\d+(?:[.,]\d+)?\s*(?:l|lít|lit|ml|w|mah)\b(?:\s+[A-Za-z]{2,15})?\s*$",
            "",
            clauses[0],
            flags=re.I,
        ).strip(" ,.-–—")
        chosen = [cl0 or clauses[0]]
        cur_words = len(chosen[0].split())
        # Chỉ nối thêm tính từ/mã loại rất ngắn (<= 2 từ) khi phần lõi < 6 từ để giữ Cảnh 1 gọn 4-9 từ
        for cl in clauses[1:]:
            cl_clean = cl.strip(" ,.-–—")
            cl_words = cl_clean.split()
            if cur_words >= 6 or not cl_words or len(cl_words) > 2:
                break
            if cl_clean.lower() in ("chính hãng", "hàng loại 1", "sản phẩm mới", "hàng mới"):
                continue
            if cur_words + len(cl_words) <= 9:
                chosen.append(cl_clean)
                cur_words += len(cl_words)
            else:
                break
        t = " ".join(chosen).strip()

    t = re.sub(r"\s+", " ", t).strip(" ,.-–—")
    if xin1_phrase and xin1_phrase not in t.lower() and len(t.split()) <= 8:
        t = f"{t} {xin1_phrase}".strip()
    if not t:
        return "sản phẩm chính hãng tại xưởng"

    dangling_end = {"của", "cho", "và", "với", "trong", "bằng", "loại", "lắp", "kèm", "bộ", "mẫu"}
    if len(t.split()) > 10:
        for match in re.finditer(r"\s+(?:dành cho|thiết kế|chất liệu|với thiết kế|phù hợp|giúp)\s+", t, re.I):
            candidate = t[:match.start()].strip(" ,.-")
            c_words = candidate.split()
            if len(c_words) >= 4 and not c_words[-1].isdigit() and c_words[-1].lower() not in dangling_end:
                t = candidate
                break

    if len(t.split()) > 12:
        words = t.split()
        cut = 9
        while cut < min(len(words), 13) and (words[cut - 1].isdigit() or words[cut - 1].lower() in dangling_end):
            cut += 1
        t = " ".join(words[:cut])

    t = t.lower()
    return _clean_spoken_vn_text(t).strip(" ,.-")


def _product_hook_segments(title: str) -> tuple:
    """Lời mở đầu có tên sản phẩm nguyên vẹn trong một cụm thoại."""
    name = _extract_short_vn_name(title)
    return (
        '[0.0-1.5s] "Các bác xem mẫu này nhé."',
        f'[1.5-7.5s] "Đây là {name}."',
        '[7.5-10.0s] "Bấm giỏ hàng xem chi tiết nhé."',
    )


def _infer_product_en_and_scale(title: str, desc: str) -> tuple:
    """Suy luận mô tả loại sản phẩm và kích thước cầm tay chuẩn xác bằng tiếng Anh cho Prompt Ảnh Ref 2K."""
    text = f"{title} {desc}".lower()
    mapping = [
        (
            ["khăn lưới", "khăn rửa chén", "khăn lau bếp", "miếng rửa chén", "miếng cọ", "bùi nhùi"],
            "20x20cm silver diamond-weave metal mesh dishwashing cloth",
            "true-to-life 20x20cm palm-sized flexible mesh dishcloth held naturally between both hands",
        ),
        (
            ["cưa xích", "máy cưa"],
            "compact orange handheld gardening pruning power tool unit held safely by the rear handle",
            "true-to-life garden power tool scale (~40cm housing + guide bar) held cleanly on a wooden workbench",
        ),
        (
            ["cắt góc", "tạo lỗ", "dụng cụ sửa điện", "bộ dụng cụ", "tua vít"],
            "compact workshop hardware tool kit in a sturdy storage case",
            "true-to-life hand-held hardware tool kit box scale relative to the hands and body",
        ),
        (
            ["dao lam", "lưỡi cạo", "croma"],
            "sealed retail 5-pack cardboard dispenser boxes of grooming replacement foil refills",
            "true-to-life palm-sized closed retail cardboard box pack held neatly in one hand",
        ),
        (
            ["dao cạo râu", "5 lưỡi", "máy cạo râu", "tông đơ", "máy sấy", "bàn chải"],
            "compact personal grooming handle and attachment kit in a retail pack",
            "true-to-life compact hand-held personal care device and kit relative to the hands and body",
        ),
        (
            ["sạc dự phòng", "pin dự phòng", "50.000mah", "50000mah"],
            "high-capacity digital display portable power bank with built-in charging cables",
            "true-to-life hand-held power bank brick (~15cm tall) held comfortably in one hand",
        ),
        (
            ["bộ sạc", "củ sạc", "cáp sạc", "sạc nhanh"],
            "120W fast charging adapter block with foldable dual-function phone stand and cable",
            "true-to-life palm-sized charger adapter and retail box relative to the hands and body",
        ),
        (
            ["kính cường lực"],
            "crystal-clear tempered glass screen protector kit inside an alignment applicator frame box",
            "true-to-life smartphone-sized screen protector alignment tray box held naturally in both hands",
        ),
        (
            ["pin maxel", "pin 3a", "pin aaa", "pin tiểu"],
            "blister pack of AAA alkaline dry-cell household remote batteries",
            "true-to-life palm-sized retail battery blister card held naturally in one hand",
        ),
        (
            ["tranh đồng hồ", "tráng gương"],
            "glossy 30x60cm crystal-porcelain decorative wall clock artwork panel",
            "true-to-life 30x60cm framed decorative wall clock artwork resting visibly against the display counter",
        ),
        (
            ["đồng hồ treo tường", "dạ quang"],
            "luminous silent-sweep round decorative wall clock",
            "true-to-life ~30cm diameter wall clock held comfortably with both hands",
        ),
        (
            ["bóng sưởi", "đèn sưởi"],
            "gold-tinted 275W infrared bathroom heat lamp bulb in retail box",
            "true-to-life ~17x12cm infrared heat lamp bulb held carefully by its base next to its retail box",
        ),
        (
            ["túi rác", "túi đựng rác"],
            "heavy-duty 1kg roll pack of black industrial and household trash bags",
            "true-to-life sturdy 1kg plastic bag roll bundle held neatly on the counter and in hand",
        ),
        (
            ["lõi chống hôi", "thoát sàn", "ngăn mùi"],
            "compact silicone & ABS one-way floor drain anti-odor valve core in retail box",
            "true-to-life palm-sized plumbing floor drain valve accessory held in one hand",
        ),
        (
            ["cần câu", "fishing"],
            "telescopic fishing rod combo kit with spinning reel and tackle accessory case",
            "true-to-life collapsed travel fishing rod and compact tackle kit held naturally across both hands",
        ),
        (
            ["chân chống xe đạp"],
            "adjustable aluminum-steel alloy bicycle side kickstand bracket",
            "true-to-life ~35cm matte black bicycle kickstand bracket held horizontally in hand",
        ),
        (
            ["bếp nướng", "lẩu điện", "nồi", "chảo", "bếp từ", "bếp điện", "bếp ga", "máy xay", "ấm siêu tốc"],
            "dual-zone 3L electric tabletop hotpot & non-stick grill cooker",
            "true-to-life tabletop household electric cooker resting cleanly on the foreground counter with hands beside it",
        ),
        (
            ["bình giữ nhiệt", "inox 316", "cốc", "ly"],
            "1000ml 316 stainless-steel vacuum insulated thermos bottle with tea infuser",
            "true-to-life tall hand-held thermos bottle (~26cm height) relative to the hands and body",
        ),
        (
            ["xịt mối", "diệt mối", "chai xịt"],
            "500ml household wood-care trigger spray bottle",
            "true-to-life hand-held 500ml trigger spray bottle held securely in one hand",
        ),
        (
            ["tất cổ cao", "vớ lửng", "tất dành", "tất thể thao", "đôi vớ", "đôi tất"],
            "neatly bundled 10-pair / 15-pair cotton crew socks multipack",
            "true-to-life neat retail multi-pair sock bundle held clearly in both hands",
        ),
        (
            ["găng tay", "bao tay"],
            "pair of thick fleece-lined winter windproof gloves",
            "true-to-life natural adult glove pair size held clearly toward the camera",
        ),
        (
            ["mũ", "nón", "khăn ống"],
            "plush fleece-lined winter warm hat / knit beanie set",
            "true-to-life winter knit/fleece hat held cleanly at chest level to show plush lining",
        ),
        (
            ["áo choàng", "lông cừu"],
            "plush fleece hooded winter lounge robe neatly folded",
            "true-to-life plush folded winter lounge robe held over forearms/on hanger",
        ),
        (
            ["dép bông", "dép nam", "giày lười", "giày nữ", "giày", "dép", "sandal"],
            "pair of cushioned non-slip footwear items",
            "true-to-life natural shoe / slipper proportion relative to the hands and body",
        ),
        (
            ["khăn tắm", "khăn mặt", "khăn lau"],
            "soft folded fabric towel",
            "true-to-life hand-held folded towel size relative to the hands and body",
        ),
        (
            ["cân tiểu ly", "cân điện tử", "cân nhà bếp"],
            "compact stainless-steel digital kitchen scale",
            "true-to-life compact 18x14cm hand-held digital scale relative to the hands and body",
        ),
        (
            ["thắt lưng", "dây nịt", "belt"],
            "men's sleek automatic ratchet leather belt with metallic buckle",
            "true-to-life palm-sized coiled belt and gift box scale relative to the hands and body",
        ),
        (
            ["kính", "mắt kính", "gọng kính"],
            "eyeglasses frame",
            "true-to-life palm-sized eyewear frame relative to the hands and body",
        ),
        (
            ["ví", "bóp", "wallet"],
            "compact leather wallet",
            "true-to-life palm-sized wallet relative to the hands and body",
        ),
        (
            ["túi", "balo", "cặp"],
            "handbag / backpack",
            "true-to-life natural bag proportion relative to the hands and body",
        ),
        (
            ["tai nghe", "loa", "bluetooth"],
            "compact wireless Bluetooth earbuds charging case and retail box",
            "true-to-life palm-sized audio earbuds case held neatly toward camera",
        ),
        (
            ["đồng hồ", "watch"],
            "wristwatch",
            "true-to-life compact wristwatch scale relative to the hands and body",
        ),
        (
            ["bộ vẽ", "dụng cụ vẽ", "bút màu", "màu vẽ"],
            "art & drawing supply kit box",
            "true-to-life hand-held stationery case proportion relative to the hands and body",
        ),
        (
            ["fish oil", "men vi sinh", "vitality", "viên nang", "bổ sung dinh dưỡng"],
            "sealed dietary wellness supplement bottle (120 softgels / capsules)",
            "true-to-life hand-held supplement bottle (~12cm tall) held cleanly with label facing camera",
        ),
        (
            ["tinh dầu", "nước hoa", "bọt rửa mặt", "kem nâng tông", "chống nắng", "trắng da", "kem", "serum", "sữa rửa mặt", "son", "mỹ phẩm"],
            "sealed cosmetic / fragrance bottle or pump cleanser container",
            "true-to-life palm-sized skincare / fragrance bottle & retail box relative to the hands and body",
        ),
        (
            ["kho quẹt", "bánh pía", "bánh", "kẹo", "hạt sen", "hạt", "khô gà", "khô bò", "trà"],
            "packaged food specialty item",
            "true-to-life hand-held food jar / retail pack size relative to the hands and body",
        ),
        (
            ["áo", "quần", "váy", "đầm"],
            "neatly folded garment item",
            "true-to-life natural clothing item proportion relative to the hands and body",
        ),
    ]
    for keywords, prod_en, scale_en in mapping:
        if any(kw in text for kw in keywords):
            return prod_en, scale_en
    return "authentic product item", "true-to-life natural hand-held scale relative to the hands and body"


def build_hyper_realistic_ref_prompt(
    ck: str,
    appearance_en: str,
    outfit_en: str,
    setting_en: str,
    prod_type_en: str,
    prod_scale_en: str,
    gender: str = "female",
) -> str:
    """
    Xây dựng Prompt tạo Ảnh Reference 2K (1536x2752) theo cấu trúc Hyper-Photorealistic Portrait:
      1. Subject & Identity Lock (Close-medium upper-body 9:16 portrait at 1.2m distance)
      2. Skin Pores, Douyin Glass-Skin & Makeup
      3. Hair & Adult Physique (90-60-90 / Athletic)
      4. Expression, Relaxed Asymmetrical Pose & 100% Product Lock
      5. Camera, Lens & Lighting Physics (Sony A7R V 50mm f/1.4 GM + natural iPhone 16 Pro realism)
      6. Strict Anti-AI Negative Prompt
    """
    is_male = (gender or "").lower() == "male" or "nv3" in (ck or "").lower()
    app_low = (appearance_en or "").lower()
    has_glasses = (
        ("nv1" in (ck or "").lower())
        or ("framed glasses" in app_low and "no glasses" not in app_low and "without glasses" not in app_low)
    )

    if is_male:
        skin_and_details = (
            "Detailed visible natural skin pores and authentic masculine epidermal micro-texture (zero plastic or waxy smoothing), "
            "healthy warm-fair complexion with subtle natural light reflection on the bridge of the nose, cheekbones, and forehead; "
            "matching skin tone across face, neck, forearms, and hands. Sharp masculine jawline, naturally groomed eyebrows, "
            "and expressive dark eyes with crisp dual catchlights."
        )
        physique_block = (
            "PHYSIQUE: Athletic, mature adult masculine proportions with broad shoulders, toned chest, V-taper torso, and natural confident posture."
        )
        pose_block = (
            "Expression / Pose: Warm, charismatic, approachable smile toward the camera, lips gently parted as if speaking naturally, "
            "subtle head tilt, torso turned slightly (5-8 degrees) for relaxed masculine asymmetry rather than a stiff frontal pose."
        )
    else:
        glasses_clause = (
            " She wears thin, lightweight black-framed glasses with crystal-clear anti-reflective lenses — zero white glare or distortion over her eyes."
            if has_glasses
            else ""
        )
        skin_and_details = (
            "Detailed visible natural skin pores and lifelike epidermal micro-texture (absolutely zero plastic or airbrushed doll skin), "
            "radiant rosy dewy Douyin glass-skin finish with subtle specular light reflection on the bridge of her nose, cheeks, and forehead. "
            "Her face, neck, and hands match in the same fair, radiant skin tone without any unevenness. "
            "Makeup: Fresh Korean soft-glam luminous makeup, soft pink blush across the cheeks and a touch of blush on the nose tip for a youthful look, "
            "subtle aegyosal under bright expressive dark-brown eyes with crisp catchlights, wispy curled eyelashes, thin defined winged eyeliner, "
            "naturally brushed eyebrows, and glossy ombré lips with a nude-pink base blending into cherry-blossom red lip tint in the center."
            + glasses_clause
        )
        physique_block = (
            "PHYSIQUE: Full, mature adult feminine proportions with natural womanly curves, C-cup natural bust, using 90-60-90 proportions, "
            "natural upper-body volume, relatively slender waist, and graceful feminine posture."
        )
        pose_block = (
            "Expression / Pose: Warm, charming, friendly smile looking directly into the camera lens, lips gently parted, "
            "subtle head tilt, torso turned slightly (5-10 degrees three-quarter angle), gently relaxed neck and one shoulder slightly closer to the camera "
            "for relaxed feminine asymmetry (NOT a stiff frontal mannequin pose)."
        )

    if build_credible_environment_ref_prompt is not None:
        return build_credible_environment_ref_prompt(
            ck=ck,
            appearance_en=appearance_en,
            outfit_en=outfit_en,
            setting_en=setting_en,
            prod_type_en=prod_type_en,
            prod_scale_en=prod_scale_en,
            gender=gender,
            cam_settings=_load_cam_broll_settings(),
        )

    return (
        "Subject & Identity: A hyper-photorealistic vertical 9:16 MEDIUM-FULL ENVIRONMENTAL SHOT (framed from mid-thigh/hips up with natural headroom, "
        f"camera at 2.2 meters distance with 35mm wide-environmental perspective so the presenter occupies ~45% of the frame width and the credible background behind them is clearly visible) of the exact same person from the attached character reference image "
        f"({appearance_en}), preserving their original facial identity, bone structure, and features 100% without altering facial identity. "
        f"Outfit & Credible Background Setting: {outfit_en}, {setting_en}. "
        f"Skin & Makeup: {skin_and_details} "
        f"{physique_block} "
        f"{pose_block} "
        f"Product Action & Lock: Clean, natural hands holding and presenting the exact {prod_type_en} from the attached product reference image "
        f"at chest-to-waist level facing the camera ({prod_scale_en}, NOT oversized), with neat authentic retail packages on the foreground table. "
        "Keep the product 100% identical to the product reference image (preserve exact shape, material texture, weave, color, logo, and labels without redesigning). "
        "Camera & Lighting: Shot on Sony A7R V full-frame camera with 35mm f/1.4 GM prime lens stopped down to f/4.5 for deep environmental depth of field, "
        "soft diffused key lighting from the front-left combined with natural overhead facility lighting, keeping the background racks, production line, and facility architecture clearly recognizable behind the presenter. "
        "Ultra-high resolution 2K (1536x2752), indistinguishable from a genuine photograph, zero AI-generated appearance. "
        "Negative prompt: AI look, CGI, 3D render, plastic skin, waxy airbrushed face, doll face, stiff pose, frontal passport pose, unnatural symmetry, "
        "dead eyes, crossed eyes, blurry eyes, opaque glasses glare, altered facial identity, giant oversized product, redesigned product, "
        "extra fingers, deformed hands, extreme close-up cropping out background, random text, watermark."
    )


def _split_into_karaoke_phrases(text: str, max_chars: int = 28) -> list:
    """
    Tách câu thoại tiếng Việt thành danh sách các phrase [TEXT_IN_HOA <= 28 ký tự, số_từ_nói].
    """
    clean = re.sub(r"[\"“”]", "", text)
    clean = re.sub(r"(\d+)\s*-\s*(\d+)", r"\1 đến \2", clean)
    clean = re.sub(r"[,.;:!?\-]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return [["ƯU ĐÃI TẬN XƯỞNG HÔM NAY", 6]]

    words = clean.split()
    phrases = []
    cur_words = []

    def _spoken_word_count(w_list):
        return max(1, sum(_count_token_spoken_words(w) for w in w_list))

    for w in words:
        wu = w.upper()
        candidate = " ".join(cur_words + [wu])
        if len(candidate) <= max_chars and len(cur_words) < 6:
            cur_words.append(wu)
        else:
            if cur_words:
                phrases.append([" ".join(cur_words), _spoken_word_count(cur_words)])
            cur_words = [wu[:max_chars]]
    if cur_words:
        phrases.append([" ".join(cur_words), _spoken_word_count(cur_words)])
    return phrases


def _clean_usp_sentence_vn(sent: str) -> str:
    """Làm sạch một câu mô tả thành câu nói tự nhiên, từ chối chuỗi rác / viết hoa / ngoặc vỡ."""
    raw = str(sent or "").strip()
    if not raw:
        return ""
    if any(ch in raw for ch in ("(", ")", "[", "]", "【", "】", "#", "=", "http")):
        return ""
    if re.search(r"\d{2}-\d{4}", raw):
        return ""
    s = re.sub(r"^[\s\-•*+\d\.)\u2600-\u27bf\ufe0f\u200d]+", "", raw).strip()
    alpha = [ch for ch in s if ch.isalpha()]
    if not alpha or len(alpha) < 12:
        return ""
    upper_ratio = sum(1 for ch in alpha if ch.isupper()) / len(alpha)
    if upper_ratio > 0.45:
        return ""
    s = _clean_spoken_vn_text(s)
    words = s.split()
    if len(words) < 6 or len(words) > 16:
        return ""
    dangling = {"và", "hoặc", "nhưng", "để", "cho", "với", "tại", "không", "là", "bị", "vì", "dùng"}
    if words[-1].lower().strip(".,;:") in dangling:
        return ""
    s = s[0].upper() + s[1:]
    return s.rstrip(",.;:!? ") + "."


def _extract_usp_lines(title: str, desc: str, short_name: str) -> list:
    """Trích xuất 6 cặp câu USP mạch lạc, bung hết chi tiết tính năng/thông số ở Cảnh 3 (28-34 từ + 14 từ chốt = 42-48 từ)."""
    sn = (short_name or "sản phẩm chính hãng").strip()
    if len(sn.split()) > 7:
        sn = " ".join(sn.split()[:6])
    text_low = f"{title or ''} {desc or ''}".lower()

    if any(k in text_low for k in ("bếp nướng", "lẩu điện", "nồi chiên", "bếp từ", "bếp điện", "nồi lẩu")):
        return [
            (
                "Dung tích ba lít hai ngăn tiện lợi, mâm nhiệt chống dính công suất mạnh ít khói.",
                "Cuối tuần tụ họp gia đình chuẩn bài luôn, kiểm tra kỹ từng chiếc tại kho.",
            ),
            (
                "Vừa nướng thịt vừa ăn lẩu cùng lúc cực tiện, vệ sinh lau chùi rất nhẹ nhàng.",
                "Hàng chuẩn nhà máy đầy đủ phụ kiện, nhận hàng các bác kiểm tra thoải mái.",
            ),
            (
                "Khay nướng phủ chống dính dày dặn, làm nóng nhanh giúp đồ chín đều giữ trọn vị.",
                "Lô mới xuất xưởng đang trợ giá rất mềm so với mua lẻ ngoài siêu thị.",
            ),
            (
                "Thiết kế hai vùng chỉnh nhiệt độc lập dễ dùng, nấu lẩu chiên xào gì cũng gọn.",
                "Đóng gói xốp chống sốc cẩn thận trước khi giao tận tay các bác nha.",
            ),
            (
                "Mâm nhiệt đun sôi lẹ tiết kiệm điện, dùng cho bữa ăn gia đình ba đến năm người.",
                "Hôm nay tổng kho xả số lượng có hạn nên giá mới hời thế này.",
            ),
            (
                "Bề mặt chống dính xịn sò hạn chế bám cháy, dùng bền bỉ quanh năm rất đáng tiền.",
                "Bấm giỏ hàng kiểm tra mức trợ giá từng tài khoản kẻo hết suất nha.",
            ),
        ]

    if any(k in text_low for k in ("khăn lưới", "khăn rửa chén", "miếng cọ", "khăn lau bếp")):
        return [
            (
                f"Mẫu {sn} cọ sạch xoong nồi không làm trầy xước men chống dính.",
                "Sợi lưới kim loại đan kim cương bền chắc, đánh bay dầu mỡ cực nhanh.",
            ),
            (
                "Lau bếp rửa chén thoát nước lẹ, không bám mùi hôi hay nhanh rách như mút xốp.",
                "Hàng xuất trực tiếp nhà máy, kiểm tra kỹ từng đường viền trước khi giao.",
            ),
            (
                f"Combo {sn} dệt dày dặn tái sử dụng bền gấp nhiều lần khăn thường.",
                "Mua dùng cho bếp gia đình hay quán ăn đều cực kỳ sạch sẽ tiết kiệm.",
            ),
            (
                "Chất lưới khô ráo thoáng nhanh nên dùng hằng ngày rất sạch sẽ an tâm.",
                "Xưởng đóng gói gọn đẹp đủ số lượng, nhận hàng các bác kiểm tra thoải mái.",
            ),
            (
                "Chà xoong nồi chảo chống dính rất êm tay mà sạch bong cặn bám cứng đầu.",
                "Lô mới tại tổng kho luôn sẵn hàng, đặt hôm nay giữ đúng giá trợ lực.",
            ),
            (
                "Một xấp nhiều khăn dùng cả năm không lo rách, vừa kinh tế vừa sạch bếp.",
                "Kiểm định kỹ từng chiếc trước khi xuất kho gửi tận tay các bác.",
            ),
        ]

    if any(k in text_low for k in ("mũ", "nón", "găng tay", "khăn ống", "áo choàng")):
        usp_pairs = [
            (
                "Em này che kín đầu tai mặt cổ cực ấm, lót lông mềm mịn rất êm.",
                "Đường may chắc chắn tỉ mỉ, đội hằng ngày vừa vặn mà không bị bí bách.",
            ),
            (
                "Vải ngoài chắn gió nhẹ thoáng, có dây rút điều chỉnh ôm vừa khuôn mặt.",
                "Đi xe máy sáng sớm hay tối muộn mùa đông giữ nhiệt cực kỳ yên tâm.",
            ),
            (
                f"Thiết kế {sn} ôm gọn đầu mặt chống gió rét mà vẫn thở dễ dàng.",
                "Mua dùng hằng ngày hay tặng người thân mùa lạnh đều rất thiết thực.",
            ),
            (
                "Chất liệu lót lông dày dặn êm ái, cầm lên khác hẳn hàng mỏng trôi nổi.",
                "Mỗi lô xuất xưởng đều được chọn lọc kỹ màu sắc và đường chỉ.",
            ),
            (
                "Che gió bụi toàn diện vùng cổ tai mặt mà phom gọn đẹp dễ phối đồ.",
                "Xưởng xả kho số lượng lớn nên hôm nay mới có mức trợ giá sâu.",
            ),
            (
                "Đội đi làm hay đi phượt mùa lạnh siêu ấm, gấp gọn cất cốp xe rất tiện.",
                "Đặt sớm trong hôm nay để giữ trọn suất trợ giá tại kho nhé.",
            ),
        ]
    elif any(k in text_low for k in ("pin ", "maxel", "sạc", "tai nghe", "đèn", "bóng sưởi")):
        usp_pairs = [
            (
                f"Bộ {sn} cho nguồn điện ổn định, chuyên lắp điều khiển tivi máy lạnh.",
                "Đóng gói nguyên vỉ chắc chắn tại kho, hạn dùng dài lâu rất an tâm.",
            ),
            (
                "Dùng cho chuột không dây, đồng hồ hay điều khiển gia đình cực kỳ bền bỉ.",
                "Hàng nhập lô mới trực tiếp từ tổng kho nên chất lượng luôn đồng đều.",
            ),
            (
                f"Mua sẵn {sn} trong nhà lúc cần thay thế cực kỳ chủ động tiết kiệm.",
                "Mức trợ giá tại xưởng hôm nay rẻ hơn rất nhiều so với mua lẻ ngoài tiệm.",
            ),
            (
                "Lõi pin khô bền ổn định, hạn chế chảy nước làm hỏng thiết bị điện trong nhà.",
                "Kiểm định kỹ đầu ra tại kho trước khi đóng hộp giao tới các bác.",
            ),
            (
                "Số lượng nhiều dùng thoải mái cả năm cho các thiết bị điện nhỏ hằng ngày.",
                "Đóng gói chống ẩm cẩn thận, nhận hàng các bác kiểm tra thoải mái.",
            ),
            (
                f"Lấy ngay bộ {sn} đợt xả kho hôm nay để hưởng trọn mức giá tận gốc.",
                "Hết suất trợ giá trên sàn là đơn giá sẽ quay lại mức niêm yết bình thường.",
            ),
        ]
    else:
        usp_pairs = [
            (
                f"Mẫu {sn} chuẩn xưởng gia công tỉ mỉ, chất liệu chọn lọc rất bền chắc.",
                "Đóng gói kỹ lưỡng đầy đủ phụ kiện, nhận hàng các bác kiểm tra thoải mái.",
            ),
            (
                "Thiết kế hiện đại chắc tay, hoàn thiện sắc nét dùng hằng ngày rất tiện lợi.",
                "Hàng xuất trực tiếp từ nhà máy, kiểm tra kỹ từng chiếc trước khi giao.",
            ),
            (
                f"Bộ {sn} dùng cho gia đình rất hợp lý, cam kết chuẩn y hình từ xưởng.",
                "Mua đợt xả kho này vừa tiết kiệm vừa yên tâm về chất lượng thực tế.",
            ),
            (
                "Thao tác sử dụng đơn giản ngay tại nhà, tiết kiệm nhiều thời gian công sức.",
                "Mỗi lô hàng xuất kho đều được rà soát lỗi cẩn thận trước khi niêm phong.",
            ),
            (
                "Độ bền cao chịu lực tốt, dùng thường xuyên hằng ngày vẫn đẹp như mới.",
                "Hôm nay xưởng xả lô mới trực tiếp không qua trung gian nên giá cực mềm.",
            ),
            (
                f"Chọn đúng mẫu {sn} tại kho giúp yên tâm cả về độ bền lẫn giá hời.",
                "Số lượng trợ giá mỗi ngày có hạn nên các bác tranh thủ chốt sớm nhé.",
            ),
        ]

    raw_desc = str(desc or "")
    sents = re.split(r"[\n•]+|(?<!\d)\.(?!\d)", raw_desc)
    cleaned_s = []
    seen_low = set()
    for s in sents:
        cs = _clean_usp_sentence_vn(s)
        if cs and cs.lower() not in seen_low and len(cs.split()) <= 16:
            seen_low.add(cs.lower())
            cleaned_s.append(cs)
        if len(cleaned_s) >= 2:
            break
    if len(cleaned_s) >= 1 and len(usp_pairs[0][0].split()) + len(cleaned_s[0].split()) <= 33:
        usp_pairs[0] = (usp_pairs[0][0], cleaned_s[0])
    if len(cleaned_s) >= 2 and len(usp_pairs[1][0].split()) + len(cleaned_s[1].split()) <= 33:
        usp_pairs[1] = (usp_pairs[1][0], cleaned_s[1])
    return usp_pairs


def select_best_product_images(prod_img_dir: str) -> tuple:
    """Chọn primary_product_refs (1 ảnh đơn rõ nét) và slide_overlay_files (tối đa 5 ảnh)."""
    jpgs = sorted(
        glob.glob(os.path.join(prod_img_dir, "prod_*.jpg")),
        key=lambda p: int(re.findall(r"prod_(\d+)", os.path.basename(p))[0]) if re.findall(r"prod_(\d+)", os.path.basename(p)) else 999,
    )
    if not jpgs:
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
            jpgs.extend(sorted(glob.glob(os.path.join(prod_img_dir, ext))))
    if not jpgs:
        return (["prod_1.jpg"], ["prod_1.jpg"])

    valid_rels = []
    for p in jpgs:
        try:
            if os.path.getsize(p) > 3000:
                valid_rels.append(os.path.basename(p))
        except OSError:
            pass
    if not valid_rels:
        valid_rels = [os.path.basename(jpgs[0])]

    primary_rel = valid_rels[0]
    slides = valid_rels[:5]
    return ([primary_rel], slides)


def _adapt_dialect_lines(timed_lines: list, region: str) -> list:
    if (region or "").lower() != "south":
        return timed_lines
    out = []
    for ln in timed_lines:
        s = ln
        s = re.sub(r"\bcác bác\b", "cả nhà", s, flags=re.I)
        s = re.sub(r"\bCác bác\b", "Cả nhà", s)
        s = re.sub(r"\bnhé\b", "nha", s, flags=re.I)
        s = re.sub(r"\bđó ạ\b", "luôn nghen", s, flags=re.I)
        s = re.sub(r"\bgiúp em ạ\b", "giúp em nha", s, flags=re.I)
        s = re.sub(r"\bthôi ạ\b", "thôi nghen", s, flags=re.I)
        out.append(s)
    return out


def make_video_prompt(
    scene_idx: int,
    timed_lines: list,
    scene_actions: dict,
    voice_prompt_en: str = "",
    prod_type_en: str = "authentic product",
    style_label: str = "Nhà Xưởng & Tổng Kho Xuất Hàng",
) -> str:
    if build_scene_video_prompt_with_broll is not None:
        return build_scene_video_prompt_with_broll(
            scene_idx=scene_idx,
            timed_lines=timed_lines,
            scene_actions=scene_actions or {},
            prod_type_en=prod_type_en,
            setting_en=style_label,
            voice_prompt_en=voice_prompt_en,
            cam_settings=_load_cam_broll_settings(),
            fx_settings=_load_video_fx_settings(),
        )
    action_str = scene_actions.get(str(scene_idx)) or scene_actions.get(1) or (
        "The presenter looks directly into the camera lens with a warm, charming, energetic smile and lifelike eye contact "
        "(natural eye blinking and crisp catchlights), speaking naturally with accurate Vietnamese lip-sync while holding the exact product "
        "from the reference image steady at chest-to-waist level, tilting it slightly toward the camera to showcase it, then keeping the presenting pose at the end."
    )
    voice_block = "\n".join(timed_lines)
    voice_dir = f" ({voice_prompt_en})" if voice_prompt_en else ""
    return (
        "A hyper-photorealistic 10-second vertical 9:16 video starting directly from the provided 2K reference image, "
        "shot on Sony A7R V 35mm f/1.4 GM lens at f/4.5, one continuous medium-full environmental shot, front-facing eye-level camera. "
        "Preserve 100% of the character's exact facial identity, visible natural skin pores, rosy dewy glass-skin texture, "
        "clear eyes with crisp catchlights (and clear anti-reflective glasses if worn), the exact product in hand, "
        "the items on the table, and the background warehouse/factory layout from the reference image — "
        "do not alter, smooth, or re-synthesize the face, and do not redesign or replace the product's shape, weave, color, or logo.\n\n"
        f"ACTION: {action_str}\n\n"
        f"VOICE{voice_dir} — read the dialogue in 3 timed segments exactly as marked. Keep a steady, even pace so each segment "
        "fills its time window. Finish the last word exactly at 10.0 seconds. Read each word exactly once — "
        "no repetition, no looping, no added words, then stay silent:\n"
        f"{voice_block}\n\n"
        "No background music, no watermark.\n"
        "Negative: AI plastic skin, waxy face, altered face, crossed or blurry eyes, glasses glare, warped mouth, changed product, altered product design, repeating voice, looping dialogue, second voice pass, rushed reading"
    )


def _build_fallback_script_variants(
    pname: str,
    desc: str,
    price_k: str,
    ceil_k: str,
    high1: str,
    high2: str,
) -> dict:
    """Bộ sinh kịch bản Fallback chuẩn KICH_BAN.md (6 biến thể đầy đủ, 42-48 từ/cảnh, giàu năng lượng chốt đơn)."""
    short_vn = _extract_short_vn_name(pname)
    prod_type_en, prod_scale_en = _infer_product_en_and_scale(pname, desc)
    usp_pairs = _extract_usp_lines(pname, desc, short_vn)
    hook_templates = [
        (
            '[0.0-3.5s] "Cái này là cho các bác này, cái này là cho nha, không lấy đồng lời nào luôn."',
            f'[3.5-7.5s] "Hôm nay sàn trợ giá siêu phẩm {short_vn} cực kỳ rẻ tại xưởng,"',
            '[7.5-10.0s] "các bác bấm giỏ hàng xem giá giúp em nhé."',
        ),
        (
            f'[0.0-4.0s] "{price_k} cho nguyên siêu phẩm {short_vn} này các bác ơi."',
            '[4.0-7.8s] "Ở đâu bán giá này em cũng bái phục, tận xưởng không thể rẻ vậy đâu."',
            '[7.8-10.0s] "Hôm nay kênh em được trợ giá cực kỳ rẻ luôn."',
        ),
        (
            '[0.0-3.8s] "Cái này mỗi tài khoản săn được một lần với giá rẻ thế này thôi các bác ơi."',
            f'[3.8-7.6s] "Nguyên siêu phẩm {short_vn} chuẩn xưởng đang trợ giá sâu bất ngờ,"',
            '[7.6-10.0s] "các bác bấm giỏ hàng góc trái xem thử ngay nhé."',
        ),
        (
            '[0.0-3.6s] "Các bác dùng thử đúng một lần mà không thấy ưng thì cứ quay lại gặp em nhé."',
            f'[3.6-7.6s] "Riêng em có sao nói vậy, mẫu {short_vn} chuẩn xịn giá tận gốc,"',
            '[7.6-10.0s] "bấm tay vào giỏ hàng góc trái săn liền giúp em ạ."',
        ),
        (
            '[0.0-3.5s] "Báo động giá xưởng luôn các bác ơi, lô mới xuất kho hôm nay chốt ầm ầm."',
            f'[3.5-7.5s] "Lấy tận gốc {short_vn} không qua trung gian trợ giá cực hời,"',
            '[7.5-10.0s] "các bác ấn ngay giỏ hàng kiểm tra suất của mình nhé."',
        ),
        (
            '[0.0-3.5s] "Các bác ơi khoan vội lướt qua clip này kẻo bỏ lỡ suất ngon tiếc hùi hụi nha."',
            f'[3.5-7.5s] "Tổng kho đang xả siêu phẩm {short_vn} giá rẻ bất ngờ,"',
            '[7.5-10.0s] "bấm ngay vào giỏ hàng góc trái kiểm tra liền giúp em nhé."',
        ),
    ]

    scene2_templates = [
        (
            f'[0.0-3.6s] "Giá hôm nay không phải là {high1} đâu, không phải {high2}, {ceil_k} cũng không luôn."',
            '[3.6-6.2s] "Mà mỗi một tài khoản các bác sẽ nhìn thấy một giá khác nhau nha."',
            f'[6.2-10.0s] "Bấm tay giỏ hàng góc trái, thấy chưa tới {ceil_k} thì săn liền luôn nha."',
        ),
        (
            f'[0.0-3.6s] "Giá không phải là {high1} đâu, không phải {high2}, {ceil_k} cũng không luôn."',
            '[3.6-6.2s] "Mà mỗi tài khoản các bác sẽ thấy một mức giá khác nhau nha."',
            f'[6.2-10.0s] "Các bác bấm giỏ hàng góc trái, nếu thấy dưới {ceil_k} săn liền giúp em ạ."',
        ),
        (
            f'[0.0-3.6s] "Giá hôm nay không phải {high1}, không phải {high2}, {ceil_k} cũng không luôn."',
            '[3.6-6.2s] "Tùy từng tài khoản mà các bác sẽ nhìn thấy mức trợ giá riêng nha."',
            f'[6.2-10.0s] "Cho nên bấm giỏ hàng góc trái, thấy dưới {ceil_k} là chốt đơn liền tay ạ."',
        ),
    ]
    scene3_closings = [
        '[7.0-10.0s] "Mua tại video này em còn hỗ trợ miễn ship tận nhà nữa nhá."',
        '[7.0-10.0s] "Ưu đãi chớp nhoáng hôm nay thôi, hết suất là về giá gốc đó ạ."',
        '[7.0-10.0s] "Vì đã được trợ giá rồi, chốt ngay em còn miễn ship tận nhà nhá."',
    ]
    hook_styles = [
        "Cái Này Là Cho Nhé",
        "Giá Sốc Bái Phục",
        "Mỗi TK Săn 1 Lần",
        "Cam Kết Trải Nghiệm",
        "Báo Động Giá Xưởng",
        "Khoan Vội Lướt",
    ]

    variants = []
    for i in range(6):
        h1, h2, h3 = hook_templates[i % len(hook_templates)]
        s2_1, s2_2, s2_3 = scene2_templates[i % len(scene2_templates)]
        u1, u2 = usp_pairs[i % len(usp_pairs)]
        s3_1 = f'[0.0-3.6s] "{u1}"'
        s3_2 = f'[3.6-7.0s] "{u2}"'
        s3_3 = scene3_closings[i % len(scene3_closings)]
        variants.append({
            "hook_style": hook_styles[i % len(hook_styles)],
            "scene1": [h1, h2, h3],
            "scene2": [s2_1, s2_2, s2_3],
            "scene3": [s3_1, s3_2, s3_3],
        })

    return {
        "clean_spoken_name": short_vn,
        "prod_type_en": prod_type_en,
        "prod_scale_en": prod_scale_en,
        "source": "fallback",
        "variants": variants,
    }


_BANNED_ROBOTIC_PHRASES = (
    "cơ hội vàng",
    "sở hữu giá tốt nhất",
    "hệ thống trợ giá ngẫu nhiên",
    "hệ thống tự động trợ giá ngẫu nhiên",
    "bấm giỏ hàng xem giá chuẩn",
    "tối ưu trải nghiệm",
    "đáp ứng mọi nhu cầu",
    "không thể bỏ lỡ cơ hội",
    "làm con chó",
    "ăn cứt",
)


def _normalize_timed_lines(raw_lines, scene_num: int):
    if not isinstance(raw_lines, list) or len(raw_lines) != 3:
        return None
    default_slots = (
        ("[0.0-3.7s]", "[3.7-7.0s]", "[7.0-10.0s]")
        if scene_num == 3
        else ("[0.0-3.6s]", "[3.6-7.2s]", "[7.2-10.0s]")
    )
    out = []
    for idx, ln in enumerate(raw_lines):
        raw_s = str(ln or "").strip()
        if not raw_s:
            return None
        m = re.match(r"^(\[[^\]]+\])\s*(.*)$", raw_s)
        slot = m.group(1) if m else default_slots[idx]
        spoken = (m.group(2) if m else raw_s).strip().strip('"“”')
        if any(ch in spoken for ch in ("(", ")", "[", "]", "【", "】", "=", "\ufe0f")):
            return None
        if re.search(r"\b[A-ZÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚĂĐĨŨƠƯẠ-Ỹ]{4,}\s+[A-ZÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚĂĐĨŨƠƯẠ-Ỹ]{4,}", spoken):
            return None
        spoken = _clean_spoken_vn_text(spoken).strip('"“” ')
        if not spoken:
            return None
        out.append(f'{slot} "{spoken}"')

    joined = " ".join(re.sub(r"^\[[^\]]+\]\s*", "", x).strip().strip('"') for x in out)
    low_j = joined.lower()
    if any(bp in low_j for bp in _BANNED_ROBOTIC_PHRASES):
        return None
    if scene_num == 2:
        if not ("không phải" in low_j and "tài khoản" in low_j and "giỏ hàng" in low_j):
            return None
    w_cnt = _count_spoken_words_vn(joined)
    if w_cnt < 36 or w_cnt > 56:
        return None
    return out


def _validate_ai_script_payload(data: dict, pname: str):
    if not isinstance(data, dict):
        return None
    clean_name = _clean_spoken_vn_text(str(data.get("clean_spoken_name") or "")).strip(" ,.-")
    if not clean_name or len(clean_name.split()) < 2 or len(clean_name.split()) > 11:
        return None
    if any(ch in clean_name for ch in ("(", ")", "[", "]", "【", "】", "=", "\ufe0f")):
        return None
    if re.search(r"\b(\d+)\s*(?:trong|in)\s*1\b", str(pname or ""), flags=re.I):
        if re.search(r"\b\d+$", clean_name) and not re.search(r"\b\d+\s*(?:trong|in)\s*1$", clean_name, flags=re.I):
            return None

    raw_variants = data.get("variants")
    if not isinstance(raw_variants, list) or len(raw_variants) < 3:
        return None

    valid_variants = []
    for var in raw_variants[:8]:
        if not isinstance(var, dict):
            continue
        s1 = _normalize_timed_lines(var.get("scene1"), 1)
        s2 = _normalize_timed_lines(var.get("scene2"), 2)
        s3 = _normalize_timed_lines(var.get("scene3"), 3)
        if not (s1 and s2 and s3):
            continue
        if re.search(r"\b(\d+)\s*(?:trong|in)\s*1\b", str(pname or ""), flags=re.I):
            s1_joined = " ".join(s1).lower()
            if re.search(r"mùa đông\s+3(?!\s+trong\s+1)", s1_joined):
                continue
        valid_variants.append({
            "hook_style": str(var.get("hook_style") or f"Kịch bản {len(valid_variants) + 1}").strip(),
            "scene1": s1,
            "scene2": s2,
            "scene3": s3,
        })

    if len(valid_variants) < 3:
        return None

    prod_type_en = str(data.get("prod_type_en") or "").strip()
    prod_scale_en = str(data.get("prod_scale_en") or "").strip()
    if len(prod_type_en) < 8 or not prod_type_en.isascii():
        prod_type_en = ""
    if len(prod_scale_en) < 12 or not prod_scale_en.isascii():
        prod_scale_en = ""

    return {
        "clean_spoken_name": clean_name,
        "prod_type_en": prod_type_en,
        "prod_scale_en": prod_scale_en,
        "variants": valid_variants,
    }


def _load_skill_script_guide() -> str:
    kb_path = os.path.join(TEMPLATE_DIR, "KICH_BAN.md")
    if os.path.isfile(kb_path):
        try:
            with open(kb_path, "r", encoding="utf-8") as f:
                return f.read()[:7000]
        except Exception:
            pass
    return ""


def _generate_ai_scripts_via_cliproxy(
    pname: str,
    desc: str,
    price_k: str,
    ceil_k: str,
    high1: str,
    high2: str,
    num_variants: int = 6,
):
    """Gọi LLM flagship qua CLIProxy (:8317) bám theo Skill KICH_BAN.md để viết kịch bản năng lượng cao, chuẩn nhịp 42-48 từ."""
    if os.environ.get("NHXUONG_DISABLE_AI_SCRIPT", "").strip() == "1":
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
    skill_guide = _load_skill_script_guide()

    sys_prompt = (
        "Bạn là Đạo diễn Kịch bản Affiliate Thực Chiến TikTok Shop (Template Nhà Xưởng 30s = 3 cảnh × 10s, giọng nhanh năng lượng ~4,7 từ/giây).\n"
        "TUÂN THỦ TUYỆT ĐỐI SKILL & CÁC VÍ DỤ CHUẨN VÀNG DƯỚI ĐÂY:\n"
        f"{skill_guide}\n\n"
        "NHIỆM VỤ: Trả về DUY NHẤT 1 JSON object hợp lệ (KHÔNG markdown code fence, KHÔNG giải thích ngoài JSON) theo cấu trúc:\n"
        "{\n"
        '  "clean_spoken_name": "tên sản phẩm tiếng Việt ĐẦY ĐỦ Ý NGHĨA, tự nhiên khi đọc thành lời",\n'
        '  "prod_type_en": "short accurate English visual description of the exact physical product for 2K photo prompt",\n'
        '  "prod_scale_en": "accurate English hand-held proportion scale sentence (not oversized)",\n'
        '  "variants": [\n'
        "    {\n"
        '      "hook_style": "Tên góc hook",\n'
        '      "scene1": ["[0.0-3.5s] \\"...\\"", "[3.5-7.6s] \\"...\\"", "[7.6-10.0s] \\"...\\""],\n'
        '      "scene2": ["[0.0-3.6s] \\"...\\"", "[3.6-6.0s] \\"...\\"", "[6.0-10.0s] \\"...\\""],\n'
        '      "scene3": ["[0.0-3.7s] \\"...\\"", "[3.7-7.0s] \\"...\\"", "[7.0-10.0s] \\"...\\""]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "LUẬT THÉP BẮT BUỘC (VI PHẠM SẼ BỊ TỪ CHỐI):\n"
        f"1. Sinh ĐÚNG {num_variants} biến thể trong `variants` với 6 góc Hook ĐA DẠNG GIỮ NGUYÊN PHONG CÁCH CHỐT ĐƠN ĐỜI THƯỜNG:\n"
        "   - Biến thể 1 (Hook A): \"Cái này là cho các bác này, cái này là cho nha, sàn cho chứ bán buôn gì nữa, không lấy một đồng lời lãi nào luôn...\"\n"
        f"   - Biến thể 2 (Hook C): \"{price_k} cho nguyên siêu phẩm ... này các bác ơi. Ở đâu bán cái giá đó thì em cũng đến bái phục luôn, tận xưởng không thể rẻ vậy được...\"\n"
        "   - Biến thể 3 (Hook B): \"Cái này là mỗi tài khoản săn được một lần, chỉ săn được một lần với giá rẻ thế này thôi các bác ơi...\"\n"
        "   - Biến thể 4 (Hook D): Đánh thẳng nỗi đau thực tế người dùng SP + cam kết trải nghiệm mạnh (KHÔNG dùng từ thô tục 'làm con chó'/'ăn cứt').\n"
        "   - Biến thể 5 (Hook E): Báo động giá xưởng lô mới xuất kho không qua trung gian.\n"
        "   - Biến thể 6 (Hook F): Khoan vội lướt qua clip này kẻo tiếc hùi hụi nha.\n"
        "2. NGÂN SÁCH TỪ NGHIÊM NGẶT (CỰC KỲ QUAN TRỌNG): Mỗi dòng câu [0.0-...], [...-...], [...-10.0s] chỉ dài **13–16 TỪ**, sao cho TỔNG MỖI CẢNH (scene1, scene2, scene3) NẰM TRONG **42–48 TỪ NÓI PHÁT ÂM** (tối thiểu 40, TUYỆT ĐỐI KHÔNG vượt 52 từ!). CẤM viết 55–65 từ như trước!\n"
        "3. `clean_spoken_name` CHỈ lấy **TÊN CỐT LÕI NGẮN GỌN ĐỦ NGHĨA (4–9 TỪ)** — bỏ sạch mã SKU/model (`DKL-C15G1`), tag shop `[KOC]/[MC]/【...】`, () và chuỗi thông số dài phía sau, NHƯNG giữ cụm định danh quan trọng ('2 trong 1', '3 trong 1'). "
        "VD: 'Bếp nướng lẩu điện đa năng 3L Bear DKL-C15G1 - 2 trong 1 - Mâm nhiệt chống dính' -> clean_spoken_name='bếp nướng lẩu điện đa năng 2 trong 1'; "
        "'Mũ Lông Giữ Ấm Mùa Đông 3 Trong 1, Che Đầu Tai Mặt Cổ...' -> clean_spoken_name='mũ lông giữ ấm mùa đông 3 trong 1'.\n"
        "4. `scene1`: Nói gọn `clean_spoken_name` + năng lượng bùng nổ đúng Hook tương ứng + mời bấm giỏ hàng.\n"
        f"5. `scene2`: KHÓA CỨNG thang giá giảm dần `{high1}` -> `{high2}` -> `{ceil_k}`: "
        f"\"Giá hôm nay không phải là {high1} đâu, không phải {high2}, {ceil_k} cũng không luôn.\" -> \"Mà mỗi một tài khoản các bác sẽ nhìn thấy một giá khác nhau nha.\" -> \"Bấm tay vào giỏ hàng góc trái, thấy giá chưa tới {ceil_k} thì săn liền luôn nha.\" "
        "Giữ nguyên mốc số gọn như `300`, `200`, `140K`, `2 triệu rưỡi`, `1 triệu 7` (KHÔNG viết dài thành 'hai trăm chín mươi', 'một trăm bốn mươi ki').\n"
        "6. `scene3`: 6 biến thể PHẢI có 6 cách kể `scene3` KHÁC NHAU! Bung hết CHI TIẾT ĐẮT GIÁ từ tên & mô tả SP ('Nguyên một...', dung tích 3 lít, mâm nhiệt chống dính, che đầu tai mặt cổ, công dụng thực tế) giữ trọn trong **27–33 từ**, rồi chốt bằng 1 trong 2 câu chốt: \"Mua tại video này em còn hỗ trợ miễn ship tận nhà nữa nhá.\" hoặc \"Ưu đãi chớp nhoáng hôm nay thôi, hết suất là về giá gốc đó ạ.\" (tổng 42–48 từ).\n"
        "7. TUYỆT ĐỐI CẤM văn quảng cáo sáo rỗng ('Chớp lấy cơ hội vàng', 'sở hữu giá tốt nhất', 'hệ thống trợ giá ngẫu nhiên', 'bấm giỏ hàng xem giá chuẩn'), CẤM 'TikTok/Shopee/Lazada/100%/chữa bệnh/nhất thế giới', CẤM từ thô tục, chữ IN HOA cả cụm, ngoặc, emoji."
    )
    user_prompt = (
        f"Tên sản phẩm gốc: {str(pname or '').strip()}\n"
        f"Giá hiện tại (~): {price_k}\n"
        f"Thang giá Scene 2 BẮT BUỘC (từ cao xuống thấp): high1={high1} -> high2={high2} -> ceil_k={ceil_k}\n"
        f"Mô tả sản phẩm:\n{str(desc or '')[:1600]}"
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
                "temperature": 0.6,
                "max_tokens": 8192,
            }
            req = urllib.request.Request(
                clip_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
            content = (((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE).strip()
            m_json = re.search(r"\{[\s\S]*\}", content)
            parsed = json.loads(m_json.group(0) if m_json else content)
            validated = _validate_ai_script_payload(parsed, pname)
            if validated:
                validated["source"] = f"cliproxy:{model_name}"
                return validated
        except Exception:
            continue
    return None


def _resolve_product_scripts_pack(
    pname: str,
    desc: str,
    price_k: str,
    ceil_k: str,
    high1: str,
    high2: str,
    use_ai: bool = True,
) -> dict:
    """Ưu tiên sinh kịch bản bằng AI CLIProxy theo Skill; fallback bộ quy tắc thông minh khi offline."""
    fallback = _build_fallback_script_variants(pname, desc, price_k, ceil_k, high1, high2)
    if not use_ai:
        return fallback
    ai_res = _generate_ai_scripts_via_cliproxy(pname, desc, price_k, ceil_k, high1, high2, num_variants=6)
    if not ai_res:
        return fallback
    if not ai_res.get("prod_type_en"):
        ai_res["prod_type_en"] = fallback["prod_type_en"]
    if not ai_res.get("prod_scale_en"):
        ai_res["prod_scale_en"] = fallback["prod_scale_en"]
    return ai_res


def _atomic_write_json(path: str, obj: dict) -> None:
    tmp_path = f"{path}.tmp.{os.getpid()}"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def generate_project_from_template(
    pid: str,
    pdir: str,
    info_data: dict,
    characters_data: dict,
    videos_per_character: int = None,
    primary_product_refs: list = None,
    slide_overlay_files: list = None,
) -> dict:
    """
    Sinh prompts.json và spec_v*.json trong thư mục projects/<pid>/ theo Template Nhà Xưởng.
    Ưu tiên gọi LLM qua CLIProxy (:8317) bám theo Skill KICH_BAN.md; fallback thông minh khi offline.
    """
    cfg = load_template_config()
    scene_actions = cfg.get("scene_actions", {})
    char_presets_map = cfg.get("character_presets", {})

    os.makedirs(pdir, exist_ok=True)
    prod_img_dir = os.path.join(pdir, "product_images")
    os.makedirs(prod_img_dir, exist_ok=True)

    auto_primary, auto_slides = select_best_product_images(prod_img_dir)
    primary_refs = primary_product_refs if primary_product_refs else auto_primary
    slide_overlays = slide_overlay_files if slide_overlay_files else auto_slides

    pname = (
        info_data.get("name")
        or info_data.get("title")
        or info_data.get("product_name")
        or f"Sản phẩm {pid}"
    )
    desc = info_data.get("description") or ""
    price_raw = info_data.get("price") or info_data.get("price_str") or "69.000₫"

    price_k, ceil_k, high1, high2 = _parse_price_k(price_raw)
    script_pack = _resolve_product_scripts_pack(pname, desc, price_k, ceil_k, high1, high2, use_ai=True)
    prod_type_en = script_pack["prod_type_en"]
    prod_scale_en = script_pack["prod_scale_en"]
    variants_pool = script_pack["variants"]

    chars_dict = characters_data.get("characters", {})
    voices_dict = characters_data.get("voices", {})
    default_vpc = int(
        videos_per_character
        or characters_data.get("default_videos_per_character")
        or cfg.get("default_videos_per_character", 3)
    )

    videos_json = {}
    enabled_chars = [
        (ck, cval)
        for ck, cval in chars_dict.items()
        if cval.get("enabled", True) is not False
    ]
    if not enabled_chars:
        enabled_chars = list(chars_dict.items())

    global_var_counter = 0
    for char_idx, (ck, cval) in enumerate(enabled_chars):
        char_vpc = int(
            videos_per_character
            if videos_per_character is not None
            else cval.get("videos_per_character", default_vpc)
        )
        char_vpc = max(1, min(5, char_vpc))
        voice_key = cval.get("default_voice", ck)
        v_obj = voices_dict.get(voice_key, {})
        voice_id = cval.get("voice_id") or v_obj.get("voice_id", "")
        voice_name = cval.get("voice_name") or v_obj.get("name", "")
        voice_region = cval.get("voice_region") or v_obj.get("region", "north")
        voice_gender = cval.get("voice_gender") or v_obj.get("gender", "female")
        voice_prompt_en = cval.get("voice_prompt_en") or v_obj.get("voice_prompt_en", "")
        char_id = cval.get("character_id", "")
        proj_id = cval.get("project_id", "")
        raw_app_en = cval.get("appearance_en") or (
            "beautiful 23-year-old Vietnamese/East Asian woman with refined symmetrical facial features, fair rosy dewy Douyin glass-skin with visible natural pores, expressive dark-brown eyes, thin black-framed anti-reflective glasses, voluminous shoulder-length layered glossy black hair with airy see-through bangs"
            if "nv1" in ck.lower()
            else "gorgeous 23-year-old Vietnamese/East Asian woman with refined symmetrical V-line face, radiant fair rosy dewy Douyin glass-skin with visible natural pores, wavy dark-brown hair in a high ponytail with pastel hair clips, no glasses"
        )
        appearance_en = re.sub(
            r",?\s*\bwearing\s+(?:a|an)\s+(?:crisp|fitted|tailored|chic|smart|modern|elegant|casual)\b.*$",
            "",
            raw_app_en,
            flags=re.I,
        ).strip(" ,.")

        presets = char_presets_map.get(ck) or char_presets_map.get("nv1" if char_idx % 2 == 0 else "nv2", [])

        for v_idx in range(1, char_vpc + 1):
            global_var_counter += 1
            preset = presets[(v_idx - 1) % len(presets)] if presets else {}
            if ck == "nv1" and v_idx <= 5:
                vkey = f"v{(v_idx - 1) * 2 + 1}"
            elif ck == "nv2" and v_idx <= 5:
                vkey = f"v{v_idx * 2}"
            else:
                vkey = f"{ck}_v{v_idx}"

            char_v = f"{ck}_v{v_idx}"
            hook_title = preset.get("hook_title") or f"{ck.upper()} - Kịch bản {v_idx}"
            style_label = preset.get("style") or "Xưởng sản xuất & Kiểm định chất lượng"
            outfit_en = preset.get("outfit_en") or "wearing a chic open tailored blazer over a fitted soft ribbed knit top"
            setting_en = preset.get("setting_en") or "standing behind a clean display worktable in a bright modern manufacturing and inspection facility with creamy background bokeh"

            ref_img_prompt = build_hyper_realistic_ref_prompt(
                ck=ck,
                appearance_en=appearance_en,
                outfit_en=outfit_en,
                setting_en=setting_en,
                prod_type_en=prod_type_en,
                prod_scale_en=prod_scale_en,
                gender=voice_gender,
            )

            sc_pack = variants_pool[(global_var_counter - 1) % len(variants_pool)]
            raw_scenes = [
                (1, f"{vkey}_s1", f"{vkey}_s1.mp4", _adapt_dialect_lines(sc_pack["scene1"], voice_region)),
                (2, f"{vkey}_s2", f"{vkey}_s2.mp4", _adapt_dialect_lines(sc_pack["scene2"], voice_region)),
                (3, f"{vkey}_s3", f"{vkey}_s3.mp4", _adapt_dialect_lines(sc_pack["scene3"], voice_region)),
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
                v_prompt = make_video_prompt(
                    sc_num,
                    timed_lines,
                    scene_actions,
                    voice_prompt_en=voice_prompt_en,
                    prod_type_en=prod_type_en,
                    style_label=setting_en or style_label,
                )
                scenes_list.append({
                    "id": sc_id,
                    "file": sc_file,
                    "words": total_w,
                    "prompt": v_prompt,
                    "include_prod_uuid_in_video": True,
                })
                spec_scenes.append({
                    "file": sc_file,
                    "words": total_w,
                    "phrases": phrases,
                })

            ref_img_name = f"{vkey}-refimg.jpg"
            videos_json[vkey] = {
                "char_v": char_v,
                "character": ck,
                "hook_title": hook_title,
                "style": style_label,
                "template_id": cfg.get("id", "nha_xuong"),
                "template_name": cfg.get("folder_name", "Nhà Xưởng"),
                "character_id": char_id,
                "project_id": proj_id,
                "voice_id": voice_id,
                "voice_name": voice_name,
                "ref_image": ref_img_name,
                "ref_image_prompt": ref_img_prompt,
                "primary_product_refs": primary_refs,
                "slide_overlay_files": slide_overlays,
                "scenes": scenes_list,
            }

            spec_obj = {
                "scenes": spec_scenes,
                "overlays": [os.path.join("product_images", f) for f in slide_overlays],
                "output": f"{pid}_{char_v}.mp4",
            }
            _atomic_write_json(os.path.join(pdir, f"spec_{vkey}.json"), spec_obj)

    prompts_obj = {
        "product_id": pid,
        "product_name": pname,
        "clean_spoken_name": script_pack["clean_spoken_name"],
        "script_source": script_pack["source"],
        "template_id": cfg.get("id", "nha_xuong"),
        "template_name": cfg.get("folder_name", "Nhà Xưởng"),
        "videos_per_character": default_vpc,
        "primary_product_refs": primary_refs,
        "slide_overlay_files": slide_overlays,
        "ref_img_prompt_nv1": videos_json.get("v1", {}).get("ref_image_prompt", ""),
        "ref_img_prompt_nv2": videos_json.get("v2", {}).get("ref_image_prompt", ""),
        "videos": videos_json,
    }
    _atomic_write_json(os.path.join(pdir, "prompts.json"), prompts_obj)

    return prompts_obj


def refresh_unrendered_scripts_for_product(
    pid: str,
    pdir: str,
    use_ai: bool = True,
    characters_data: dict = None,
) -> dict:
    """Làm mới lời thoại + model Omni 1.1 Flash CHỈ cho các phân cảnh chưa render (.mp4 chưa có hoặc <= 50KB).

    Giữ nguyên 100% các phân cảnh đã render, ảnh Ref 2K, flow_refs_state.json và video final đã xuất.
    """
    prompts_path = os.path.join(pdir, "prompts.json")
    if not os.path.isfile(prompts_path):
        return {"ok": False, "pid": pid, "error": "missing_prompts_json"}

    with open(prompts_path, "r", encoding="utf-8") as f:
        prompts_obj = json.load(f)

    videos_map = prompts_obj.get("videos") or {}
    if not videos_map:
        return {"ok": False, "pid": pid, "error": "empty_videos"}

    unrendered_targets = []
    rendered_skipped = 0
    for vkey, vcfg in videos_map.items():
        if not isinstance(vcfg, dict):
            continue
        for sc in vcfg.get("scenes") or []:
            if not isinstance(sc, dict):
                continue
            sc_file = str(sc.get("file") or f"{sc.get('id', '')}.mp4")
            mp4_abs = os.path.join(pdir, sc_file)
            if os.path.isfile(mp4_abs) and os.path.getsize(mp4_abs) > 50000:
                rendered_skipped += 1
            else:
                unrendered_targets.append((vkey, sc))

    if not unrendered_targets:
        return {
            "ok": True,
            "pid": pid,
            "updated_scenes": 0,
            "rendered_skipped": rendered_skipped,
            "source": "skipped_all_rendered",
        }

    info_data = {}
    for cand_info in (os.path.join(pdir, "product_images", "info.json"), os.path.join(pdir, "info.json")):
        if os.path.isfile(cand_info):
            try:
                with open(cand_info, "r", encoding="utf-8") as f_inf:
                    info_data = json.load(f_inf)
                if info_data:
                    break
            except Exception:
                pass

    if characters_data is None:
        vc_path = os.path.join(WS_ROOT, "flow_final_pipeline", "voices_and_characters.json")
        if os.path.isfile(vc_path):
            try:
                with open(vc_path, "r", encoding="utf-8") as f_vc:
                    characters_data = json.load(f_vc)
            except Exception:
                characters_data = {}
        else:
            characters_data = {}

    pname = (
        info_data.get("name")
        or info_data.get("title")
        or prompts_obj.get("product_name")
        or f"Sản phẩm {pid}"
    )
    desc = info_data.get("description") or ""
    price_raw = info_data.get("price") or info_data.get("price_str") or "69.000₫"
    price_k, ceil_k, high1, high2 = _parse_price_k(price_raw)
    script_pack = _resolve_product_scripts_pack(pname, desc, price_k, ceil_k, high1, high2, use_ai=use_ai)
    variants_pool = script_pack["variants"]

    chars_dict = (characters_data or {}).get("characters", {})
    voices_dict = (characters_data or {}).get("voices", {})
    voice_marker_re = re.compile(
        r"(then stay silent:\s*\n)([\s\S]*?)(\n\s*\n\s*(?:No on-screen text|No background music|Negative:|$))"
    )

    updated_scenes = 0
    for var_idx, (vkey, vcfg) in enumerate(videos_map.items()):
        if not isinstance(vcfg, dict):
            continue
        ck = str(vcfg.get("character") or "").strip()
        cval = chars_dict.get(ck, {})
        voice_key = cval.get("default_voice", ck)
        v_obj = voices_dict.get(voice_key, {})
        voice_region = cval.get("voice_region") or v_obj.get("region") or "north"

        sc_pack = variants_pool[var_idx % len(variants_pool)]
        scene_lines_map = {
            1: _adapt_dialect_lines(sc_pack["scene1"], voice_region),
            2: _adapt_dialect_lines(sc_pack["scene2"], voice_region),
            3: _adapt_dialect_lines(sc_pack["scene3"], voice_region),
        }

        spec_updates = {}
        for sc_pos, sc in enumerate(vcfg.get("scenes") or [], 1):
            if not isinstance(sc, dict):
                continue
            sc_file = str(sc.get("file") or f"{sc.get('id', '')}.mp4")
            mp4_abs = os.path.join(pdir, sc_file)
            if os.path.isfile(mp4_abs) and os.path.getsize(mp4_abs) > 50000:
                continue

            mk_old = str(sc.get("model_key") or "").strip().lower()
            if mk_old and not mk_old.startswith("abra_"):
                sc.pop("model_key", None)

            m_snum = re.search(r"_s(\d+)$", str(sc.get("id") or ""))
            sc_num = int(m_snum.group(1)) if m_snum else sc_pos
            if sc_num not in scene_lines_map:
                sc_num = ((sc_pos - 1) % 3) + 1
            timed_lines = scene_lines_map[sc_num]
            joined_dialogue = " ".join(
                re.sub(r"^\[[^\]]+\]\s*", "", ln).strip().strip('"')
                for ln in timed_lines
            )
            phrases = _split_into_karaoke_phrases(joined_dialogue, max_chars=28)
            total_w = sum(w for _, w in phrases)
            voice_block = "\n".join(timed_lines)

            old_prompt = str(sc.get("prompt") or "")
            new_prompt, n_sub = voice_marker_re.subn(
                lambda m: m.group(1) + voice_block + m.group(3),
                old_prompt,
                count=1,
            )
            if n_sub > 0:
                sc["prompt"] = new_prompt
                sc["words"] = total_w
                updated_scenes += 1
                spec_updates[sc_file] = (total_w, phrases)

        if spec_updates:
            spec_path = os.path.join(pdir, f"spec_{vkey}.json")
            if os.path.isfile(spec_path):
                try:
                    with open(spec_path, "r", encoding="utf-8") as f_sp:
                        spec_obj = json.load(f_sp)
                    spec_changed = False
                    for sp_sc in spec_obj.get("scenes") or []:
                        if isinstance(sp_sc, dict) and sp_sc.get("file") in spec_updates:
                            tw, ph = spec_updates[sp_sc["file"]]
                            sp_sc["words"] = tw
                            sp_sc["phrases"] = ph
                            spec_changed = True
                    if spec_changed:
                        _atomic_write_json(spec_path, spec_obj)
                except Exception:
                    pass

    if updated_scenes > 0:
        prompts_obj["clean_spoken_name"] = script_pack["clean_spoken_name"]
        prompts_obj["script_source"] = script_pack["source"]
        _atomic_write_json(prompts_path, prompts_obj)

    return {
        "ok": True,
        "pid": pid,
        "clean_spoken_name": script_pack["clean_spoken_name"],
        "source": script_pack["source"],
        "updated_scenes": updated_scenes,
        "rendered_skipped": rendered_skipped,
    }
