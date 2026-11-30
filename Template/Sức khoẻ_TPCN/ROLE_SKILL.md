# 🩺 ROLE SKILL & PHÂN TÍCH CẤU TRÚC VIDEO SỨC KHOẺ / TPCN (TEMPLATE #007)

## 1. Đúc kết phân tích từ 14 Video Mẫu thực chiến (`Template/Sức khoẻ_TPCN/video mẫu`)

Qua phân tích hình ảnh, nhịp dựng và lời thoại đầy đủ của 14 video mẫu (*Mộc Trà Tâm Sen, LiveSpo Colytis, Viên Ngậm Gừng An Khương, Trà Cây Dây Đau Xương, Omega-3 Mỹ, Sao Thái Dương, Serum/Kem dưỡng...*), dòng video chuyển đổi cao nhất ngành Sức khoẻ & Thực phẩm chức năng (TPCN) có **6 đặc trưng cốt lõi**:

1. **Hình tượng Nhân vật & Giọng nói tạo niềm tin tuyệt đối**:
   - Nam trung niên (~45–48 tuổi), gương mặt phúc hậu, điềm đạm, mặc áo sơ mi xanh nhạt lịch sự, ngồi/đứng ngay sau bàn tư vấn thuốc Đông - Tây y / kệ thảo dược.
   - Giọng nam miền Bắc trầm ấm, tốc độ vừa phải (**40–44 âm tiết / 10 giây**), xưng hô gần gũi (*"các bác", "anh chị", "cô bác" - "em"*), tư vấn chân thành như người nhà chứ không gào thét xả kho.

2. **2 Chế độ Mở đầu (Hook 0–5s) — Tích chọn linh hoạt (`enable_comment_hook: true / false`)**:
   - **Chế độ A — Giả vờ đọc Comment khách hàng (`enable_comment_hook: true`)**:
     - Hiển thị **Card Rep Comment TikTok** (nền trắng bo tròn có đuôi thoại, avatar tròn + `"Trả lời bình luận của <tên_ngẫu_nhiên>"` chuẩn `tokcomment.com`) ngay giữa ngực từ `0.0s` đến lúc đọc xong câu hỏi (~`4.8s`).
     - Nhân vật đọc to nguyên văn lời tâm sự/câu hỏi nỗi đau của khách, sau đó Card tắt đi và nhân vật gật đầu giải đáp ngay: *"Dạ bác nào đang gặp tình trạng... thì lưu ý ngay giúp em nhé..."*.
   - **Chế độ B — Đánh thẳng Nỗi đau triệu chứng (`enable_comment_hook: false`)**:
     - Không hiện Card CMT; câu đầu tiên xoáy trực diện vào triệu chứng đời thường khiến khách dừng lướt (*nóng trong, nổi mẩn, mất ngủ trằn trọc, tê bì tay chân, đầy bụng khó tiêu...*).

3. **Cấu trúc Kịch bản 4 Phân cảnh Nối câu Xuyên suốt (35s – 40s sau hậu kỳ)**:
   - Viết như **1 bài tư vấn liền mạch duy nhất** rồi mới tách thành 4 đoạn 10s tại đúng dấu phẩy chuyển ý (tuyệt đối không chào lại hay mở bài lại ở Cảnh 2, 3, 4):
     - **Cảnh 1 (0–10s) — Đọc CMT / Nỗi đau + Đồng cảm triệu chứng**: Nêu triệu chứng cụ thể & nguyên nhân gốc từ bên trong, kết cảnh bằng liên từ mở (*"...thì lưu ý giúp em nhé,"*).
     - **Cảnh 2 (10–20s) — Giải pháp từ gốc & Giới thiệu Sản phẩm**: Nối trực tiếp (*"đừng để cơ thể quá tải, các bác chủ động bổ sung ngay..."*), giơ rõ lọ/hộp sản phẩm, nêu xuất xứ & công dụng hỗ trợ chính.
     - **Cảnh 3 (20–30s) — Bóc tách Bảng Thành phần Vàng & Cơ chế lành tính**: Kể tên 3–5 thành phần thảo dược / hoạt chất kèm định lượng mg rõ ràng, giải thích vì sao an toàn lành tính khi dùng đều đặn.
     - **Cảnh 4 (30–40s) — Hướng dẫn sử dụng, Quy cách kinh tế & Chốt Giỏ hàng**: Chỉ rõ ngày uống mấy viên/gói, 1 hộp dùng được bao nhiêu ngày (30–60 ngày), nhắc ưu đãi và mời bấm giỏ hàng góc trái màn hình.

4. **Bố cục Hình ảnh & Slide Sản Phẩm Góc Trên Trái Gọn Đẹp (Không cần Thumbnail)**:
   - Không chèn Thumbnail 0.1s đầu video (`skip_thumbnail: true`) để vào thẳng cảnh đọc Comment tự nhiên như video quay thật trên TikTok.
   - Từ **Cảnh 2 đến hết Cảnh 4** (ngay sau khi tắt Card Comment ở Cảnh 1), chèn khung Slide ảnh sản phẩm & bảng thành phần thu gọn (`320×320`, đặt tại góc trên bên trái `28:28` theo chuẩn các template khác nhưng nhỏ gọn hơn) để tuyệt đối không chạm hay che khuất gương mặt nhân vật.

