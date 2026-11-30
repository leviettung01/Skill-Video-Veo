# -*- coding: utf-8 -*-
"""
💬 Bộ Tạo Card Comment TikTok Chuẩn Postfully / Native TikTok Sticker (`tiktok_comment_card.py`)
------------------------------------------------------------------------------------------------
Tạo ảnh PNG trong suốt (RGBA, chống răng cưa 4x Supersampling) khớp từng pixel với công cụ
`https://postfully.app/tools/tiktok-comment-generator/` và bộ video mẫu thực chiến:
  1. `tiktok_reply_white` / `postfully_reply` (Mặc định — Chuẩn Postfully Light Mode):
     - Khung trắng tinh `#FFFFFF`, 3 góc bo tròn `R=22px`, cạnh trái thẳng đứng kéo xuống tạo
       đuôi bong bóng thoại vát chéo 45° đầu bo tròn đặc trưng ở góc dưới bên trái.
     - Avatar tròn chuẩn TikTok/Postfully (`#CCD6DD` nền xám xanh nhạt + `#657786` hình người
       cắt viền tròn mượt mà, hoặc ảnh đại diện thật trong thư mục `avatars/`).
     - Dòng tiêu đề xám `#686A70`: `"Reply to <username>'s comment"` hoặc `"Trả lời bình luận của <username>"`.
     - Nội dung bình luận in đậm sắc nét `#12141D`, tự động co giãn chiều rộng ôm sát chữ (`auto-fit width`),
       hỗ trợ hiển thị Emoji màu (`😊`, `🙏`, `❤️`...) qua `seguiemj.ttf`.
  2. `postfully_reply_dark` (Chuẩn Postfully Dark Mode `#161823`, chữ trắng).
  3. `tiktok_white_clean` (Hộp trắng bo 4 góc căn giữa chữ đen đậm — chuẩn mẫu feedback `03`, `07`).
"""

from __future__ import annotations

import hashlib
import math
import os
import random
import re
from typing import Optional
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
WS_DIR = os.path.abspath(os.path.join(SCRIPTS_DIR, "..", ".."))
AVATARS_CUSTOM_DIR = os.path.join(WS_DIR, "Template", "Sức khoẻ_TPCN", "avatars")

RANDOM_VN_USERNAMES = [
    "minhduc.hn82",
    "anh_tuan_1978",
    "doibontoi",
    "lan_anh.gd",
    "hoang_nam79",
    "co_hanh_hp",
    "thanh_tung.80",
    "huong_giang84",
    "quoc_bao_1975",
    "ngoc_mai_family",
    "chuminh_68",
    "phuong_thao.85",
    "van_hung.hn",
    "bich_ngoc_1983",
    "manh_cuong77",
    "thu_trang_81",
    "duc_thinh_76",
    "kim_oanh.84",
    "quang_huy_1982",
    "user68419205",
]

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "]+"
)


def _load_font(bold: bool = True, size: int = 40) -> ImageFont.FreeTypeFont:
    win_fonts = r"C:\Windows\Fonts"
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf", "calibrib.ttf"]
        if bold
        else ["seguisb.ttf", "segoeui.ttf", "arial.ttf", "tahoma.ttf"]
    )
    for fn in candidates:
        fp = os.path.join(win_fonts, fn)
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _load_emoji_font(size: int = 40) -> Optional[ImageFont.FreeTypeFont]:
    fp = os.path.join(r"C:\Windows\Fonts", "seguiemj.ttf")
    if os.path.isfile(fp):
        try:
            return ImageFont.truetype(fp, size=size)
        except Exception:
            pass
    return None


def _measure_rich_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    text_font: ImageFont.FreeTypeFont,
    emoji_font: Optional[ImageFont.FreeTypeFont],
) -> int:
    if not text:
        return 0
    if not emoji_font or not _EMOJI_RE.search(text):
        bb = draw.textbbox((0, 0), text, font=text_font)
        return max(0, bb[2] - bb[0])
    total_w = 0
    last_idx = 0
    for m in _EMOJI_RE.finditer(text):
        if m.start() > last_idx:
            seg = text[last_idx:m.start()]
            bb = draw.textbbox((0, 0), seg, font=text_font)
            total_w += max(0, bb[2] - bb[0])
        em_seg = m.group(0)
        bbe = draw.textbbox((0, 0), em_seg, font=emoji_font)
        total_w += max(0, bbe[2] - bbe[0])
        last_idx = m.end()
    if last_idx < len(text):
        seg = text[last_idx:]
        bb = draw.textbbox((0, 0), seg, font=text_font)
        total_w += max(0, bb[2] - bb[0])
    return total_w


