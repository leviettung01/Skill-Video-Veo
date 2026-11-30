# -*- coding: utf-8 -*-
"""
🩺 Generator cho Template #007 "Sức khoẻ_TPCN" (`Template/Sức khoẻ_TPCN/generator.py`)
-------------------------------------------------------------------------------------
- Phân tích thông tin sản phẩm Sức khoẻ / Thực phẩm chức năng / Trà thảo mộc / Dược mỹ phẩm (`info.json` + `product_images/`).
- Dùng OpenCV nhận diện khuôn mặt để TỰ ĐỘNG LOẠI BỎ các ảnh quảng cáo có mặt người mẫu khác khỏi `primary_product_refs`
  và `slide_overlay_files`, chọn đúng ảnh lọ/hộp đơn chiếc sạch nét làm khóa tham chiếu sản phẩm 100%.
- Hỗ trợ công tắc tích chọn `enable_comment_hook` (Có / Không):
    + Khi bật (`True`): Tự tạo Card Rep Comment TikTok chuẩn `tokcomment.com` (tên + avatar ngẫu nhiên) và mở đầu Cảnh 1
      bằng việc đọc câu hỏi thực tế của khách rồi giải đáp trực diện.
    + Khi tắt (`False`): Mở đầu trực tiếp bằng Hook xoáy vào triệu chứng/nỗi đau khách hàng.
- Viết kịch bản 4 phân cảnh × 10s nối câu xuyên suốt từ đầu tới cuối (40–45 âm tiết/cảnh, chuẩn Policy Sức khoẻ TikTok Shop),
  khóa tư thế đầu-cuối (Anchor Pose) và kích hoạt hậu kỳ `postprocess_speech_continuity = True` trong `spec_*.json`.
"""

from __future__ import annotations

import glob
import html
import json
import os
import re
import shutil
import sys
from PIL import Image

