# -*- coding: utf-8 -*-
"""
🎙️ HẬU KỲ GIỌNG NÓI LIỀN MẠCH — CẮT KHOẢNG LẶNG & LỌC LẶP TỪ (`speech_continuity_postproc.py`)
-------------------------------------------------------------------------------------------------
Phân tích lại từng file video phân cảnh (`v1-s1.mp4` .. `v1-sN.mp4`) bằng:
  1. Whisper ASR (`word_timestamps=True`, chạy offline qua model `base` đã cache cục bộ)
  2. Đường bao năng lượng âm thanh RMS 10ms (`16kHz PCM`) để bắt chính xác phụ âm đầu & âm đuôi
  3. Đối chiếu với kịch bản gốc (`expected_text`) của từng phân cảnh để:
     - Phát hiện & cắt bỏ các từ/cụm từ bị AI đọc lặp (`stutter / duplicate n-grams`) vượt quá kịch bản gốc
     - Phát hiện & cắt bỏ đoạn AI đọc vòng lại lần 2 ở cuối clip (`looping / second voice pass`)
     - Cắt bỏ khoảng lặng thừa ở đầu phân cảnh, cuối phân cảnh và các khoảng nghỉ dài bất thường giữa câu (`> 0.38s`),
       giữ đệm âm tự nhiên (`40–80ms`) + micro-fade `18ms` chống nổ tiếng (pop/click)
     - Tự động đo chính xác thời điểm kết thúc phần đọc Comment khách hàng ở Cảnh 1 (`comment_end_sec`)
       để tắt Card Rep CMT TikTok khớp từng phần mười giây với lời nói!
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import unicodedata
import wave
from typing import Optional

import numpy as np

_WHISPER_MODEL_CACHE = {}


def _get_whisper_model(model_name: str = "base"):
    if model_name in _WHISPER_MODEL_CACHE:
        return _WHISPER_MODEL_CACHE[model_name]
    try:
        import whisper
        m = whisper.load_model(model_name)
        _WHISPER_MODEL_CACHE[model_name] = m
        return m
    except Exception:
        return None


def _norm_vn_word(w: str) -> str:
    s = re.sub(r"[^\w\s]", "", str(w or "").lower(), flags=re.UNICODE).strip()
    return s


def _strip_accents(s: str) -> str:
    s = str(s or "").replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower().strip()


def _words_similar(a: str, b: str) -> bool:
    na, nb = _norm_vn_word(a), _norm_vn_word(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    sa, sb = _strip_accents(na), _strip_accents(nb)
    if sa == sb:
        return True
    if len(sa) >= 3 and len(sb) >= 3 and (sa[:3] == sb[:3]):
        return True
    return False


def _extract_expected_text_from_scene(sc: dict) -> str:
    if sc.get("expected_text"):
        return str(sc["expected_text"]).strip()
    if sc.get("dialogue"):
        return str(sc["dialogue"]).strip()
    phrases = sc.get("phrases") or []
    if phrases:
        return " ".join(str(p[0] or "").strip() for p in phrases if p and str(p[0] or "").strip())
    return ""


def _extract_wav_and_rms_db(video_path: str, tmp_wav: str, frame_ms: int = 10) -> tuple[float, np.ndarray]:
    """Trích xuất WAV mono 16kHz và tính mảng năng lượng RMS (dBFS) mỗi 10ms."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", video_path,
            "-vn", "-ac", "1", "-ar", "16000", "-f", "wav",
            tmp_wav,
        ],
        capture_output=True,
        check=True,
        timeout=45,
    )
    with wave.open(tmp_wav, "rb") as wf:
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    duration = n_frames / float(max(1, sr))
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    step = max(1, int(sr * frame_ms / 1000))
    n_win = max(1, int(math.ceil(len(samples) / float(step))))
    padded = np.pad(samples, (0, n_win * step - len(samples)))
    frames = padded.reshape(n_win, step)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    rms_db = 20.0 * np.log10(rms + 1e-9)
    return duration, rms_db


