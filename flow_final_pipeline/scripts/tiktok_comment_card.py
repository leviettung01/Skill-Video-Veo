# -*- coding: utf-8 -*-
"""
💬 Bộ Tạo Card Rep Comment TikTok Chuẩn Native / TokComment.com (`tiktok_comment_card.py`)
------------------------------------------------------------------------------------------
Tạo ảnh PNG trong suốt (RGBA, chống răng cưa 2x Supersampling) mô phỏng 100% khung
"Trả lời bình luận" (TikTok Reply Sticker / tokcomment.com) xuất hiện ở đầu các video
tư vấn Sức khoẻ / TPCN / Mỹ phẩm:
  - Avatar tròn ngẫu nhiên (hỗ trợ cả ảnh thật trong thư mục `avatars/`, avatar hoa sen /
    phong cảnh trung niên Việt Nam, avatar chữ cái Gradient, và avatar mặc định xám TikTok).
  - Tên người dùng TikTok Việt Nam tự nhiên ngẫu nhiên (hoặc truyền tuỳ chỉnh).
  - Tiêu đề phụ chuẩn UI TikTok: "Trả lời bình luận của <tên>" hoặc "Reply to <tên>'s comment".
  - Nội dung bình luận in đậm (#161823), tự động căn dòng tiếng Việt đẹp mắt, bóng đổ mềm
    và đuôi bong bóng thoại góc trái dưới đặc trưng của TikTok.
  - Hỗ trợ 3 style thực tế từ bộ video mẫu:
      1. `tiktok_reply_white` (Chuẩn tokcomment.com: Avatar + Reply header + Đuôi thoại trắng)
      2. `tiktok_dark_glass`  (Hộp đen mờ chữ trắng căn giữa — mẫu Mộc Trà Tâm Sen)
      3. `tiktok_white_clean` (Hộp trắng bo góc chữ đen đậm căn giữa — mẫu LiveSpo Colytis)
"""

from __future__ import annotations

import hashlib
import math
import os
import random
import textwrap
from typing import Optional
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
WS_DIR = os.path.abspath(os.path.join(SCRIPTS_DIR, "..", ".."))
AVATARS_CUSTOM_DIR = os.path.join(WS_DIR, "Template", "Sức khoẻ_TPCN", "avatars")

RANDOM_VN_USERNAMES = [
    "anh_tuan_1978",
    "minhduc.hn82",
    "lan_anh.gd",
    "hoang_nam79",
    "co_hanh_hp",
    "thanh_tung.80",
    "huong_giang84",
    "quoc_bao_1975",
    "ngoc_mai_family",
    "chuminh_68",
    "phuong_thao.85",
    "van_hung.bds",
    "bich_ngoc_1983",
    "dinh_ thang77",
    "manh_cuong.hn",
    "thu_trang_81",
    "duc_thinh_76",
    "kim_oanh.84",
    "quang_huy_1982",
    "user89412056",
]

AVATAR_PALETTES = [
    ("#E85D75", "#F9A8B8"),
    ("#3A86FF", "#8ECAE6"),
    ("#2A9D8F", "#80ED99"),
    ("#F4A261", "#E9C46A"),
    ("#8338EC", "#C77DFF"),
    ("#457B9D", "#A8DADC"),
    ("#6D597A", "#B56576"),
    ("#52796F", "#84A98C"),
]


