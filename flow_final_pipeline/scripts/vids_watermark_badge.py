# -*- coding: utf-8 -*-
"""
Multi-Icon Compact Corner Badges (88x88 px at fixed 856:1693) for covering the Google Vids sparkle watermark on 1080x1920 vertical videos.

Exact measured watermark coordinates on 1080x1920 Google Vids MP4:
  - Center: (cx = 900.0, cy = 1737.5)
  - Bounding box of 4-point star tips: x = [863 .. 937] (74px), y = [1700 .. 1775] (75px)
  - Compact circular badge: 88x88 px (radius = 44px) placed at top-left (x = 856, y = 1693),
    covering [856..944, 1693..1781] with a 5-6px opaque safety margin on all 4 tips while staying compact.

Supported icon styles (`BADGE_STYLES`):
  1. `cart`     — Giỏ hàng TikTok Shop vàng cam
  2. `heart`    — Trái tim yêu thích đỏ hồng
  3. `bag`      — Túi mua sắm chính hãng cam vàng
  4. `star`     — Ngôi sao vàng uy tín
  5. `gift`     — Hộp quà ưu đãi / trợ giá
  6. `verified` — Huy hiệu tích xanh chính hãng
"""

import hashlib
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Tuple
from PIL import Image, ImageDraw, ImageFilter

try:
    import numpy as _np
except Exception:
    _np = None

VIDS_LOGO_CX = 900
VIDS_LOGO_CY = 1737
BADGE_SIZE = 88
BADGE_X = 856  # 856 + 44 = 900
BADGE_Y = 1693  # 1693 + 44 = 1737

BADGE_STYLES = ("cart", "heart", "bag", "star", "gift", "verified")

_STAR_TEMPLATE_CACHE = None


def choose_vids_badge_style(seed_key: str = "") -> str:
    """
    Deterministically pick a badge icon style from `BADGE_STYLES` so that:
      - Variants `v1`, `v2`, `v3`... of the SAME product ALWAYS receive DIFFERENT icons.
      - Across different products, all 6 icon styles rotate evenly.
    """
    s = str(seed_key or "").strip().lower()
    if not s:
        return "heart"
    if s in BADGE_STYLES:
        return s
    m_v = re.search(r"(?:^|[_\-])(?:nv\d+[_\-])?v(\d+)(?:[_\-\.]|$)", s)
    v_num = int(m_v.group(1)) if m_v else 1
    base_key = re.sub(r"(?:[_\-])?(?:nv\d+[_\-])?v\d+(?:\.[a-z0-9]+)?$", "", s)
    h = int(hashlib.md5((base_key or s).encode("utf-8")).hexdigest()[:8], 16)
    return BADGE_STYLES[(h + max(0, v_num - 1)) % len(BADGE_STYLES)]


def _draw_base_disc(size: int, scale: int, bg_rgb: tuple, ring_rgb: tuple) -> Tuple[Image.Image, ImageDraw.ImageDraw]:
    S = size * scale
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    pad_sh = 2 * scale
    sdraw.ellipse([pad_sh, pad_sh + scale, S - pad_sh, S - pad_sh + scale], fill=(0, 0, 0, 135))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=1.5 * scale))
    img = Image.alpha_composite(img, shadow)

    draw = ImageDraw.Draw(img)
    pad = int(1.5 * scale)
    draw.ellipse([pad, pad, S - pad, S - pad], fill=(*bg_rgb, 255))
    ring_w = max(2, int(1.8 * scale))
    draw.ellipse([pad, pad, S - pad, S - pad], outline=(*ring_rgb, 230), width=ring_w)
    return img, draw


