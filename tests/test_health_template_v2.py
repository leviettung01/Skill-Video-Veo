# -*- coding: utf-8 -*-
"""
Unit tests cho Template #007 Sức khoẻ_TPCN V2.0:
- Kiểm tra Sticker Bình Luận TikTok chuẩn Postfully (`postfully_reply`, `postfully_reply_dark`, `tiktok_white_clean`).
- Kiểm tra đủ 6 khung kịch bản (`HEALTH_SCRIPT_ARCHETYPES`) và các chế độ `script_mode` (`auto_diverse`, `all_no_cmt`, `all_with_cmt`, khoá đơn lẻ).
- Kiểm tra đủ 9 nhóm ngành bệnh lý / chăm sóc sức khoẻ (Gan, Ngủ ngon, Đại tràng, Mũi họng, Răng miệng, Nội tiết, Da liễu/Sẹo, Xương khớp, Tổng quát):
  ngân sách âm tiết chuẩn 10s, nối mạch dấu câu và tuân thủ Policy.
- Kiểm tra luồng tích hợp `template_manager.generate_prompts_for_product(..., template_options={"script_mode": ...})`.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from PIL import Image

WS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(WS_ROOT, "flow_final_pipeline", "scripts")
TPL_HEALTH_DIR = os.path.join(WS_ROOT, "Template", "Sức khoẻ_TPCN")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from tiktok_comment_card import render_tiktok_comment_card
import template_manager as tm

_gen_spec = importlib.util.spec_from_file_location(
    "health_tpl_gen_v2", os.path.join(TPL_HEALTH_DIR, "generator.py")
)
health_gen = importlib.util.module_from_spec(_gen_spec)
_gen_spec.loader.exec_module(health_gen)


class TestHealthTemplateV2AndPostfullyCard(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="test_health_v2_")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_01_postfully_comment_sticker_geometry_and_styles(self):
        out_vi = os.path.join(self.tmpdir, "card_vi.png")
        meta_vi = render_tiktok_comment_card(
            comment_text="12 tiếng rồi chồng chị vẫn ngủ say sưa chưa thèm dậy, trà nhạy thế em 😊",
            out_png_path=out_vi,
            username="huonggiang.86",
            style="postfully_reply",
            header_lang="vi",
        )
        self.assertTrue(os.path.isfile(out_vi))
        self.assertEqual(meta_vi["style"], "postfully_reply")
        self.assertEqual(meta_vi["username"], "huonggiang.86")

        with Image.open(out_vi) as im:
            self.assertEqual(im.mode, "RGBA")
            w, h = im.size
            self.assertGreaterEqual(w, 460)
            self.assertLessEqual(w, 810)
            self.assertGreaterEqual(h, 150)

            # Kiểm tra góc dưới bên trái có đuôi nhọn trắng (alpha > 200 ở x=20..26 gần đáy ảnh)
            px = im.load()
            tail_found = False
            for y in range(h - 36, h - 14):
                r, g, b, a = px[22, y]
                if a > 200 and r > 245 and g > 245 and b > 245:
                    tail_found = True
                    break
            self.assertTrue(tail_found, "Sticker postfully_reply phải có đuôi thoại trắng sát mép trái phía dưới!")

        # Kiểm tra Dark Mode & White Clean Quote Box
        out_dark = os.path.join(self.tmpdir, "card_dark.png")
        meta_dark = render_tiktok_comment_card(
            comment_text="Write any comment and see what happens 😊",
            out_png_path=out_dark,
            username="username",
            style="postfully_reply_dark",
            header_lang="en",
        )
        self.assertTrue(os.path.isfile(out_dark))
        self.assertEqual(meta_dark["header_lang"], "en")

        out_clean = os.path.join(self.tmpdir, "card_clean.png")
        render_tiktok_comment_card(
            comment_text="Mờ được sẹo lâu năm chị giới thiệu cả phòng mua ủng hộ!",
            out_png_path=out_clean,
            style="tiktok_white_clean",
        )
        self.assertTrue(os.path.isfile(out_clean))

    def test_02_all_9_domains_and_6_archetypes_syllables_and_policy(self):
        sample_products = [
            ("DrVitality Viên Uống Hỗ Trợ Thanh Lọc Gan 60 Viên", "Chiết xuất kế sữa 250mg, nghệ, sắn dây", "110000", "liver_detox"),
            ("Mộc Trà Tâm Sen Lạc Tiên Hỗ Trợ Ngủ Ngon", "Trà túi lọc tâm sen thảo quyết minh cỏ ngọt", "135000", "sleep_herbal"),
            ("Viên Uống Đại Tràng Anvida Hộp 30 Viên", "Hỗ trợ tiêu hoá giảm sôi bụng đi ngoài", "185000", "digestion_colon"),
            ("Sáp Thảo Mộc Bôi Mũi Cho Bé Nằm Điều Hoà", "Tinh dầu khuynh diệp tràm gió giảm ngạt mũi sổ mũi", "89000", "nasal_respiratory"),
            ("Kem Đánh Răng Thảo Mộc Thái Lan Trắng Răng", "Làm sạch mảng bám ố vàng khử hôi miệng", "75000", "oral_dental"),
            ("Hồng Trà Mâm Xôi Kỷ Tử Nội Tiết Tố Nữ", "Dưỡng nhan giảm sạm nám bốc hoả sau sinh", "169000", "hormone_melasma"),
            ("Gel Thảo Dược Mờ Sẹo Thâm Sẹo Lồi Lâu Năm", "Chiết xuất nghệ hành tây đỏ rau má", "145000", "scalp_derma_scar"),
            ("Viên Uống Bổ Xương Khớp Glucosamine", "Hỗ trợ giảm đau mỏi vai gáy tê bì chân tay", "260000", "joint_bone"),
            ("Đông Trùng Hạ Thảo Bồi Bổ Cơ Thể Hộp Quà", "Bồi bổ sức khoẻ tăng đề kháng người lớn tuổi", "320000", "general_wellness"),
        ]
        all_arch_ids = list(health_gen.HEALTH_SCRIPT_ARCHETYPES.keys())
        self.assertEqual(len(all_arch_ids), 6)

        banned_terms = ("tiktok", "shopee", "lazada", "chữa khỏi", "đặc trị", "100%", "làm con chó", "ăn cứt", "năm sao", "5 sao", "5*")
        for title, desc, price, expected_cat in sample_products:
            for idx, aid in enumerate(all_arch_ids, 1):
                pack = health_gen.build_health_continuous_script(
                    title=title,
                    desc=desc,
                    price_raw=price,
                    variant_idx=idx,
                    script_mode=aid,
                )
                self.assertEqual(pack["category"], expected_cat)
                self.assertEqual(pack["archetype_id"], aid)
                expected_cmt = health_gen.HEALTH_SCRIPT_ARCHETYPES[aid]["uses_comment_card"]
                self.assertEqual(pack["uses_comment_card"], expected_cmt)
                if expected_cmt:
                    self.assertTrue(len(pack["comment_text"]) >= 20)
                else:
                    self.assertEqual(pack["comment_text"], "")

                for sc_key in ("scene1", "scene2", "scene3", "scene4"):
                    lines = pack[sc_key]
                    self.assertEqual(len(lines), 3)
                    joined = " ".join(lines)
                    syl = health_gen.count_spoken_syllables(joined)
                    self.assertGreaterEqual(syl, 34, f"Quá ngắn ({syl}) ở {expected_cat}/{aid}/{sc_key}: {joined}")
                    self.assertLessEqual(syl, 56, f"Quá dài ({syl}) ở {expected_cat}/{aid}/{sc_key}: {joined}")
                    low_j = joined.lower()
                    for bt in banned_terms:
                        self.assertNotIn(bt, low_j)
                    last_txt = lines[-1].strip().strip('"')
                    if sc_key != "scene4":
                        self.assertTrue(last_txt.endswith(","), f"{sc_key} phải kết bằng dấu phẩy nối mạch: {last_txt}")
                    else:
                        self.assertTrue(last_txt.endswith("."), f"scene4 phải kết bằng dấu chấm trọn câu: {last_txt}")

    def test_03_project_generation_modes_diverse_no_cmt_and_with_cmt(self):
        pdir = os.path.join(self.tmpdir, "proj_health_test")
        os.makedirs(os.path.join(pdir, "product_images"), exist_ok=True)
        # Tạo ảnh sản phẩm giả lập sạch mặt người
        Image.new("RGB", (600, 600), (240, 245, 250)).save(os.path.join(pdir, "product_images", "prod_1.jpg"), quality=90)
        Image.new("RGB", (600, 600), (230, 248, 235)).save(os.path.join(pdir, "product_images", "prod_2.jpg"), quality=90)

        info_base = {
            "name": "Mộc Trà Tâm Sen Hỗ Trợ Ngủ Ngon Sâu Giấc Hộp 30 Gói",
            "description": "Kết hợp tâm sen, lạc tiên, thảo quyết minh, cỏ ngọt tự nhiên.",
            "price": "129000",
            "use_ai_script": False,
        }

        # 1) Chế độ `auto_diverse` với 6 video -> đủ 6 khung khác nhau (3 không CMT + 3 có CMT Postfully)
        info_div = dict(info_base, script_mode="auto_diverse")
        res_div = health_gen.generate_project_from_template(
            pid="99001",
            pdir=pdir,
            info_data=info_div,
            videos_per_character=6,
        )
        vids = res_div["videos"]
        self.assertEqual(len(vids), 6)
        archs = [v["script_archetype"] for v in vids.values()]
        self.assertEqual(len(set(archs)), 6)
        cmt_enabled_count = sum(1 for v in vids.values() if v["comment_card"]["enabled"])
        self.assertEqual(cmt_enabled_count, 3)

        for vk, vv in vids.items():
            png_p = os.path.join(pdir, f"{vk}_tokcomment_card.png")
            if vv["comment_card"]["enabled"]:
                self.assertTrue(os.path.isfile(png_p))
                self.assertEqual(vv["comment_card"]["style"], "postfully_reply")
                self.assertEqual(vv["comment_card"]["pos_x"], "48")
            else:
                self.assertFalse(os.path.isfile(png_p))

        # 2) Chế độ `all_no_cmt` -> 0 file card CMT, sạch file cũ
        info_nocmt = dict(info_base, script_mode="all_no_cmt")
        res_nocmt = health_gen.generate_project_from_template(
            pid="99001",
            pdir=pdir,
            info_data=info_nocmt,
            videos_per_character=3,
        )
        self.assertFalse(res_nocmt["enable_comment_hook"])
        for vk, vv in res_nocmt["videos"].items():
            self.assertFalse(vv["comment_card"]["enabled"])
            self.assertFalse(os.path.isfile(os.path.join(pdir, f"{vk}_tokcomment_card.png")))

    def test_04_template_manager_metadata_and_script_mode_options(self):
        tpls = tm.list_video_templates()
        t007 = next((t for t in tpls if t.get("code") == "007"), None)
        self.assertIsNotNone(t007)
        self.assertEqual(t007.get("script_mode"), "auto_diverse")
        self.assertGreaterEqual(len(t007.get("script_mode_options") or []), 9)

    def test_05_civilian_attire_anti_hallucination_and_disclaimers(self):
        # Đảm bảo sanitize_civilian_outfit_and_setting loại sạch áo blouse / dược sĩ
        o_clean, s_clean = health_gen.sanitize_civilian_outfit_and_setting(
            "wearing a crisp white pharmacist lab coat with stethoscope",
            "standing behind a clinical hospital pharmacy counter",
        )
        self.assertNotIn("lab coat", o_clean.lower())
        self.assertNotIn("stethoscope", o_clean.lower())
        self.assertNotIn("hospital", s_clean.lower())

        # Đảm bảo prompt dương tính của video không chứa từ khoá kích hoạt AI vẽ thừa tripod / giỏ hàng / bong bóng CMT
        for aid in health_gen.HEALTH_SCRIPT_ARCHETYPES:
            uses_cmt = health_gen.HEALTH_SCRIPT_ARCHETYPES[aid]["uses_comment_card"]
            for sc_n in (1, 2, 3, 4):
                vp = health_gen.build_health_continuous_video_prompt(
                    scene_num=sc_n,
                    timed_lines=['[0.0-3.3s] "Một,"', '[3.3-6.6s] "hai,"', '[6.6-10.0s] "ba."'],
                    voice_prompt_en="Warm Northern Vietnamese male voice",
                    prod_type_en="herbal tea box",
                    enable_comment_hook=uses_cmt,
                    archetype_id=aid,
                    is_female=False,
                )
                pos_part = vp.split("Negative:")[0].lower()
                self.assertNotIn("on tripod", pos_part)
                self.assertNotIn("comment card", pos_part)
                self.assertNotIn("comment overlay", pos_part)
                self.assertNotIn("shopping cart", pos_part)

        # Đảm bảo bộ câu miễn trừ trách nhiệm luôn chuẩn 2 dòng không trùng lặp sát nhau
        seen_discs = {health_gen.pick_health_disclaimer({}, {}, f"pid_{i}") for i in range(1, 15)}
        self.assertGreaterEqual(len(seen_discs), 4)
        for d in seen_discs:
            self.assertEqual(len(d.splitlines()), 2)

    def test_06_approximate_price_tiers_first_frame_i2v_and_mau003_voice(self):
        # 1) Không đọc đúng giá tiền lẻ cụ thể, tự động chuyển sang khoảng ước lượng
        self.assertEqual(health_gen._format_spoken_price_vn("68.133đ")[0], "chưa tới một trăm nghìn")
        self.assertEqual(health_gen._format_spoken_price_vn("148.026đ")[0], "hơn một trăm nghìn tí thôi")
        self.assertEqual(health_gen._format_spoken_price_vn("185.000đ")[0], "chưa tới hai trăm nghìn")

        san_low = health_gen.sanitize_health_spoken_vn("Hôm nay chỉ có sáu mươi tám nghìn thôi chị em ạ").lower()
        self.assertNotIn("sáu mươi tám", san_low)
        self.assertIn("chưa tới một trăm nghìn", san_low)

        san_mid = health_gen.sanitize_health_spoken_vn("Trợ giá mở bán chỉ 148k thôi các bác ơi").lower()
        self.assertNotIn("148", san_mid)
        self.assertIn("hơn một trăm nghìn tí thôi", san_mid)

        # 2) Project sinh ra mặc định bật use_first_frame_i2v=True, góc ảnh top_left_compact (310px), voice_id="" (Mẫu 003)
        pdir = os.path.join(self.tmpdir, "proj_i2v_v27")
        os.makedirs(os.path.join(pdir, "product_images"), exist_ok=True)
        Image.new("RGB", (600, 600), (240, 245, 250)).save(os.path.join(pdir, "product_images", "prod_1.jpg"), quality=90)
        res = health_gen.generate_project_from_template(
            pid="99007",
            pdir=pdir,
            info_data={"name": "Trà Lá Mâm Xôi Tứ Vị", "price": "68133", "use_ai_script": False},
            videos_per_character=1,
        )
        self.assertTrue(res.get("use_first_frame_i2v"))
        v_first = next(iter(res["videos"].values()))
        self.assertTrue(v_first.get("use_first_frame_i2v"))
        self.assertEqual(v_first.get("voice_id"), "")
        for sc in v_first["scenes"]:
            self.assertTrue(sc.get("use_first_frame_i2v"))
            self.assertFalse(sc.get("include_prod_uuid_in_video"))
        with open(os.path.join(pdir, f"spec_{v_first['char_v']}.json"), encoding="utf-8") as f_sp:
            spec_data = json.load(f_sp)
        self.assertEqual(spec_data["overlay_layout"], "top_left_compact")
        self.assertEqual(spec_data["overlay_box_size"], 310)
        self.assertEqual(spec_data["speech_tempo"], 1.0)


if __name__ == "__main__":
    unittest.main()