def _draw_rich_line(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    text_font: ImageFont.FreeTypeFont,
    emoji_font: Optional[ImageFont.FreeTypeFont],
    fill_rgba: tuple,
) -> None:
    if not emoji_font or not _EMOJI_RE.search(text):
        bb = draw.textbbox((0, 0), "Ag", font=text_font)
        draw.text((x, y - bb[1]), text, font=text_font, fill=fill_rgba)
        return
    base_bb = draw.textbbox((0, 0), "Ag", font=text_font)
    cur_x = x
    last_idx = 0
    for m in _EMOJI_RE.finditer(text):
        if m.start() > last_idx:
            seg = text[last_idx:m.start()]
            draw.text((cur_x, y - base_bb[1]), seg, font=text_font, fill=fill_rgba)
            bb = draw.textbbox((0, 0), seg, font=text_font)
            cur_x += max(0, bb[2] - bb[0])
        em_seg = m.group(0)
        bbe = draw.textbbox((0, 0), em_seg, font=emoji_font)
        txt_h = max(1, base_bb[3] - base_bb[1])
        em_h = max(1, bbe[3] - bbe[1])
        em_y = y + (txt_h - em_h) // 2 - bbe[1] + int(txt_h * 0.04)
        try:
            draw.text((cur_x + max(2, int(txt_h * 0.06)), em_y), em_seg, font=emoji_font, embedded_color=True)
        except Exception:
            draw.text((cur_x, y - base_bb[1]), em_seg, font=emoji_font, fill=fill_rgba)
        cur_x += max(0, bbe[2] - bbe[0]) + max(2, int(txt_h * 0.06))
        last_idx = m.end()
    if last_idx < len(text):
        seg = text[last_idx:]
        draw.text((cur_x, y - base_bb[1]), seg, font=text_font, fill=fill_rgba)


def _wrap_pixel_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    emoji_font: Optional[ImageFont.FreeTypeFont],
    max_px_width: int,
) -> list[str]:
    words = (text or "").strip().split()
    if not words:
        return [""]
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        cand = " ".join(cur + [w])
        if _measure_rich_line(draw, cand, font, emoji_font) <= max_px_width or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines


def _build_postfully_avatar(
    size_px: int,
    rng: random.Random,
    custom_avatar_path: str = "",
    avatar_mode: str = "postfully_default",
) -> Image.Image:
    """
    Sinh Avatar tròn chuẩn Postfully / TikTok:
      - Nếu có `custom_avatar_path` hoặc `avatar_mode == 'random_photo'` (khi có ảnh thật trong `avatars/`): cắt tròn chống răng cưa.
      - Mặc định chuẩn Postfully (`#CCD6DD` nền xám xanh dịu + `#657786` silhouette đầu & vai chạm viền đáy mượt mà).
    """
    ss = 2
    d = size_px * ss

    cand_paths = []
    if custom_avatar_path and os.path.isfile(custom_avatar_path):
        cand_paths.append(custom_avatar_path)
    elif avatar_mode in ("random_photo", "auto") and os.path.isdir(AVATARS_CUSTOM_DIR):
        for fn in sorted(os.listdir(AVATARS_CUSTOM_DIR)):
            if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                cand_paths.append(os.path.join(AVATARS_CUSTOM_DIR, fn))

    if cand_paths and (custom_avatar_path or avatar_mode == "random_photo" or rng.random() < 0.45):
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

    # Chuẩn Postfully / TikTok Default User Silhouette (#CCD6DD circle + #657786 person clipped inside circle)
    bg_palettes = [
        ((204, 214, 221, 255), (101, 119, 134, 255)),  # Exact Postfully RGB sampled from reference
        ((210, 216, 224, 255), (108, 122, 137, 255)),
        ((201, 211, 220, 255), (96, 114, 130, 255)),
    ]
    bg_col, fg_col = bg_palettes[0] if avatar_mode == "postfully_default" else rng.choice(bg_palettes)

    inner = Image.new("RGBA", (d, d), bg_col)
    idraw = ImageDraw.Draw(inner)
    cx = d // 2
    # Đầu tròn tỷ lệ chuẩn Postfully (có khoảng hở thanh thoát giữa đầu & vai)
    head_r = int(round(d * 0.165))
    cy_head = int(round(d * 0.355))
    idraw.ellipse((cx - head_r, cy_head - head_r, cx + head_r, cy_head + head_r), fill=fg_col)
    # Bờ vai cong tròn chạm đáy vòng tròn (clipped by outer circular mask)
    sh_rx = int(round(d * 0.355))
    sh_ry = int(round(d * 0.305))
    cy_sh = int(round(d * 0.94))
    idraw.ellipse((cx - sh_rx, cy_sh - sh_ry, cx + sh_rx, cy_sh + sh_ry), fill=fg_col)

    mask = Image.new("L", (d, d), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d - 1, d - 1), fill=255)
    out = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    out.paste(inner, (0, 0), mask)
    return out.resize((size_px, size_px), Image.Resampling.LANCZOS)


