#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build final 1080p 60fps video: concat scenes + Kho Template Subtitle (Karaoke / Custom ASS) + top-left slide overlays.
Usage: python3 build_final.py spec.json
"""
import json, subprocess, sys, os, shutil, re

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

try:
    import engine_settings_manager as _esm
except Exception:
    _esm = None

try:
    from subtitle_template_engine import (
        DEFAULT_SUBTITLE_SETTINGS,
        build_ass_from_subtitle_settings,
    )
except Exception:
    DEFAULT_SUBTITLE_SETTINGS = {}
    build_ass_from_subtitle_settings = None

TARGET_FPS = 60


def ts(s):
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = s % 60
    return f"{h}:{m:02d}:{sec:05.2f}"


def probe_clip_duration(clip_path: str, default_dur: float = 10.0) -> float:
    if not os.path.exists(clip_path):
        return default_dur
    try:
        r = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                clip_path,
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        val = float((r.stdout or "").strip())
        if 2.0 <= val <= 30.0:
            return val
    except Exception:
        pass
    return default_dur


def compute_face_safe_comment_pos_y(
    scene1_video_path: str,
    card_png_path: str,
    requested_y: int = 950,
    max_scale_w: int = 820,
) -> int:
    """
    Ensure the TikTok Reply-to-Comment sticker NEVER overlaps the character's face/head on 1080x1920 vertical video:
      1. Detects face bounding boxes across early frames (0.5s, 1.8s, 3.2s) of Scene 1 via OpenCV Haar cascades.
      2. Places the comment card cleanly BELOW the character's chin (`chin_y + 42px`, chest zone like @daumegym31),
         clamped safely above Karaoke subtitles (`y <= 1555 - card_h`).
      3. Even if OpenCV is unavailable or face is angled, strictly forbids the portrait head band `[240 .. 940]`.
    """
    card_h = 260
    try:
        from PIL import Image as _PilIm
        with _PilIm.open(card_png_path) as _cim:
            cw, ch = _cim.size
            if cw > 0 and ch > 0:
                eff_w = min(max_scale_w, cw)
                card_h = int(round(ch * (eff_w / float(cw))))
    except Exception:
        pass

    detected_head_top = None
    detected_chin_bot = None
    if scene1_video_path and os.path.isfile(scene1_video_path):
        try:
            import cv2 as _cv2
            import numpy as _np_bf

            cascades = []
            for cname in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"):
                cp = os.path.join(_cv2.data.haarcascades, cname)
                if os.path.isfile(cp):
                    c_obj = _cv2.CascadeClassifier(cp)
                    if not c_obj.empty():
                        cascades.append(c_obj)
            if cascades:
                sw, sh = 540, 960
                fb_len = sw * sh
                for ss in (0.55, 1.80, 3.10):
                    r_f = subprocess.run(
                        [
                            "ffmpeg", "-v", "error",
                            "-ss", f"{ss:.2f}",
                            "-i", scene1_video_path,
                            "-vf", f"scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,scale={sw}:{sh}",
                            "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-",
                        ],
                        capture_output=True,
                        timeout=6,
                    )
                    if r_f.returncode != 0 or len(r_f.stdout) < fb_len:
                        continue
                    gray = _np_bf.frombuffer(r_f.stdout[:fb_len], dtype=_np_bf.uint8).reshape((sh, sw))
                    gray_eq = _cv2.equalizeHist(gray)
                    best_box = None
                    for cas in cascades:
                        faces = cas.detectMultiScale(gray_eq, scaleFactor=1.1, minNeighbors=4, minSize=(75, 75))
                        for (fx, fy, fw, fh) in faces:
                            # Map to 1080x1920
                            X, Y, W, H = fx * 2, fy * 2, fw * 2, fh * 2
                            if 80 <= Y <= 1020 and W >= 150:
                                if best_box is None or (W * H) > (best_box[2] * best_box[3]):
                                    best_box = (X, Y, W, H)
                        if best_box is not None:
                            break
                    if best_box is not None:
                        _, Y, _, H = best_box
                        h_top = max(0, int(Y - H * 0.42))
                        c_bot = int(Y + H * 1.15)
                        detected_head_top = h_top if detected_head_top is None else min(detected_head_top, h_top)
                        detected_chin_bot = c_bot if detected_chin_bot is None else max(detected_chin_bot, c_bot)
        except Exception:
            pass

    y = int(requested_y)
    max_allowed_y = max(930, 1555 - card_h)
    if detected_chin_bot is not None and detected_head_top is not None:
        safe_chest_y = detected_chin_bot + 40
        # Check if requested position overlaps [detected_head_top - 16 .. safe_chest_y]
        if (y + card_h) > (detected_head_top - 16) and y < safe_chest_y:
            y = safe_chest_y
    else:
        # Fallback portrait head-zone guard: never place comment card across [220 .. 945]
        if (y + card_h) > 220 and y < 945:
            y = 950

    return min(y, max_allowed_y)


def build_ass(spec, ass_path, scene_durations, subtitle_settings=None):
    if build_ass_from_subtitle_settings is not None:
        return build_ass_from_subtitle_settings(
            spec=spec,
            ass_path=ass_path,
            scene_durations=scene_durations,
            subtitle_settings=subtitle_settings,
        )

    # Fallback mặc định chuẩn hiện tại (Font DejaVu Sans cỡ 48, Trắng + Vàng Gold #FFE066, Viền đen 3px, MarginV 225)
    L = []
    L.append(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n"
        "ScaledBorderAndShadow: yes\n"
    )
    L.append(
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
        "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
    )
    L.append(
        "Style: Sub,DejaVu Sans,48,&H00FFFFFF,&H0066E0FF,&H00000000,"
        "&H80000000,-1,0,0,0,100,100,0,0,1,3,0,2,30,30,225,1\n"
    )
    L.append(
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
    )
    off = 0.0
    for i, sc in enumerate(spec["scenes"]):
        sc_dur = scene_durations[i] if i < len(scene_durations) else 10.0
        phrases = sc.get("phrases") or []
        total = sum(max(1, sw) for _, sw in phrases) or max(1, sc.get("words", 10))
        t = off
        for _, (text, sw) in enumerate(phrases):
            text_str = str(text or "").strip().upper()
            if not text_str:
                continue
            dur = (max(1, sw) / float(total)) * sc_dur
            toks = text_str.split()
            kcs = max(1, int(round(dur * 100 / max(1, len(toks)))))
            ktxt = "".join(f"{{\\k{kcs}}}{w} " for w in toks).rstrip()
            L.append(
                f"Dialogue: 0,{ts(t)},{ts(t+dur)},Sub,,0,0,0,,"
                f"{{\\fad(150,150)}}{ktxt}\n"
            )
            t += dur
        off += sc_dur
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write("".join(L))
    return ass_path


def main():
    cli_args = [a for a in sys.argv[1:] if not a.startswith("--")]
    skip_auto_thumb = "--skip-auto-thumb" in sys.argv[1:]
    inject_existing_thumb_only = "--inject-existing-thumb" in sys.argv[1:]
    spec_path = cli_args[0]
    base = os.path.dirname(os.path.abspath(spec_path))
    spec = json.load(open(spec_path, encoding="utf-8"))
    n_scenes = len(spec["scenes"])
    assert n_scenes >= 2, "need at least 2 scenes"
    orig_scene_files = [os.path.join(base, sc["file"]) for sc in spec["scenes"]]

    # 0. Hậu kỳ phân tích lại giọng nói: cắt khoảng lặng & lọc từ lặp để nói xuyên suốt như 1 video liền mạch
    if spec.get("postprocess_speech_continuity"):
        try:
            from speech_continuity_postproc import postprocess_project_scenes_for_continuity
            max_pause_cfg = float(spec.get("max_internal_pause_sec", 0.36))
            pp_rep = postprocess_project_scenes_for_continuity(
                base_dir=base,
                spec=spec,
                max_internal_pause_sec=max_pause_cfg,
            )
            print(
                f"SPEECH_CONTINUITY_OK: {pp_rep.get('total_orig_sec')}s -> {pp_rep.get('total_trimmed_sec')}s",
                flush=True,
            )
        except Exception as pp_err:
            print(f"[WARN] speech_continuity_postproc skipped: {pp_err}", flush=True)

    overlay_layout = str(spec.get("overlay_layout") or "top_left").strip().lower()
    ov = []
    if overlay_layout != "none":
        ov = [im for im in (spec.get("overlays") or []) if os.path.exists(os.path.join(base, im))]
        if not ov:
            p_img_dir = os.path.join(base, "product_images")
            if os.path.isdir(p_img_dir):
                for fn in sorted(os.listdir(p_img_dir)):
                    if fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        ov.append(os.path.join("product_images", fn))
            if not ov and os.path.exists(os.path.join(base, "v1-refimg.jpg")):
                ov.append("v1-refimg.jpg")
        ov = ov[:5]
        if overlay_layout == "top_left":
            assert len(ov) >= 1, "need at least 1 overlay image"

    # Kiểm tra & tự tạo ảnh Card Rep Comment TikTok (nếu kịch bản bật `comment_card`)
    cmt_card_rel = ""
    cmt_start_s = 0.0
    cmt_end_s = 4.8
    cmt_pos_x = "48"
    cmt_pos_y = 840
    cc_cfg = spec.get("comment_card")
    if isinstance(cc_cfg, dict) and cc_cfg.get("enabled", False):
        cmt_card_rel = str(cc_cfg.get("card_file") or "_tokcomment_card.png").strip()
        cmt_card_abs = os.path.join(base, cmt_card_rel)
        if not os.path.isfile(cmt_card_abs):
            try:
                from tiktok_comment_card import render_tiktok_comment_card
                render_tiktok_comment_card(
                    comment_text=str(cc_cfg.get("comment_text") or ""),
                    out_png_path=cmt_card_abs,
                    username=str(cc_cfg.get("username") or ""),
                    avatar_path=str(cc_cfg.get("avatar_path") or ""),
                    style=str(cc_cfg.get("style") or "postfully_reply"),
                    header_lang=str(cc_cfg.get("header_lang") or "vi"),
                    seed=cc_cfg.get("seed"),
                )
            except Exception as cc_err:
                print(f"[WARN] Could not render tiktok_comment_card: {cc_err}", flush=True)
        if os.path.isfile(cmt_card_abs):
            cmt_start_s = float(cc_cfg.get("start_sec", 0.0))
            cmt_end_s = float(cc_cfg.get("end_sec", 4.8))
            raw_px = str(cc_cfg.get("pos_x") if cc_cfg.get("pos_x") is not None else "48").strip()
            cmt_pos_x = "(W-w)/2" if raw_px.lower() in ("center", "(w-w)/2") else raw_px
            req_pos_y = int(cc_cfg.get("pos_y", 950))
            sc1_for_face = os.path.join(base, spec["scenes"][0]["file"]) if spec.get("scenes") else ""
            if not os.path.isfile(sc1_for_face) and orig_scene_files:
                sc1_for_face = orig_scene_files[0]
            cmt_pos_y = compute_face_safe_comment_pos_y(sc1_for_face, cmt_card_abs, requested_y=req_pos_y)
        else:
            cmt_card_rel = ""

    raw_scene_durations = [
        probe_clip_duration(os.path.join(base, sc["file"]), default_dur=float(spec.get("scene_duration_sec", 10.0)))
        for sc in spec["scenes"]
    ]
    speech_tempo = float(spec.get("speech_tempo") or 1.0)
    if abs(speech_tempo - 1.0) < 0.015 and _esm is not None:
        try:
            cfg_tempo = float((_esm.load_engine_settings() or {}).get("final_speech_tempo") or 1.0)
            if 0.85 <= cfg_tempo <= 1.30:
                speech_tempo = cfg_tempo
        except Exception:
            pass
    if speech_tempo < 0.85 or speech_tempo > 1.30:
        speech_tempo = 1.0
    use_tempo = abs(speech_tempo - 1.0) >= 0.015
    if use_tempo:
        print(f"SPEECH_TEMPO_ACTIVE: {speech_tempo:.2f}x", flush=True)
    scene_durations = [
        (d / speech_tempo if use_tempo else d)
        for d in raw_scene_durations
    ]
    if use_tempo and cmt_card_rel:
        cmt_start_s = cmt_start_s / speech_tempo
        cmt_end_s = cmt_end_s / speech_tempo
    total_dur = sum(scene_durations)

    # Hardware-aware FFmpeg configuration & Subtitle Template settings from engine_settings_manager
    threads_cnt = 4
    use_nvenc = False
    cpu_preset = "medium"
    auto_gen_thumb = True
    auto_inject_01s = True
    sub_settings = dict(DEFAULT_SUBTITLE_SETTINGS or {})
    if _esm is not None:
        try:
            cfg = _esm.load_engine_settings()
            hw = cfg.get("hardware") or {}
            threads_cnt = int(cfg.get("ffmpeg_threads_per_job") or 4)
            enc_pref = cfg.get("video_encoder", "auto")
            use_nvenc = (enc_pref == "h264_nvenc") or (enc_pref == "auto" and hw.get("has_nvenc"))
            cpu_preset = cfg.get("ffmpeg_preset") or "fast"
            if cpu_preset not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium"):
                cpu_preset = "fast"
            auto_gen_thumb = bool(cfg.get("auto_generate_thumbnail", True))
            auto_inject_01s = bool(cfg.get("auto_inject_thumbnail_01s", True))
            if isinstance(cfg.get("subtitle_settings"), dict):
                sub_settings.update(cfg["subtitle_settings"])
        except Exception:
            pass
    if isinstance(spec.get("subtitle_settings"), dict):
        sub_settings.update(spec["subtitle_settings"])
    if spec.get("skip_thumbnail"):
        auto_gen_thumb = False
        auto_inject_01s = False
        inject_existing_thumb_only = False

    out_rel = os.path.basename(spec["output"])
    tmp_out_rel = "_tmp_build_" + out_rel
    tmp_out = os.path.join(base, tmp_out_rel)
    out = os.path.join(base, out_rel)
    ass_rel = "_tmp_" + out_rel.replace(".mp4", ".ass")
    ass = os.path.join(base, ass_rel)
    old_same_ass = os.path.join(base, out_rel.replace(".mp4", ".ass"))
    if os.path.exists(old_same_ass):
        try:
            os.remove(old_same_ass)
        except OSError:
            pass
    build_ass(spec, ass, scene_durations, subtitle_settings=sub_settings)

    # Nếu có dòng khuyến cáo chuẩn Policy ngành Sức khoẻ / TPCN thì chèn chữ trắng viền đen sắc nét 2 dòng (KHÔNG hộp nền đen, chuẩn mẫu thực chiến)
    disclaimer_txt = str(spec.get("health_disclaimer_text") or "").strip()
    if disclaimer_txt and os.path.isfile(ass):
        try:
            with open(ass, "r", encoding="utf-8") as f_ass:
                ass_content = f_ass.read()
            disc_style = (
                "Style: HealthDisc,DejaVu Sans,30,&H00FFFFFF,&H00FFFFFF,&H00000000,"
                "&H00000000,-1,0,0,0,100,100,0,0,1,2.6,0,2,36,36,46,1\n"
            )
            ass_content = ass_content.replace("[Events]\n", disc_style + "\n[Events]\n", 1)
            disc_clean = disclaimer_txt.replace("\n", "\\N")
            ass_content += f"Dialogue: 1,0:00:00.00,{ts(total_dur)},HealthDisc,,0,0,0,,{disc_clean}\n"
            with open(ass, "w", encoding="utf-8") as f_ass:
                f_ass.write(ass_content)
        except Exception:
            pass

    n_ov = len(ov)
    marks = []
    if n_ov > 0:
        if overlay_layout == "health_center_showcase" and len(scene_durations) >= 3:
            # Chuẩn video mẫu Sức khoẻ/TPCN: Hiển thị khung ảnh chi tiết thành phần/cách dùng ở giữa-dưới màn hình
            # trong nửa sau Cảnh 2 và toàn bộ Cảnh 3 (giữ trọn phần đầu Cảnh 1 đọc CMT và Cảnh cuối chốt đơn nhìn trực diện)
            ov_start = round(scene_durations[0] + scene_durations[1] * 0.35, 2)
            ov_end = round(sum(scene_durations[:-1]), 2)
            if ov_end <= ov_start + 3.0:
                ov_start = round(scene_durations[0], 2)
                ov_end = round(total_dur * 0.82, 2)
            ov_window = max(3.0, ov_end - ov_start)
            step = ov_window / float(n_ov)
            for idx_ov in range(n_ov):
                t_a = round(ov_start + idx_ov * step, 2)
                t_b = round(ov_end if idx_ov == n_ov - 1 else (ov_start + (idx_ov + 1) * step), 2)
                marks.append((t_a, t_b))
        elif overlay_layout == "top_left_compact":
            ov_start = round(scene_durations[0], 2) if len(scene_durations) >= 2 else 0.0
            ov_window = max(3.0, total_dur - ov_start)
            step = ov_window / float(n_ov)
            for idx_ov in range(n_ov):
                t_a = round(ov_start + idx_ov * step, 2)
                t_b = round(total_dur if idx_ov == n_ov - 1 else (ov_start + (idx_ov + 1) * step), 2)
                marks.append((t_a, t_b))
        else:
            ov_window = min(20.0, max(total_dur - scene_durations[0], total_dur * 0.66))
            ov_start = max(0.0, total_dur - ov_window)
            step = ov_window / float(n_ov)
            for idx_ov in range(n_ov):
                t_a = round(ov_start + idx_ov * step, 2)
                t_b = round(total_dur if idx_ov == n_ov - 1 else (ov_start + (idx_ov + 1) * step), 2)
                marks.append((t_a, t_b))

    norm_v = []
    norm_a = []
    v_pts_flt = f"setpts=PTS/{speech_tempo:.4f}," if use_tempo else ""
    a_tmp_flt = f"atempo={speech_tempo:.4f}," if use_tempo else ""
    for idx in range(n_scenes):
        norm_v.append(
            f"[{idx}:v]{v_pts_flt}scale=1080:1920:force_original_aspect_ratio=decrease,"
            f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={TARGET_FPS},format=yuv420p[vn{idx}];"
        )
        if spec.get("postprocess_speech_continuity"):
            norm_a.append(
                f"[{idx}:a]{a_tmp_flt}loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[an{idx}];"
            )
        else:
            norm_a.append(
                f"[{idx}:a]{a_tmp_flt}aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[an{idx}];"
            )

    v_inputs = "".join(f"[vn{i}]" for i in range(n_scenes))
    a_inputs = "".join(f"[an{i}]" for i in range(n_scenes))

    fc = (
        "".join(norm_v)
        + "".join(norm_a)
        + f"{v_inputs}concat=n={n_scenes}:v=1:a=0[vcat];"
        + f"{a_inputs}concat=n={n_scenes}:v=0:a=1[acat];"
    )
    if overlay_layout == "health_center_showcase":
        ov_box_sz = int(spec.get("overlay_box_size") or 800)
        ov_xy = "(W-w)/2:835"
    elif overlay_layout == "top_left_compact":
        ov_box_sz = int(spec.get("overlay_box_size") or 310)
        ov_xy = "28:34"
    elif overlay_layout == "top_right_compact":
        ov_box_sz = int(spec.get("overlay_box_size") or 310)
        ov_xy = "W-w-28:34"
    else:
        ov_box_sz = int(spec.get("overlay_box_size") or 390)
        ov_xy = "30:30"
    for j in range(n_ov):
        fc += (
            f"[{n_scenes + j}:v]scale={ov_box_sz}:{ov_box_sz}:force_original_aspect_ratio=decrease,"
            f"pad={ov_box_sz}:{ov_box_sz}:(ow-iw)/2:(oh-ih)/2:color=black@0.0,format=rgba[ov{j+1}];"
        )

    prev = "vcat"
    # 1. Chèn các ảnh Slide Sản Phẩm / Bảng Thành Phần
    for j, (a, b) in enumerate(marks, start=1):
        nxt = f"vov{j}"
        fc += f"[{prev}][ov{j}]overlay={ov_xy}:eof_action=repeat:enable='between(t,{a},{b})'[{nxt}];"
        prev = nxt

    # 1B. Chèn Card Rep Comment TikTok chuẩn Postfully ở phần mở đầu Cảnh 1 (giữ nguyên độ nét & tỷ lệ auto-fit gốc)
    next_extra_input_idx = n_scenes + n_ov
    if cmt_card_rel:
        cmt_input_idx = next_extra_input_idx
        next_extra_input_idx += 1
        fc += (
            f"[{cmt_input_idx}:v]scale='min(820,iw)':-1,format=rgba[vcmt];"
            f"[{prev}][vcmt]overlay={cmt_pos_x}:{cmt_pos_y}:eof_action=repeat:enable='between(t,{cmt_start_s:.2f},{cmt_end_s:.2f})'[vcmt_out];"
        )
        prev = "vcmt_out"

    # 1C. Tự động che logo góc phải dưới cố định của Google Vids bằng icon Trái Tim nhỏ gọn (88x88 tại 856:1693)
    vids_badge_abs = ""
    if spec.get("cover_vids_logo") is not False:
        try:
            import vids_watermark_badge as _vwb
            cand_vids_clips = list(
                dict.fromkeys(
                    orig_scene_files + [os.path.join(base, sc["file"]) for sc in spec["scenes"]]
                )
            )
            need_vids_cover = bool(spec.get("cover_vids_logo")) or any(
                _vwb.clip_has_vids_watermark(p) for p in cand_vids_clips
            )
            if need_vids_cover:
                badge_style = str(spec.get("vids_badge_style") or "").strip() or _vwb.choose_vids_badge_style(out_rel)
                vids_badge_abs = _vwb.ensure_vids_badge_png(badge_style)
                badge_input_idx = next_extra_input_idx
                next_extra_input_idx += 1
                fc += (
                    f"[{badge_input_idx}:v]format=rgba[vvids_badge];"
                    f"[{prev}][vvids_badge]overlay={_vwb.BADGE_X}:{_vwb.BADGE_Y}:eof_action=repeat[vvids_cov];"
                )
                prev = "vvids_cov"
        except Exception as vw_err:
            print(f"[WARN] vids_watermark_badge check skipped: {vw_err}", flush=True)
            vids_badge_abs = ""

    # 2. Render Phụ đề chuyên nghiệp từ Kho Template Subtitle (`[vout]`)
    fc += f"[{prev}]ass='{ass_rel}'[vout]"

    cmd = ["ffmpeg", "-y", "-v", "error"]
    for sc in spec["scenes"]:
        cmd += ["-i", sc["file"]]
    for im in ov:
        cmd += ["-i", im]
    if cmt_card_rel:
        cmd += ["-i", cmt_card_rel]
    if vids_badge_abs:
        cmd += ["-i", vids_badge_abs]
    cmd += [
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[acat]",
        "-r", str(TARGET_FPS),
        "-threads", str(threads_cnt),
    ]
    cmd_prefix = list(cmd)
    cmd_tail = ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", tmp_out_rel]
    if use_nvenc:
        cmd = cmd_prefix + ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"] + cmd_tail
    else:
        cmd = cmd_prefix + ["-c:v", "libx264", "-preset", cpu_preset, "-crf", "19"] + cmd_tail
    ff_res = subprocess.run(cmd, cwd=base, capture_output=True, text=True)
    if ff_res.returncode != 0 and use_nvenc:
        # Fallback sang libx264 nếu h264_nvenc quá tải phiên GPU song song
        cmd_cpu = cmd_prefix + ["-c:v", "libx264", "-preset", cpu_preset, "-crf", "19"] + cmd_tail
        ff_res = subprocess.run(cmd_cpu, cwd=base, capture_output=True, text=True)
    if ff_res.returncode != 0:
        err_tail = "\n".join((ff_res.stderr or "").strip().splitlines()[-8:]) or f"exit code {ff_res.returncode}"
        print(f"[build_final][FFmpeg ERROR] {spec_path}:\n{err_tail}", file=sys.stderr, flush=True)
        raise RuntimeError(f"FFmpeg ghép video thất bại: {err_tail[:320]}")

    dst_central = out
    thumb_root_override_bf = None  # output root của lần build này (để thumbnail đi cùng chỗ với video)
    try:
        ws_root = os.path.dirname(os.path.dirname(base))
        final_videos_dir = os.path.join(ws_root, "final_videos")
        char_folder_bf = ""
        try:
            import storage_paths as _sp_bf
            char_hint_bf = str(spec.get("character") or spec.get("char_v") or "").strip()
            pid_hint_bf = os.path.basename(base)
            char_folder_bf = _sp_bf.infer_character_folder(out_rel, char_key=char_hint_bf, pid=pid_hint_bf)
            if os.path.normcase(os.path.abspath(os.path.dirname(base))) == os.path.normcase(os.path.abspath(_sp_bf.get_projects_dir())):
                final_videos_dir = _sp_bf.get_final_videos_dir()
        except Exception:
            m_nv_bf = re.search(r"(?:^|[_\-])(nv\d+)(?:[_\-\.]|$)", str(out_rel).lower())
            char_folder_bf = m_nv_bf.group(1) if m_nv_bf else "nv1"
        if os.path.basename(os.path.dirname(base)).lower() == "projects" or os.path.exists(final_videos_dir):
            target_fv_dir = os.path.join(final_videos_dir, char_folder_bf) if char_folder_bf else final_videos_dir
            os.makedirs(target_fv_dir, exist_ok=True)
            dst_central = os.path.join(target_fv_dir, os.path.basename(out_rel))
            thumb_root_override_bf = os.path.dirname(final_videos_dir)
            shutil.copy2(tmp_out, dst_central)
            try:
                os.remove(tmp_out)
            except OSError:
                pass
        else:
            os.replace(tmp_out, out)
    except Exception as e:
        print("WARN copying to final_videos:", e)

    # Auto-generate AI Thumbnail & inject 0.1s intro frame into Final Video (thumbnails saved strictly in thumbnails/<char>/)
    if _esm is not None and (inject_existing_thumb_only or (auto_gen_thumb and not skip_auto_thumb)):
        try:
            pid_dir = os.path.basename(base)
            spec_bname = os.path.basename(spec_path)
            m_vk = re.match(r"^spec_(.+)\.json$", spec_bname, re.I)
            vkey_str = m_vk.group(1) if m_vk else "v1"
            char_v_sp = str(spec.get("char_v") or "").strip()
            if not char_v_sp:
                out_stem = os.path.splitext(out_rel)[0]
                if out_stem.startswith(f"{pid_dir}_"):
                    char_v_sp = out_stem[len(pid_dir) + 1:]
            if not char_v_sp:
                try:
                    import sync_web_ui_state as _sws_bf
                    char_v_sp = _sws_bf.get_char_v_code(vkey_str, str(spec.get("character") or "nv1"))
                except Exception:
                    char_key_sp = str(spec.get("character") or "nv1")
                    char_v_sp = vkey_str if re.match(r"^nv\d+_v\d+$", vkey_str.lower()) else f"{char_key_sp}_{vkey_str}"
            if inject_existing_thumb_only:
                ex_th = _esm.get_variant_thumbnail_path(pid_dir, char_v_sp)
                if (not ex_th or not os.path.isfile(ex_th)) and auto_gen_thumb:
                    res_fb = _esm.generate_thumbnail_for_variant(
                        pid=pid_dir,
                        vkey=vkey_str,
                        inject_01s=False,
                        prefer_existing_ref=True,
                    )
                    if res_fb.get("ok"):
                        ex_th = str(res_fb.get("thumbnail_path") or res_fb.get("project_thumbnail_path") or "").strip()
                if ex_th and os.path.isfile(ex_th) and os.path.isfile(dst_central):
                    if auto_inject_01s:
                        dur_01s_bf = float((_esm.load_engine_settings() or {}).get("thumbnail_duration_sec") or 0.1)
                        inj_bf = _esm.inject_thumbnail_01s_into_video(dst_central, ex_th, duration_sec=dur_01s_bf)
                        if inj_bf and inj_bf.get("ok"):
                            print(f"THUMB_INJECT_OK: {ex_th} (duration={dur_01s_bf}s)")
                    try:
                        import storage_paths as _sp_th_bf
                        central_th = _sp_th_bf.get_central_thumbnail_output_path(
                            os.path.splitext(os.path.basename(dst_central))[0] + "_thumb.jpg",
                            char_key=char_v_sp,
                            pid=pid_dir,
                            root_override=thumb_root_override_bf,
                        )
                        if os.path.abspath(central_th) != os.path.abspath(ex_th):
                            shutil.copy2(ex_th, central_th)
                    except Exception:
                        pass
            else:
                res_th = _esm.generate_thumbnail_for_variant(
                    pid=pid_dir,
                    vkey=vkey_str,
                    inject_01s=auto_inject_01s,
                    prefer_existing_ref=True,
                )
                if res_th.get("ok"):
                    th_p = str(res_th.get("thumbnail_path") or res_th.get("project_thumbnail_path") or "").strip()
                    print(f"THUMB_OK: {th_p} (injected_01s={res_th.get('injected_01s')})")
        except Exception as th_err:
            print("WARN generating/injecting thumbnail:", th_err)

    r = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=width,height,codec_name,r_frame_rate",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1",
            dst_central,
        ],
        capture_output=True, text=True, check=True,
    )
    print(r.stdout)
    print("OK:", dst_central)


if __name__ == "__main__":
    main()