def _refine_word_bounds_with_rms(
    start_s: float,
    end_s: float,
    rms_db: np.ndarray,
    speech_thresh_db: float,
    duration: float,
    frame_ms: int = 10,
) -> tuple[float, float]:
    """Mở rộng nhẹ biên từ theo năng lượng âm thanh thực tế để không bao giờ cắt cụt phụ âm đầu/âm đuôi."""
    dt = frame_ms / 1000.0
    n = len(rms_db)
    i0 = max(0, min(n - 1, int(start_s / dt)))
    i1 = max(i0, min(n - 1, int(math.ceil(end_s / dt))))

    # Lùi tối đa 70ms nếu sát trước vẫn đang có năng lượng giọng nói
    look_back = max(0, i0 - 7)
    while i0 > look_back and rms_db[i0 - 1] > speech_thresh_db:
        i0 -= 1

    # Tiến tối đa 110ms để giữ trọn âm đuôi tiếng Việt (-ng, -nh, -m, -c, -t, nhá, nhé, ạ)
    look_fwd = min(n - 1, i1 + 11)
    while i1 < look_fwd and rms_db[i1] > (speech_thresh_db - 3.0):
        i1 += 1

    return max(0.0, round(i0 * dt, 3)), min(duration, round((i1 + 1) * dt, 3))


def _count_max_consecutive_ngram(tokens: list[str], ngram: list[str]) -> int:
    """Đếm số lần lặp liên tiếp tối đa của một n-gram trong kịch bản gốc (bảo vệ từ láy hợp lệ)."""
    k = len(ngram)
    if k == 0 or len(tokens) < k:
        return 1
    max_rep = 0
    i = 0
    while i <= len(tokens) - k:
        if all(_words_similar(tokens[i + j], ngram[j]) for j in range(k)):
            rep = 1
            pos = i + k
            while pos <= len(tokens) - k and all(_words_similar(tokens[pos + j], ngram[j]) for j in range(k)):
                rep += 1
                pos += k
            max_rep = max(max_rep, rep)
            i = pos
        else:
            i += 1
    return max(1, max_rep)