def _draw_postfully_bubble(
    drw: ImageDraw.ImageDraw,
    ox: int,
    oy: int,
    w: int,
    box_h: int,
    radius: int,
    tail_h: int,
    tail_w: int,
    r_tip: int,
    fill_rgba: tuple,
) -> None:
    """
    Vẽ khung bong bóng thoại chuẩn Postfully / TikTok Reply Sticker:
      - 3 góc (trên-trái, trên-phải, dưới-phải) bo tròn `radius`.
      - Cạnh dọc bên trái `x = ox` chạy THẲNG ĐỨNG xuống tận đỉnh đuôi thoại `oy + box_h + tail_h`,
        bo tròn nhẹ bán kính `r_tip` ở mũi nhọn, rồi vát chéo 45° lên gặp đáy phẳng tại `(ox + tail_w, oy + box_h)`.
    """
    x0, y0 = ox, oy
    x1, y1 = ox + w, oy + box_h

    # 1. Thân hộp bo 4 góc trước
    drw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=fill_rgba)
    # 2. Lấp vuông vức góc dưới bên trái để cạnh trái chạy thẳng mượt xuống đuôi thoại
    drw.rectangle((x0, y1 - radius, x0 + max(radius, tail_w), y1), fill=fill_rgba)

    # 3. Vẽ mũi tròn ở chóp đuôi (x0 + r_tip, y1 + tail_h - r_tip)
    tip_cx = x0 + r_tip
    tip_cy = y1 + tail_h - r_tip
    drw.ellipse((x0, y1 + tail_h - 2 * r_tip, x0 + 2 * r_tip, y1 + tail_h), fill=fill_rgba)

    # 4. Nối đa giác từ cạnh trái thẳng qua tiếp điểm chóp tròn lên đáy hộp (x0 + tail_w, y1)
    dx = tail_w - r_tip
    dy = tail_h - r_tip
    dist = max(1.0, math.hypot(dx, dy))
    # Tiếp điểm bên phải dưới của đường tròn mũi nhọn
    tx = tip_cx + int(round(r_tip * (dy / dist)))
    ty = tip_cy + int(round(r_tip * (dx / dist)))
    poly = [
        (x0, y1 - 2),
        (x0, tip_cy),
        (tx, ty),
        (x0 + tail_w, y1),
        (x0 + tail_w, y1 - 2),
    ]
    drw.polygon(poly, fill=fill_rgba)


