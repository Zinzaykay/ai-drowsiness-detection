# Thư mục Logs (`logs/`)

Thư mục này dùng để lưu log dữ liệu realtime theo từng phiên chạy camera nhằm phục vụ phân tích hành vi mô hình Random Forest, kiểm thử các kịch bản và hiệu chỉnh ngưỡng State Machine (`ALERT -> WARNING -> DROWSY`).

## 1. Vị trí lưu file log

Mỗi lần người dùng bấm **BẬT CAMERA**, hệ thống tự động tạo một file CSV mới trong:

```text
logs/sessions/session_YYYYMMDD_HHMMSS.csv
```

Ví dụ: `logs/sessions/session_20261203_140530.csv`

- Mỗi phiên chạy camera tạo một file riêng, **không ghi đè** dữ liệu của các phiên trước.
- Khi bấm **TẮT CAMERA** hoặc đóng ứng dụng, hệ thống tự động flush toàn bộ hàng đợi và đóng file CSV an toàn.
- Thư mục `logs/` (ngoại trừ file `README.md` này) đã được thêm vào `.gitignore` để tránh đưa dữ liệu test cá nhân lên Git.

## 2. Cấu trúc các cột trong file CSV

Mỗi dòng dữ liệu tương ứng với một lần model Random Forest đưa ra dự đoán (khi buffer đủ 30 frame hợp lệ) hoặc một sự kiện chuyển trạng thái / mất khuôn mặt / thiếu dữ liệu:

| Cột | Kiểu dữ liệu | Ý nghĩa |
|---|---|---|
| `timestamp` | `YYYY-MM-DD HH:MM:SS.mmm` | Thời gian thực tại thời điểm ghi nhận |
| `elapsed_seconds` | `float` | Số giây đã trôi qua tính từ lúc bắt đầu phiên camera |
| `drowsy_score` | `float` / rỗng | Drowsiness Score thô trong `[0.0, 1.0]` từ `predict_proba` lớp `DROWSY` của Random Forest (chưa hiệu chuẩn); rỗng khi model chưa dự đoán |
| `predicted_label` | `ALERT` / `DROWSY` / rỗng | Nhãn nhị phân do `DrowsinessPredictor` trả về theo ngưỡng mặc định của model |
| `ear` | `float` / rỗng | Eye Aspect Ratio tại frame hiện tại |
| `mar` | `float` / rỗng | Mouth Aspect Ratio tại frame hiện tại |
| `pitch` | `float` / rỗng | Góc cúi/ngẩng đầu (độ) |
| `yaw` | `float` / rỗng | Góc quay đầu trái/phải (độ) |
| `roll` | `float` / rỗng | Góc nghiêng đầu (độ, góc gốc từ extractor trước khi chuẩn hóa mod 360 trong buffer AI) |
| `current_state` | `ALERT` / `WARNING` / `DROWSY` | Trạng thái hiện tại của State Machine 3 cấp độ |
| `event_label` | `str` | Nhãn tình huống kiểm thử người dùng chọn trên GUI (`UNKNOWN`, `NORMAL`, `BLINK`, `EYE_CLOSED`, `YAWN`, `HEAD_NOD`) |
| `face_detected` | `True` / `False` | Trạng thái có phát hiện được khuôn mặt hay không |

## 3. Cách sử dụng log để kiểm thử & tinh chỉnh ngưỡng

1. Mở ứng dụng (`python main.py`).
2. Trước hoặc trong khi kiểm thử một tình huống (ví dụ: nhắm mắt kéo dài, ngáp, chớp mắt bình thường, gật đầu), chọn nhãn tương ứng ở mục **Nhãn test (CSV)** trên giao diện (mặc định là `UNKNOWN`).
   - Lưu ý: Nhãn này chỉ ghi vào cột `event_label` trong CSV để phân tích sau, **không can thiệp** vào kết quả dự đoán hay cảnh báo của model.
3. Thực hiện kịch bản kiểm thử rồi bấm **TẮT CAMERA**.
4. Mở file mới nhất trong `logs/sessions/` bằng Excel hoặc Python (`pandas.read_csv(...)`) để kiểm tra:
   - Phân bố `drowsy_score` theo từng `event_label` (`NORMAL`, `BLINK`, `EYE_CLOSED`, `YAWN`, `HEAD_NOD`).
   - Các thời điểm `current_state` chuyển đổi giữa `ALERT`, `WARNING`, `DROWSY`.
   - Từ đó điều chỉnh các ngưỡng tạm thời trong `STATE_MACHINE_CONFIG` tại `app/app_config.py`.