def _filter_repeated_and_looped_words(words: list[dict], expected_text: str, clip_duration: float) -> tuple[list[dict], list[str]]:
    """
    Loại bỏ:
      1. Từ/cụm từ bị đọc lắp/lặp liên tiếp (1-gram, 2-gram, 3-gram) không có trong kịch bản gốc.
      2. Đoạn đọc vòng lại từ đầu phân cảnh ở cuối clip (`second voice pass / looping dialogue`).
    """
    notes: list[str] = []
    if not words:
        return words, notes

    exp_tokens = [_norm_vn_word(t) for t in re.split(r"\s+", expected_text or "") if _norm_vn_word(t)]

    # 1. Phát hiện đọc lặp vòng lại ở cuối clip (chỉ cắt khi số lần lặp cụm mở đầu vượt quá số lần xuất hiện hợp lệ trong expected_text)
    if len(words) >= 8:
        head_norms = [_norm_vn_word(w["word"]) for w in words[:4] if _norm_vn_word(w["word"])]
        if len(head_norms) >= 2:
            exp_head_occurrences = sum(
                1
                for ei in range(max(0, len(exp_tokens) - 1))
                if _words_similar(exp_tokens[ei], head_norms[0]) and _words_similar(exp_tokens[ei + 1], head_norms[1])
            ) or 1
            seen_head_occurrences = 1
            for idx in range(max(5, len(words) // 2), len(words) - 1):
                cand_2 = [_norm_vn_word(words[idx]["word"]), _norm_vn_word(words[idx + 1]["word"])]
                matched_head = _words_similar(cand_2[0], head_norms[0]) and _words_similar(cand_2[1], head_norms[1])
                if not matched_head:
                    continue
                seen_head_occurrences += 1
                if seen_head_occurrences <= exp_head_occurrences:
                    continue
                if words[idx]["start"] < clip_duration * 0.58:
                    continue
                gap_before = words[idx]["start"] - words[idx - 1]["end"]
                if gap_before >= 0.18 or idx >= max(6, len(exp_tokens) - 3):
                    dropped_txt = " ".join(w["word"].strip() for w in words[idx:])
                    notes.append(f"cut_loop_tail@{words[idx]['start']:.2f}s('{dropped_txt[:40]}')")
                    words = words[:idx]
                    break

    # 2. Nếu kịch bản gốc có độ dài xác định, kiểm tra nếu sau khi đã đọc hết câu cuối cùng lại phát sinh thêm từ thừa sau khoảng nghỉ > 0.45s
    if len(exp_tokens) >= 6 and len(words) > len(exp_tokens) + 3:
        tail_exp = exp_tokens[-3:]
        for idx in range(max(4, len(exp_tokens) - 4), len(words) - 1):
            w_slice = [_norm_vn_word(w["word"]) for w in words[idx - 2: idx + 1]]
            if len(w_slice) == 3 and sum(_words_similar(w_slice[j], tail_exp[j]) for j in range(3)) >= 2:
                if idx + 1 < len(words) and (words[idx + 1]["start"] - words[idx]["end"]) >= 0.35:
                    dropped_txt = " ".join(w["word"].strip() for w in words[idx + 1:])
                    notes.append(f"cut_extra_after_script_end@{words[idx + 1]['start']:.2f}s('{dropped_txt[:40]}')")
                    words = words[: idx + 1]
                    break

    # 3. Lọc lặp n-gram liên tiếp (3-gram -> 2-gram -> 1-gram) đối chiếu kịch bản gốc
    cleaned = list(words)
    for k in (3, 2, 1):
        i = 0
        out_pass = []
        while i < len(cleaned):
            if len(out_pass) >= k and i + k <= len(cleaned):
                prev_ng = [_norm_vn_word(x["word"]) for x in out_pass[-k:]]
                curr_ng = [_norm_vn_word(x["word"]) for x in cleaned[i: i + k]]
                gap_ng = cleaned[i]["start"] - out_pass[-1]["end"]
                if (
                    all(prev_ng)
                    and all(_words_similar(prev_ng[j], curr_ng[j]) for j in range(k))
                    and gap_ng <= 0.85
                ):
                    allowed_reps = _count_max_consecutive_ngram(exp_tokens, curr_ng) if exp_tokens else 1
                    # Đếm xem trong out_pass đã xuất hiện bao nhiêu lần liên tiếp
                    cur_reps = 1
                    chk = len(out_pass) - 2 * k
                    while chk >= 0 and all(
                        _words_similar(_norm_vn_word(out_pass[chk + j]["word"]), curr_ng[j]) for j in range(k)
                    ):
                        cur_reps += 1
                        chk -= k
                    if cur_reps >= allowed_reps:
                        dup_str = " ".join(x["word"].strip() for x in cleaned[i: i + k])
                        notes.append(f"cut_repeat_{k}gram@{cleaned[i]['start']:.2f}s('{dup_str}')")
                        i += k
                        continue
            out_pass.append(cleaned[i])
            i += 1
        cleaned = out_pass

    return cleaned, notes


def _build_keep_intervals_from_words(
    words: list[dict],
    rms_db: np.ndarray,
    duration: float,
    is_first_scene: bool,
    is_last_scene: bool,
    max_internal_pause_sec: float = 0.36,
    target_pause_keep_sec: float = 0.13,
) -> list[tuple[float, float]]:
    """Chuyển danh sách từ đã lọc lặp thành các đoạn thời gian giữ lại `[start, end]` mượt tự nhiên."""
    valid_rms = rms_db[rms_db > -65.0]
    p85 = float(np.percentile(valid_rms, 85)) if len(valid_rms) > 10 else -22.0
    p15 = float(np.percentile(valid_rms, 15)) if len(valid_rms) > 10 else -48.0
    speech_thresh_db = max(-43.0, min(-26.0, (p85 + p15) * 0.5 - 2.5))

    if not words:
        # Fallback thuần RMS nếu Whisper không trả từ
        dt = 0.01
        active_idx = np.where(rms_db > speech_thresh_db)[0]
        if len(active_idx) == 0:
            return [(0.0, duration)]
        s0 = max(0.0, active_idx[0] * dt - (0.08 if is_first_scene else 0.04))
        e0 = min(duration, (active_idx[-1] + 1) * dt + (0.18 if is_last_scene else 0.06))
        return [(round(s0, 3), round(e0, 3))] if e0 - s0 >= 1.5 else [(0.0, duration)]

    refined = []
    for w in words:
        rs, re_ = _refine_word_bounds_with_rms(
            float(w["start"]),
            float(w["end"]),
            rms_db,
            speech_thresh_db,
            duration,
        )
        refined.append({"word": w["word"], "start": rs, "end": max(rs + 0.04, re_)})

    lead_pad = 0.08 if is_first_scene else 0.04
    tail_pad = 0.18 if is_last_scene else 0.05

    intervals: list[list[float]] = []
    cur_s = max(0.0, refined[0]["start"] - lead_pad)
    cur_e = refined[0]["end"]

    for nxt in refined[1:]:
        gap = nxt["start"] - cur_e
        if gap > max_internal_pause_sec:
            # Nén khoảng lặng dài (>0.36s) về ~0.13s (chia đôi đệm cuối đoạn trước + đệm đầu đoạn sau)
            half_keep = target_pause_keep_sec * 0.5
            seg_end = min(duration, cur_e + half_keep)
            seg_next_start = max(seg_end, nxt["start"] - half_keep)
            if seg_next_start - seg_end >= 0.08:
                intervals.append([round(cur_s, 3), round(seg_end, 3)])
                cur_s = round(seg_next_start, 3)
                cur_e = nxt["end"]
            else:
                cur_e = max(cur_e, nxt["end"])
        else:
            cur_e = max(cur_e, nxt["end"])

    cur_e = min(duration, cur_e + tail_pad)
    intervals.append([round(cur_s, 3), round(cur_e, 3)])

    # Gộp các đoạn quá sát nhau (< 0.07s) hoặc loại đoạn rác quá ngắn (< 0.12s)
    merged: list[tuple[float, float]] = []
    for s, e in intervals:
        if e - s < 0.12:
            continue
        if merged and (s - merged[-1][1]) < 0.07:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))

    return merged or [(0.0, duration)]