TEMPLATE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(TEMPLATE_DIR, "template_config.json")
WS_ROOT = os.path.abspath(os.path.join(TEMPLATE_DIR, "..", ".."))
SCRIPTS_DIR = os.path.join(WS_ROOT, "flow_final_pipeline", "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

try:
    from tiktok_comment_card import render_tiktok_comment_card
except Exception:
    render_tiktok_comment_card = None


HEALTH_POLICY_REPL = (
    (r"\btiktok\s*shop\b", "kênh"),
    (r"\btiktok\b", "kênh"),
    (r"\bshopee\b", "cửa hàng"),
    (r"\blazada\b", "cửa hàng"),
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


def _atomic_write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def sanitize_health_spoken_vn(text: str) -> str:
    s = html.unescape(str(text or ""))
    s = re.sub(r"[\u2600-\u27bf\ufe0f\u200d📌🔥💥✅🎁🚚✨⭐⚠️❤️👉👇💊🌿]+", " ", s)
    for pat, repl in HEALTH_POLICY_REPL:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _count_token_syllables(w: str) -> int:
    wu = str(w or "").strip().upper().strip(",.;:!?\"'()[]")
    if not wu:
        return 0
    if wu in ("DRVITALITY", "DR.VITALITY"):
        return 5
    if wu in ("LYCOPENE", "ORNITHINE", "METHIONINE", "ASPARTATE", "NIACINAMIDE"):
        return 4
    if wu in ("OMEGA", "BIOTIN", "COLYTIS", "LIVESPO"):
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


def _split_into_karaoke_phrases(dialogue: str, max_chars: int = 28) -> list[list]:
    clean = re.sub(r"[\"“”]", "", str(dialogue or ""))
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
    valid = [os.path.basename(p) for p in jpgs if os.path.isfile(p) and os.path.getsize(p) > 2500 and "clean" not in os.path.basename(p).lower()]
    if not valid:
        return (["prod_1.jpg"], ["prod_1.jpg"])

    face_free = []
    for bn in valid:
        if not _has_human_face_cv2(os.path.join(prod_img_dir, bn)):
            face_free.append(bn)

    pool = face_free if face_free else valid

    # Ưu tiên ảnh đơn chính diện ít chữ phụ nhất cho primary_ref (ví dụ prod_7 / prod_6 / prod_1 trong nhóm không mặt người)
    # Đo mật độ vùng trung tâm hoặc ưu tiên ảnh hero sạch
    primary_pick = pool[0]
    for cand_hero in pool:
        # Nếu prod_1 có mặt người đã bị loại, các ảnh giữa/cuối như prod_7 (hero bottle) hoặc prod_2 rất sạch
        if cand_hero in ("prod_7.jpg", "prod_1.jpg"):
            primary_pick = cand_hero
            if cand_hero == "prod_1.jpg":
                break

    # Slide overlays ưu tiên các tấm infographic thành phần, hàm lượng, liều dùng (prod_2, prod_3, prod_4, prod_6, prod_8)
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
    if any(k in txt for k in ("trà", "túi lọc", "mộc trà", "thảo mộc")):
        return "herbal wellness tea box"
    if any(k in txt for k in ("serum", "tinh chất", "nhỏ giọt")):
        return "dropper serum bottle"
    if any(k in txt for k in ("kem", "bôi", "dưỡng")):
        return "skincare cream jar"
    if any(k in txt for k in ("ống uống", "bào tử", "colytis", "livespo")):
        return "probiotic supplement box"
    if any(k in txt for k in ("viên nén", "viên uống", "60 viên", "chai", "lọ", "liver", "omega")):
        return "compact dark supplement bottle with white cap"
    return "health supplement package"


def build_health_continuous_script(
    title: str,
    desc: str,
    price_raw,
    enable_comment_hook: bool = True,
    variant_idx: int = 1,
) -> dict:
    """
    Sinh kịch bản tư vấn Sức khoẻ / TPCN 4 phân cảnh × 10s nói liền một mạch từ đầu đến cuối
    (41–45 âm tiết/cảnh, câu trước nối mượt sang câu sau, chuẩn Policy Sức khoẻ TikTok Shop).
    """
    txt = f"{title or ''} {desc or ''}".lower()

    # 1. Nhóm Hỗ trợ Gan / Thanh lọc / Giải độc (VD: DrVitality Liver Health 1738158146037843775)
    if any(k in txt for k in ("gan", "liver", "kế sữa", "thanh lọc", "mát gan", "milk thistle")):
        brand_spoken = "DrVitality" if "vitality" in txt else "thảo mộc mát gan"
        has_kessua = "kế sữa" in txt or "milk thistle" in txt or "chiết xuất sữa" in txt
        has_nghe = "nghệ" in txt or "turmeric" in txt
        has_sanday = "sắn dây" in txt or "dây sắn" in txt or "ngó sen" in txt

        if variant_idx % 2 == 1:
            comment_card_txt = "Anh hay thức khuya bia rượu, người cứ nóng trong mệt mỏi, có loại nào hỗ trợ gan tốt không em?"
            if enable_comment_hook:
                s1 = [
                    f'[0.0-4.9s] "{comment_card_txt}"',
                    '[4.9-7.6s] "Dạ bác nào hay tiệc tùng, ăn nhiều đồ cay nóng dầu mỡ"',
                    '[7.6-10.0s] "khiến cơ thể bức bối uể oải thì lưu ý ngay giúp em,"',
                ]
            else:
                s1 = [
                    '[0.0-3.5s] "Các bác nào hay thức khuya, tiếp khách bia rượu thường xuyên"',
                    '[3.5-7.0s] "mà người cứ nóng trong nổi mẩn, sáng dậy uể oải đắng miệng,"',
                    '[7.0-10.0s] "đó là dấu hiệu lá gan đang quá tải cần lưu ý ngay,"',
                ]

            ing_line = (
                '[3.4-6.9s] "kế sữa hai trăm năm mươi mi li gam, tinh nghệ và sắn dây,"'
                if (has_kessua and has_nghe)
                else '[3.4-6.9s] "các thảo mộc thanh nhiệt tự nhiên định lượng rất chuẩn xác,"'
            )
            s2 = [
                '[0.0-3.4s] "đừng đợi cơ thể mệt nhoài, các bác chủ động chăm sóc từ bên trong"',
                f'[3.4-7.0s] "với lọ viên uống hỗ trợ chức năng gan {brand_spoken} này nhé,"',
                '[7.0-10.0s] "giúp hỗ trợ thanh lọc và bảo vệ gan để người nhẹ nhõm khoẻ khoắn,"',
            ]
            s3 = [
                '[0.0-3.4s] "điểm đắt giá nhất là mỗi hai viên kết hợp ba chiết xuất thực vật gồm"',
                ing_line,
                '[6.9-10.0s] "cùng nhóm axit amin và lycopene hỗ trợ chống oxy hoá lành tính,"',
            ]
            s4 = [
                '[0.0-3.4s] "cách dùng lại cực kỳ nhàn, mỗi ngày người lớn chỉ uống hai viên,"',
                '[3.4-6.8s] "một lọ sáu mươi viên nén dùng đều đặn trọn vẹn ba mươi ngày,"',
                '[6.8-10.0s] "đang có ưu đãi tốt ở giỏ hàng góc trái, các bác tham khảo ngay nhé."',
            ]
        else:
            comment_card_txt = "Chồng chị hay đi tiếp khách về người mệt lừ, ăn uống kém ngon thì uống lọ giải độc gan này ngày mấy viên em?"
            if enable_comment_hook:
                s1 = [
                    f'[0.0-5.1s] "{comment_card_txt}"',
                    '[5.1-7.7s] "Dạ chị ơi một ngày anh chỉ cần uống đều đặn hai viên nén"',
                    '[7.7-10.0s] "cùng nước lọc sau bữa ăn là rất gọn gàng tiện lợi nhé,"',
                ]
            else:
                s1 = [
                    '[0.0-3.5s] "Đàn ông trung niên hay phải bia rượu tiếp khách, thức khuya làm việc"',
                    '[3.5-7.0s] "rất dễ gặp cảnh nóng bức trong người, ăn đồ dầu mỡ đầy bụng,"',
                    '[7.0-10.0s] "nên việc hỗ trợ lá gan từ sớm là cực kỳ quan trọng nhé,"',
                ]
            s2 = [
                '[0.0-3.5s] "bởi vì dòng viên uống hỗ trợ gan DrVitality công thức chuẩn Úc này"',
                '[3.5-7.0s] "được thiết kế riêng cho người lớn bận rộn muốn bảo vệ chức năng gan,"',
                '[7.0-10.0s] "hỗ trợ cơ thể thanh thoát, ăn ngon ngủ sâu và đỡ mệt mỏi hơn,"',
            ]
            s3 = [
                '[0.0-3.5s] "bảng thành phần ghi rất minh bạch trên vỏ lọ với chiết xuất kế sữa,"',
                '[3.5-7.0s] "kết hợp củ nghệ vàng, sắn dây cùng bộ ba axit amin thiết yếu,"',
                '[7.0-10.0s] "vừa hỗ trợ chống oxy hoá tế bào gan vừa êm dịu dễ hấp thu,"',
            ]
            s4 = [
                '[0.0-3.4s] "một hộp nguyên niêm phong có sẵn sáu mươi viên dùng đủ một tháng,"',
                '[3.4-6.8s] "bảo quản nơi khô thoáng, mang đi làm hay công tác đều rất tiện,"',
                '[6.8-10.0s] "kênh đang trợ giá rất hời ở giỏ hàng góc trái, anh chị đặt sớm nhé."',
            ]

        return {
            "category": "liver_detox",
            "comment_text": comment_card_txt,
            "scene1": s1,
            "scene2": s2,
            "scene3": s3,
            "scene4": s4,
        }

    # 2. Nhóm Mất ngủ / Trà thảo mộc an thần
    if any(k in txt for k in ("mất ngủ", "tâm sen", "lạc tiên", "ngủ ngon", "an thần")):
        comment_card_txt = "Mắt thì nhắm nhưng đầu cứ suy nghĩ trằn trọc đến gần sáng không ngủ được, có cách nào hỗ trợ không em?"
        s1 = (
            [
                f'[0.0-5.0s] "{comment_card_txt}"',
                '[5.0-7.6s] "Dạ bác nào cứ đặt lưng xuống là trằn trọc thao thức,"',
                '[7.6-10.0s] "ngủ chập chờn sáng dậy người uể oải thì lưu ý giúp em nhé,"',
            ]
            if enable_comment_hook
            else [
                '[0.0-3.5s] "Các cô bác nào đêm nằm cứ trằn trọc mãi không vào giấc được,"',
                '[3.5-7.0s] "ngủ không sâu giấc khiến sáng dậy đầu óc cứ lừ đừ mệt mỏi,"',
                '[7.0-10.0s] "thì hãy chăm sóc lại giấc ngủ tự nhiên bằng thảo mộc nhé,"',
            ]
        )
        s2 = [
            '[0.0-3.5s] "mình pha ngay một tách trà thảo mộc ấm trước khi ngủ bốn mươi phút,"',
            '[3.5-7.0s] "hỗ trợ thư giãn thần kinh, giảm căng thẳng để cơn buồn ngủ đến nhẹ nhàng,"',
            '[7.0-10.0s] "sáng thức dậy tinh thần tỉnh táo khoan khoái chứ không hề mệt người,"',
        ]
        s3 = [
            '[0.0-3.5s] "bên trong mỗi túi lọc kết hợp các vị thảo mộc quý như tâm sen,"',
            '[3.5-7.0s] "lạc tiên, thảo quyết minh, đinh lăng và vị ngọt thanh từ cỏ ngọt,"',
            '[7.0-10.0s] "không chứa đường tinh luyện nên cô bác lớn tuổi uống hàng ngày rất yên tâm,"',
        ]
        s4 = [
            '[0.0-3.4s] "dạng túi lọc tiện lợi chỉ cần hãm nước sôi năm phút là dùng ngay,"',
            '[3.4-6.8s] "lưu ý chỉ uống buổi tối để giấc ngủ sâu trọn vẹn tới sáng,"',
            '[6.8-10.0s] "hộp lớn dùng cả tháng giá rất mềm ở giỏ hàng góc trái các bác nhé."',
        ]
        return {"category": "sleep_herbal", "comment_text": comment_card_txt, "scene1": s1, "scene2": s2, "scene3": s3, "scene4": s4}

    # 3. Nhóm Tiêu hoá / Đại tràng / Lợi khuẩn
    if any(k in txt for k in ("tiêu hóa", "tiêu hoá", "đại tràng", "lợi khuẩn", "men vi sinh", "bào tử")):
        comment_card_txt = "Anh cứ ăn đồ lạ hay dầu mỡ vào là bụng sôi ùng ục, đi ngoài lắt nhắt khổ quá, dùng loại này ổn không em?"
        s1 = (
            [
                f'[0.0-5.0s] "{comment_card_txt}"',
                '[5.0-7.6s] "Dạ bác nào hệ tiêu hoá yếu, ăn chút đồ tanh lạnh dầu mỡ"',
                '[7.6-10.0s] "là đầy bụng rối loạn tiêu hoá thì bổ sung lợi khuẩn ngay nhé,"',
            ]
            if enable_comment_hook
            else [
                '[0.0-3.5s] "Cô bác nào bụng dạ yếu, ăn uống thất thường hay bị đầy hơi chướng bụng,"',
                '[3.5-7.0s] "không dám ăn đồ ngon vì sợ rối loạn đường ruột mất cân bằng vi sinh,"',
                '[7.0-10.0s] "thì cần bù đắp ngay lượng lợi khuẩn sống cho hệ tiêu hoá nhé,"',
            ]
        )
        s2 = [
            '[0.0-3.5s] "dòng bào tử lợi khuẩn nồng độ cao này được nghiên cứu chuyên biệt,"',
            '[3.5-7.0s] "giúp hỗ trợ cân bằng hệ vi sinh đường ruột và êm dịu đại tràng,"',
            '[7.0-10.0s] "để các bác ăn uống ngon miệng hơn mà bụng dạ nhẹ nhàng êm ái,"',
        ]
        s3 = [
            '[0.0-3.5s] "nhờ cấu trúc dạng bào tử bền vững nên đi qua môi trường axit dạ dày,"',
            '[3.5-7.0s] "tiến thẳng xuống ruột non và đại tràng để phát huy tác dụng hỗ trợ,"',
            '[7.0-10.0s] "đạt chuẩn sản xuất nghiêm ngặt, người đang dùng kháng sinh cũng uống được,"',
        ]
        s4 = [
            '[0.0-3.4s] "mỗi ngày chỉ cần lắc đều uống trực tiếp hoặc pha cùng nước đun sôi để nguội,"',
            '[3.4-6.8s] "duy trì đều đặn theo liệu trình sẽ thấy đường ruột ổn định rõ rệt,"',
            '[6.8-10.0s] "các bác bấm vào giỏ hàng góc trái màn hình để nhận ưu đãi hôm nay nhé."',
        ]
        return {"category": "digestion", "comment_text": comment_card_txt, "scene1": s1, "scene2": s2, "scene3": s3, "scene4": s4}

    # 4. Mặc định Đa năng cho mọi sản phẩm Sức khoẻ / TPCN / Dược liệu
    clean_t = sanitize_health_spoken_vn(title or "sản phẩm chăm sóc sức khoẻ")
    short_t = " ".join(clean_t.split()[:6])
    comment_card_txt = f"Dạo này anh làm việc hay mệt mỏi uể oải, dùng {short_t} này hàng ngày có dễ uống và hiệu quả không em?"
    s1 = (
        [
            f'[0.0-5.0s] "{comment_card_txt}"',
            '[5.0-7.6s] "Dạ anh chị nào bận rộn, cơ thể hay suy giảm sức bền mệt mỏi"',
            '[7.6-10.0s] "thì việc chủ động bồi bổ từ sớm là cực kỳ cần thiết nhé,"',
        ]
        if enable_comment_hook
        else [
            '[0.0-3.5s] "Bước sang tuổi trung niên cơ thể rất dễ xuống sức, hay mệt mỏi uể oải,"',
            '[3.5-7.0s] "nếu chỉ ăn uống thông thường nhiều khi chưa bù đắp đủ dưỡng chất thiết yếu,"',
            '[7.0-10.0s] "nên các bác hãy chủ động chăm sóc sức khoẻ đều đặn từ bên trong,"',
        ]
    )
    s2 = [
        f'[0.0-3.5s] "trên tay em là dòng {short_t} chính hãng rất được tin dùng,"',
        '[3.5-7.0s] "hỗ trợ bồi bổ cơ thể, tăng cường sức khoẻ bền bỉ nhẹ nhàng mỗi ngày,"',
        '[7.0-10.0s] "phù hợp cho người lớn muốn duy trì thể trạng dẻo dai tinh thần minh mẫn,"',
    ]
    s3 = [
        '[0.0-3.5s] "công thức kết hợp các chiết xuất thảo mộc tự nhiên và dưỡng chất chọn lọc,"',
        '[3.5-7.0s] "hàm lượng thành phần được công bố rõ ràng minh bạch ngay trên bao bì,"',
        '[7.0-10.0s] "rất lành tính, dễ hấp thu và tiện lợi khi sử dụng đều đặn lâu dài,"',
    ]
    s4 = [
        '[0.0-3.4s] "mỗi ngày các bác chỉ cần dùng đúng liều lượng hướng dẫn cùng nước ấm,"',
        '[3.4-6.8s] "quy cách đóng hộp chỉn chu dùng được trọn tháng cực kỳ tiết kiệm,"',
        '[6.8-10.0s] "ưu đãi đang có sẵn ở giỏ hàng góc trái màn hình, các bác tham khảo nhé."',
    ]
    return {"category": "general_wellness", "comment_text": comment_card_txt, "scene1": s1, "scene2": s2, "scene3": s3, "scene4": s4}


def build_health_ref_image_prompt(
    appearance_en: str,
    outfit_en: str,
    setting_en: str,
    prod_type_en: str,
) -> str:
    return (
        "Hyper-photorealistic vertical 9:16 medium close-up health consultation portrait (framed from top of head with natural headroom "
        "down to waist seated behind a consultation desk, front-facing eye-level camera at 1.15 meters distance): "
        f"the exact same middle-aged Vietnamese male health consultant from the character reference ({appearance_en}, "
        "preserving 100% of his identical facial features, hairline, warm approachable eyes, and natural masculine skin texture with visible pores), "
        f"{outfit_en}, {setting_en}. "
        f"He looks directly into the camera lens with a warm, calm, trustworthy reassuring smile, holding the exact {prod_type_en} "
        "from the product reference image naturally in his right hand at lower-chest level above the wooden consultation desk while his left hand "
        "rests/gestures gently in a calm advisor posture. "
        "Keep the product 100% identical to the product reference image at realistic true-to-life hand-held scale relative to his hand "
        "(NOT oversized, preserve exact bottle/box shape, cap, label colors, and typography; do not redesign or alter the product in any way). "
        "Shot on Sony A7R V 50mm f/1.4 GM lens at f/2.8, soft clean natural indoor consultation lighting, 2K (1536x2752) resolution, zero AI plastic skin."
    )


def build_health_continuous_video_prompt(
    scene_num: int,
    timed_lines: list[str],
    voice_prompt_en: str,
    prod_type_en: str,
    enable_comment_hook: bool = True,
) -> str:
    if scene_num == 1 and enable_comment_hook:
        action_en = (
            f"Starting directly from the neutral consultation pose in the reference image, from [0.0-4.9s] the male health consultant looks "
            f"attentively slightly toward the front-center screen with an empathetic, thoughtful expression as he reads a customer's question aloud "
            f"while holding the exact {prod_type_en} steady at lower-chest level. At [4.9s], he looks straight into the camera lens with a warm, "
            f"reassuring nod and explains empathetically with calm natural left-hand gestures until [10.0s], ending smoothly in the neutral upright "
            f"presenting posture looking directly at the camera so the shot connects seamlessly into the next clip."
        )
    elif scene_num == 1:
        action_en = (
            f"Starting directly from the reference image pose, the male health consultant looks straight into the camera lens with an empathetic, "
            f"concerned yet reassuring advisor expression, speaking naturally while holding the exact {prod_type_en} steady at lower-chest level "
            f"and gesturing gently with his free hand, returning smoothly to the neutral upright presenting posture at [10.0s]."
        )
    elif scene_num == 2:
        action_en = (
            f"Seamless continuation from the previous shot's neutral presenting posture: the male health consultant looks directly into the camera "
            f"with a confident, trustworthy smile, raising the exact {prod_type_en} slightly closer to chest level and pointing gently toward its "
            f"front label with his left index finger to introduce the solution, then settling smoothly back into the neutral presenting posture at [10.0s]."
        )
    elif scene_num == 3:
        action_en = (
            f"Seamless continuation from the previous shot's neutral presenting posture: the male health consultant maintains warm eye contact with "
            f"the camera above the desk, holding the exact {prod_type_en} steady in his right hand while calmly counting 1-2-3 key herbal ingredients "
            f"with his left fingers in a clear, authoritative pharmacist-style explanation, returning smoothly to the neutral upright pose at [10.0s]."
        )
    else:
        action_en = (
            f"Seamless continuation from the previous shot's neutral presenting posture: the male health consultant smiles warmly at the camera, "
            f"briefly holding up two fingers on his left hand to indicate the simple 2-tablets-daily dosage while holding the exact {prod_type_en} "
            f"clearly in his right hand, then gesturing politely downward toward the bottom-left shopping cart corner before holding a warm reassuring smile at [10.0s]."
        )

    voice_block = "\n".join(timed_lines)
    continuity_prosody = (
        "End the final clause with a natural mid-discourse continuation tone (not an abrupt full stop) so it flows directly into the next clip."
        if scene_num < 4
        else "Finish the closing call-to-action warmly and clearly by 9.8s, then stay silent."
    )

    return (
        "A hyper-photorealistic 10-second vertical 9:16 continuous talking-head consultation video starting directly from the provided 2K reference image, "
        "one steady front-facing eye-level medium shot on tripod. Preserve 100% of the male consultant's exact facial identity, natural skin pores, "
        "hairline, light-blue shirt, clean hands, the exact product in his hand, the wooden desk, and the background shelves from the reference image — "
        "do not alter, smooth, or re-synthesize his face, and do not redesign, resize, or alter the product's bottle/box shape, cap, color, or label.\n\n"
        f"ACTION: {action_en}\n\n"
        f"VOICE ({voice_prompt_en}) — Speak immediately at 0.0s in one smooth, calm, continuous Northern Vietnamese health consultation monologue "
        f"with natural Vietnamese lip-sync. Read each timed segment at an even, unhurried pace — strictly read every word once with zero stuttering, "
        f"zero word repetition, and zero looping. {continuity_prosody}\n"
        f"{voice_block}\n\n"
        "No background music, no on-screen text, no subtitles, no watermark.\n"
        "Negative: AI plastic skin, waxy face, altered face, tattoos on hands, warped fingers, changed product, altered label, oversized bottle, "
        "repeating voice, stuttering words, looping dialogue, second voice pass, long dead silence, background music"
    )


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

    if not info_data:
        for cand_info in (os.path.join(pdir, "info.json"), os.path.join(prod_img_dir, "info.json")):
            if os.path.isfile(cand_info):
                try:
                    with open(cand_info, "r", encoding="utf-8") as f:
                        info_data = json.load(f)
                    if info_data:
                        break
                except Exception:
                    pass
    info_data = info_data or {}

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

    # Công tắc tích chọn Đọc Comment Khách Hàng (`enable_comment_hook`)
    env_cmt = os.environ.get("HEALTH_ENABLE_COMMENT_HOOK", "").strip().lower()
    if env_cmt in ("1", "true", "yes", "on"):
        enable_comment_hook = True
    elif env_cmt in ("0", "false", "no", "off"):
        enable_comment_hook = False
    elif "enable_comment_hook" in info_data:
        enable_comment_hook = bool(info_data["enable_comment_hook"])
    else:
        enable_comment_hook = bool(cfg.get("enable_comment_hook", True))

    skip_thumbnail = bool(cfg.get("skip_thumbnail", True))
    postproc_cont = bool(cfg.get("postprocess_speech_continuity", True))
    max_pause_sec = float(cfg.get("max_internal_pause_sec", 0.35))
    overlay_layout = str(cfg.get("overlay_layout") or "top_left_compact")
    overlay_box_size = int(cfg.get("overlay_box_size") or 320)
    cmt_style = str(cfg.get("comment_card_style") or "tiktok_reply_white")
    cmt_lang = str(cfg.get("comment_header_lang") or "vi")
    disclaimer_txt = (
        str(cfg.get("health_disclaimer_text") or "").strip()
        if cfg.get("enable_health_disclaimer", True)
        else ""
    )

    chars_dict = (characters_data or {}).get("characters", {})
    voices_dict = (characters_data or {}).get("voices", {})
    pref_keys = [str(k).lower() for k in (cfg.get("preferred_character_keys") or ["nv8"])]
    only_pref = bool(cfg.get("only_preferred_characters", True))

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

    default_vpc = int(videos_per_character or cfg.get("default_videos_per_character", 1))
    bg_presets = cfg.get("background_presets") or [
        {
            "id": "ke_thao_duoc_dong_y",
            "style": "Phòng Tư Vấn Kệ Thảo Dược & TPCN Đông - Tây Y",
            "outfit_en": "wearing a crisp neat light sky-blue short-sleeve collared button-down shirt and a classic silver wristwatch",
            "setting_en": "seated comfortably behind a clean natural oak consultation table in a bright Vietnamese herbal and health supplement consultation room with wooden shelves of herbal boxes behind him",
        }
    ]

    prod_type_en = _infer_health_product_type_en(pname, desc)
    videos_json = {}
    var_counter = 0

    for ck, cval in selected_chars:
        char_vpc = int(videos_per_character or cval.get("videos_per_character") or default_vpc)
        char_vpc = max(1, min(4, char_vpc))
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
        char_id = cval.get("character_id") or ""
        proj_id = cval.get("project_id") or ""

        for v_idx in range(1, char_vpc + 1):
            var_counter += 1
            vkey = f"{ck}_v{v_idx}"
            char_v = f"{ck}_v{v_idx}"
            bg = bg_presets[(var_counter - 1) % len(bg_presets)]
            style_label = bg.get("style", "Phòng Tư Vấn Sức Khoẻ")

            script_pack = build_health_continuous_script(
                title=pname,
                desc=desc,
                price_raw=price_raw,
                enable_comment_hook=enable_comment_hook,
                variant_idx=var_counter,
            )

            ref_img_prompt = build_health_ref_image_prompt(
                appearance_en=appearance_en,
                outfit_en=bg.get("outfit_en", ""),
                setting_en=bg.get("setting_en", ""),
                prod_type_en=prod_type_en,
            )

            # Nếu bật đọc CMT khách hàng -> sinh ngay file PNG Card Rep CMT TikTok trong thư mục dự án
            cmt_card_meta = {"enabled": False}
            if enable_comment_hook:
                cmt_png_rel = f"{vkey}_tokcomment_card.png"
                cmt_png_abs = os.path.join(pdir, cmt_png_rel)
                cmt_txt = script_pack["comment_text"]
                rendered_info = {}
                if render_tiktok_comment_card is not None:
                    try:
                        rendered_info = render_tiktok_comment_card(
                            comment_text=cmt_txt,
                            out_png_path=cmt_png_abs,
                            style=cmt_style,
                            header_lang=cmt_lang,
                            seed=f"{pid}_{vkey}",
                        )
                    except Exception:
                        rendered_info = {}
                cmt_card_meta = {
                    "enabled": True,
                    "card_file": cmt_png_rel,
                    "username": rendered_info.get("username", ""),
                    "comment_text": cmt_txt,
                    "spoken_text": cmt_txt,
                    "style": cmt_style,
                    "header_lang": cmt_lang,
                    "start_sec": 0.0,
                    "end_sec": 4.9,
                    "pos_y": 880,
                    "seed": f"{pid}_{vkey}",
                }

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
                    enable_comment_hook=(enable_comment_hook and sc_num == 1),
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
            hook_mode_tag = "Rep CMT TikTok" if enable_comment_hook else "Hook Trực Tiếp"
            videos_json[vkey] = {
                "char_v": char_v,
                "character": ck,
                "hook_title": f"{ck.upper()} - Tư Vấn Sức Khoẻ ({hook_mode_tag} • {style_label})",
                "style": style_label,
                "background_preset_id": bg.get("id", ""),
                "enable_comment_hook": enable_comment_hook,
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

    prompts_obj = {
        "product_id": pid,
        "product_name": pname,
        "clean_spoken_name": sanitize_health_spoken_vn(pname),
        "script_source": "health_continuous_4scene_v1",
        "template_code": cfg.get("code", "007"),
        "template_id": cfg.get("id", "suc_khoe_tpcn"),
        "template_name": cfg.get("folder_name", "Sức khoẻ_TPCN"),
        "scene_duration_sec": 10,
        "skip_thumbnail": skip_thumbnail,
        "enable_comment_hook": enable_comment_hook,
        "postprocess_speech_continuity": postproc_cont,
        "videos_per_character": default_vpc,
        "primary_product_refs": eff_primary,
        "slide_overlay_files": eff_slides,
        "videos": videos_json,
    }
    _atomic_write_json(os.path.join(pdir, "prompts.json"), prompts_obj)
    return prompts_obj
