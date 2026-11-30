# HƯỚNG DẪN RENDER & HẬU KỲ — TEMPLATE #007 SỨC KHOẺ & TPCN

1. **Khởi tạo dự án & Sinh kịch bản + Card Rep CMT TikTok**:
   ```powershell
   python flow_final_pipeline/scripts/product_crawler_bridge.py 1738158146037843775 --template 007
   ```
2. **Render Ảnh Ref 2K + 4 Phân cảnh 10s trên Google Flow**:
   ```powershell
   python flow_final_pipeline/scripts/run_all_7_videos_mt.py 1738158146037843775
   ```
3. **Hậu kỳ tự động trong `build_final.py`**:
   - Phân tích lại giọng nói từng cảnh bằng `speech_continuity_postproc.py` (Whisper `word_timestamps` + RMS 10ms), cắt bỏ khoảng lặng đầu/cuối/giữa câu và cắt từ lặp.
   - Đóng bộ Card Rep Comment TikTok (`tiktok_comment_card.py`) khớp đúng thời lượng đọc câu hỏi ở Cảnh 1.
   - Đóng khung ảnh chi tiết Bảng thành phần ở Cảnh 2–3 + Phụ đề Karaoke + Dòng khuyến cáo TPCN chuẩn Policy ở 1080p 60FPS.