def _map_original_time_to_trimmed(orig_t: float, keep_intervals: list[tuple[float, float]]) -> float:
    acc = 0.0
    for s, e in keep_intervals:
        if orig_t <= s:
            return round(acc, 3)
        if s <= orig_t <= e:
            return round(acc + (orig_t - s), 3)
        acc += (e - s)
    return round(acc, 3)


def _render_trimmed_clip_ffmpeg(
    src_mp4: str,
    dst_mp4: str,
    keep_intervals: list[tuple[float, float]],
    orig_duration: float,
) -> bool:
    """Cắt và nối mượt các đoạn giữ lại kèm micro-fade âm thanh 16ms để liền tiếng 100%."""
    total_keep = sum(e - s for s, e in keep_intervals)
    if len(keep_intervals) == 1 and abs(keep_intervals[0][0]) < 0.05 and abs(orig_duration - keep_intervals[0][1]) < 0.06:
        if os.path.abspath(src_mp4) != os.path.abspath(dst_mp4):
            import shutil
            shutil.copy2(src_mp4, dst_mp4)
        return True

    if total_keep < 1.5:
        return False

    vf_parts = []
    af_parts = []
    cat_inputs = []
    for idx, (s, e) in enumerate(keep_intervals):
        seg_d = max(0.08, round(e - s, 3))
        fade_d = min(0.018, seg_d * 0.2)
        fade_out_st = max(0.0, round(seg_d - fade_d, 3))
        vf_parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{idx}];")
        af_parts.append(
            f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}[a{idx}];"
        )
        cat_inputs.append(f"[v{idx}][a{idx}]")

    fc = "".join(vf_parts) + "".join(af_parts) + "".join(cat_inputs) + f"concat=n={len(keep_intervals)}:v=1:a=1[vout][aout]"
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", src_mp4,
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart",
        dst_mp4,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return r.returncode == 0 and os.path.isfile(dst_mp4) and os.path.getsize(dst_mp4) > 20000


