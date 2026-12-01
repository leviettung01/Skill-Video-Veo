import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "flow_final_pipeline" / "scripts"
for p in (str(REPO_ROOT), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import storage_paths as sp
import engine_settings_manager as esm
import server
import veo_skill_cli as vsc
import sync_web_ui_state as sws
import build_final as bf


class TestConfigurableOutputStorage(unittest.TestCase):
    def test_default_resolution_when_output_root_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "engine_settings.json"
            cfg_path.write_text(json.dumps({"output_root_dir": ""}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"SKILL_OUTPUT_ROOT_DIR": ""}, clear=False):
                os.environ.pop("SKILL_OUTPUT_ROOT_DIR", None)
                self.assertEqual(sp.get_configured_output_root(str(cfg_path)), "")
                with mock.patch.object(sp, "ENGINE_SETTINGS_JSON", str(cfg_path)):
                    paths = sp.get_all_storage_paths()
                    self.assertEqual(Path(paths["effective_output_root_dir"]), Path(sp.WS_DIR))
                    self.assertEqual(Path(paths["final_videos_dir"]), Path(sp.WS_DIR) / "final_videos")
                    self.assertEqual(Path(paths["projects_dir"]), Path(sp.WS_DIR) / "projects")
                    self.assertEqual(Path(paths["thumbnails_dir"]), Path(sp.WS_DIR) / "thumbnails")
                    self.assertEqual(
                        Path(paths["workflow_outputs_dir"]),
                        Path(sp.WS_DIR) / "WorkFlow" / "workflow_outputs",
                    )

    def test_custom_output_root_resolves_and_creates_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "VideoOutRoot"
            cfg_path = Path(tmp) / "engine_settings.json"
            cfg_path.write_text(json.dumps({"output_root_dir": str(out_root)}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"SKILL_OUTPUT_ROOT_DIR": ""}, clear=False):
                os.environ.pop("SKILL_OUTPUT_ROOT_DIR", None)
                with mock.patch.object(sp, "ENGINE_SETTINGS_JSON", str(cfg_path)):
                    created = sp.ensure_output_dirs()
                    for k in ("final_videos_dir", "projects_dir", "thumbnails_dir", "fashion_projects_dir", "workflow_outputs_dir"):
                        self.assertTrue(Path(created[k]).is_dir(), f"Missing created dir {k}: {created[k]}")
                    self.assertEqual(Path(created["final_videos_dir"]), out_root / "final_videos")
                    self.assertEqual(Path(created["projects_dir"]), out_root / "projects")
                    self.assertEqual(Path(created["thumbnails_dir"]), out_root / "thumbnails")
                    self.assertEqual(Path(created["fashion_projects_dir"]), out_root / "fashion_motion_projects")
                    self.assertEqual(Path(created["workflow_outputs_dir"]), out_root / "workflow_outputs")

    def test_save_engine_settings_validates_and_refreshes_globals(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "engine_settings.json"
            cfg_path.write_text("{}", encoding="utf-8")
            target_root = tmp_path / "CustomOutput"

            try:
                with (
                    mock.patch.object(sp, "ENGINE_SETTINGS_JSON", str(cfg_path)),
                    mock.patch.object(esm, "ENGINE_SETTINGS_JSON", str(cfg_path)),
                    mock.patch.object(esm, "list_available_flow_accounts", return_value=[]),
                ):
                    bad = esm.save_engine_settings({"output_root_dir": "Z:\\_NoSuchDrive_SkillAutoVeo_Test\\out"})
                    drv_z = os.path.exists("Z:\\")
                    if not drv_z:
                        self.assertFalse(bad["ok"])

                    res = esm.save_engine_settings({"output_root_dir": str(target_root)})
                    self.assertTrue(res["ok"])
                    cfg_ret = res["settings"]
                    self.assertEqual(Path(cfg_ret["output_root_dir"]), target_root.resolve())
                    self.assertEqual(Path(cfg_ret["final_videos_dir"]), (target_root / "final_videos").resolve())
                    self.assertGreaterEqual(float(cfg_ret["output_disk_total_gb"]), 0.0)

                    sp.refresh_loaded_module_paths()
                    self.assertEqual(Path(vsc.PROJECTS_DIR), (target_root / "projects").resolve())
                    self.assertEqual(Path(sws.FINAL_VIDEOS_DIR), (target_root / "final_videos").resolve())
                    self.assertEqual(Path(esm.THUMBS_ROOT_DIR), (target_root / "thumbnails").resolve())
                    self.assertEqual(Path(server.FINAL_VIDEOS_DIR), (target_root / "final_videos").resolve())
            finally:
                sp.refresh_loaded_module_paths()

    def test_server_media_allows_custom_output_root_and_blocks_disallowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "OutRoot"
            fv = out_root / "final_videos"
            fv.mkdir(parents=True, exist_ok=True)
            mp4 = fv / "demo_nv1_v1.mp4"
            mp4.write_bytes(b"ftypmp42" + b"\x00" * 1024)
            bad_txt = fv / "secret.txt"
            bad_txt.write_text("nope", encoding="utf-8")

            with (
                mock.patch.object(sp, "get_output_root_dir", return_value=str(out_root)),
                mock.patch.object(sp, "get_all_storage_paths", return_value={"effective_output_root_dir": str(out_root), "final_videos_dir": str(fv)}),
                mock.patch.object(server, "FINAL_VIDEOS_DIR", fv),
                mock.patch.object(server._esm, "load_engine_settings", return_value={"output_root_dir": str(out_root), "final_videos_dir": str(fv)}),
            ):
                p_abs, forb_abs = server._resolve_allowed_media_path(str(mp4))
                self.assertEqual(p_abs, mp4.resolve())
                self.assertFalse(forb_abs)

                p_rel, forb_rel = server._resolve_allowed_media_path("final_videos/demo_nv1_v1.mp4")
                self.assertEqual(p_rel, mp4.resolve())
                self.assertFalse(forb_rel)

                p_bad, forb_bad = server._resolve_allowed_media_path(str(bad_txt))
                self.assertIsNone(p_bad)
                self.assertTrue(forb_bad)

    def test_build_final_routes_to_configured_final_videos_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "CustomOut"
            projs_dir = out_root / "projects"
            pdir = projs_dir / "888001"
            finals_dir = out_root / "final_videos"
            pdir.mkdir(parents=True, exist_ok=True)
            finals_dir.mkdir(parents=True, exist_ok=True)
            for idx in range(1, 4):
                (pdir / f"v1_s{idx}.mp4").write_bytes(b"clip")
            (pdir / "ov1.jpg").write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF")
            spec_path = pdir / "spec_v1.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "output": "888001_nv1_v1.mp4",
                        "char_v": "nv1_v1",
                        "overlays": ["ov1.jpg"],
                        "scenes": [
                            {"file": "v1_s1.mp4", "text": "a", "duration": 10.0},
                            {"file": "v1_s2.mp4", "text": "b", "duration": 10.0},
                            {"file": "v1_s3.mp4", "text": "c", "duration": 10.0},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            class _FakeEsm:
                def load_engine_settings(self):
                    return {"auto_generate_thumbnail": False, "auto_inject_thumbnail_01s": False}

            def _fake_run(cmd, *args, **kwargs):
                if cmd and "ffmpeg" in os.path.basename(str(cmd[0])).lower():
                    cwd = kwargs.get("cwd")
                    target = Path(cmd[-1])
                    if cwd and not target.is_absolute():
                        target = Path(cwd) / target
                    target.write_bytes(b"fake_final_mp4_bytes")
                    return mock.MagicMock(returncode=0, stdout="", stderr="")
                return mock.MagicMock(returncode=0, stdout="10.0\n", stderr="")

            with (
                mock.patch.object(bf, "_esm", _FakeEsm()),
                mock.patch.object(bf.subprocess, "run", side_effect=_fake_run),
                mock.patch("storage_paths.get_projects_dir", return_value=str(projs_dir)),
                mock.patch("storage_paths.get_final_videos_dir", return_value=str(finals_dir)),
                mock.patch.object(sys, "argv", ["build_final.py", str(spec_path), "--skip-auto-thumb"]),
            ):
                bf.main()

            self.assertTrue((finals_dir / "nv1" / "888001_nv1_v1.mp4").is_file())


if __name__ == "__main__":
    unittest.main()