def _load_font(bold: bool = True, size: int = 40) -> ImageFont.FreeTypeFont:
    win_fonts = r"C:\Windows\Fonts"
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf", "calibrib.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "tahoma.ttf", "calibri.ttf"]
    )
    for fn in candidates:
        fp = os.path.join(win_fonts, fn)
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _build_random_avatar(size_px: int, username: str, rng: random.Random, custom_avatar_path: str = "") -> Image.Image:
    """Sinh Avatar tròn chống răng cưa chuẩn người dùng TikTok Việt Nam."""
    ss = 2
    d = size_px * ss

    # 1. Nếu có ảnh avatar thật truyền vào hoặc trong thư mục avatars/
    cand_paths = []
    if custom_avatar_path and os.path.isfile(custom_avatar_path):
        cand_paths.append(custom_avatar_path)
    elif os.path.isdir(AVATARS_CUSTOM_DIR):
        for fn in sorted(os.listdir(AVATARS_CUSTOM_DIR)):
            if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                cand_paths.append(os.path.join(AVATARS_CUSTOM_DIR, fn))

    if cand_paths and (custom_avatar_path or rng.random() < 0.65):
        pick_p = custom_avatar_path if (custom_avatar_path and os.path.isfile(custom_avatar_path)) else rng.choice(cand_paths)
        try:
            with Image.open(pick_p) as raw_av:
                av_fit = ImageOps.fit(raw_av.convert("RGBA"), (d, d), method=Image.Resampling.LANCZOS)
                mask = Image.new("L", (d, d), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, d - 1, d - 1), fill=255)
                out = Image.new("RGBA", (d, d), (0, 0, 0, 0))
                out.paste(av_fit, (0, 0), mask)
                return out.resize((size_px, size_px), Image.Resampling.LANCZOS)
        except Exception:
            pass

    # 2. Sinh Avatar TikTok tự nhiên (45% Silhouette xám chuẩn TikTok như video mẫu, 30% Hoa sen/Phong cảnh, 25% Chữ cái Gradient)
    mode_roll = rng.random()
    canvas = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    if mode_roll < 0.45:
        # Avatar mặc định xám chuẩn TikTok (giống hệt video Trà thảo mộc tâm sen)
        draw.ellipse((0, 0, d - 1, d - 1), fill=(212, 214, 220, 255))
        head_r = int(d * 0.18)
        cx, cy_head = d // 2, int(d * 0.37)
        draw.ellipse((cx - head_r, cy_head - head_r, cx + head_r, cy_head + head_r), fill=(255, 255, 255, 255))
        body_w, body_h = int(d * 0.34), int(d * 0.28)
        cy_body = int(d * 0.80)
        draw.ellipse((cx - body_w, cy_body - body_h, cx + body_w, cy_body + body_h), fill=(255, 255, 255, 255))
    elif mode_roll < 0.75:
        # Avatar phong cách ảnh hoa sen / thiên nhiên rất phổ biến ở khách hàng trung niên VN
        c1, c2 = rng.choice([("#2D6A4F", "#95D5B2"), ("#B56576", "#F4ACB7"), ("#355070", "#E56B6F")])
        r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
        r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
        grad = Image.new("RGBA", (d, d), (0, 0, 0, 255))
        g_draw = ImageDraw.Draw(grad)
        for y in range(d):
            t = y / max(1, d - 1)
            col = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t), 255)
            g_draw.line([(0, y), (d, y)], fill=col)
        # Vẽ cánh hoa sen cách điệu mềm mại ở tâm
        cx, cy = d // 2, int(d * 0.56)
        for ang in (-38, -18, 0, 18, 38):
            rad = math.radians(ang)
            px = cx + int(math.sin(rad) * d * 0.14)
            py = cy - int(math.cos(rad) * d * 0.12)
            prx, pry = int(d * 0.11), int(d * 0.22)
            g_draw.ellipse((px - prx, py - pry, px + prx, py + pry), fill=(255, 240, 246, 225))
        g_draw.ellipse((cx - int(d * 0.08), cy - int(d * 0.06), cx + int(d * 0.08), cy + int(d * 0.08)), fill=(255, 214, 102, 245))
        canvas = grad
    else:
        # Avatar chữ cái đầu trên nền Gradient hiện đại
        c1, c2 = rng.choice(AVATAR_PALETTES)
        r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
        r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
        grad = Image.new("RGBA", (d, d), (0, 0, 0, 255))
        g_draw = ImageDraw.Draw(grad)
        for y in range(d):
            t = y / max(1, d - 1)
            col = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t), 255)
            g_draw.line([(0, y), (d, y)], fill=col)
        clean_chars = [ch.upper() for ch in (username or "U") if ch.isalpha()]
        initial = clean_chars[0] if clean_chars else "K"
        f_init = _load_font(bold=True, size=int(d * 0.46))
        bbox = g_draw.textbbox((0, 0), initial, font=f_init)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        g_draw.text(((d - tw) // 2 - bbox[0], (d - th) // 2 - bbox[1]), initial, font=f_init, fill=(255, 255, 255, 255))
        canvas = grad

    mask = Image.new("L", (d, d), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d - 1, d - 1), fill=255)
    out = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    out.paste(canvas, (0, 0), mask)
    return out.resize((size_px, size_px), Image.Resampling.LANCZOS)


def _wrap_pixel_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_px_width: int) -> list[str]:
    words = (text or "").strip().split()
    if not words:
        return [""]
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        cand = " ".join(cur + [w])
        bbox = draw.textbbox((0, 0), cand, font=font)
        if (bbox[2] - bbox[0]) <= max_px_width or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def render_tiktok_comment_card(
    comment_text: str,
    out_png_path: str,
    username: str = "",
    avatar_path: str = "",
    style: str = "tiktok_reply_white",
    header_lang: str = "vi",
    seed: Optional[int | str] = None,
    card_width: int = 900,
) -> dict:
    """
    Render thẻ bình luận TikTok sắc nét (PNG RGBA có bóng đổ) để ghép lên khung hình 1080x1920.

    Trả về dict metadata:
      {
        "ok": True,
        "path": out_png_path,
        "username": chosen_username,
        "comment_text": comment_text,
        "width": final_w,
        "height": final_h,
        "style": style,
      }
    """
    clean_comment = " ".join(str(comment_text or "").strip().split())
    if not clean_comment:
        clean_comment = "Em ơi tư vấn giúp anh sản phẩm này dùng như thế nào cho hiệu quả nhất với?"

    if seed is not None:
        seed_int = int(hashlib.md5(str(seed).encode("utf-8")).hexdigest()[:8], 16)
        rng = random.Random(seed_int)
    else:
        rng = random.Random()

    chosen_user = (username or "").strip().replace(" ", "") or rng.choice(RANDOM_VN_USERNAMES).replace(" ", "")
    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)

    # Supersampling 2x để bo góc và font chữ mượt tuyệt đối như vector
    ss = 2
    W = int(card_width) * ss
    pad_shadow = 28 * ss

    dummy_im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy_im)

    if style in ("tiktok_dark_glass", "tiktok_white_clean"):
        is_dark = style == "tiktok_dark_glass"
        body_size = (42 if len(clean_comment) <= 95 else 38) * ss
        f_body = _load_font(bold=True, size=body_size)
        pad_x, pad_y = 40 * ss, 34 * ss
        lines = _wrap_pixel_lines(dummy_draw, clean_comment, f_body, W - 2 * pad_x)
        line_h = int(body_size * 1.34)
        box_h = pad_y * 2 + len(lines) * line_h
        canvas_w, canvas_h = W + pad_shadow * 2, box_h + pad_shadow * 2

        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(shadow)
        s_draw.rounded_rectangle(
            (pad_shadow, pad_shadow + 8 * ss, pad_shadow + W, pad_shadow + box_h + 8 * ss),
            radius=28 * ss,
            fill=(0, 0, 0, 72),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14 * ss))

        fg = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        fg_draw = ImageDraw.Draw(fg)
        bg_fill = (20, 22, 28, 232) if is_dark else (255, 255, 255, 252)
        txt_fill = (255, 255, 255, 255) if is_dark else (22, 24, 35, 255)
        fg_draw.rounded_rectangle(
            (pad_shadow, pad_shadow, pad_shadow + W, pad_shadow + box_h),
            radius=28 * ss,
            fill=bg_fill,
        )
        cur_y = pad_shadow + pad_y
        for ln in lines:
            bb = fg_draw.textbbox((0, 0), ln, font=f_body)
            lw = bb[2] - bb[0]
            fg_draw.text((pad_shadow + (W - lw) // 2 - bb[0], cur_y - bb[1]), ln, font=f_body, fill=txt_fill)
            cur_y += line_h

        merged = Image.alpha_composite(shadow, fg)
        final_im = merged.resize((canvas_w // ss, canvas_h // ss), Image.Resampling.LANCZOS)
        final_im.save(out_png_path, format="PNG")
        return {
            "ok": True,
            "path": out_png_path,
            "username": chosen_user,
            "comment_text": clean_comment,
            "width": final_im.width,
            "height": final_im.height,
            "style": style,
        }

    # Mặc định: Chuẩn TokComment.com / TikTok Reply Sticker (`tiktok_reply_white`)
    header_size = 27 * ss
    body_size = (40 if len(clean_comment) <= 95 else (36 if len(clean_comment) <= 145 else 33)) * ss
    f_header = _load_font(bold=False, size=header_size)
    f_body = _load_font(bold=True, size=body_size)

    pad_left = 34 * ss
    pad_right = 36 * ss
    pad_top = 30 * ss
    pad_bottom = 32 * ss
    av_size = 88 * ss
    gap_av_txt = 24 * ss

    txt_x = pad_left + av_size + gap_av_txt
    max_txt_w = W - txt_x - pad_right

    if str(header_lang or "vi").lower() == "en":
        header_str = f"Reply to {chosen_user}'s comment"
    else:
        header_str = f"Trả lời bình luận của {chosen_user}"

    body_lines = _wrap_pixel_lines(dummy_draw, clean_comment, f_body, max_txt_w)
    header_h = int(header_size * 1.35)
    gap_hdr_body = 10 * ss
    line_h = int(body_size * 1.30)
    content_h = max(av_size + 8 * ss, header_h + gap_hdr_body + len(body_lines) * line_h)
    box_h = pad_top + content_h + pad_bottom
    tail_h = 22 * ss

    canvas_w = W + pad_shadow * 2
    canvas_h = box_h + tail_h + pad_shadow * 2

    def _draw_bubble_shape(drw: ImageDraw.ImageDraw, ox: int, oy: int, fill_rgba: tuple):
        x0, y0 = ox, oy
        x1, y1 = ox + W, oy + box_h
        r = 28 * ss
        drw.rounded_rectangle((x0, y0, x1, y1), radius=r, fill=fill_rgba)
        # Đuôi bong bóng thoại góc dưới bên trái chuẩn TikTok Reply Sticker
        tail_pts = [
            (x0 + 46 * ss, y1 - 4 * ss),
            (x0 + 46 * ss, y1 + tail_h),
            (x0 + 82 * ss, y1 - 4 * ss),
        ]
        drw.polygon(tail_pts, fill=fill_rgba)

    shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    _draw_bubble_shape(ImageDraw.Draw(shadow), pad_shadow, pad_shadow + 8 * ss, (0, 0, 0, 58))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14 * ss))

    fg = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    fg_draw = ImageDraw.Draw(fg)
    _draw_bubble_shape(fg_draw, pad_shadow, pad_shadow, (255, 255, 255, 255))

    # Dán Avatar tròn
    av_im = _build_random_avatar(av_size, chosen_user, rng, custom_avatar_path=avatar_path)
    av_x = pad_shadow + pad_left
    av_y = pad_shadow + pad_top + 6 * ss
    fg.paste(av_im, (av_x, av_y), av_im)

    # Vẽ Header ("Trả lời bình luận của ...")
    tx = pad_shadow + txt_x
    ty = pad_shadow + pad_top
    hb = fg_draw.textbbox((0, 0), header_str, font=f_header)
    fg_draw.text((tx - hb[0], ty - hb[1]), header_str, font=f_header, fill=(117, 118, 123, 255))

    # Vẽ Nội dung Comment In Đậm (#161823)
    cy = ty + header_h + gap_hdr_body
    for ln in body_lines:
        bb = fg_draw.textbbox((0, 0), ln, font=f_body)
        fg_draw.text((tx - bb[0], cy - bb[1]), ln, font=f_body, fill=(22, 24, 35, 255))
        cy += line_h

    merged = Image.alpha_composite(shadow, fg)
    final_im = merged.resize((canvas_w // ss, canvas_h // ss), Image.Resampling.LANCZOS)
    final_im.save(out_png_path, format="PNG")

    return {
        "ok": True,
        "path": out_png_path,
        "username": chosen_user,
        "comment_text": clean_comment,
        "width": final_im.width,
        "height": final_im.height,
        "style": style,
    }


if __name__ == "__main__":
    import sys
    out_test = sys.argv[1] if len(sys.argv) > 1 else os.path.join(WS_DIR, "Template", "Sức khoẻ_TPCN", "demo_images", "sample_tokcomment_card.png")
    info = render_tiktok_comment_card(
        comment_text="Anh hay phải tiếp khách bia rượu, người cứ nóng bức nổi mẩn với mệt mỏi uể oải cả tuần nay, có loại nào hỗ trợ thanh lọc gan tốt không em?",
        out_png_path=out_test,
        style="tiktok_reply_white",
        header_lang="vi",
    )
    print("Generated:", info)
