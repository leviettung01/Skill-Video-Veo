# -*- coding: utf-8 -*-
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT_DIR / "flow_final_pipeline" / "scripts"
for _p in (str(ROOT_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import storage_paths as sp
import build_final as bf
import engine_settings_manager as esm
import server


class TestCharacterFolderOrganization(unittest.TestCase):
    def test_infer_character_folder_variants_and_special_pipelines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdir_tr = root / "projects" / "transform_abc123"
            pdir_tr.mkdir(parents=True)
            (pdir_tr / "transform.json").write_text(
                json.dumps({"id": "transform_abc123", "character_key": "nv5"}),
                encoding="utf-8",
            )

            self.assertEqual(sp.infer_character_folder("1736454031235778227_nv8_v3.mp4", root_override=str(root)), "nv8")
            self.assertEqual(sp.infer_character_folder("1736454031235778227_nv1_v2_thumb.jpg", root_override=str(root)), "nv1")
            self.assertEqual(sp.infer_character_folder("1729402221779257978_v2.mp4", root_override=str(root)), "nv2")
            self.assertEqual(sp.infer_character_folder("1729402221779257978-v1-final-30s.mp4", root_override=str(root)), "nv1")
            self.assertEqual(sp.infer_character_folder("cooking_20261116_pho_final.mp4", root_override=str(root)), "pov")
            self.assertEqual(sp.infer_character_folder("fashion_fvt009_final.mp4", root_override=str(root)), "fashion")
            self.assertEqual(sp.infer_character_folder("wf_demo_export.mp4", root_override=str(root)), "workflow")
            self.assertEqual(sp.infer_character_folder("transform_abc123_farm_final.mp4", root_override=str(root)), "nv5")

    def test_organize_outputs_evicts_stray_thumbs_and_separates_by_character(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "OutRoot"
            fv = root / "final_videos"
            th = root / "thumbnails"
            projs = root / "projects"
            (fv / "thumbnails").mkdir(parents=True)
            th.mkdir(parents=True)
            (projs / "cooking_demo1").mkdir(parents=True)

            old_nv8_vid = fv / "1736454031235778227_nv8_v3.mp4"
            old_nv1_vid = fv / "1735109997221349342_nv1_v1.mp4"
            old_cook_vid = fv / "cooking_demo1_final.mp4"
            stray_nv8_th = fv / "1736454031235778227_nv8_v3_thumb.jpg"
            stray_sub_th = fv / "thumbnails" / "1735109997221349342_nv1_v1_thumb.jpg"
            flat_nv2_th = th / "1735109997221349342_nv2_v1_thumb.jpg"

            old_nv8_vid.write_bytes(b"v" * 60000)
            old_nv1_vid.write_bytes(b"v" * 60000)
            old_cook_vid.write_bytes(b"v" * 60000)
            stray_nv8_th.write_bytes(b"j" * 8000)
            stray_sub_th.write_bytes(b"j" * 8000)
            flat_nv2_th.write_bytes(b"j" * 8000)

            reg_path = th / ".thumb_injected_registry.json"
            old_norm = os.path.normcase(os.path.abspath(str(old_nv8_vid)))
            reg_path.write_text(json.dumps({old_norm: {"injected": True}}), encoding="utf-8")

            cook_mf = projs / "cooking_demo1" / "cooking_manifest.json"
            cook_mf.write_text(
                json.dumps({"project_id": "cooking_demo1", "final_video_path": str(old_cook_vid)}),
                encoding="utf-8",
            )

            res = sp.organize_outputs_by_character("all", root_override=str(root))
            self.assertTrue(res["ok"])
            self.assertEqual(res["moved_videos"], 3)
            self.assertEqual(res["cleaned_stray_thumbs"], 2)
            self.assertEqual(res["moved_thumbnails"], 1)

            # Root final_videos has ZERO flat files and ZERO stray thumbnails / thumbnails subdir
            self.assertFalse((fv / "thumbnails").exists())
            flat_fv_files = [p.name for p in fv.iterdir() if p.is_file()]
            self.assertEqual(flat_fv_files, [])
            all_jpgs_in_fv = list(fv.rglob("*.jpg"))
            self.assertEqual(all_jpgs_in_fv, [])

            # Videos & thumbnails placed in exact character folders
            new_nv8_vid = fv / "nv8" / "1736454031235778227_nv8_v3.mp4"
            self.assertTrue(new_nv8_vid.is_file())
            self.assertTrue((fv / "nv1" / "1735109997221349342_nv1_v1.mp4").is_file())
            self.assertTrue((fv / "pov" / "cooking_demo1_final.mp4").is_file())
            self.assertTrue((th / "nv8" / "1736454031235778227_nv8_v3_thumb.jpg").is_file())
            self.assertTrue((th / "nv1" / "1735109997221349342_nv1_v1_thumb.jpg").is_file())
            self.assertTrue((th / "nv2" / "1735109997221349342_nv2_v1_thumb.jpg").is_file())

            # Registry & manifest updated cleanly
            reg_after = json.loads(reg_path.read_text(encoding="utf-8"))
            self.assertIn(os.path.normcase(os.path.abspath(str(new_nv8_vid))), reg_after)
            mf_after = json.loads(cook_mf.read_text(encoding="utf-8"))
            self.assertEqual(Path(mf_after["final_video_path"]), fv / "pov" / "cooking_demo1_final.mp4")

    def test_build_final_never_writes_sidecar_jpg_into_final_videos(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "OutBuild"
            projs_dir = out_root / "projects"
            finals_dir = out_root / "final_videos"
            thumbs_dir = out_root / "thumbnails"
            pdir = projs_dir / "999008"
            (pdir / "thumbnails").mkdir(parents=True)
            finals_dir.mkdir(parents=True)
            thumbs_dir.mkdir(parents=True)

            for idx in range(1, 3):
                (pdir / f"nv8_v1_s{idx}.mp4").write_bytes(b"clip_bytes")
            (pdir / "ov1.jpg").write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF")
            proj_th = pdir / "thumbnails" / "999008_nv8_v1_thumb.jpg"
            proj_th.write_bytes(b"\xff\xd8\xff\xe0" + b"x" * 6000)

            spec_path = pdir / "spec_nv8_v1.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "output": "999008_nv8_v1.mp4",
                        "character": "nv8",
                        "char_v": "nv8_v1",
                        "overlays": ["ov1.jpg"],
                        "scenes": [
                            {"file": "nv8_v1_s1.mp4", "text": "a", "duration": 10.0},
                            {"file": "nv8_v1_s2.mp4", "text": "b", "duration": 10.0},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            class _FakeEsm:
                def load_engine_settings(self):
                    return {"auto_generate_thumbnail": True, "auto_inject_thumbnail_01s": False}

                def generate_thumbnail_for_variant(self, pid, vkey, inject_01s=False, prefer_existing_ref=True):
                    central_th = thumbs_dir / "nv8" / "999008_nv8_v1_thumb.jpg"
                    central_th.parent.mkdir(parents=True, exist_ok=True)
                    central_th.write_bytes(proj_th.read_bytes())
                    return {"ok": True, "thumbnail_path": str(central_th), "injected_01s": False}

            def _fake_run(cmd, *args, **kwargs):
                if cmd and "ffmpeg" in os.path.basename(str(cmd[0])).lower():
                    cwd = kwargs.get("cwd")
                    target = Path(cmd[-1])
                    if cwd and not target.is_absolute():
                        target = Path(cwd) / target
                    target.write_bytes(b"v" * 60000)
                    return mock.MagicMock(returncode=0, stdout="", stderr="")
                return mock.MagicMock(returncode=0, stdout="10.0\n", stderr="")

            with (
                mock.patch.object(bf, "_esm", _FakeEsm()),
                mock.patch.object(bf.subprocess, "run", side_effect=_fake_run),
                mock.patch("storage_paths.get_projects_dir", return_value=str(projs_dir)),
                mock.patch("storage_paths.get_final_videos_dir", return_value=str(finals_dir)),
                mock.patch("storage_paths.get_thumbnails_dir", return_value=str(thumbs_dir)),
                mock.patch.object(sys, "argv", ["build_final.py", str(spec_path)]),
            ):
                bf.main()

            self.assertTrue((finals_dir / "nv8" / "999008_nv8_v1.mp4").is_file())
            self.assertTrue((thumbs_dir / "nv8" / "999008_nv8_v1_thumb.jpg").is_file())
            self.assertEqual(list(finals_dir.rglob("*.jpg")), [])

    def test_matrix_overview_char_filter_and_open_folder_routes(self):
        _cloud_mod = getattr(server, "_cloud", None)  # cổng bản quyền chỉ có ở bản thương mại
        if _cloud_mod is not None:
            _gate = mock.patch.object(_cloud_mod, "require_auth_response", return_value=(True, 200, ""))
            _gate.start()
            self.addCleanup(_gate.stop)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "MatrixRoot"
            fv = root / "final_videos"
            th = root / "thumbnails"
            (fv / "nv1").mkdir(parents=True)
            (fv / "nv8").mkdir(parents=True)
            (th / "nv8").mkdir(parents=True)
            nv1_mp4 = fv / "nv1" / "1001_nv1_v1.mp4"
            nv8_mp4 = fv / "nv8" / "1001_nv8_v1.mp4"
            nv1_mp4.write_bytes(b"v" * 60000)
            nv8_mp4.write_bytes(b"v" * 60000)

            fake_index = [{"id": "1001", "name": "SP Test 1001", "done_products": 2}]
            fake_detail = {
                "id": "1001",
                "name": "SP Test 1001",
                "products": [
                    {"id": "1001_nv1_v1", "vkey": "nv1_v1", "char_v_code": "nv1_v1", "character_key": "nv1", "final_video_path": str(nv1_mp4)},
                    {"id": "1001_nv8_v1", "vkey": "nv8_v1", "char_v_code": "nv8_v1", "character_key": "nv8", "final_video_path": str(nv8_mp4)},
                ],
            }

            captured = {}

            def _make_handler(req_path, body_obj=None):
                h = server.SkillWebHandler.__new__(server.SkillWebHandler)
                h.path = req_path
                if body_obj is not None:
                    raw = json.dumps(body_obj).encode("utf-8")
                    h.headers = {"Content-Length": str(len(raw))}
                    h.rfile = io.BytesIO(raw)
                else:
                    h.headers = {}
                    h.rfile = io.BytesIO(b"")
                h._send_json = lambda payload, status=200: captured.update({"status": status, "payload": payload})
                return h

            with (
                mock.patch.object(server.core, "_load_projects_index", return_value=fake_index),
                mock.patch.object(server.core, "load_project", return_value=fake_detail),
                mock.patch.object(sp, "get_final_videos_dir", return_value=str(fv)),
                mock.patch.object(sp, "get_thumbnails_dir", return_value=str(th)),
                mock.patch.object(server, "FINAL_VIDEOS_DIR", fv),
            ):
                _make_handler("/api/matrix-overview?mode=videos&char=nv8").do_GET()
                self.assertEqual(captured["status"], 200)
                payload = captured["payload"]
                self.assertTrue(payload["ok"])
                self.assertEqual(payload["char"], "nv8")
                self.assertEqual(len(payload["items"]), 1)
                self.assertEqual(len(payload["items"][0]["products"]), 1)
                self.assertEqual(payload["items"][0]["products"][0]["character_key"], "nv8")

                # Verify /api/open-folder dry_run routes `final_videos/thumbnails` -> `thumbnails` and `final_videos/nv8` -> `final_videos/nv8`
                for req_path, expected_dir in (
                    ("final_videos/thumbnails", th),
                    ("final_videos/nv8", fv / "nv8"),
                    ("thumbnails/nv8", th / "nv8"),
                ):
                    _make_handler("/api/open-folder", {"path": req_path, "dry_run": True}).do_POST()
                    self.assertEqual(captured["status"], 200)
                    self.assertEqual(Path(captured["payload"]["opened"]).resolve(), expected_dir.resolve())
                    self.assertFalse((fv / "thumbnails").exists())


if __name__ == "__main__":
    unittest.main()