5. **Tuân thủ Tuyệt đối Policy TikTok Shop Ngành Sức Khoẻ / TPCN**:
   - Chỉ dùng các từ chuẩn: *"hỗ trợ", "bổ sung", "chăm sóc", "cải thiện", "bảo vệ chức năng", "giúp cơ thể nhẹ nhõm khoẻ khoắn"*.
   - Tuyệt đối cấm: *"thuốc chữa bệnh", "đặc trị", "khỏi hẳn 100%", "dứt điểm vĩnh viễn", "cam kết khỏi bệnh", "TikTok"*.
   - Tự động hiển thị dòng khuyến cáo nhỏ chuẩn quy định ở đáy khung hình: *"Thực phẩm này không phải là thuốc và không có tác dụng thay thế thuốc chữa bệnh."*

6. **Hậu kỳ Phân tích Giọng nói Xuyên suốt (`speech_continuity_postproc.py`)**:
   - Dùng Whisper (`word_timestamps=True`) + đo năng lượng âm thanh RMS 10ms trên từng clip phân cảnh để:
     1. Tự động cắt bỏ khoảng lặng thừa ở đầu clip, cuối clip và các nhịp nghỉ quá `0.35s` giữa câu.
     2. Đối chiếu với văn bản kịch bản gốc để tự động cắt bỏ từ bị đọc lắp/lặp (`1-gram / 2-gram / 3-gram`) hoặc đoạn AI đọc vòng lại lần 2 ở cuối clip (`second voice pass`), bảo toàn các từ láy tiếng Việt hợp lệ.
     3. Bắt chính xác thời điểm kết thúc câu đọc Comment khách hàng ở Cảnh 1 để tắt Card Rep CMT khớp từng phần mười giây.

---

## 2. Cấu trúc Prompt Chuẩn (Ảnh Ref 2K + Cảnh Video Nối Tiếp Xuyên Suốt)

### 2.1. Prompt Ảnh Tham Chiếu 2K (Nano Banana 2.1, 9:16)
Gắn **1 ảnh Character Sheet NV8** + **1 ảnh lọ/hộp sản phẩm đơn chiếc sạch nét** (đã lọc bỏ ảnh có mặt người mẫu khác):
```text
Hyper-photorealistic vertical 9:16 medium close-up consultation portrait (framed from top of head with natural headroom down to waist behind a consultation desk, front-facing eye-level camera at 1.15 meters distance): the exact same 46-year-old Vietnamese male health consultant from the character reference ([appearance_en], 100% identical face, hairline, warm approachable eyes, and natural masculine skin texture with visible pores), [outfit_en], [setting_en]. He looks directly into the camera lens with a warm, calm, trustworthy reassuring smile, holding the exact [product_type_en] from the product reference image naturally in one hand at lower-chest level above the table while his other hand gestures gently to explain. Preserve 100% of the exact product shape, cap, bottle/box proportions, label colors, and printed text from the product reference image at realistic true-to-life hand-held scale (NOT oversized, do not redesign or alter the product in any way). Shot on Sony A7R V 50mm f/1.4 GM at f/2.8, clean natural consultation room lighting, 2K (1536x2752), zero AI plastic skin.
```

### 2.2. Prompt Cảnh Video 10s Nối Mạch Xuyên Suốt (Omni 1.1 / 1.2 Flash)
Mỗi cảnh đều xuất phát từ **cùng 1 ảnh Ref 2K**, khóa tư thế đầu-cuối (`Anchor Pose Continuity`) và khóa ngữ điệu nối câu (`Connected Discourse Prosody`):
```text
A hyper-photorealistic 10-second vertical 9:16 continuous talking-head consultation video starting directly from the provided 2K reference image, one steady front-facing eye-level medium shot. Keep the male consultant's exact facial identity, natural skin texture, shirt, the exact product in his hand, the desk, and the consultation room shelves 100% unchanged from the reference image — do not alter or redesign the product's bottle/box shape, color, or label.

ACTION: [Mô tả diễn xuất liền mạch theo từng cảnh, bắt đầu và kết thúc ở tư thế chuẩn cầm sản phẩm ngang ngực nhìn thẳng ống kính để nối mượt không giật hình sang phân cảnh kế tiếp].

VOICE ([voice_prompt_en]) — Speak continuously in one smooth, natural Northern Vietnamese consultative flow as part of an ongoing monologue. Start speaking immediately at 0.0s with zero throat-clearing or intro delay, maintain a calm steady pace across all 3 timed segments, and read each word strictly once with zero repetition and zero looping:
[0.0-X.Xs] "[Thoại đoạn 1]"
[X.X-Y.Ys] "[Thoại đoạn 2]"
[Y.Y-10.0s] "[Thoại đoạn 3]"

No background music, no on-screen text, no watermark.
Negative: plastic skin, altered face, warped fingers, changed product label, oversized bottle, repeating words, stuttering, looping dialogue, second voice pass, long pauses, background music.
```