def render_tiktok_comment_card(
    comment_text: str,
    out_png_path: str,
    username: str = "",
    avatar_path: str = "",
    style: str = "postfully_reply",
    header_lang: str = "vi",
    seed: Optional[int | str] = None,
    card_width: int = 760,
    avatar_mode: str = "auto",
) -> dict:
    """
    Render thẻ bình luận TikTok sắc nét (PNG RGBA 4x Supersampling) chuẩn Postfully.app.
    """
    clean_comment = " ".join(str(comment_text or "").strip().split())
    if not clean_comment:
        clean_comment = "Tư vấn giúp anh sản phẩm này dùng như thế nào cho hiệu quả nhất với?"

    if seed is not None:
        seed_int = int(hashlib.md5(str(seed).encode("utf-8")).hexdigest()[:8], 16)
        rng = random.Random(seed_int)
    else:
        rng = random.Random()

    chosen_user = (username or "").strip().replace(" ", "") or rng.choice(RANDOM_VN_USERNAMES).replace(" ", "")
    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)

    # 4x Supersampling để đường chéo đuôi thoại, vòng tròn avatar & chữ mượt như SVG vector
    ss = 4
    pad_shadow = 22 * ss
    dummy_im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy_im)

    style_norm = str(style or "postfully_reply").strip().lower()

    # Nhánh hộp chữ nhật bo tròn 4 góc không đuôi (mẫu 03, 07 trong thư mục hook mới)
    if style_norm in ("tiktok_dark_glass", "tiktok_white_clean", "tiktok_white_box"):
        is_dark = style_norm == "tiktok_dark_glass"
        max_box_w = int(card_width) * ss
        body_size = (36 if len(clean_comment) <= 95 else 33) * ss
        f_body = _load_font(bold=True, size=body_size)
        f_emoji = _load_emoji_font(size=body_size)
        pad_x, pad_y = 32 * ss, 26 * ss
        lines = _wrap_pixel_lines(dummy_draw, clean_comment, f_body, f_emoji, max_box_w - 2 * pad_x)
        widest_ln = max((_measure_rich_line(dummy_draw, ln, f_body, f_emoji) for ln in lines), default=300 * ss)
        W = max(460 * ss, min(max_box_w, widest_ln + 2 * pad_x))
        line_h = int(body_size * 1.28)
        box_h = pad_y * 2 + len(lines) * line_h
        canvas_w, canvas_h = W + pad_shadow * 2, box_h + pad_shadow * 2

        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            (pad_shadow, pad_shadow + 6 * ss, pad_shadow + W, pad_shadow + box_h + 6 * ss),
            radius=22 * ss,
            fill=(0, 0, 0, 62),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10 * ss))

        fg = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        fg_draw = ImageDraw.Draw(fg)
        bg_fill = (22, 24, 35, 242) if is_dark else (255, 255, 255, 255)
        txt_fill = (255, 255, 255, 255) if is_dark else (18, 20, 29, 255)
        fg_draw.rounded_rectangle(
            (pad_shadow, pad_shadow, pad_shadow + W, pad_shadow + box_h),
            radius=22 * ss,
            fill=bg_fill,
        )
        cur_y = pad_shadow + pad_y
        for ln in lines:
            lw = _measure_rich_line(fg_draw, ln, f_body, f_emoji)
            _draw_rich_line(fg_draw, pad_shadow + (W - lw) // 2, cur_y, ln, f_body, f_emoji, txt_fill)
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
            "style": style_norm,
        }

    # Mặc định: Chuẩn Postfully.app TikTok Comment Generator (`postfully_reply` / `tiktok_reply_white` / `postfully_reply_dark`)
    is_dark_reply = style_norm in ("postfully_reply_dark", "tiktok_reply_dark")
    max_W = int(card_width) * ss

    header_size = 22 * ss
    body_size = (36 if len(clean_comment) <= 85 else (33 if len(clean_comment) <= 145 else 30)) * ss
    f_header = _load_font(bold=False, size=header_size)
    f_body = _load_font(bold=True, size=body_size)
    f_emoji = _load_emoji_font(size=body_size)

    pad_left = 26 * ss
    pad_right = 32 * ss
    pad_top = 24 * ss
    pad_bottom = 26 * ss
    av_size = 72 * ss
    gap_av_txt = 18 * ss

    txt_x = pad_left + av_size + gap_av_txt
    max_txt_w = max_W - txt_x - pad_right

    if str(header_lang or "vi").lower() == "en":
        header_str = f"Reply to {chosen_user}'s comment"
    else:
        header_str = f"Trả lời bình luận của {chosen_user}"

    body_lines = _wrap_pixel_lines(dummy_draw, clean_comment, f_body, f_emoji, max_txt_w)
    hdr_bb = dummy_draw.textbbox((0, 0), header_str, font=f_header)
    hdr_w = max(0, hdr_bb[2] - hdr_bb[0])
    body_max_w = max((_measure_rich_line(dummy_draw, ln, f_body, f_emoji) for ln in body_lines), default=240 * ss)

    # Tự động co giãn chiều rộng ôm sát chữ giống hệt Postfully.app (không bị thừa khoảng trắng bên phải)
    needed_w = txt_x + max(hdr_w, body_max_w) + pad_right
    W = max(460 * ss, min(max_W, needed_w))

    header_h = int(header_size * 1.25)
    gap_hdr_body = 7 * ss
    line_h = int(body_size * 1.24)
    text_block_h = header_h + gap_hdr_body + len(body_lines) * line_h
    content_h = max(av_size + 10 * ss, text_block_h)
    box_h = pad_top + content_h + pad_bottom

    corner_r = 21 * ss
    tail_h = 34 * ss
    tail_w = 35 * ss
    r_tip = 5 * ss

    canvas_w = W + pad_shadow * 2
    canvas_h = box_h + tail_h + pad_shadow * 2

    shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    _draw_postfully_bubble(
        ImageDraw.Draw(shadow),
        pad_shadow,
        pad_shadow + 6 * ss,
        W,
        box_h,
        corner_r,
        tail_h,
        tail_w,
        r_tip,
        (0, 0, 0, 56),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=11 * ss))

    fg = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    fg_draw = ImageDraw.Draw(fg)
    bubble_bg = (22, 24, 35, 255) if is_dark_reply else (255, 255, 255, 255)
    hdr_col = (162, 166, 174, 255) if is_dark_reply else (105, 108, 114, 255)
    body_col = (255, 255, 255, 255) if is_dark_reply else (18, 20, 29, 255)

    _draw_postfully_bubble(
        fg_draw,
        pad_shadow,
        pad_shadow,
        W,
        box_h,
        corner_r,
        tail_h,
        tail_w,
        r_tip,
        bubble_bg,
    )

    # Dán Avatar tròn chuẩn Postfully (nằm ngay dưới mép trên header ~8px, cân đối với dòng 1)
    av_im = _build_postfully_avatar(
        av_size,
        rng,
        custom_avatar_path=avatar_path,
        avatar_mode=avatar_mode,
    )
    av_x = pad_shadow + pad_left
    av_y = pad_shadow + pad_top + 13 * ss
    fg.paste(av_im, (av_x, av_y), av_im)

    # Vẽ Header ("Reply to ...'s comment" / "Trả lời bình luận của ...")
    tx = pad_shadow + txt_x
    ty = pad_shadow + pad_top
    hb = fg_draw.textbbox((0, 0), "Ag", font=f_header)
    fg_draw.text((tx, ty - hb[1]), header_str, font=f_header, fill=hdr_col)

    # Vẽ Nội dung Comment In Đậm (#12141D) + Emoji màu
    cy = ty + header_h + gap_hdr_body
    for ln in body_lines:
        _draw_rich_line(fg_draw, tx, cy, ln, f_body, f_emoji, body_col)
        cy += line_h

    merged = Image.alpha_composite(shadow, fg)
    final_im = merged.resize((canvas_w // ss, canvas_h // ss), Image.Resampling.LANCZOS)
    final_im.save(out_png_path, format="PNG")

    return {
        "ok": True,
        "path": out_png_path,
        "username": chosen_user,
        "header_lang": str(header_lang or "vi").lower(),
        "header_text": header_str,
        "comment_text": clean_comment,
        "width": final_im.width,
        "height": final_im.height,
        "style": style_norm,
    }


if __name__ == "__main__":
    out_vi = os.path.join(WS_DIR, "Template", "Sức khoẻ_TPCN", "demo_images", "05_sample_tokcomment_card_vi.png")
    out_en = os.path.join(WS_DIR, "Template", "Sức khoẻ_TPCN", "demo_images", "06_sample_tokcomment_card_en.png")
    print("VI:", render_tiktok_comment_card(
        comment_text="Anh hay thức khuya tiếp khách, người cứ nóng hầm hập mệt mỏi uể oải, dùng loại này ổn không em? 🙏",
        out_png_path=out_vi,
        style="postfully_reply",
        header_lang="vi",
        avatar_mode="postfully_default",
        seed="demo_vi",
    ))
    print("EN:", render_tiktok_comment_card(
        comment_text="Write any comment and see what happens 😊",
        out_png_path=out_en,
        username="username",
        style="postfully_reply",
        header_lang="en",
        avatar_mode="postfully_default",
        seed="demo_en",
    ))
