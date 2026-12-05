# -*- coding: utf-8 -*-
"""
Two-Way AI Telegram Assistant & Direct MP4 Video Streamer (`@botculi_rendervideo_bot` — Trạm Render Video AI)
-----------------------------------------------------------------------------------------------------------
1. Natural-language Vietnamese two-way chat (powered by CLIProxy LLM + smart fallback router):
   - Understands free-form requests like "gửi vài video mới xong", "cho xem video nhân vật 10",
     "xem video sản phẩm số 4", "gửi video canxi", "gửi ảnh nhân vật mới", "bao lâu nữa xong?", etc.
2. Direct inline 1080x1920 60FPS MP4 video upload (`sendVideo`, `supports_streaming=True`):
   - Automatically compresses >45MB 60FPS masters into ~20-28MB 1080p60 faststart MP4s so 100% of videos
     stream inline on Telegram mobile/desktop without hitting Telegram's 50MB Bot API limit.
3. One-tap Inline Keyboard buttons (`callback_query`) + automatic 5-minute progress reports + product milestones.
4. Logs user requests to `flow_final_pipeline/telegram_inbox.jsonl` so the main Antigravity agent stays synced.
"""

import argparse
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
FFP_DIR = SCRIPTS_DIR.parent
WS_DIR = FFP_DIR.parent
CFG_PATH = FFP_DIR / "telegram_config.json"
INBOX_PATH = FFP_DIR / "telegram_inbox.jsonl"
TG_CACHE_DIR = FFP_DIR / ".tg_video_cache"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(WS_DIR) not in sys.path:
    sys.path.insert(0, str(WS_DIR))

try:
    import storage_paths as _sp_tg

    PROJECTS_DIR = Path(_sp_tg.get_projects_dir())
    FINAL_ROOT = Path(_sp_tg.get_final_videos_dir())
    OUT_ROOT = FINAL_ROOT.parent
except Exception:
    OUT_ROOT = WS_DIR
    PROJECTS_DIR = OUT_ROOT / "projects"
    FINAL_ROOT = OUT_ROOT / "final_videos"
CHARS_DIR = FFP_DIR / "characters"

PIDS_40 = [
    "1731436377798510728", "1732192180019562632", "1738179751033472670", "1737128758058386573", "1738280049019094686",
    "1737303334677940129", "1734835841672185758", "1737129821864887437", "1737559935853430185", "1736439472830056281",
    "1731189853510665776", "1731653018375916233", "1729958693491935262", "1730999668202965579", "1734372293632755423",
    "1737304178557289613", "1737047168857244758", "1731511202019968560", "1737129943053206571", "1731174477172279183",
    "1729694761926364047", "1730051297069402211", "1730660642007975966", "1729698559461133009", "1729588537256806446",
    "1734701858033796730", "1734924639764579412", "1733221839026947706", "1732976878725793549", "1731275698054269755",
    "1736347798594552930", "1731587092669957414", "1736104610810070016", "1729614993198779065", "1733594200801903798",
    "1731383458281786041", "1730357954793474163", "1729929478811388601", "1738624901495555838", "1730018662514723062",
]
TARGET_CHARS = ["nv1", "nv2", "nv10", "nv11"]
PHASE2_CHARS = ["nv8", "nv9", "nv3", "nv4", "nv6", "nv7"]
ALL_CHARS = ["nv1", "nv2", "nv10", "nv11", "nv8", "nv9", "nv3", "nv4", "nv6", "nv7"]
TG_MAX_DIRECT_BYTES = 45 * 1024 * 1024
BATCH_START_TS = time.time()


def get_quick_reply_markup() -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "🎬 Xem 4 Video Mẫu (NV1,2,10,11)", "callback_data": "cb:sample_4chars"},
                {"text": "🆕 3 Video Mới Nhất", "callback_data": "cb:latest_3"},
            ],
            [
                {"text": "📊 Tiến Độ & Credit", "callback_data": "cb:status"},
                {"text": "👤 Ảnh Nhân Vật NV10 & NV11", "callback_data": "cb:chars_new"},
            ],
        ]
    }


def load_cfg() -> dict:
    if CFG_PATH.is_file():
        try:
            return json.loads(CFG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "enabled": True,
        "bot_name": "Trạm Render Video AI",
        "bot_username": "botculi_rendervideo_bot",
        "bot_token": os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        "chat_ids": [],
        "last_update_id": 0,
        "report_interval_sec": 300,
    }


def save_cfg(cfg: dict) -> None:
    tmp = CFG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(CFG_PATH))


def log_inbox_message(chat_id, username: str, text: str, action_taken: str) -> None:
    try:
        rec = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "chat_id": chat_id,
            "username": username,
            "text": text,
            "action_taken": action_taken,
        }
        with open(INBOX_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def tg_api(token: str, method: str, payload: dict | None = None, timeout: int = 25) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def tg_multipart_upload(
    token: str,
    method: str,
    fields: dict,
    file_field: str,
    file_path: str,
    timeout: int = 120,
) -> dict:
    boundary = f"----AntigravityTG{uuid.uuid4().hex}"
    body_parts = []
    for k, v in fields.items():
        if v is None:
            continue
        val_s = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
        body_parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
            f"{val_s}\r\n".encode("utf-8")
        )
    fname = os.path.basename(file_path)
    ctype = mimetypes.guess_type(fname)[0] or "application/octet-stream"
    with open(file_path, "rb") as fp:
        file_bytes = fp.read()
    body_parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{file_field}"; filename="{fname}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
    )
    body_parts.append(file_bytes)
    body_parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    raw_body = b"".join(body_parts)

    url = f"https://api.telegram.org/bot{token}/{method}"
    req = urllib.request.Request(
        url,
        data=raw_body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(raw_body)),
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def send_chat_action(token: str, chat_id: int | str, action: str = "typing") -> None:
    try:
        tg_api(token, "sendChatAction", {"chat_id": chat_id, "action": action}, timeout=10)
    except Exception:
        pass


