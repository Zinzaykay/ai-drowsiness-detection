# Tích hợp hiển thị 5 đặc trưng & Luồng xử lý AI trong Module `app/`

## 1. Thông tin task
- **Người thực hiện:** Hoàng Tuấn Dũng
- **Branch:** `feature/camera-gui`
- **Phạm vi:** Module `app/` (`app/components/metrics_panel.py`, `app/gui.py`, `app/controller.py`, `app/app_config.py`) và unit test (`test/test_metrics_display.py`, `test/test_controller_ai.py`).

---

## 2. Mục tiêu task
1. **Hoàn thiện hiển thị 5 đặc trưng (`EAR`, `MAR`, `Pitch`, `Yaw`, `Roll`):**
   - Bổ sung hiển thị `Pitch`, `Yaw`, `Roll` dạng số có dấu (đơn vị độ `°`) bên cạnh `EAR` và `MAR` (giữ progress bar) trên `MetricsPanel`.
   - Hiển thị `N/A` khi chưa có dữ liệu hoặc thiếu trường, và reset toàn bộ 5 chỉ số về `N/A` khi không phát hiện khuôn mặt.
   - Giữ tương thích ngược với các lời gọi `update_metrics()` cũ và chế độ Demo Test trên GUI.
2. **Chuẩn bị luồng xử lý AI trong `AppController`:**
   - Nạp an toàn `DrowsinessPredictor` từ `ai/model/drowsiness_rf.joblib` (App không crash nếu thiếu model).
   - Xây dựng rolling buffer (`collections.deque`) theo `predictor.window_size` (30 frame) với đúng thứ tự `REAL_FEATURE_COLUMNS` (`["ear", "mar", "pitch", "yaw", "roll"]`) và đồng bộ preprocessing `roll % 360.0`.
   - Kết nối `predictor.predict()` (label `0` → `ALERT`, `1` → `DROWSY`) với `AlertManager.handle_status()` và hiển thị xác suất `DROWSY` lên GUI.

---

## 3. Các file đã tạo hoặc sửa

| File | Trạng thái | Nội dung chính |
| :--- | :--- | :--- |
| `app/components/metrics_panel.py` | Chỉnh sửa | Thêm hàng 3 cột hiển thị `Pitch`, `Yaw`, `Roll` dạng số có dấu; đổi mặc định sang `N/A`; mở rộng `update_metrics()` và thêm `reset()`. |
| `app/gui.py` | Chỉnh sửa | Mở rộng `DrowsinessGUI.update_metrics()` truyền đủ 5 chỉ số và màu sắc xuống `MetricsPanel`, giữ tương thích tham số cũ. |
| `app/app_config.py` | Chỉnh sửa | Bổ sung `RF_MODEL_PATH = BASE_DIR / "ai" / "model" / "drowsiness_rf.joblib"`. |
| `app/controller.py` | Chỉnh sửa | Nạp `DrowsinessPredictor` an toàn; thêm rolling buffer 30 frame, kiểm tra dữ liệu hợp lệ, chuẩn hóa `roll % 360.0`, dự đoán và gọi `AlertManager.handle_status()`. |
| `test/test_metrics_display.py` | Tạo mới | 8 unit test kiểm tra `MetricsPanel`, `DrowsinessGUI` và `AppController` với đủ/thiếu/mất khuôn mặt và Demo Mode. |
| `test/test_controller_ai.py` | Tạo mới | 10 unit test kiểm tra rolling buffer, NaN/Inf, reset buffer, `Predictor`, `AlertManager` và xử lý lỗi thiếu model. |

---

## 4. Chức năng
- **Hiển thị 5 đặc trưng thời gian thực:**
  - `EAR`, `MAR`: hiển thị số thập phân 2 chữ số kèm thanh progress bar và màu theo ngưỡng (`EAR_THRESHOLD`, `MAR_THRESHOLD`).
  - `Pitch`, `Yaw`, `Roll`: hiển thị góc có dấu (`+`/`-`, độ `°`) và màu theo ngưỡng (`HEAD_PITCH_THRESHOLD`, `HEAD_YAW_THRESHOLD`).
  - Tự động hiển thị `N/A` cho từng chỉ số chưa có dữ liệu hoặc khi `has_face=False`.
- **Dự đoán buồn ngủ theo cửa sổ trượt (30 frame):**
  - Tự động thu thập frame hợp lệ, chạy `DrowsinessPredictor` khi đủ 30 frame liên tiếp.
  - Hiển thị trạng thái `ALERT` / `DROWSY` kèm xác suất `DROWSY` (%) lên GUI và kích hoạt/dừng âm thanh qua `AlertManager`.

---

## 5. Nguyên lý hoạt động
1. **Khởi tạo:** Khi tạo `AppController`, `_init_predictor()` nạp `DrowsinessPredictor(app_config.RF_MODEL_PATH)` và khởi tạo `self._feature_buffer = deque(maxlen=predictor.window_size)`. Nếu model lỗi/không tồn tại, `self.predictor = None` và App vẫn hoạt động bình thường ở chế độ chỉ hiển thị chỉ số.
2. **Xử lý từng frame (`process_frame`):**
   - Nếu `has_face=False`: xóa `self._feature_buffer`, reset 5 chỉ số trên GUI về `N/A` và báo `"Không phát hiện khuôn mặt"`.
   - Nếu `has_face=True`: cập nhật 5 chỉ số lên GUI (giá trị thiếu hiển thị `N/A`). Đồng thời `_extract_valid_features()` kiểm tra đủ 5 trường theo thứ tự `REAL_FEATURE_COLUMNS`, loại bỏ `None`/`bool`/`NaN`/`Inf` và chuẩn hóa `roll = roll % 360.0` (khớp với `ai/dataset.py`).
   - Nếu frame thiếu trường hoặc có `NaN`/`Inf`: xóa buffer để tránh ghép các đoạn dữ liệu gián đoạn.
   - Khi buffer đủ 30 frame: `_predict_and_handle()` gọi `self.predictor.predict(list(self._feature_buffer))` trong khối `try...except`:
     - `label == 0` → `ALERT`; `label == 1` → `DROWSY`.
     - Cập nhật GUI (kèm xác suất `DROWSY`), ghi log có cooldown, và gọi `self.alert_manager.handle_status(status)`.
3. **Dừng camera (`stop_camera`):** Xóa `self._feature_buffer` để không dùng lại dữ liệu của phiên trước.

---

## 6. Cách sử dụng
- **Chạy ứng dụng:**
  ```bash
  python main.py
  ```
- **Chạy kiểm thử (không cần webcam):**
  ```bash
  python test/test_metrics_display.py
  python test/test_controller_ai.py
  ```

---

## 7. Kiến thức áp dụng
- **Kiến trúc MVC:** Tách biệt hiển thị (`MetricsPanel`, `DrowsinessGUI`) và điều phối/ngưỡng/AI (`AppController`).
- **Cửa sổ trượt (Sliding Window) với `collections.deque`:** Lưu trữ cố định 30 frame liên tiếp với độ phức tạp $O(1)$ khi thêm/loại bỏ phần tử cũ, đảm bảo tính liên tục thời gian của chuỗi đặc trưng.
- **Đồng bộ tiền xử lý (Preprocessing Consistency):** Chuẩn hóa góc `roll % 360.0` ở thời điểm inference để khớp hoàn toàn với pipeline huấn luyện trong `ai/dataset.py`.
- **Xử lý lỗi an toàn (Graceful Degradation):** Cô lập lỗi nạp model hoặc lỗi dự đoán để không làm gián đoạn vòng lặp polling GUI và luồng camera.
