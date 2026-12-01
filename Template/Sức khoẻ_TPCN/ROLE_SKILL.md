# 🩺 ROLE SKILL & BỘ HOOK NẶNG VIDEO SỨC KHOẺ / TPCN V2.7 (TEMPLATE #007)

## 1. Nhân Vật NV8 (Voice Mẫu 003), Khóa Frame Đầu I2V & Luật Chống Vi Phạm TikTok

- **Nhân vật mặc định**: **`nv8` — Nam Trung Niên Tư Vấn Sức Khoẻ** kết hợp giọng **`v03_nv8_tu_nhien_mau003`** (Giọng nam trung niên miền Bắc tự nhiên Mẫu 003, ấm rõ chữ, nhịp nói chuẩn 44–49 âm tiết/10s đọc đủ 100% câu chữ + `speech_tempo = 1.0`).
- **Khóa Frame Đầu (`use_first_frame_i2v: true`)**: Mọi cảnh video đều lấy ảnh 2K nhân vật cầm sản phẩm làm Frame đầu tiên (`abra_i2v_10s`), giữ cố định tuyệt đối bối cảnh, áo và sản phẩm.
- **Tuyệt đối tuân thủ chính sách TikTok Shop**:
  - **CẤM 100%** trang phục bác sĩ, áo blouse trắng dược sĩ, áo phẫu thuật scrubs, ống nghe, bảng tên y tế, quầy thuốc tây bệnh viện/phòng khám.
  - Chỉ sử dụng trang phục đời thường lịch sự: áo sơ mi cộc tay xanh nhạt, sơ mi đũi cổ tàu, áo polo trung niên gọn gàng tại bàn trà gỗ, kệ hũ thủy tinh thảo mộc hoặc phòng khách ấm cúng.
  - **CẤM TUYỆT ĐỐI** nói *"toàn đánh giá 5 sao / năm sao / 5*"* trong lời thoại — bắt buộc thay bằng *"khách hàng phản hồi tích cực khen nức nở"*.
  - **CẤM TUYỆT ĐỐI** đọc đúng số tiền lẻ cụ thể (*68k, 78k, 148k...*) — bắt buộc chỉ nói khoảng ước lượng (*"chưa tới một trăm nghìn"*, *"hơn một trăm nghìn tí thôi"*, *"chưa tới hai trăm nghìn"*).

## 2. Cấu Trúc 4 Tầng Đời Thường & Bộ 6 Khung Hook Nặng (`video mẫu/hook mới`)

1. **Cảnh 1 (0–10s)**: Tung **Hook Nặng** tốc độ nhanh, dứt khoát (*Thách đố cược thẳng mặt "bao nhiêu cái cũng được luôn" / "không bay bay mới là chuyện lạ đấy" / Rep CMT gạch đỏ xây nhà hỏi sao không bán hộp to / Rep CMT vợ không cho hôn kiểu lốc xoáy / Rep CMT thách thưởng 1 tỷ*).
2. **Cảnh 2 (10–20s)**: Trò chuyện dân dã sát nỗi khổ sinh hoạt (*ôm bụng chạy nhà vệ sinh, đánh rắm bùm bụp, đêm bé khò khè sụt sịt há mồm thở, ăn đồ lạnh ê buốt răng...*) & chỉ cách dùng giản dị dễ hiểu.
3. **Cảnh 3 (20–30s)**: Kể thành phần thảo dược tự nhiên theo văn nói mộc mạc (*"thành phần toàn thảo dược lành tính thôi, như là... trong này, đấy có cả... nữa"*) + liều dùng ngắn gọn.
4. **Cảnh 4 (30–40s)**: Nhắc *khách hàng phản hồi tích cực khen nức nở trong giỏ hàng* + trợ giá mở bán *chả đáng bao nhiêu, hết sale giá lại thay đổi* + chỉ giỏ hàng góc trái.

## 3. Đồ Họa Hậu Kỳ Chuẩn Gọn Sạch (`60 FPS`)

- **Ảnh phụ sản phẩm ở góc trên (`top_left_compact`, `310px` tại `28:34`)**: Chỉ hiển thị gọn trên góc trái phía trên từ Cảnh 2 trở đi — **tuyệt đối không đặt ảnh lớn giữa màn hình che khuất người và sản phẩm trên tay nhân vật**.
- **Sticker Bình Luận Postfully (`tiktok_comment_card.py`)**: Bong bóng trắng `#FFFFFF` khử răng cưa `4x`, đuôi thoại vát 45° sát mép trái ở đầu Cảnh 1 cho các kịch bản Rep CMT.
- **Dòng khuyến cáo Random 2 dòng (Chữ trắng `#FFFFFF` viền đen sắc nét, không hộp nền đen)**: Tự động xoay vòng ngẫu nhiên các câu miễn trừ trách nhiệm chuẩn ngành TPCN ở sát đáy khung hình.