def render_vids_badge_png(out_png_path: str, style: str = "heart", size: int = BADGE_SIZE) -> str:
    """
    Render a crisp 4x-supersampled compact circular badge (88x88 RGBA PNG) in one of 6 distinct icon styles,
    with a 100% opaque dark backing circle so 0% of the underlying Google Vids sparkle bleeds through.
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
    st = str(style or "heart").strip().lower()
    if st not in BADGE_STYLES:
        st = choose_vids_badge_style(st)

    scale = 4
    S = size * scale
    cx = S / 2.0
    cy = S / 2.0

    if st == "cart":
        img, draw = _draw_base_disc(size, scale, (26, 24, 32), (255, 132, 56))
        lw = max(3, int(3.4 * scale))
        c_main = (255, 186, 52, 255)
        c_hi = (255, 245, 225, 255)
        # Handle + basket frame
        p1 = (cx - 21 * scale, cy - 15 * scale)
        p2 = (cx - 14 * scale, cy - 15 * scale)
        p3 = (cx - 8 * scale, cy + 7 * scale)
        p4 = (cx + 14 * scale, cy + 7 * scale)
        draw.line([p1, p2, p3, p4], fill=c_main, width=lw, joint="curve")
        # Basket body polygon
        basket = [
            (cx - 12.5 * scale, cy - 9.5 * scale),
            (cx + 18.5 * scale, cy - 9.5 * scale),
            (cx + 14.0 * scale, cy + 4.5 * scale),
            (cx - 7.5 * scale, cy + 4.5 * scale),
        ]
        draw.polygon(basket, fill=(255, 122, 45, 255), outline=c_main)
        # Subtle horizontal stripe on basket
        draw.line([(cx - 8.5 * scale, cy - 2.5 * scale), (cx + 14.5 * scale, cy - 2.5 * scale)], fill=c_hi, width=max(2, int(1.8 * scale)))
        # Two wheels
        wr = 3.8 * scale
        for wx in (cx - 5.5 * scale, cx + 11.5 * scale):
            wy = cy + 14.5 * scale
            draw.ellipse([wx - wr, wy - wr, wx + wr, wy + wr], fill=c_hi, outline=c_main, width=max(2, int(1.4 * scale)))

    elif st == "bag":
        img, draw = _draw_base_disc(size, scale, (24, 26, 35), (251, 191, 36))
        # Arched handle
        hr_x, hr_y = 8.5 * scale, 10.5 * scale
        draw.arc(
            [cx - hr_x, cy - 21.5 * scale, cx + hr_x, cy - 2.0 * scale],
            start=180,
            end=360,
            fill=(255, 240, 210, 255),
            width=max(3, int(3.2 * scale)),
        )
        # Tapered shopping tote body
        bag_pts = [
            (cx - 15.5 * scale, cy - 10.5 * scale),
            (cx + 15.5 * scale, cy - 10.5 * scale),
            (cx + 18.5 * scale, cy + 17.5 * scale),
            (cx - 18.5 * scale, cy + 17.5 * scale),
        ]
        draw.polygon(bag_pts, fill=(255, 107, 53, 255), outline=(253, 210, 92, 255))
        # Handle rivets + small 4-point sparkle accent on bag front
        for rx in (cx - hr_x, cx + hr_x):
            rr = 1.9 * scale
            draw.ellipse([rx - rr, cy - 7.5 * scale - rr, rx + rr, cy - 7.5 * scale + rr], fill=(255, 248, 230, 255))
        # Tiny heart/smile curve on bag
        draw.arc(
            [cx - 6.5 * scale, cy - 1.5 * scale, cx + 6.5 * scale, cy + 9.5 * scale],
            start=15,
            end=165,
            fill=(255, 245, 230, 245),
            width=max(2, int(2.4 * scale)),
        )

    elif st == "star":
        img, draw = _draw_base_disc(size, scale, (20, 26, 42), (250, 204, 21))
        outer_r = 21.5 * scale
        inner_r = 9.4 * scale
        pts = []
        pts_sh = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = outer_r if i % 2 == 0 else inner_r
            px = cx + r * math.cos(ang)
            py = cy + 1.0 * scale + r * math.sin(ang)
            pts.append((px, py))
            pts_sh.append((px, py + 1.5 * scale))
        draw.polygon(pts_sh, fill=(161, 98, 7, 220))
        draw.polygon(pts, fill=(250, 204, 21, 255))
        # Gloss dot
        gr = 2.6 * scale
        draw.ellipse([cx - 4 * scale - gr, cy - 4 * scale - gr, cx - 4 * scale + gr, cy - 4 * scale + gr], fill=(254, 249, 195, 200))

    elif st == "gift":
        img, draw = _draw_base_disc(size, scale, (30, 22, 34), (251, 113, 133))
        # Bow loops on top
        lw_b = max(2, int(2.8 * scale))
        gold = (253, 224, 71, 255)
        draw.ellipse([cx - 12 * scale, cy - 20.5 * scale, cx - 1 * scale, cy - 10.5 * scale], outline=gold, width=lw_b)
        draw.ellipse([cx + 1 * scale, cy - 20.5 * scale, cx + 12 * scale, cy - 10.5 * scale], outline=gold, width=lw_b)
        # Lid + Box
        draw.rounded_rectangle(
            [cx - 18.5 * scale, cy - 12.0 * scale, cx + 18.5 * scale, cy - 4.0 * scale],
            radius=2.5 * scale,
            fill=(244, 63, 94, 255),
        )
        draw.rounded_rectangle(
            [cx - 16.0 * scale, cy - 4.0 * scale, cx + 16.0 * scale, cy + 17.5 * scale],
            radius=3.0 * scale,
            fill=(225, 29, 72, 255),
        )
        # Vertical & horizontal gold ribbons
        draw.rectangle([cx - 3.0 * scale, cy - 12.0 * scale, cx + 3.0 * scale, cy + 17.5 * scale], fill=gold)
        draw.rectangle([cx - 16.0 * scale, cy + 4.0 * scale, cx + 16.0 * scale, cy + 9.0 * scale], fill=gold)

    elif st == "verified":
        img, draw = _draw_base_disc(size, scale, (19, 30, 28), (52, 211, 153))
        ir = 20.5 * scale
        draw.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=(16, 185, 129, 255))
        # Crisp bold white checkmark
        ck_pts = [
            (cx - 9.5 * scale, cy + 0.5 * scale),
            (cx - 2.2 * scale, cy + 8.0 * scale),
            (cx + 10.8 * scale, cy - 6.8 * scale),
        ]
        draw.line(ck_pts, fill=(255, 255, 255, 255), width=max(4, int(4.4 * scale)), joint="curve")

    else:  # "heart"
        img, draw = _draw_base_disc(size, scale, (28, 25, 32), (255, 92, 122))
        cy_h = cy + 1.5 * scale
        pts = []
        heart_scale = (S * 0.245) / 16.0
        for i in range(360):
            t = math.radians(i)
            hx = 16.0 * (math.sin(t) ** 3)
            hy = -(
                13.0 * math.cos(t)
                - 5.0 * math.cos(2 * t)
                - 2.0 * math.cos(3 * t)
                - math.cos(4 * t)
            )
            pts.append((cx + hx * heart_scale, cy_h + hy * heart_scale))
        pts_shadow = [(px, py + 1.2 * scale) for px, py in pts]
        draw.polygon(pts_shadow, fill=(140, 18, 45, 220))
        draw.polygon(pts, fill=(255, 59, 92, 255))
        hl_r = 2.4 * scale
        hl_cx = cx - 5.2 * scale
        hl_cy = cy_h - 4.8 * scale
        draw.ellipse([hl_cx - hl_r, hl_cy - hl_r, hl_cx + hl_r, hl_cy + hl_r], fill=(255, 210, 220, 190))

    final_img = img.resize((size, size), Image.Resampling.LANCZOS)
    final_img.save(out_png_path, format="PNG")
    return out_png_path


def render_compact_heart_badge_png(out_png_path: str, size: int = BADGE_SIZE) -> str:
    """Backward-compatible helper rendering the compact Heart badge."""
    return render_vids_badge_png(out_png_path, style="heart", size=size)


def ensure_vids_badge_png(style: str = "heart") -> str:
    st = str(style or "heart").strip().lower()
    if st not in BADGE_STYLES:
        st = choose_vids_badge_style(st)
    assets_dir = Path(__file__).resolve().parent.parent / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    fname = "vids_heart_cover_88.png" if st == "heart" else f"vids_{st}_cover_88.png"
    badge_path = assets_dir / fname
    if not badge_path.is_file() or badge_path.stat().st_size < 500:
        render_vids_badge_png(str(badge_path), style=st, size=BADGE_SIZE)
    return str(badge_path)


def ensure_default_vids_badge_png() -> str:
    return ensure_vids_badge_png("heart")


def _get_star_ncc_template():
    global _STAR_TEMPLATE_CACHE
    if _STAR_TEMPLATE_CACHE is not None or _np is None:
        return _STAR_TEMPLATE_CACHE
    size = 120
    cx, cy, rx, ry = 60.0, 60.5, 37.0, 37.5
    yy, xx = _np.mgrid[0:size, 0:size]
    dx = _np.abs(xx - cx) / rx
    dy = _np.abs(yy - cy) / ry
    dist = (dx ** 0.58) + (dy ** 0.58)
    tmpl = _np.clip(1.0 - dist, 0.0, 1.0)
    im = Image.fromarray((tmpl * 255.0).astype(_np.uint8), mode="L").filter(ImageFilter.GaussianBlur(radius=1.0))
    arr = _np.asarray(im, dtype=_np.float32) / 255.0
    mask = ((xx - cx) ** 2 + (yy - cy) ** 2) <= (44.0 ** 2)
    vals = arr[mask]
    vals_zm = vals - vals.mean()
    denom = float(_np.linalg.norm(vals_zm)) + 1e-8
    ring_r = _np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    dark_ring_mask = (ring_r >= 30.0) & (ring_r <= 38.5)
    center_disc_mask = ring_r <= 20.0
    _STAR_TEMPLATE_CACHE = (vals_zm, denom, mask, dark_ring_mask, center_disc_mask)
    return _STAR_TEMPLATE_CACHE


def _crop_already_has_opaque_badge(arr_rgb: "_np.ndarray", dark_ring_mask, center_disc_mask) -> bool:
    """Detect if any of our 6 dark-backed vivid badges is already overlaid at (900, 1737)."""
    luma = 0.299 * arr_rgb[:, :, 0] + 0.587 * arr_rgb[:, :, 1] + 0.114 * arr_rgb[:, :, 2]
    ring_luma = luma[dark_ring_mask]
    if float(_np.mean(ring_luma)) < 48.0 and float(_np.std(ring_luma)) < 32.0:
        c_rgb = arr_rgb[center_disc_mask]
        chroma = _np.max(c_rgb, axis=1) - _np.min(c_rgb, axis=1)
        if float(_np.percentile(chroma, 85)) > 75.0:
            return True
    return False


def frame_has_vids_sparkle_logo(rgb_img: Image.Image) -> bool:
    """
    Detect the fixed Google Vids translucent 4-point star at (900, 1737.5) on a single 1080x1920 RGB image.
    """
    if rgb_img.size != (1080, 1920):
        rgb_img = rgb_img.resize((1080, 1920), Image.Resampling.BILINEAR)
    crop = rgb_img.crop((840, 1677, 960, 1797))
    if _np is not None:
        tmpl = _get_star_ncc_template()
        if tmpl is not None:
            star_zm, star_norm, roi_mask, dark_ring_mask, center_disc_mask = tmpl
            arr = _np.asarray(crop, dtype=_np.float32)
            if _crop_already_has_opaque_badge(arr, dark_ring_mask, center_disc_mask):
                return False
            luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
            f_im = Image.fromarray(_np.clip(luma, 0, 255).astype(_np.uint8), mode="L")
            bg_im = f_im.filter(ImageFilter.GaussianBlur(radius=14.0))
            res = _np.asarray(f_im, dtype=_np.float32) - _np.asarray(bg_im, dtype=_np.float32)
            roi_vals = res[roi_mask]
            roi_zm = roi_vals - roi_vals.mean()
            roi_norm = float(_np.linalg.norm(roi_zm))
            if roi_norm < 1e-4:
                return False
            ncc = float(_np.dot(roi_zm, star_zm) / (roi_norm * star_norm))
            peak_delta = float(_np.mean(res[57:64, 57:64]))
            return ncc >= 0.285 and peak_delta >= 3.5

    px = rgb_img.load()
    star_pts = [(900, 1737), (900, 1723), (900, 1751), (886, 1737), (914, 1737)]
    bg_pts = [(876, 1713), (924, 1713), (876, 1761), (924, 1761)]
    mean_star = sum(0.299 * px[x, y][0] + 0.587 * px[x, y][1] + 0.114 * px[x, y][2] for x, y in star_pts) / len(star_pts)
    mean_bg = sum(0.299 * px[x, y][0] + 0.587 * px[x, y][1] + 0.114 * px[x, y][2] for x, y in bg_pts) / len(bg_pts)
    return (mean_star - mean_bg) >= 10.5


def score_video_vids_watermark(video_path: str) -> Tuple[float, float]:
    """
    Multi-frame Normalized Cross-Correlation (NCC) against the exact (900, 1737.5) 4-point sparkle template.
    """
    if _np is None or not video_path or not os.path.isfile(video_path):
        return 0.0, 0.0
    tmpl = _get_star_ncc_template()
    if tmpl is None:
        return 0.0, 0.0
    star_zm, star_norm, roi_mask, dark_ring_mask, center_disc_mask = tmpl
    fb = 120 * 120 * 3
    residuals = []
    for ss in (0.75, 3.85, 7.35):
        try:
            cmd = [
                "ffmpeg",
                "-v", "error",
                "-ss", f"{ss:.2f}",
                "-i", video_path,
                "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,crop=120:120:840:1677",
                "-frames:v", "1",
                "-f", "rawvideo",
                "-pix_fmt", "rgb24",
                "-",
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=6)
            if res.returncode == 0 and len(res.stdout) >= fb:
                arr = _np.frombuffer(res.stdout[:fb], dtype=_np.uint8).reshape((120, 120, 3)).astype(_np.float32)
                if _crop_already_has_opaque_badge(arr, dark_ring_mask, center_disc_mask):
                    return 0.0, 0.0
                luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
                f_im = Image.fromarray(_np.clip(luma, 0, 255).astype(_np.uint8), mode="L")
                bg_im = f_im.filter(ImageFilter.GaussianBlur(radius=14.0))
                residuals.append(_np.asarray(f_im, dtype=_np.float32) - _np.asarray(bg_im, dtype=_np.float32))
        except Exception:
            continue
    if not residuals:
        return 0.0, 0.0
    mean_res = _np.mean(residuals, axis=0)
    roi_vals = mean_res[roi_mask]
    roi_zm = roi_vals - roi_vals.mean()
    roi_norm = float(_np.linalg.norm(roi_zm))
    if roi_norm < 1e-4:
        return 0.0, 0.0
    ncc = float(_np.dot(roi_zm, star_zm) / (roi_norm * star_norm))
    peak_delta = float(_np.mean(mean_res[57:64, 57:64]))
    return ncc, peak_delta


def has_vids_sidecar(video_path: str) -> bool:
    """Check `<video_path>.vids_wm` as well as parent folder when `<video_path>` is in `_trimmed`."""
    if not video_path:
        return False
    if os.path.isfile(video_path + ".vids_wm"):
        return True
    p_abs = os.path.abspath(video_path)
    bname = os.path.basename(p_abs)
    parent_dir = os.path.dirname(p_abs)
    if bname.startswith("_trimmed_"):
        orig_in_same = os.path.join(parent_dir, bname[len("_trimmed_"):])
        if os.path.isfile(orig_in_same + ".vids_wm"):
            return True
    if os.path.basename(parent_dir).startswith("_trimmed"):
        orig_cand = os.path.join(os.path.dirname(parent_dir), bname)
        if os.path.isfile(orig_cand + ".vids_wm"):
            return True
    return False


def clip_has_vids_watermark(video_path: str) -> bool:
    """
    Primary check: deterministic `.vids_wm` marker written by `GoogleVidsClient.generate_video`.
    Fallback check: multi-frame NCC signature (`NCC >= 0.285` and `peak_delta >= 5.0`) at fixed (900, 1737.5).
    """
    if not video_path or not os.path.isfile(video_path):
        return False
    if has_vids_sidecar(video_path):
        return True
    ncc, peak_delta = score_video_vids_watermark(video_path)
    return ncc >= 0.285 and peak_delta >= 5.0


def overlay_vids_badge_inplace(
    video_path: str,
    style: str = "",
    skip_intro_sec: float = 0.0,
    crf: int = 18,
    preset: str = "fast",
) -> bool:
    """
    Overlay a compact 88x88 badge at (856, 1693) onto an existing 1080x1920 MP4 in-place
    while copying audio losslessly (`-c:a copy`).
    """
    if not video_path or not os.path.isfile(video_path):
        return False
    eff_style = style or choose_vids_badge_style(os.path.basename(video_path))
    badge_png = ensure_vids_badge_png(eff_style)
    p_abs = os.path.abspath(video_path)
    tmp_out = p_abs + f".vids_cov_{os.getpid()}.tmp.mp4"
    enable_expr = f":enable='gte(t,{skip_intro_sec:.2f})'" if skip_intro_sec > 0.01 else ""
    fc = (
        f"[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,"
        f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1[vb];"
        f"[1:v]format=rgba[vbadge];"
        f"[vb][vbadge]overlay={BADGE_X}:{BADGE_Y}:eof_action=repeat{enable_expr},format=yuv420p[vout]"
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", p_abs,
        "-i", badge_png,
        "-filter_complex", fc,
        "-map", "[vout]",
        "-map", "0:a?",
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", str(crf),
        "-c:a", "copy",
        "-movflags", "+faststart",
        tmp_out,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0 or not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) < 20000:
        try:
            if os.path.exists(tmp_out):
                os.remove(tmp_out)
        except OSError:
            pass
        return False
    os.replace(tmp_out, p_abs)
    return True
