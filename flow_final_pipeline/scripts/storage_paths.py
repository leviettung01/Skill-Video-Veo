# -*- coding: utf-8 -*-
"""
Central configurable storage path resolver for SkillAutoVeo outputs.
Allows relocating heavy generated artifacts (final_videos, projects, thumbnails,
fashion_motion_projects, workflow_outputs, output_videos) to another drive/folder
via `output_root_dir` in `flow_final_pipeline/engine_settings.json` or
`SKILL_OUTPUT_ROOT_DIR` environment variable without altering workspace tools/configs.
"""
import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
PIPELINE_DIR = os.path.abspath(os.path.join(SCRIPTS_DIR, ".."))
WS_DIR = os.path.abspath(os.path.join(PIPELINE_DIR, ".."))
ENGINE_SETTINGS_JSON = os.path.join(PIPELINE_DIR, "engine_settings.json")


def _same_path(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def normalize_output_root(raw: str) -> str:
    s = str(raw or "").strip().strip('"').strip("'").strip()
    if not s:
        return ""
    return os.path.abspath(os.path.expanduser(s))


def get_configured_output_root(settings_path: str = "") -> str:
    env_root = normalize_output_root(os.environ.get("SKILL_OUTPUT_ROOT_DIR", ""))
    if env_root:
        return "" if _same_path(env_root, WS_DIR) else env_root

    cfg_path = settings_path or ENGINE_SETTINGS_JSON
    if cfg_path and os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                out_root = normalize_output_root(data.get("output_root_dir") or "")
                if out_root:
                    return "" if _same_path(out_root, WS_DIR) else out_root
                legacy_fv = normalize_output_root(data.get("final_videos_dir") or "")
                if legacy_fv and os.path.basename(legacy_fv).lower() == "final_videos":
                    parent = os.path.dirname(legacy_fv)
                    if parent and not _same_path(parent, WS_DIR):
                        return parent
        except Exception:
            pass
    return ""


def get_output_root_dir(root_override: str = None) -> str:
    if root_override is not None:
        norm = normalize_output_root(root_override)
        return norm if (norm and not _same_path(norm, WS_DIR)) else WS_DIR
    return get_configured_output_root() or WS_DIR


def get_projects_dir(root_override: str = None) -> str:
    return os.path.join(get_output_root_dir(root_override), "projects")


def get_final_videos_dir(root_override: str = None) -> str:
    return os.path.join(get_output_root_dir(root_override), "final_videos")


def get_thumbnails_dir(root_override: str = None) -> str:
    return os.path.join(get_output_root_dir(root_override), "thumbnails")


def get_fashion_projects_dir(root_override: str = None) -> str:
    return os.path.join(get_output_root_dir(root_override), "fashion_motion_projects")


def get_workflow_outputs_dir(root_override: str = None) -> str:
    if root_override is not None:
        norm = normalize_output_root(root_override)
        eff = "" if (not norm or _same_path(norm, WS_DIR)) else norm
    else:
        eff = get_configured_output_root()
    if eff:
        return os.path.join(eff, "workflow_outputs")
    return os.path.join(WS_DIR, "WorkFlow", "workflow_outputs")


def get_grok_output_videos_dir(root_override: str = None) -> str:
    if root_override is not None:
        norm = normalize_output_root(root_override)
        eff = "" if (not norm or _same_path(norm, WS_DIR)) else norm
    else:
        eff = get_configured_output_root()
    if eff:
        return os.path.join(eff, "output_videos")
    return os.path.join(WS_DIR, "output_videos")


def validate_output_root_dir(raw: str) -> tuple:
    norm = normalize_output_root(raw)
    if not norm or _same_path(norm, WS_DIR):
        return (True, "", "")

    drive, _ = os.path.splitdrive(norm)
    if drive and not os.path.exists(drive + os.sep):
        return (False, "", f"Ổ đĩa hoặc đường dẫn gốc không tồn tại: {drive}")

    probe_file = ""
    try:
        os.makedirs(norm, exist_ok=True)
        probe_file = os.path.join(norm, f".skill_write_probe_{os.getpid()}_{uuid.uuid4().hex[:8]}.tmp")
        with open(probe_file, "w", encoding="utf-8") as fw:
            fw.write("ok")
        return (True, norm, "")
    except Exception as exc:
        return (False, "", f"Không thể truy cập hoặc ghi vào thư mục '{norm}': {exc}")
    finally:
        if probe_file and os.path.exists(probe_file):
            try:
                os.remove(probe_file)
            except OSError:
                pass


def ensure_output_dirs(root: str = None) -> dict:
    eff = get_output_root_dir(root)
    paths = {
        "effective_output_root_dir": eff,
        "final_videos_dir": os.path.join(eff, "final_videos"),
        "projects_dir": os.path.join(eff, "projects"),
        "thumbnails_dir": os.path.join(eff, "thumbnails"),
        "fashion_projects_dir": os.path.join(eff, "fashion_motion_projects"),
        "workflow_outputs_dir": get_workflow_outputs_dir(root if root is not None else eff),
    }
    for d in paths.values():
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
    return paths


def _nearest_existing_path(path: str) -> str:
    cur = os.path.abspath(str(path or WS_DIR))
    while cur:
        if os.path.exists(cur):
            return cur
        parent = os.path.dirname(cur)
        if not parent or parent == cur:
            break
        cur = parent
    return ""


def get_disk_free_gb(path: str) -> float:
    try:
        cand = _nearest_existing_path(path)
        if not cand:
            return 0.0
        return round(shutil.disk_usage(cand).free / (1024 ** 3), 1)
    except Exception:
        return 0.0


def get_disk_total_gb(path: str) -> float:
    try:
        cand = _nearest_existing_path(path)
        if not cand:
            return 0.0
        return round(shutil.disk_usage(cand).total / (1024 ** 3), 1)
    except Exception:
        return 0.0


def get_all_storage_paths(root_override: str = None) -> dict:
    if root_override is not None:
        norm = normalize_output_root(root_override)
        configured = "" if (not norm or _same_path(norm, WS_DIR)) else norm
    else:
        configured = get_configured_output_root()
    eff = configured or WS_DIR
    return {
        "output_root_dir": configured,
        "effective_output_root_dir": eff,
        "final_videos_dir": get_final_videos_dir(eff),
        "projects_dir": get_projects_dir(eff),
        "thumbnails_dir": get_thumbnails_dir(eff),
        "fashion_projects_dir": get_fashion_projects_dir(eff),
        "workflow_outputs_dir": get_workflow_outputs_dir(configured),
        "output_disk_free_gb": get_disk_free_gb(eff),
        "output_disk_total_gb": get_disk_total_gb(eff),
    }


def refresh_loaded_module_paths() -> dict:
    """Update module-level output directory globals across all currently imported modules."""
    info = get_all_storage_paths()
    p = info["projects_dir"]
    fv = info["final_videos_dir"]
    th = info["thumbnails_dir"]
    fp = info["fashion_projects_dir"]
    wf = info["workflow_outputs_dir"]
    gv_out = get_grok_output_videos_dir()

    def _mods(*names):
        found = []
        for nm in names:
            for key in (nm, f"flow_final_pipeline.scripts.{nm}"):
                mod = sys.modules.get(key)
                if mod is not None and mod not in found:
                    found.append(mod)
        return found

    for mod in _mods("veo_skill_cli"):
        mod.PROJECTS_DIR = Path(p)
        mod.PROJECTS_INDEX_FILE = Path(p) / "projects_index.json"

    for key in ("server", "__main__"):
        mod = sys.modules.get(key)
        if mod is not None and hasattr(mod, "SKILL_DIR") and hasattr(mod, "FINAL_VIDEOS_DIR"):
            mod.FINAL_VIDEOS_DIR = Path(fv)
            if hasattr(mod, "FASHION_PROJECTS_DIR"):
                mod.FASHION_PROJECTS_DIR = Path(fp)

    for mod in _mods("engine_settings_manager"):
        mod.PROJECTS_DIR = p
        mod.FINAL_VIDEOS_DIR = fv
        mod.THUMBS_ROOT_DIR = th
        mod.FASHION_STUDIO_PROJECTS_DIR = fp

    for mod in _mods("sync_web_ui_state"):
        mod.PROJECTS_DIR = p
        mod.FINAL_VIDEOS_DIR = fv
        mod.THUMBS_ROOT_DIR = th
        mod.FASHION_STUDIO_DIR = fp

    for mod in _mods("product_crawler_bridge"):
        mod.PROJECTS_DIR = p
        mod.FINAL_VIDEOS_DIR = fv

    for mod in _mods("run_all_7_videos_mt"):
        mod.PROJECTS_DIR = p
        mod.FINAL_VIDEOS_DIR = fv

    for mod in _mods("gen_all_7_ref_images", "character_library_manager", "template_manager"):
        mod.PROJECTS_DIR = p

    for mod in _mods("fashion_motion_control_engine"):
        mod.PROJECTS_DIR = p
        mod.FINAL_VIDEOS_DIR = fv
        mod.FASHION_STUDIO_DIR = fp

    for mod in _mods("flow_workflow_engine"):
        mod.FINAL_VIDEOS_DIR = fv
        mod.WORKFLOW_OUTPUTS_DIR = wf

    for mod in _mods("transform_engine"):
        mod.JOBS = Path(p)
        mod.FINAL_VIDEOS_DIR = Path(fv)
        mod.THUMBS_ROOT_DIR = Path(th)

    for mod in _mods("cooking_storyboard_engine"):
        mod.PROJECTS_DIR = Path(p)
        mod.FINAL_VIDEOS_DIR = Path(fv)

    for mod in _mods("grok_video_tool"):
        mod.THUMB_DIR = Path(th)
        mod.OUTPUT_DIR = Path(gv_out)

    return info


# ==============================================================================
# PER-CHARACTER SUBFOLDER SEPARATION (FINAL VIDEOS & THUMBNAILS)
# ==============================================================================

_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
_VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv")


def sanitize_char_folder(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_\-]", "", str(name or "").strip().lower())
    return cleaned or "nv1"


def infer_character_folder(
    filename_or_vkey: str = "",
    char_key: str = "",
    pid: str = "",
    root_override: str = None,
) -> str:
    """
    Deterministically map any variant key, filename, or project ID to its dedicated
    character/category folder name (`nv1`..`nv99`, `pov`, `fashion`, `workflow`, `other`).
    """
    ck = str(char_key or "").strip().lower()
    fn = os.path.basename(str(filename_or_vkey or "").strip()).lower()
    p = str(pid or "").strip().lower()

    # 1. Explicit character key (`nv1`, `nv8`, `nv2_v1`, `pov`, `fashion`, `workflow`)
    if ck:
        m_ck_exact = re.match(r"^(nv\d+)(?:_v\d+)?$", ck)
        if m_ck_exact:
            return m_ck_exact.group(1)
        if ck in ("pov", "cooking", "cooking_storyboard"):
            return "pov"
        if ck in ("fashion", "motion_fashion"):
            return "fashion"
        if ck in ("workflow", "wf"):
            return "workflow"
        m_ck_any = re.search(r"(?:^|[_\-])(nv\d+)(?:[_\-]|$)", ck)
        if m_ck_any and not (ck == "nv5_fashion" and (p.startswith("fashion_") or fn.startswith(("fashion_", "demo_google_vids_fashion")))):
            return m_ck_any.group(1)

    # 2. Filename or variant key containing explicit `nv<N>` (`<pid>_nv8_v3.mp4`, `nv5_v1`, `<pid>_nv2_v1_thumb.jpg`)
    if fn:
        m_fn_nv = re.search(r"(?:^|[_\-])(nv\d+)(?:[_\-\.]|$)", fn)
        if m_fn_nv:
            return m_fn_nv.group(1)

    # 3. Specialized pipeline prefixes (`cooking_`, `pov_`, `transform_`, `fashion_`, `wf_`, `workflow_`)
    probe_str = p or fn
    if p.startswith(("cooking_", "pov_")) or fn.startswith(("cooking_", "pov_")) or "_pov" in fn:
        return "pov"

    if p.startswith("transform_") or fn.startswith("transform_"):
        m_tr = re.match(r"^(transform_[a-z0-9]+)", p or fn)
        tr_pid = m_tr.group(1) if m_tr else p
        if tr_pid:
            tj_path = os.path.join(get_projects_dir(root_override), tr_pid, "transform.json")
            if os.path.isfile(tj_path):
                try:
                    with open(tj_path, "r", encoding="utf-8") as f:
                        tj = json.load(f)
                    tr_ck = str(tj.get("character_key") or tj.get("character") or "").strip().lower()
                    m_tr_nv = re.match(r"^(nv\d+)", tr_ck)
                    if m_tr_nv:
                        return m_tr_nv.group(1)
                except Exception:
                    pass
        return "nv5"

    if p.startswith("fashion_") or fn.startswith(("fashion_", "demo_google_vids_fashion")):
        f_cand = p
        if not f_cand and fn.startswith("fashion_"):
            f_cand = re.sub(r"_final(?:_1080p_[0-9]+fps)?(?:\.[a-z0-9]+)?$", "", fn)
            f_cand = re.sub(r"_(?:nv\d+_)?(?:v\d+_)?thumb\.[a-z0-9]+$", "", f_cand)
        if f_cand:
            fj_path = os.path.join(get_fashion_projects_dir(root_override), f_cand, "fashion_project.json")
            if os.path.isfile(fj_path):
                try:
                    with open(fj_path, "r", encoding="utf-8") as f:
                        fj = json.load(f)
                    f_ck = str(fj.get("character_key") or fj.get("character") or "").strip().lower()
                    m_f_nv = re.match(r"^(nv\d+)$", f_ck)
                    if m_f_nv:
                        return m_f_nv.group(1)
                except Exception:
                    pass
        return "fashion"

    if p.startswith(("wf_", "workflow_")) or fn.startswith(("wf_", "workflow_")):
        return "workflow"

    # 4. Legacy bare `v<N>` (`<pid>_v2.mp4`, `<pid>-v1-final-30s.mp4`, `v1`, `v2_thumb.jpg`)
    if fn:
        m_bare_v = re.search(r"(?:^|[_\-])v([1-9]\d*)(?:[_\-\.]|$)", fn)
        if m_bare_v:
            v_num = int(m_bare_v.group(1))
            return "nv2" if v_num in (2, 4, 6, 7, 8) else "nv1"

    # 5. Fallback for numeric TikTok Shop product IDs -> nv1
    if (p and p.isdigit()) or re.match(r"^\d{10,}", probe_str):
        return "nv1"

    return "other"


def get_character_final_videos_dir(char_folder: str, root_override: str = None, create: bool = True) -> str:
    sub = sanitize_char_folder(char_folder)
    d = os.path.join(get_final_videos_dir(root_override), sub)
    if create:
        os.makedirs(d, exist_ok=True)
    return d


def get_character_thumbnails_dir(char_folder: str, root_override: str = None, create: bool = True) -> str:
    sub = sanitize_char_folder(char_folder)
    d = os.path.join(get_thumbnails_dir(root_override), sub)
    if create:
        os.makedirs(d, exist_ok=True)
    return d


def get_final_video_output_path(
    filename: str,
    char_key: str = "",
    pid: str = "",
    root_override: str = None,
    create_dir: bool = True,
) -> str:
    bname = os.path.basename(str(filename or "").strip())
    cf = infer_character_folder(bname, char_key=char_key, pid=pid, root_override=root_override)
    return os.path.join(get_character_final_videos_dir(cf, root_override=root_override, create=create_dir), bname)


def find_existing_final_video(
    filename: str,
    char_key: str = "",
    pid: str = "",
    root_override: str = None,
    min_bytes: int = 1000,
) -> str:
    bname = os.path.basename(str(filename or "").strip())
    if not bname:
        return ""
    fv_root = get_final_videos_dir(root_override)
    cf = infer_character_folder(bname, char_key=char_key, pid=pid, root_override=root_override)
    candidates = [
        os.path.join(fv_root, cf, bname),
        os.path.join(fv_root, bname),
    ]
    if os.path.isdir(fv_root):
        try:
            for entry in os.scandir(fv_root):
                if entry.is_dir() and entry.name.lower() not in (cf, "thumbnails"):
                    candidates.append(os.path.join(entry.path, bname))
        except OSError:
            pass
    for c in candidates:
        try:
            if os.path.isfile(c) and os.path.getsize(c) > min_bytes:
                return c
        except OSError:
            continue
    return ""


def get_central_thumbnail_output_path(
    filename: str,
    char_key: str = "",
    pid: str = "",
    root_override: str = None,
    create_dir: bool = True,
) -> str:
    bname = os.path.basename(str(filename or "").strip())
    cf = infer_character_folder(bname, char_key=char_key, pid=pid, root_override=root_override)
    return os.path.join(get_character_thumbnails_dir(cf, root_override=root_override, create=create_dir), bname)


def find_existing_thumbnail(
    filename: str,
    char_key: str = "",
    pid: str = "",
    extra_dirs: list = None,
    root_override: str = None,
    min_bytes: int = 1000,
) -> str:
    bname = os.path.basename(str(filename or "").strip())
    if not bname:
        return ""
    th_root = get_thumbnails_dir(root_override)
    cf = infer_character_folder(bname, char_key=char_key, pid=pid, root_override=root_override)
    candidates = [os.path.join(th_root, cf, bname)]
    for ed in (extra_dirs or []):
        if ed:
            candidates.append(os.path.join(str(ed), bname))
    candidates.append(os.path.join(th_root, bname))
    if os.path.isdir(th_root):
        try:
            for entry in os.scandir(th_root):
                if entry.is_dir() and entry.name.lower() != cf and not entry.name.startswith("."):
                    candidates.append(os.path.join(entry.path, bname))
        except OSError:
            pass
    for c in candidates:
        try:
            if os.path.isfile(c) and os.path.getsize(c) > min_bytes:
                return c
        except OSError:
            continue
    return ""


def _char_sort_order(ck: str) -> tuple:
    s = str(ck or "").strip().lower()
    m = re.match(r"^nv(\d+)$", s)
    if m:
        return (0, int(m.group(1)), s)
    special = {"pov": 1, "fashion": 2, "workflow": 3, "other": 9}
    return (special.get(s, 5), 0, s)


def list_character_folders_summary(root_override: str = None) -> list:
    fv_root = get_final_videos_dir(root_override)
    th_root = get_thumbnails_dir(root_override)
    chars = set()
    video_counts = {}
    thumb_counts = {}

    if os.path.isdir(fv_root):
        try:
            for entry in os.scandir(fv_root):
                if entry.is_dir() and not entry.name.startswith(".") and entry.name.lower() != "thumbnails":
                    ck = entry.name.lower()
                    chars.add(ck)
                    cnt = sum(
                        1 for f in os.scandir(entry.path)
                        if f.is_file() and f.name.lower().endswith(_VIDEO_EXTS)
                    )
                    video_counts[ck] = video_counts.get(ck, 0) + cnt
                elif entry.is_file() and entry.name.lower().endswith(_VIDEO_EXTS):
                    ck = infer_character_folder(entry.name, root_override=root_override)
                    chars.add(ck)
                    video_counts[ck] = video_counts.get(ck, 0) + 1
        except OSError:
            pass

    if os.path.isdir(th_root):
        try:
            for entry in os.scandir(th_root):
                if entry.is_dir() and not entry.name.startswith("."):
                    ck = entry.name.lower()
                    chars.add(ck)
                    cnt = sum(
                        1 for f in os.scandir(entry.path)
                        if f.is_file() and f.name.lower().endswith(_IMAGE_EXTS)
                    )
                    thumb_counts[ck] = thumb_counts.get(ck, 0) + cnt
                elif entry.is_file() and not entry.name.startswith(".") and entry.name.lower().endswith(_IMAGE_EXTS):
                    ck = infer_character_folder(entry.name, root_override=root_override)
                    chars.add(ck)
                    thumb_counts[ck] = thumb_counts.get(ck, 0) + 1
        except OSError:
            pass

    out = []
    for ck in sorted(chars, key=_char_sort_order):
        out.append({
            "char_key": ck,
            "videos_count": video_counts.get(ck, 0),
            "thumbnails_count": thumb_counts.get(ck, 0),
            "video_dir": os.path.join(fv_root, ck),
            "thumb_dir": os.path.join(th_root, ck),
        })
    return out


def _safe_move_or_dedup(src: str, dst: str) -> str:
    """Move `src` to `dst`. If `dst` already exists, keep the larger/newer file and remove `src`."""
    if _same_path(src, dst):
        return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        try:
            src_stat = os.stat(src)
            dst_stat = os.stat(dst)
            if src_stat.st_size > dst_stat.st_size or (
                src_stat.st_size == dst_stat.st_size and src_stat.st_mtime > dst_stat.st_mtime
            ):
                os.replace(src, dst)
            else:
                os.remove(src)
        except OSError:
            shutil.copy2(src, dst)
            try:
                os.remove(src)
            except OSError:
                pass
    else:
        try:
            os.replace(src, dst)
        except OSError:
            shutil.move(src, dst)
    return dst


def organize_outputs_by_character(target_char: str = "", root_override: str = None) -> dict:
    """
    1. Evict all stray image files (`*_thumb.jpg`, `.png`, `.webp`) and `final_videos/thumbnails`
       out of `final_videos/` into `thumbnails/<char_folder>/`.
    2. Move flat video files in `final_videos/` into `final_videos/<char_folder>/`.
    3. Move flat thumbnail files in `thumbnails/` into `thumbnails/<char_folder>/`.
    4. Preserve `.thumb_injected_registry.json` entries and update `cooking_manifest.json`,
       `transform.json`, and `fashion_project.json` references when paths move.
    """
    fv_root = get_final_videos_dir(root_override)
    th_root = get_thumbnails_dir(root_override)
    os.makedirs(fv_root, exist_ok=True)
    os.makedirs(th_root, exist_ok=True)

    filter_char = str(target_char or "").strip().lower()
    if filter_char in ("", "all", "*"):
        filter_char = ""

    moved_videos = 0
    moved_thumbs = 0
    cleaned_stray_thumbs = 0
    by_char = {}
    moved_video_map = {}   # normcase(old_abs) -> new_abs
    moved_thumb_map = {}   # normcase(old_abs) -> new_abs

    def _bump(ck: str, field: str):
        rec = by_char.setdefault(ck, {
            "char_key": ck,
            "moved_videos": 0,
            "moved_thumbnails": 0,
            "cleaned_stray_thumbs": 0,
            "video_dir": os.path.join(fv_root, ck),
            "thumb_dir": os.path.join(th_root, ck),
        })
        rec[field] = rec.get(field, 0) + 1

    # Step A: Clean stray image files from `final_videos/` (root, `final_videos/thumbnails`, and character subfolders)
    scan_dirs_for_stray_imgs = [fv_root]
    stray_thumbs_subdir = os.path.join(fv_root, "thumbnails")
    if os.path.isdir(stray_thumbs_subdir):
        scan_dirs_for_stray_imgs.append(stray_thumbs_subdir)
    try:
        for entry in os.scandir(fv_root):
            if entry.is_dir() and not _same_path(entry.path, stray_thumbs_subdir):
                scan_dirs_for_stray_imgs.append(entry.path)
    except OSError:
        pass

    for sdir in scan_dirs_for_stray_imgs:
        if not os.path.isdir(sdir):
            continue
        try:
            entries = list(os.scandir(sdir))
        except OSError:
            continue
        for ent in entries:
            if not ent.is_file() or ent.name.startswith("."):
                continue
            low = ent.name.lower()
            if low.endswith(_IMAGE_EXTS):
                cf = infer_character_folder(ent.name, root_override=root_override)
                if filter_char and cf != filter_char:
                    continue
                dst_th = os.path.join(get_character_thumbnails_dir(cf, root_override=root_override, create=True), ent.name)
                old_norm = os.path.normcase(os.path.abspath(ent.path))
                _safe_move_or_dedup(ent.path, dst_th)
                moved_thumb_map[old_norm] = dst_th
                cleaned_stray_thumbs += 1
                _bump(cf, "cleaned_stray_thumbs")

    if os.path.isdir(stray_thumbs_subdir):
        try:
            if not os.listdir(stray_thumbs_subdir):
                os.rmdir(stray_thumbs_subdir)
        except OSError:
            pass

    # Step B: Move flat video files in `final_videos/` into `final_videos/<char_folder>/`
    try:
        fv_entries = list(os.scandir(fv_root))
    except OSError:
        fv_entries = []

    for ent in fv_entries:
        if not ent.is_file() or ent.name.startswith("."):
            continue
        low = ent.name.lower()
        if low.endswith(_VIDEO_EXTS):
            cf = infer_character_folder(ent.name, root_override=root_override)
            if filter_char and cf != filter_char:
                continue
            dst_vid = os.path.join(get_character_final_videos_dir(cf, root_override=root_override, create=True), ent.name)
            old_norm = os.path.normcase(os.path.abspath(ent.path))
            _safe_move_or_dedup(ent.path, dst_vid)
            moved_video_map[old_norm] = dst_vid
            moved_videos += 1
            _bump(cf, "moved_videos")

    # Step C: Move flat image files in `thumbnails/` into `thumbnails/<char_folder>/`
    try:
        th_entries = list(os.scandir(th_root))
    except OSError:
        th_entries = []

    for ent in th_entries:
        if not ent.is_file() or ent.name.startswith("."):
            continue
        low = ent.name.lower()
        if low.endswith(_IMAGE_EXTS):
            cf = infer_character_folder(ent.name, root_override=root_override)
            if filter_char and cf != filter_char:
                continue
            dst_th = os.path.join(get_character_thumbnails_dir(cf, root_override=root_override, create=True), ent.name)
            old_norm = os.path.normcase(os.path.abspath(ent.path))
            _safe_move_or_dedup(ent.path, dst_th)
            moved_thumb_map[old_norm] = dst_th
            moved_thumbs += 1
            _bump(cf, "moved_thumbnails")

    # Step D1: Keep `.thumb_injected_registry.json` aligned with relocated final videos
    reg_file = os.path.join(th_root, ".thumb_injected_registry.json")
    if moved_video_map and os.path.isfile(reg_file):
        try:
            with open(reg_file, "r", encoding="utf-8") as f:
                reg = json.load(f)
            if isinstance(reg, dict):
                reg_changed = False
                for old_norm, new_abs in list(moved_video_map.items()):
                    if old_norm in reg:
                        new_norm = os.path.normcase(os.path.abspath(new_abs))
                        reg[new_norm] = reg[old_norm]
                        reg_changed = True
                if reg_changed:
                    tmp_reg = reg_file + ".tmp"
                    with open(tmp_reg, "w", encoding="utf-8") as fw:
                        json.dump(reg, fw, ensure_ascii=False, indent=2)
                    os.replace(tmp_reg, reg_file)
        except Exception:
            pass

    # Step D2: Update `final_video_path` & `thumbnail_path` in specialized manifests if relocated
    if moved_video_map or moved_thumb_map:
        proj_root = get_projects_dir(root_override)
        fash_root = get_fashion_projects_dir(root_override)
        manifest_candidates = []
        if os.path.isdir(proj_root):
            try:
                for p_ent in os.scandir(proj_root):
                    if p_ent.is_dir():
                        for m_name in ("cooking_manifest.json", "transform.json"):
                            mp = os.path.join(p_ent.path, m_name)
                            if os.path.isfile(mp):
                                manifest_candidates.append(mp)
            except OSError:
                pass
        if os.path.isdir(fash_root):
            try:
                for f_ent in os.scandir(fash_root):
                    if f_ent.is_dir():
                        mp = os.path.join(f_ent.path, "fashion_project.json")
                        if os.path.isfile(mp):
                            manifest_candidates.append(mp)
            except OSError:
                pass

        for mp in manifest_candidates:
            try:
                with open(mp, "r", encoding="utf-8") as f:
                    mdata = json.load(f)
                if not isinstance(mdata, dict):
                    continue
                dirty = False
                fv_val = str(mdata.get("final_video_path") or "").strip()
                if fv_val:
                    fv_norm = os.path.normcase(os.path.abspath(fv_val))
                    if fv_norm in moved_video_map:
                        mdata["final_video_path"] = moved_video_map[fv_norm]
                        dirty = True
                th_val = str(mdata.get("thumbnail_path") or "").strip()
                if th_val:
                    th_norm = os.path.normcase(os.path.abspath(th_val))
                    if th_norm in moved_thumb_map:
                        mdata["thumbnail_path"] = moved_thumb_map[th_norm]
                        dirty = True
                if dirty:
                    tmp_m = mp + ".tmp"
                    with open(tmp_m, "w", encoding="utf-8") as fw:
                        json.dump(mdata, fw, ensure_ascii=False, indent=2)
                    os.replace(tmp_m, mp)
            except Exception:
                continue

    return {
        "ok": True,
        "target_char": filter_char or "all",
        "moved_videos": moved_videos,
        "moved_thumbnails": moved_thumbs,
        "cleaned_stray_thumbs": cleaned_stray_thumbs,
        "by_character": [by_char[k] for k in sorted(by_char.keys(), key=_char_sort_order)],
        "folders_summary": list_character_folders_summary(root_override=root_override),
    }

