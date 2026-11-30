# CẤU TRÚC KỊCH BẢN & PROMPT CHUẨN — TEMPLATE #007 SỨC KHOẺ & TPCN

Xem tài liệu đầy đủ tại `ROLE_SKILL.md`.

## Tóm tắt nhanh các tham số tuỳ biến trong `template_config.json`
- `"enable_comment_hook"`: `true` (Giả vờ đọc Comment khách hàng + hiện Card Rep CMT TikTok ở Cảnh 1) hoặc `false` (Vào thẳng Hook nỗi đau triệu chứng, không hiện Card CMT).
- `"comment_card_style"`: `"tiktok_reply_white"` (Chuẩn `tokcomment.com`: Avatar tròn + `"Trả lời bình luận của ..."` + Đuôi thoại trắng), `"tiktok_dark_glass"`, hoặc `"tiktok_white_clean"`.
- `"skip_thumbnail"`: `true` (Không tạo và không chèn Thumbnail 0.1s đầu video).
- `"postprocess_speech_continuity"`: `true` (Tự động chạy Whisper + RMS 10ms cắt khoảng lặng & lọc từ lặp ở bước ghép FFmpeg `build_final.py`).
- `"overlay_layout"`: `"top_left_compact"` (Hiển thị Slide ảnh sản phẩm & bảng thành phần kích thước gọn `320x320` ở góc trên cùng bên trái `28:28` từ Cảnh 2 đến Cảnh 4 như các template khác, tuyệt đối không che mặt nhân vật).
