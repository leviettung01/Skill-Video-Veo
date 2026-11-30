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