def postprocess_project_scenes_for_continuity(
    base_dir: str,
    spec: dict,
    max_internal_pause_sec: float = 0.36,
) -> dict:
    """
    Chạy hậu kỳ phân tích giọng nói trên toàn bộ danh sách `spec['scenes']`:
      - Cắt khoảng lặng đầu/cuối/giữa câu & cắt các từ lặp / đọc vòng lần 2.
      - Ghi ra file `_trimmed_<scene_file>` trong `base_dir` và cập nhật `sc['trimmed_file']` + `sc['postproc_report']`.
      - Nếu Cảnh 1 có `comment_card` kèm `comment_spoken_text`, tự động định vị chính xác giây kết thúc câu đọc comment
        trên timeline đã cắt (`comment_end_sec`) để `build_final.py` tắt Card Comment chuẩn từng nhịp!
    """
    scenes = spec.get("scenes") or []
    if not scenes:
        return {"ok": False, "reason": "empty_scenes"}

    model = _get_whisper_model("base")
    reports = []
    prev_tail_words: list[str] = []

    for idx, sc in enumerate(scenes):
        raw_rel = sc.get("raw_file") or sc.get("file")
        src_mp4 = os.path.join(base_dir, raw_rel)
        if not os.path.isfile(src_mp4):
            continue

        tmp_wav = os.path.join(base_dir, f"_tmp_asr_s{idx + 1}.wav")
        trimmed_rel = f"_trimmed_{ os.path.basename(raw_rel) }"
        trimmed_abs = os.path.join(base_dir, trimmed_rel)

        try:
            orig_dur, rms_db = _extract_wav_and_rms_db(src_mp4, tmp_wav)
        except Exception as e_wav:
            reports.append({"scene": idx + 1, "ok": False, "error": str(e_wav)})
            continue
        finally:
            if os.path.exists(tmp_wav):
                try:
                    os.remove(tmp_wav)
                except OSError:
                    pass

        expected_text = _extract_expected_text_from_scene(sc)
        asr_words = []
        if model is not None:
            try:
                res = model.transcribe(
                    src_mp4,
                    language="vi",
                    fp16=False,
                    word_timestamps=True,
                    condition_on_previous_text=False,
                )
                for seg in res.get("segments", []):
                    for w in seg.get("words", []):
                        w_txt = str(w.get("word") or "").strip()
                        if w_txt:
                            asr_words.append({
                                "word": w_txt,
                                "start": float(w.get("start", 0.0)),
                                "end": float(w.get("end", 0.0)),
                            })
            except Exception:
                asr_words = []

        # Lọc trùng lặp xuyên biên giới phân cảnh (nếu đầu Cảnh i+1 lặp lại đúng 1-2 từ cuối Cảnh i mà kịch bản không có)
        cross_notes = []
        if idx > 0 and prev_tail_words and len(asr_words) >= 3:
            exp_head = [_norm_vn_word(t) for t in expected_text.split()[:3] if _norm_vn_word(t)]
            for k_ov in (2, 1):
                if len(prev_tail_words) >= k_ov and len(asr_words) > k_ov:
                    head_k = [_norm_vn_word(w["word"]) for w in asr_words[:k_ov]]
                    tail_k = prev_tail_words[-k_ov:]
                    in_expected = (
                        len(exp_head) >= k_ov
                        and all(_words_similar(head_k[j], exp_head[j]) for j in range(k_ov))
                    )
                    if all(_words_similar(head_k[j], tail_k[j]) for j in range(k_ov)) and not in_expected:
                        cross_notes.append(f"cut_boundary_dup({' '.join(head_k)})")
                        asr_words = asr_words[k_ov:]
                        break

        filtered_words, filter_notes = _filter_repeated_and_looped_words(asr_words, expected_text, orig_dur)
        all_notes = cross_notes + filter_notes

        if filtered_words:
            prev_tail_words = [_norm_vn_word(w["word"]) for w in filtered_words[-3:] if _norm_vn_word(w["word"])]

        keep_intervals = _build_keep_intervals_from_words(
            words=filtered_words,
            rms_db=rms_db,
            duration=orig_dur,
            is_first_scene=(idx == 0),
            is_last_scene=(idx == len(scenes) - 1),
            max_internal_pause_sec=max_internal_pause_sec,
        )

        ok_trim = _render_trimmed_clip_ffmpeg(src_mp4, trimmed_abs, keep_intervals, orig_dur)
        new_dur = round(sum(e - s for s, e in keep_intervals), 3) if ok_trim else round(orig_dur, 3)

        if ok_trim:
            sc["raw_file"] = raw_rel
            sc["file"] = trimmed_rel

        # Nếu là Cảnh 1 và có Card Rep Comment TikTok -> tính chính xác thời điểm đọc xong comment
        if idx == 0 and isinstance(spec.get("comment_card"), dict) and spec["comment_card"].get("enabled", True):
            cc = spec["comment_card"]
            cmt_txt = str(cc.get("spoken_text") or cc.get("comment_text") or "").strip()
            cmt_tokens = [_norm_vn_word(t) for t in cmt_txt.split() if _norm_vn_word(t)]
            if cmt_tokens and filtered_words:
                tail_cmt = cmt_tokens[-min(3, len(cmt_tokens)):]
                best_end_orig = None
                search_lim = min(len(filtered_words), max(len(cmt_tokens) + 6, 4))
                for wi in range(len(tail_cmt) - 1, search_lim):
                    cand_slice = [_norm_vn_word(filtered_words[wi - len(tail_cmt) + 1 + j]["word"]) for j in range(len(tail_cmt))]
                    matches = sum(_words_similar(cand_slice[j], tail_cmt[j]) for j in range(len(tail_cmt)))
                    if matches >= max(1, len(tail_cmt) - 1):
                        best_end_orig = filtered_words[wi]["end"]
                        break
                if best_end_orig is not None:
                    mapped_end = _map_original_time_to_trimmed(best_end_orig, keep_intervals)
                    cc["end_sec"] = round(min(new_dur - 0.3, max(2.2, mapped_end + 0.18)), 2)

        rep_item = {
            "scene": idx + 1,
            "raw_file": raw_rel,
            "active_file": sc["file"],
            "orig_duration": round(orig_dur, 2),
            "trimmed_duration": round(new_dur, 2),
            "saved_sec": round(max(0.0, orig_dur - new_dur), 2),
            "keep_intervals": keep_intervals,
            "notes": all_notes,
            "asr_preview": " ".join(w["word"].strip() for w in filtered_words)[:140],
        }
        sc["postproc_report"] = rep_item
        reports.append(rep_item)

    report_out = {
        "ok": True,
        "scenes_processed": len(reports),
        "total_orig_sec": round(sum(r["orig_duration"] for r in reports), 2),
        "total_trimmed_sec": round(sum(r["trimmed_duration"] for r in reports), 2),
        "reports": reports,
    }
    try:
        with open(os.path.join(base_dir, "_speech_continuity_report.json"), "w", encoding="utf-8") as f:
            json.dump(report_out, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return report_out