def send_tg_message(token: str, chat_id: int | str, text_html: str, with_buttons: bool = False) -> bool:
    try:
        payload = {
            "chat_id": chat_id,
            "text": text_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if with_buttons:
            payload["reply_markup"] = get_quick_reply_markup()
        res = tg_api(token, "sendMessage", payload, timeout=20)
        return bool(res.get("ok"))
    except Exception as e:
        print(f"[TG-SEND-ERR] chat_id={chat_id}: {e}", flush=True)
        return False


def prepare_telegram_mp4(src_mp4: str) -> str:
    """Ensure MP4 is <= 45 MB for Telegram Bot API while keeping crisp 1080x1920 60FPS & original audio."""
    sz = os.path.getsize(src_mp4)
    if sz <= TG_MAX_DIRECT_BYTES:
        return src_mp4

    TG_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    stem = Path(src_mp4).stem
    cached = TG_CACHE_DIR / f"{stem}_tg1080p.mp4"
    if cached.is_file() and 200_000 < cached.stat().st_size <= TG_MAX_DIRECT_BYTES:
        return str(cached)

    ffmpeg_bin = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
    tmp_out = TG_CACHE_DIR / f"{stem}_tg1080p.tmp.mp4"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        src_mp4,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "24",
        "-maxrate",
        "6200k",
        "-bufsize",
        "12400k",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(tmp_out),
    ]
    subprocess.run(cmd, check=True, timeout=90)
    if tmp_out.is_file() and tmp_out.stat().st_size > 200_000:
        os.replace(str(tmp_out), str(cached))
        # Keep cache tidy (at most 30 cached MP4s)
        c_files = sorted(TG_CACHE_DIR.glob("*_tg1080p.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old_p in c_files[30:]:
            try:
                old_p.unlink()
            except OSError:
                pass
        return str(cached)
    return src_mp4


def send_tg_video(token: str, chat_id: int | str, mp4_path: str, caption_html: str) -> bool:
    try:
        send_chat_action(token, chat_id, "upload_video")
        upload_path = prepare_telegram_mp4(mp4_path)
        res = tg_multipart_upload(
            token,
            "sendVideo",
            {
                "chat_id": chat_id,
                "caption": caption_html[:1020],
                "parse_mode": "HTML",
                "supports_streaming": "true",
                "width": 1080,
                "height": 1920,
            },
            "video",
            upload_path,
            timeout=180,
        )
        return bool(res.get("ok"))
    except Exception as e:
        print(f"[TG-VID-ERR] {mp4_path}: {e}", flush=True)
        return False


def send_tg_photo(token: str, chat_id: int | str, img_path: str, caption_html: str) -> bool:
    try:
        send_chat_action(token, chat_id, "upload_photo")
        res = tg_multipart_upload(
            token,
            "sendPhoto",
            {
                "chat_id": chat_id,
                "caption": caption_html[:1020],
                "parse_mode": "HTML",
            },
            "photo",
            img_path,
            timeout=60,
        )
        return bool(res.get("ok"))
    except Exception as e:
        print(f"[TG-PHOTO-ERR] {img_path}: {e}", flush=True)
        return False


def broadcast_tg(text_html: str, with_buttons: bool = True) -> int:
    cfg = load_cfg()
    if not cfg.get("enabled", True):
        return 0
    token = str(cfg.get("bot_token") or "").strip()
    chat_ids = cfg.get("chat_ids") or []
    if not token or not chat_ids:
        return 0
    sent = 0
    for cid in list(chat_ids):
        if send_tg_message(token, cid, text_html, with_buttons=with_buttons):
            sent += 1
    return sent


def list_all_completed_videos() -> list[dict]:
    """Return all completed Final MP4s across NV1, NV2, NV10, NV11 (and NV8) sorted newest-first."""
    items = []
    prod_names = {}
    for idx, pid in enumerate(PIDS_40, 1):
        info_p = PROJECTS_DIR / pid / "product_images" / "info.json"
        pname = pid
        if info_p.is_file():
            try:
                pname = str(json.loads(info_p.read_text(encoding="utf-8")).get("name") or pid)
            except Exception:
                pass
        prod_names[pid] = (idx, pname)

    for ck in ALL_CHARS:
        cdir = FINAL_ROOT / ck
        if not cdir.is_dir():
            continue
        for mp4 in cdir.glob("*.mp4"):
            try:
                st = mp4.stat()
            except OSError:
                continue
            if st.st_size < 200_000:
                continue
            m = re.match(r"^(\d+)_(nv\d+_v\d+)\.mp4$", mp4.name, re.I)
            if not m:
                continue
            pid, vk = m.group(1), m.group(2).lower()
            if pid not in prod_names:
                continue
            idx, pname = prod_names[pid]
            items.append({
                "mtime": st.st_mtime,
                "size_mb": round(st.st_size / 1048576.0, 1),
                "idx": idx,
                "pid": pid,
                "pname": pname,
                "char": ck.lower(),
                "vkey": vk,
                "path": str(mp4),
            })
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items


def collect_batch_telemetry(live_credits: bool = True) -> dict:
    finals_by_char = {ck: 0 for ck in TARGET_CHARS}
    p2_by_char = {ck: 0 for ck in PHASE2_CHARS}
    recent_finals = []
    ref_done = 0
    scenes_done = 0
    flow_scenes = 0
    vids_scenes = 0
    p2_ref_done = 0
    p2_scenes_done = 0
    p2_flow_paid_scenes = 0
    p2_lite_0cr_scenes = 0
    p2_vids_scenes = 0
    active_items = []
    completed_products = []
    current_prod_label = ""
    latest_state_flow_cr = None
    latest_state_mtime = 0.0
    latest_acc10_flow_cr = None
    latest_acc10_mtime = 0.0

    for idx, pid in enumerate(PIDS_40, 1):
        pdir = PROJECTS_DIR / pid
        info_p = pdir / "product_images" / "info.json"
        pname = pid
        if info_p.is_file():
            try:
                pname = (json.loads(info_p.read_text(encoding="utf-8")).get("name") or pid)[:40]
            except Exception:
                pass

        st_p = pdir / "flow_state.json"
        st_data = {}
        if st_p.is_file():
            try:
                st_data = json.loads(st_p.read_text(encoding="utf-8"))
                st_mt = st_p.stat().st_mtime
                ac_cr = (st_data.get("account_credits") or {}).get("flow_acc_9")
                if ac_cr is not None and st_mt >= latest_state_mtime:
                    latest_state_flow_cr = ac_cr
                    latest_state_mtime = st_mt
                ac10_cr = (st_data.get("account_credits") or {}).get("flow_acc_10")
                if ac10_cr is not None and st_mt >= latest_acc10_mtime:
                    latest_acc10_flow_cr = ac10_cr
                    latest_acc10_mtime = st_mt
            except Exception:
                pass
        providers = st_data.get("scene_providers") or {}
        su_map = st_data.get("scene_uuids") or {}
        stg_map = st_data.get("scene_stages") or {}

        p_finals = 0
        for ck in TARGET_CHARS:
            for vo in (1, 2, 3):
                vk = f"{ck}_v{vo}"
                f_mp4 = FINAL_ROOT / ck / f"{pid}_{vk}.mp4"
                if f_mp4.is_file() and f_mp4.stat().st_size > 200_000:
                    finals_by_char[ck] += 1
                    p_finals += 1
                    recent_finals.append((f_mp4.stat().st_mtime, idx, pid, pname, vk.upper(), str(f_mp4)))

                for r_cand in (pdir / f"{vk}-refimg.jpg", pdir / f"ref_{vk}.jpg", pdir / f"{vk}_ref.jpg", pdir / f"{vk}_ref.png"):
                    if r_cand.is_file() and r_cand.stat().st_size > 15_000:
                        ref_done += 1
                        break

                for s_i in (1, 2, 3, 4):
                    sc_id = f"{vk}_s{s_i}"
                    sc_f = pdir / f"{sc_id}.mp4"
                    if sc_f.is_file() and sc_f.stat().st_size > 50_000:
                        scenes_done += 1
                        prov = str(providers.get(sc_id) or "").lower()
                        if "vids" in prov:
                            vids_scenes += 1
                        else:
                            flow_scenes += 1

        for ck in PHASE2_CHARS:
            for vo in (1, 2, 3):
                vk = f"{ck}_v{vo}"
                f_mp4 = FINAL_ROOT / ck / f"{pid}_{vk}.mp4"
                if f_mp4.is_file() and f_mp4.stat().st_size > 200_000:
                    p2_by_char[ck] += 1
                    recent_finals.append((f_mp4.stat().st_mtime, idx, pid, pname, vk.upper(), str(f_mp4)))
                for r_cand in (pdir / f"{vk}-refimg.jpg", pdir / f"ref_{vk}.jpg", pdir / f"{vk}_ref.jpg", pdir / f"{vk}_ref.png"):
                    if r_cand.is_file() and r_cand.stat().st_size > 15_000:
                        p2_ref_done += 1
                        break
                for s_i in (1, 2, 3, 4):
                    sc_id = f"{vk}_s{s_i}"
                    sc_f = pdir / f"{sc_id}.mp4"
                    if sc_f.is_file() and sc_f.stat().st_size > 50_000:
                        p2_scenes_done += 1
                        prov = str(providers.get(sc_id) or "").lower()
                        if "lite_0cr" in prov:
                            p2_lite_0cr_scenes += 1
                        elif "vids" in prov:
                            p2_vids_scenes += 1
                        else:
                            p2_flow_paid_scenes += 1
                    elif sc_id in su_map:
                        active_items.append(f"SP#{idx:02d} ({pname[:20]}) · {sc_id} [{stg_map.get(sc_id, 'run')}]")
                        if not current_prod_label:
                            current_prod_label = f"Phase 2 · SP #{idx:02d} — {pname} ({ck.upper()})"

        if p_finals == 12:
            completed_products.append((idx, pid, pname))
        elif p_finals > 0 and not current_prod_label:
            current_prod_label = f"SP #{idx:02d} — {pname} ({p_finals}/12 video)"

    recent_finals.sort(key=lambda x: x[0], reverse=True)
    tot_finals = sum(finals_by_char.values())
    p2_tot_finals = sum(p2_by_char.values())

    flow_cr = str(latest_state_flow_cr) if latest_state_flow_cr is not None else "N/A"
    flow_cr_10 = str(latest_acc10_flow_cr) if latest_acc10_flow_cr is not None else "Full (Mới kích hoạt)"
    vids_cr = "0 / 10000 (10 điểm lẻ)"
    vids_cr_10 = "Full (10000 / 10000)"
    telem_p = WS_DIR / "data" / "vids_quota_telemetry.json"
    if telem_p.is_file():
        try:
            vt_all = json.loads(telem_p.read_text(encoding="utf-8"))
            vq = vt_all.get("flow_acc_9") or {}
            if vq.get("remaining") is not None:
                vids_cr = f"{vq.get('remaining')} / {vq.get('limit', 10000)}"
            vq10 = vt_all.get("flow_acc_10") or {}
            if vq10.get("remaining") is not None:
                vids_cr_10 = f"{vq10.get('remaining')} / {vq10.get('limit', 10000)}"
        except Exception:
            pass
    if live_credits:
        try:
            import engine_settings_manager as esm
            for a in (esm.list_available_flow_accounts() or []):
                pn = str(a.get("profile_name") or a.get("name"))
                if pn == "flow_acc_9" and flow_cr == "N/A" and a.get("credits") is not None:
                    flow_cr = str(a.get("credits"))
                elif pn == "flow_acc_10" and latest_acc10_flow_cr is None and a.get("credits") is not None:
                    flow_cr_10 = str(a.get("credits"))
        except Exception:
            pass

    return {
        "ts": time.strftime("%H:%M:%S %d/%m/%Y"),
        "tot_finals": tot_finals,
        "finals_by_char": finals_by_char,
        "nv8_preserved": p2_by_char["nv8"],
        "p2_tot_finals": p2_tot_finals,
        "p2_by_char": p2_by_char,
        "p2_ref_done": p2_ref_done,
        "p2_scenes_done": p2_scenes_done,
        "p2_flow_paid_scenes": p2_flow_paid_scenes,
        "p2_lite_0cr_scenes": p2_lite_0cr_scenes,
        "p2_vids_scenes": p2_vids_scenes,
        "ref_done": ref_done,
        "scenes_done": scenes_done,
        "flow_scenes": flow_scenes,
        "vids_scenes": vids_scenes,
        "completed_products": completed_products,
        "current_prod_label": current_prod_label or "Đang chạy song song TK #8 + TK #9...",
        "recent_finals": recent_finals,
        "active_items": active_items,
        "flow_cr": flow_cr,
        "vids_cr": vids_cr,
        "flow_cr_10": flow_cr_10,
        "vids_cr_10": vids_cr_10,
    }


def format_progress_html(t: dict, title_prefix: str = "📊 BÁO CÁO TIẾN ĐỘ RENDER VIDEO AI") -> str:
    fbc = t["finals_by_char"]
    p2c = t.get("p2_by_char") or {}
    rec_lines = []
    for _, idx, pid, pname, vk, _ in t["recent_finals"][:5]:
        rec_lines.append(f"  • SP#{idx:02d} <code>{pid}</code> ({html.escape(pname[:24])}) — <b>{vk}</b>")
    rec_block = "\n".join(rec_lines) if rec_lines else "  • Đang khởi tạo video..."

    act_lines = [f"  • {html.escape(x)}" for x in t["active_items"][:5]]
    act_block = "\n".join(act_lines) if act_lines else "  • Đang chuyển tác vụ tiếp theo..."

    if t["tot_finals"] >= 480:
        p2_tot = int(t.get("p2_tot_finals", 0))
        pct2 = (p2_tot / 720.0) * 100.0
        filled2 = max(0, min(12, int(round(pct2 / 100.0 * 12))))
        bar2 = "🟦" * filled2 + "⬜" * (12 - filled2)
        mode_tag = (
            "🆓 Đang chạy <b>Veo 3.1 - Lite [Lower Priority] (0 Credit)</b>!"
            if int(t.get("p2_lite_0cr_scenes", 0)) > 0 or str(t.get("flow_cr", "")).isdigit() and int(t["flow_cr"]) < 15
            else "🔥 Đang đốt nốt Credit trả phí (<code>Omni 1.1 Flash</code> 15cr) về 0 trước khi tự bật <code>Veo 3.1 Lite 0cr</code>"
        )
        return (
            f"<b>{html.escape(title_prefix)}</b>\n"
            f"🕒 <i>{t['ts']}</i>\n\n"
            f"✅ <b>Phase 1 (NV1, NV2, NV10, NV11):</b> <b>480 / 480 (100% HOÀN TẤT!)</b>\n"
            f"🚀 <b>Phase 2 (Các nhân vật còn lại):</b> <b>{p2_tot} / 720</b> video Final\n"
            f"{bar2} <b>{pct2:.1f}%</b>  |  Tổng kho: <b>{480 + p2_tot}</b> video\n"
            f"   ├ <code>NV8</code>: <b>{p2c.get('nv8', 0)}</b>/120  |  <code>NV9</code>: <b>{p2c.get('nv9', 0)}</b>/120\n"
            f"   ├ <code>NV3</code>: <b>{p2c.get('nv3', 0)}</b>/120  |  <code>NV4</code>: <b>{p2c.get('nv4', 0)}</b>/120\n"
            f"   └ <code>NV6</code>: <b>{p2c.get('nv6', 0)}</b>/120  |  <code>NV7</code>: <b>{p2c.get('nv7', 0)}</b>/120\n\n"
            f"🖼️ <b>Ảnh Ref 2K Phase 2:</b> <b>{t.get('p2_ref_done', 0)} / 720</b>\n"
            f"🎞️ <b>Phân cảnh 1080p Phase 2:</b> <b>{t.get('p2_scenes_done', 0)} / 2.880</b>\n"
            f"   ├ ⚡ Flow Trả phí (15cr): <b>{t.get('p2_flow_paid_scenes', 0)}</b> cảnh\n"
            f"   ├ 🆓 Flow Veo 3.1 Lite (0cr): <b>{t.get('p2_lite_0cr_scenes', 0)}</b> cảnh\n"
            f"   └ 🌐 Google Vids (cũ): <b>{t.get('p2_vids_scenes', 0)}</b> cảnh\n\n"
            f"⚙️ <b>Chế độ Song Song 2 TK:</b> TK #8 (<code>Veo 3.1 Lite 0cr</code>) + TK #9 (<code>Flow Omni 1.1 Flash 25k cr</code>)\n"
            f"🔥 <b>Đang xử lý:</b> {html.escape(t['current_prod_label'])}\n\n"
            f"💳 <b>Tài khoản #8 (<code>flow_acc_9</code> — tuonglaizzz36):</b>\n"
            f"   ├ Flow Credit: <b>{html.escape(str(t['flow_cr']))}</b>  |  Vids: <b>{html.escape(str(t['vids_cr']))}</b>\n"
            f"💳 <b>Tài khoản #9 (<code>flow_acc_10</code> — namp85001):</b>\n"
            f"   └ Flow Credit: <b>{html.escape(str(t.get('flow_cr_10', 'Full')))}</b>  |  Vids: <b>{html.escape(str(t.get('vids_cr_10', 'Full')))}</b>\n\n"
            f"✅ <b>Video Final mới xong:</b>\n{rec_block}\n\n"
            f"⏳ <b>Luồng đang chạy ({len(t['active_items'])}):</b>\n{act_block}"
        )

    pct = (t["tot_finals"] / 480.0) * 100.0
    filled = max(0, min(12, int(round(pct / 100.0 * 12))))
    bar = "🟩" * filled + "⬜" * (12 - filled)
    rem_vids = max(0, 480 - t["tot_finals"])
    eta_hours = round((rem_vids / 36.0), 1) if rem_vids > 0 else 0.0

    return (
        f"<b>{html.escape(title_prefix)}</b>\n"
        f"🕒 <i>{t['ts']}</i>\n"
        f"{bar} <b>{pct:.1f}%</b> (Dự kiến còn ~{eta_hours}h)\n\n"
        f"🎬 <b>Video Final (1080p 60FPS):</b> <b>{t['tot_finals']} / 480</b>\n"
        f"   ├ <code>NV1</code>: <b>{fbc['nv1']}</b>/120  |  <code>NV2</code>: <b>{fbc['nv2']}</b>/120\n"
        f"   ├ <code>NV10</code>: <b>{fbc['nv10']}</b>/120 |  <code>NV11</code>: <b>{fbc['nv11']}</b>/120\n"
        f"   └ <code>NV8</code> (giữ nguyên): <b>{t['nv8_preserved']}</b> video\n\n"
        f"🖼️ <b>Ảnh Ref 2K:</b> <b>{t['ref_done']} / 480</b>\n"
        f"🎞️ <b>Phân cảnh 1080p:</b> <b>{t['scenes_done']} / 1.920</b>\n"
        f"   ├ ⚡ Google Flow: <b>{t['flow_scenes']}</b> cảnh\n"
        f"   └ 🌐 Google Vids: <b>{t['vids_scenes']}</b> cảnh\n\n"
        f"📦 <b>SP hoàn tất trọn bộ (12/12):</b> <b>{len(t['completed_products'])} / 40</b> SP\n"
        f"🔥 <b>Đang xử lý:</b> {html.escape(t['current_prod_label'])}\n\n"
        f"💳 <b>Tài khoản #8 (<code>flow_acc_9</code> — Độc quyền):</b>\n"
        f"   ├ Flow Credit: <b>{html.escape(str(t['flow_cr']))}</b>\n"
        f"   └ Vids Credit: <b>{html.escape(str(t['vids_cr']))}</b>\n\n"
        f"✅ <b>Video Final mới xong:</b>\n{rec_block}\n\n"
        f"⏳ <b>Luồng đang chạy ({len(t['active_items'])}):</b>\n{act_block}\n\n"
        f"💬 <i>Bạn có thể nhắn tự nhiên: \"gửi 3 video mới nhất\", \"cho xem video nhân vật 10\", \"gửi video SP 4\", hoặc bấm nút bên dưới!</i>"
    )


def select_videos_for_query(
    all_vids: list[dict],
    count: int = 3,
    char_filter: list[str] | None = None,
    prod_idx: int | None = None,
    keyword: str = "",
    diverse_chars: bool = False,
) -> list[dict]:
    pool = list(all_vids)
    if char_filter:
        cf_set = {c.lower().strip() for c in char_filter}
        pool = [v for v in pool if v["char"] in cf_set]
    else:
        # Default to the 4 active batch characters unless nv8 was explicitly requested
        pool_4 = [v for v in pool if v["char"] in TARGET_CHARS]
        if pool_4:
            pool = pool_4

    if prod_idx is not None and 1 <= prod_idx <= 40:
        pool = [v for v in pool if v["idx"] == prod_idx]

    if keyword:
        kw_low = keyword.lower().strip()
        kw_matches = [v for v in pool if kw_low in v["pname"].lower() or kw_low in v["pid"]]
        if kw_matches:
            pool = kw_matches

    count = max(1, min(6, int(count or 3)))
    if diverse_chars and not char_filter:
        picked = []
        seen_c = set()
        for ck in TARGET_CHARS:
            cand = next((v for v in pool if v["char"] == ck), None)
            if cand:
                picked.append(cand)
                seen_c.add(cand["path"])
                if len(picked) >= count:
                    return picked
        for v in pool:
            if v["path"] not in seen_c:
                picked.append(v)
                if len(picked) >= count:
                    break
        return picked

    return pool[:count]


def ai_route_user_message(user_text: str, t: dict, sample_vids: list[dict]) -> dict:
    """Use CLIProxy LLM (with fast deterministic fallback) to understand any Vietnamese chat message."""
    try:
        import engine_settings_manager as esm
        cp_cfg = esm.get_cliproxy_config()
        clip_url = f"{cp_cfg['url'].rstrip('/')}/v1/chat/completions"
        api_key = cp_cfg["api_key"]
        models = esm.resolve_cliproxy_chat_models(
            preferred=("gemini-3-flash", "gpt-6.1-terra", "gemini-3.5-flash-lite")
        )[:2]
    except Exception:
        models = []

    recent_summary = [
        f"SP#{v['idx']:02d} ({v['pid']} - {v['pname'][:32]}) [{v['vkey'].upper()}]"
        for v in sample_vids[:15]
    ]
    sys_p = (
        "Bạn là Trợ lý AI trực tiếp trên Telegram ('Trạm Render Video AI') của người dùng, đang điều hành và giám sát lô render 1.200 video Affiliate Sức khoẻ/TPCN "
        "(Phase 1: 480/480 video NV1, NV2, NV10, NV11 đã xong 100%; Phase 2: 720 video NV8, NV9, NV3, NV4, NV6, NV7 đang chạy song song trên CẢ 2 TÀI KHOẢN: "
        "Tài khoản #8 `flow_acc_9` chạy model 0-credit `Veo 3.1 - Lite [Lower Priority]`, và Tài khoản #9 mới `flow_acc_10` có 25.000 credit Google Flow chạy trực tiếp model `Omni 1.1 Flash`!).\n"
        "Bạn CÓ TOÀN QUYỀN tải/gửi trực tiếp file video MP4 Final hoặc ảnh nhân vật lên khung chat Telegram cho người dùng xem ngay!\n\n"
        f"THÔNG SỐ TRỰC TIẾP HIỆN TẠI ({t['ts']}):\n"
        f"- Phase 1 xong: {t['tot_finals']}/480 (100%) | Phase 2 xong: {t.get('p2_tot_finals', 0)}/720 {t.get('p2_by_char', {})}\n"
        f"- Ảnh Ref 2K Phase 2: {t.get('p2_ref_done', 0)}/720 | Phân cảnh 1080p Phase 2: {t.get('p2_scenes_done', 0)}/2880 (Flow Paid Omni 1.1 Flash={t.get('p2_flow_paid_scenes', 0)}, Flow 0-Cr Veo 3.1 Lite={t.get('p2_lite_0cr_scenes', 0)}, Google Vids={t.get('p2_vids_scenes', 0)})\n"
        f"- Đang xử lý: {t['current_prod_label']}\n"
        f"- Credit TK #8 (flow_acc_9 — 0-Credit Veo 3.1 Lite): Flow={t['flow_cr']}, Vids={t['vids_cr']}\n"
        f"- Credit TK #9 mới (flow_acc_10 — 25k Credit Omni 1.1 Flash): Flow={t.get('flow_cr_10', '25000')}, Vids={t.get('vids_cr_10', 'Full')}\n"
        f"- Các video vừa xuất xong gần nhất: {recent_summary}\n"
        "THÔNG SỐ MODEL & CHI PHÍ CREDIT CHÍNH XÁC:\n"
        "- Ảnh Ref 2K (1536x2752): Nano Banana 2.1 + Upscale 2K (SPrCad) trên Google Flow -> 0 Flow credit.\n"
        "- Phân cảnh trên Google Flow (~60% tải): Đang chạy đúng model `Omni 1.1 Flash` (mã nội bộ API: `abra_i2v_10s`, 10s Image-to-Video có thoại gốc Native Omni) tốn đúng 15 Flow credits/cảnh + Upsample 1080p (`p0UkFb`) tốn 0 credit -> Tổng 15 Flow credits / 1 phân cảnh 1080p 10s (60 Flow credits nếu cả 4 cảnh chạy Flow).\n"
        "- Phân cảnh trên Google Vids (~40% tải): Đang chạy model `Omni` (`model=12` Native 1080p 10s) -> Tốn 0 Flow credit, trừ quỹ riêng Google Vids (~10 Vids credit / 1 phân cảnh, chỉ có 2 model có phí là `Omni` model=12 và `Veo 3.1` model=9, KHÔNG có bản Lite Lower Priority 0 credit).\n"
        "- Chế độ 0-Credit tự động sau khi xài cạn sạch credit có phí: Google Flow trên TK #8 (gói Ultra Tier 3) CÓ SẴN model `Veo 3.1 - Lite [Lower Priority]` (`veo_3_1_i2v_lite_low_priority` & `veo_3_1_r2v_lite_low_priority`, 8s, 0 credit + Upscale 1080p `p0UkFb` 0 credit = hoàn toàn miễn phí 0 credit!). Hệ thống đã lập trình dùng HẾT SẠCH 100% credit có phí trước (hoàn thành 480 video + chạy tiếp các nhân vật còn lại như NV8 15 SP làm mới, NV9, NV3, NV4, NV6, NV7), và chỉ khi cả Flow credit (<15) lẫn Vids quota chạm 0 mới tự động chuyển sang `Veo 3.1 - Lite [Lower Priority]` (0 credit) để cày tiếp không giới hạn!\n\n"
        "NHIỆM VỤ: Phân tích tin nhắn tiếng Việt tự nhiên của người dùng và trả về DUY NHẤT 1 JSON hợp lệ:\n"
        "{\n"
        '  "intent": "send_videos" | "send_char_sheets" | "status_report" | "chat_reply",\n'
        '  "reply_vn": "Câu trả lời ngắn gọn, thân thiện, tự nhiên bằng tiếng Việt gửi cho người dùng",\n'
        '  "video_count": 3,\n'
        '  "diverse_chars": false,\n'
        '  "char_filter": [],\n'
        '  "prod_idx": null,\n'
        '  "keyword": ""\n'
        "}\n"
        "Quy tắc:\n"
        "- Nếu người dùng muốn xem/tải/gửi video (VD: 'gửi vài video vừa xong', 'cho xem thử video mới', 'xem nv10', 'gửi video sản phẩm 3', 'tải video canxi lên đây'): đặt intent='send_videos', video_count từ 1..5 (mặc định 3, hoặc 4 nếu muốn xem đủ 4 nhân vật kèm diverse_chars=true), char_filter=['nv10'] nếu họ chỉ định nhân vật (nv1, nv2, nv8, nv10, nv11), prod_idx=số thứ tự SP (1..40) nếu nói SP số mấy, keyword=từ khoá tên SP nếu có.\n"
        "- Nếu người dùng muốn xem ảnh nhân vật / character sheet (VD: 'xem mặt 2 nhân vật mới', 'gửi ảnh nv10 nv11'): đặt intent='send_char_sheets'.\n"
        "- Nếu hỏi tiến độ tổng quát: intent='status_report'.\n"
        "- Các câu hỏi/trò chuyện khác (hỏi mấy giờ xong, tốc độ, kịch bản, tâm sự, yêu cầu thêm...): intent='chat_reply' và trả lời thông minh, sát số liệu thực tế trong reply_vn."
    )

    for m_name in models:
        try:
            payload = {
                "model": m_name,
                "messages": [
                    {"role": "system", "content": sys_p},
                    {"role": "user", "content": user_text},
                ],
                "temperature": 0.3,
                "max_tokens": 700,
            }
            req = urllib.request.Request(
                clip_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
            txt = (((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.I).strip()
            mj = re.search(r"\{[\s\S]*\}", txt)
            parsed = json.loads(mj.group(0) if mj else txt)
            if isinstance(parsed, dict) and parsed.get("intent"):
                return parsed
        except Exception:
            continue

    # Fast deterministic fallback if CLIProxy is busy
    low = user_text.lower()
    chars_req = [f"nv{n}" for n in re.findall(r"(?:nv|nhân\s*vật\s*)(\d+)", low) if f"nv{n}" in ALL_CHARS]
    m_sp = re.search(r"(?:sp|sản\s*phẩm)\s*#?0*(\d{1,2})", low)
    p_idx = int(m_sp.group(1)) if m_sp else None
    m_cnt = re.search(r"(\d+)\s*video", low)
    v_cnt = int(m_cnt.group(1)) if m_cnt else (4 if not chars_req else 2)

    if any(k in low for k in ("video", "xem", "gửi", "tải", "clip", "mẫu", "vừa làm", "mới xong")):
        if any(k in low for k in ("ảnh nhân vật", "mặt nhân vật", "sheet")):
            return {"intent": "send_char_sheets", "reply_vn": "Dạ em gửi ngay ảnh Character Sheet 2K của nhân vật lên đây cho anh xem trực tiếp ạ!"}
        return {
            "intent": "send_videos",
            "reply_vn": "Dạ em tải trực tiếp video Final 1080p 60FPS vừa render xong lên đây để anh bấm xem ngay trên Telegram nhé!",
            "video_count": min(5, max(1, v_cnt)),
            "diverse_chars": not bool(chars_req),
            "char_filter": chars_req,
            "prod_idx": p_idx,
            "keyword": "",
        }
    if any(k in low for k in ("ảnh", "nhân vật mới", "sheet")):
        return {"intent": "send_char_sheets", "reply_vn": "Dạ em gửi ảnh Character Sheet 2K của 2 nhân vật nam trung niên mới (NV10 & NV11) lên đây ạ!"}
    return {
        "intent": "status_report",
        "reply_vn": f"Dạ hiện đã xong {t['tot_finals']}/480 video Final ({t['scenes_done']}/1.920 cảnh 1080p). Anh nhắn 'gửi 3 video mới nhất' hoặc bấm nút bên dưới để em tải video lên đây xem trực tiếp nhé!",
    }


def send_selected_videos_to_chat(token: str, chat_id: int | str, vids: list[dict], intro_text: str = "") -> int:
    if not vids:
        send_tg_message(
            token,
            chat_id,
            "⚠️ Chưa tìm thấy video Final khớp điều kiện đó (hoặc đang ghép FFmpeg). Em gửi tạm bảng tiến độ để anh chọn lại nhé!",
            with_buttons=True,
        )
        return 0
    if intro_text:
        send_tg_message(token, chat_id, f"🎬 {html.escape(intro_text)}\n<i>(Đang tải {len(vids)} file MP4 1080p 60FPS lên Telegram...)</i>")
    sent = 0
    for idx_v, v in enumerate(vids, 1):
        cap = (
            f"🎬 <b>[{idx_v}/{len(vids)}] SP #{v['idx']:02d} — {html.escape(v['pname'][:48])}</b>\n"
            f"👤 Nhân vật: <b>{v['vkey'].upper()}</b>  |  🆔 <code>{v['pid']}</code>\n"
            f"🎞️ Chuẩn: <code>1080×1920 • 60FPS</code> (Gốc {v['size_mb']} MB)"
        )
        if send_tg_video(token, chat_id, v["path"], cap):
            sent += 1
    send_tg_message(
        token,
        chat_id,
        f"✅ Đã tải xong <b>{sent}/{len(vids)}</b> video lên khung chat! Anh muốn xem thêm nhân vật nào hay sản phẩm số mấy cứ nhắn trực tiếp cho em nhé.",
        with_buttons=True,
    )
    return sent


def send_new_character_sheets(token: str, chat_id: int | str) -> None:
    sheets = [
        (CHARS_DIR / "nv10_ref.jpg", "👤 <b>Nhân vật mới NV10</b> — Nam Trung Niên 49 Tuổi Tư Vấn Đông Y & Thảo Dược (Sơ mi kem đời thường, giọng Bắc trầm ấm)"),
        (CHARS_DIR / "nv11_ref.jpg", "👤 <b>Nhân vật mới NV11</b> — Nam Trung Niên 45 Tuổi Chuyên Gia Sức Khoẻ Gia Đình (Kính gọng mảnh, áo polo xanh rêu)"),
    ]
    for p, cap in sheets:
        if p.is_file():
            send_tg_photo(token, chat_id, str(p), cap)
    send_tg_message(token, chat_id, "👆 Đây là 2 nhân vật nam trung niên mới (`NV10` & `NV11`) đang chạy trên Tài khoản `#8`. Bấm nút bên dưới nếu anh muốn xem video thực tế của các nhân vật nhé!", with_buttons=True)


def register_bot_commands(token: str) -> None:
    try:
        tg_api(
            token,
            "setMyCommands",
            {
                "commands": [
                    {"command": "video", "description": "Tải ngay 4 video Final mẫu (NV1, NV2, NV10, NV11) lên Telegram"},
                    {"command": "latest", "description": "Tải ngay 3 video Final vừa xuất xong mới nhất"},
                    {"command": "status", "description": "Xem tiến độ render & credit Tài khoản #8 ngay lập tức"},
                    {"command": "recent", "description": "Danh sách 10 video Final vừa xuất xong"},
                    {"command": "chars", "description": "Xem ảnh 2 nhân vật mới NV10 & NV11"},
                    {"command": "help", "description": "Hướng dẫn chat tự nhiên & tải video trực tiếp"},
                ]
            },
            timeout=15,
        )
    except Exception:
        pass


def poll_and_handle_updates(cfg: dict, poll_timeout: int = 0) -> tuple[bool, list[int]]:
    token = str(cfg.get("bot_token") or "").strip()
    if not token:
        return False, []
    offset = int(cfg.get("last_update_id") or 0) + 1
    try:
        res = tg_api(
            token,
            "getUpdates",
            {
                "offset": offset,
                "timeout": poll_timeout,
                "allowed_updates": ["message", "channel_post", "callback_query"],
            },
            timeout=poll_timeout + 20,
        )
    except Exception as e:
        print(f"[TG-POLL-WARN] {e}", flush=True)
        return False, []

    if not res.get("ok"):
        return False, []

    newly_added = []
    changed = False
    chat_ids = list(cfg.get("chat_ids") or [])

    for upd in (res.get("result") or []):
        uid = int(upd.get("update_id") or 0)
        if uid > int(cfg.get("last_update_id") or 0):
            cfg["last_update_id"] = uid
            changed = True

        # 1. Handle Inline Button clicks (`callback_query`)
        cb = upd.get("callback_query")
        if cb:
            cb_id = cb.get("id")
            cb_data = str(cb.get("data") or "")
            cb_msg = cb.get("message") or {}
            cid = (cb_msg.get("chat") or {}).get("id")
            try:
                tg_api(token, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Đang xử lý yêu cầu..."}, timeout=10)
            except Exception:
                pass
            if cid is not None:
                if cb_data == "cb:sample_4chars":
                    all_v = list_all_completed_videos()
                    picked = select_videos_for_query(all_v, count=4, diverse_chars=True)
                    send_selected_videos_to_chat(token, cid, picked, "Em gửi 4 video Final mới nhất đại diện đủ 4 nhân vật (NV1, NV2, NV10, NV11):")
                elif cb_data == "cb:latest_3":
                    all_v = list_all_completed_videos()
                    picked = select_videos_for_query(all_v, count=3, diverse_chars=False)
                    send_selected_videos_to_chat(token, cid, picked, "Em gửi 3 video Final vừa xuất xưởng nóng hổi nhất:")
                elif cb_data == "cb:chars_new":
                    send_new_character_sheets(token, cid)
                else:
                    t = collect_batch_telemetry(live_credits=True)
                    send_tg_message(token, cid, format_progress_html(t), with_buttons=True)
            continue

        # 2. Handle text messages & slash commands
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat = msg.get("chat") or {}
        cid = chat.get("id")
        if cid is None:
            continue

        uname = str(chat.get("username") or chat.get("first_name") or "")
        text_in = str(msg.get("text") or "").strip()
        if not text_in:
            continue
        cmd_low = text_in.lower().split("@")[0].strip()

        is_new_chat = cid not in chat_ids
        if is_new_chat:
            chat_ids.append(cid)
            cfg["chat_ids"] = chat_ids
            newly_added.append(cid)
            changed = True
            print(f"[TG] Registered new chat_id={cid} ({uname})", flush=True)

        if cmd_low in ("/start", "/status", "/tiendo"):
            t = collect_batch_telemetry(live_credits=True)
            hdr = (
                "🤖 <b>XIN CHÀO! EM LÀ TRỢ LÝ AI TRỰC TIẾP TRÊN TELEGRAM!</b>\n"
                "Anh có thể <b>chat tiếng Việt tự nhiên</b> với em (VD: <i>\"gửi 3 video mới nhất\"</i>, <i>\"cho xem video nhân vật 10\"</i>, <i>\"xem SP số 4\"</i>) hoặc bấm các nút bên dưới để xem video trực tiếp ngay trên Telegram!\n\n"
                if cmd_low == "/start" or is_new_chat
                else ""
            )
            send_tg_message(token, cid, hdr + format_progress_html(t), with_buttons=True)
        elif cmd_low in ("/video", "/videos"):
            all_v = list_all_completed_videos()
            picked = select_videos_for_query(all_v, count=4, diverse_chars=True)
            send_selected_videos_to_chat(token, cid, picked, "Em gửi ngay 4 video Final mới nhất của đủ 4 nhân vật (NV1, NV2, NV10, NV11):")
        elif cmd_low == "/latest":
            all_v = list_all_completed_videos()
            picked = select_videos_for_query(all_v, count=3, diverse_chars=False)
            send_selected_videos_to_chat(token, cid, picked, "Em gửi 3 video Final vừa mới render xong:")
        elif cmd_low == "/chars":
            send_new_character_sheets(token, cid)
        elif cmd_low == "/recent":
            t = collect_batch_telemetry(live_credits=False)
            lines = ["🎬 <b>10 VIDEO FINAL MỚI NHẤT:</b>"]
            for ts_m, idx, pid, pname, vk, _ in t["recent_finals"][:10]:
                t_str = time.strftime("%H:%M:%S", time.localtime(ts_m))
                lines.append(f"• <code>{t_str}</code> | SP#{idx:02d} <code>{pid}</code> ({html.escape(pname[:24])}) — <b>{vk}</b>")
            lines.append("\n👉 <i>Nhắn \"gửi 3 video mới nhất\" hoặc bấm nút dưới để xem file video trực tiếp!</i>")
            send_tg_message(token, cid, "\n".join(lines), with_buttons=True)
        elif cmd_low == "/credits":
            t = collect_batch_telemetry(live_credits=True)
            send_tg_message(
                token,
                cid,
                f"💳 <b>SỐ DƯ TÀI KHOẢN #8 (<code>flow_acc_9</code>):</b>\n"
                f"• Google Flow: <b>{html.escape(str(t['flow_cr']))}</b> credit\n"
                f"• Google Vids: <b>{html.escape(str(t['vids_cr']))}</b> credit",
                with_buttons=True,
            )
        elif cmd_low == "/help":
            send_tg_message(
                token,
                cid,
                "📌 <b>HƯỚNG DẪN GIAO TIẾP & XEM VIDEO TRỰC TIẾP:</b>\n"
                "1️⃣ <b>Chat tiếng Việt tự nhiên bất kỳ:</b>\n"
                "  • <i>\"gửi cho tôi xem 3 video vừa làm xong\"</i>\n"
                "  • <i>\"cho xem thử video nhân vật 10 và 11\"</i>\n"
                "  • <i>\"gửi video của sản phẩm số 5\"</i> hoặc <i>\"video canxi\"</i>\n"
                "  • <i>\"mấy giờ thì chạy xong hết?\"</i>\n"
                "2️⃣ <b>Hoặc dùng lệnh nhanh / nút bấm:</b>\n"
                "  • /video — Tải 4 video mẫu (NV1, NV2, NV10, NV11)\n"
                "  • /latest — Tải 3 video vừa xuất xong\n"
                "  • /chars — Xem ảnh 2 nhân vật mới NV10 & NV11\n"
                "  • /status — Báo cáo tiến độ & credit",
                with_buttons=True,
            )
        else:
            # NATURAL LANGUAGE AI CONVERSATION + VIDEO UPLOAD!
            send_chat_action(token, cid, "typing")
            t = collect_batch_telemetry(live_credits=True)
            all_v = list_all_completed_videos()
            decision = ai_route_user_message(text_in, t, all_v)
            intent = str(decision.get("intent") or "chat_reply")
            reply_vn = str(decision.get("reply_vn") or "").strip()
            log_inbox_message(cid, uname, text_in, f"{intent}: {reply_vn[:120]}")
            print(f"[TG-CHAT] @{uname}: {text_in!r} -> intent={intent}", flush=True)

            if intent == "send_videos":
                picked = select_videos_for_query(
                    all_v,
                    count=int(decision.get("video_count") or 3),
                    char_filter=decision.get("char_filter") or None,
                    prod_idx=decision.get("prod_idx"),
                    keyword=str(decision.get("keyword") or ""),
                    diverse_chars=bool(decision.get("diverse_chars", False)),
                )
                send_selected_videos_to_chat(token, cid, picked, reply_vn or "Em gửi video Final lên đây để anh xem trực tiếp ạ:")
            elif intent == "send_char_sheets":
                if reply_vn:
                    send_tg_message(token, cid, f"💬 {html.escape(reply_vn)}")
                send_new_character_sheets(token, cid)
            elif intent == "status_report":
                if reply_vn:
                    send_tg_message(token, cid, f"💬 {html.escape(reply_vn)}")
                send_tg_message(token, cid, format_progress_html(t), with_buttons=True)
            else:
                send_tg_message(
                    token,
                    cid,
                    f"💬 {html.escape(reply_vn or 'Dạ em đã ghi nhận yêu cầu của anh!')}",
                    with_buttons=True,
                )

    if changed:
        save_cfg(cfg)
    return changed, newly_added


def send_initial_showcase() -> None:
    cfg = load_cfg()
    token = str(cfg.get("bot_token") or "").strip()
    chat_ids = cfg.get("chat_ids") or []
    if not token or not chat_ids:
        print("No registered chat_ids yet for showcase.", flush=True)
        return
    all_v = list_all_completed_videos()
    picked = select_videos_for_query(all_v, count=4, diverse_chars=True)
    for cid in chat_ids:
        send_selected_videos_to_chat(
            token,
            cid,
            picked,
            "Đã nâng cấp Bot giao tiếp 2 chiều & tải video trực tiếp! Em gửi ngay 4 video Final mới nhất của đủ 4 nhân vật (NV1, NV2, NV10, NV11) để anh xem trực tiếp trên Telegram nhé:",
        )
    print(f"Showcase sent ({len(picked)} videos) to {len(chat_ids)} chat(s)!", flush=True)


def run_daemon(send_showcase_on_boot: bool = False) -> None:
    cfg = load_cfg()
    token = str(cfg.get("bot_token") or "").strip()
    me = tg_api(token, "getMe", timeout=15)
    bot_un = ((me.get("result") or {}).get("username")) or "botculi_rendervideo_bot"
    print(f"✅ Two-Way AI Telegram Daemon connected to @{bot_un}!", flush=True)
    register_bot_commands(token)

    poll_and_handle_updates(cfg, poll_timeout=1)
    if send_showcase_on_boot:
        send_initial_showcase()

    last_report_ts = time.time()
    init_t = collect_batch_telemetry(live_credits=False)
    notified_prods = {p[1] for p in init_t["completed_products"]}
    batch_done_sent = False

    while True:
        cfg = load_cfg()
        poll_and_handle_updates(cfg, poll_timeout=12)

        cfg = load_cfg()
        if not cfg.get("chat_ids"):
            continue

        now = time.time()
        interval = max(60, int(cfg.get("report_interval_sec") or 300))

        if (now - last_report_ts) >= interval:
            t = collect_batch_telemetry(live_credits=True)
            for idx, pid, pname in t["completed_products"]:
                if pid not in notified_prods and cfg.get("notify_product_complete", True):
                    notified_prods.add(pid)
                    broadcast_tg(
                        f"🎉 <b>HOÀN TẤT TRỌN BỘ 12/12 VIDEO SẢN PHẨM #{idx:02d}!</b>\n"
                        f"📦 <b>{html.escape(pname)}</b> (<code>{pid}</code>)\n"
                        f"Tổng tiến độ hiện tại: <b>{t['tot_finals']} / 480</b> video Final.",
                        with_buttons=True,
                    )
            broadcast_tg(format_progress_html(t), with_buttons=True)
            last_report_ts = now
            print(f"[TG-5M-REPORT] Sent 5m progress to {len(cfg['chat_ids'])} chat(s): {t['tot_finals']}/480 finals", flush=True)

            if t["tot_finals"] >= 480 and not batch_done_sent:
                batch_done_sent = True
                broadcast_tg(
                    format_progress_html(t, "🏆 HOÀN TẤT 100% LÔ 480 VIDEO FINAL TRÊN TÀI KHOẢN #8!"),
                    with_buttons=True,
                )
                print("🏆 480/480 completed and notified on Telegram!", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--send-once", action="store_true")
    ap.add_argument("--send-showcase", action="store_true")
    ap.add_argument("--daemon", action="store_true")
    ap.add_argument("--showcase-on-boot", action="store_true")
    args = ap.parse_args()

    cfg = load_cfg()
    token = str(cfg.get("bot_token") or "").strip()

    if args.probe:
        me = tg_api(token, "getMe", timeout=15)
        print("GET_ME:", json.dumps(me, ensure_ascii=False), flush=True)
        register_bot_commands(token)
        poll_and_handle_updates(cfg, poll_timeout=1)
        return

    if args.send_showcase:
        send_initial_showcase()
        return

    if args.send_once:
        poll_and_handle_updates(cfg, poll_timeout=0)
        t = collect_batch_telemetry(live_credits=True)
        n = broadcast_tg(format_progress_html(t), with_buttons=True)
        print(f"SENT_ONCE: {n} chat(s) | {t['tot_finals']}/480 finals", flush=True)
        return

    if args.daemon:
        run_daemon(send_showcase_on_boot=args.showcase_on_boot)
        return


if __name__ == "__main__":
    main()
