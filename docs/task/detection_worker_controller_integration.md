# Tích hợp Detection → CameraWorker → AppController (5 Đặc Trưng & Vòng Đời Camera)

## 1. Thông tin task
- **Tên task:** Hoàn thiện tích hợp Detection → CameraWorker (5 đặc trưng) và kết nối CameraWorker với AppController
- **Người thực hiện:** Hoàng Tuấn Dũng
- **Branch:** `feature/camera-gui`
- **Phạm vi:** `detection/feature_extractor/head_pose_extractor.py`, `app/workers/camera_worker.py`, `app/controller.py`, và unit test (`test/test_camera_worker.py`, `test/test_camera_worker_controller.py`).

---

## 2. Mục tiêu task
1. **Hoàn thiện trích xuất đủ 5 đặc trưng trong `CameraWorker` (TASK 1):**
   - Bổ sung gọi `get_mar()` và `get_yaw_pitch_roll(frame)` bên cạnh `get_ear()` trong `CameraWorker._process_frame()`.
   - Thống nhất dictionary kết quả trả về cho `AppController` gồm đủ `ear`, `mar`, `pitch`, `yaw`, `roll` (unpack đúng thứ tự `(pitch, yaw, roll)` từ `Head_Pose_Extractor`).
   - Khi không có khuôn mặt (`has_face=False`): trả `None` cho cả 5 đặc trưng.
   - Xử lý an toàn giá trị `NaN`/`Inf` và lỗi `cv.solvePnP()` (`cv.error`), không làm crash background thread.
2. **Hoàn thiện kết nối `CameraWorker` ↔ `AppController` & Camera Lifecycle (TASK 2):**
   - Đảm bảo pipeline khép kín: `Camera → CameraWorker (5 Features) → Queue → AppController (Validation & Rolling Buffer 30 frames) → DrowsinessPredictor → AlertManager / GUI`.
   - Ngăn chặn tạo trùng `CameraWorker` khi bấm Start nhiều lần hoặc Start/Stop liên tiếp.
   - Xử lý an toàn camera không mở được, camera bị disconnect giữa chừng (tránh vòng lặp 100% CPU), và đóng ứng dụng khi camera đang chạy.
   - Đảm bảo GUI không bị block và không xử lý trùng một frame nhiều lần.

---

## 3. Các file đã tạo hoặc sửa

| File | Trạng thái | Nội dung chính |
| :--- | :---: | :--- |
| `detection/feature_extractor/head_pose_extractor.py` | Chỉnh sửa | Kiểm tra `frame_width`, `frame_height`, tọa độ `NaN`/`Inf` trước khi gọi `cv.solvePnP()` và bắt `cv.error` để trả về `(np.nan, np.nan, np.nan)` an toàn. |
| `app/workers/camera_worker.py` | Chỉnh sửa | Thêm `_sanitize_feature()` và `_build_result()`; gọi đủ `get_ear()`, `get_mar()`, `get_yaw_pitch_roll(frame)` với `try/except` độc lập; thêm cơ chế phát hiện disconnect qua `MAX_CONSECUTIVE_READ_FAILURES = 30`. |
| `app/controller.py` | Chỉnh sửa | Chống tạo worker trùng lặp trong `start_camera()`; reset `_feature_buffer` khi khởi động lại hoặc khi worker dừng đột ngột; đảm bảo hủy polling sạch sẽ trong `on_closing()`. |
| `test/test_camera_worker.py` | Tạo mới | 7 unit test mock `Camera` và `landmarks` kiểm tra trích xuất 5 đặc trưng, `NaN`/`Inf`, lỗi `solvePnP`, và tích hợp đưa vào rolling buffer 30 frame. |
| `test/test_camera_worker_controller.py` | Tạo mới | 8 unit test kiểm tra giao tiếp qua `queue.Queue`, không xử lý trùng frame, buffer reset, start/stop/restart không trùng worker, camera lỗi/disconnect, `on_closing()`, và GUI không bị block. |

---

## 4. Chức năng
- **Trích xuất & truyền đủ 5 đặc trưng thời gian thực:** Mỗi frame có khuôn mặt đều trả về đồng thời `EAR`, `MAR`, `Pitch`, `Yaw`, `Roll` dạng `float` hữu hạn (hoặc `None` nếu lỗi/không hợp lệ).
- **Kích hoạt AI Predictor tự động:** `AppController` thu thập đủ 30 frame hợp lệ liên tiếp vào rolling buffer (`deque(maxlen=30)`) rồi gọi `DrowsinessPredictor.predict()` để phân loại `ALERT` / `DROWSY`.
- **Cô lập lỗi theo từng đặc trưng & phục hồi khi mất kết nối:**
  - Nếu `solvePnP` lỗi ở 1 frame, chỉ `pitch`, `yaw`, `roll` về `None` (giữ nguyên `ear`, `mar` hiển thị trên GUI) và rolling buffer được reset an toàn.
  - Nếu webcam bị ngắt kết nối (`read_frame()` trả `None` 30 lần liên tiếp), `CameraWorker` gửi thông báo lỗi qua queue để `AppController` dừng camera và giải phóng tài nguyên.

---

## 5. Nguyên lý hoạt động
1. **Background Thread (`CameraWorker`):**
   - `start()` khởi chạy daemon thread chạy `_worker_loop()` (kiểm tra `is_running()` để tránh tạo thread thứ hai).
   - Mỗi vòng lặp gọi `_process_frame()`: đọc frame, chạy MediaPipe `detect_for_video` với timestamp tăng đơn điệu (`+33ms`), gọi lần lượt `get_ear()`, `get_mar()`, `get_yaw_pitch_roll(frame)` và chuẩn hóa bằng `_sanitize_feature()`.
   - Kết quả được đẩy vào `queue.Queue(maxsize=2)` qua `_enqueue_result()` (nếu queue đầy sẽ loại bỏ frame cũ nhất).
   - Nếu `read_frame()` trả về `None` liên tiếp vượt `MAX_CONSECUTIVE_READ_FAILURES = 30`, worker gửi dict `error` vào queue và thoát vòng lặp để `_cleanup()` giải phóng `cv.VideoCapture` và `landmarker`.
2. **Main Thread (`AppController`):**
   - `start_camera()` kiểm tra `is_camera_running` và `_camera_worker.is_running()` để tránh tạo worker trùng, tạo queue mới, reset `_feature_buffer`, khởi chạy worker và bắt đầu chu kỳ polling `_poll_camera_queue()` mỗi `30ms` bằng `gui.after()`.
   - `_poll_camera_queue()` rút cạn queue bằng `get_nowait()`, chỉ giữ `latest_result` (mỗi frame chỉ được xử lý tối đa 1 lần), rồi gọi `process_frame(latest_result)`.
   - `process_frame()` validate 5 đặc trưng theo `REAL_FEATURE_COLUMNS`, chuẩn hóa `roll % 360.0`; khi đủ 30 frame hợp lệ mới gọi `predictor.predict()`, ngược lại reset buffer nếu mất mặt hoặc gặp giá trị không hợp lệ.

---

## 6. Cách sử dụng
- **Chạy unit test (không cần webcam thật):**
  ```powershell
  python test/test_camera_worker.py
  python test/test_camera_worker_controller.py
  python test/test_controller_ai.py
  python test/test_metrics_display.py
  ```
- **Chạy ứng dụng với webcam thật:**
  ```powershell
  python main.py
  ```
  Nhấn nút bật Camera trên giao diện; giữ khuôn mặt trong khung hình đủ 30 frame để hệ thống chuyển từ thu thập dữ liệu sang dự đoán `ALERT` / `DROWSY`.

---

## 7. Kiến thức áp dụng
- **Producer–Consumer Pattern với Bounded Queue (`queue.Queue(maxsize=2)`):** Tách biệt luồng xử lý I/O + AI/CV nặng trên background thread khỏi Main Thread của Tkinter, đồng thời drop frame cũ khi quá tải để giữ độ trễ thấp.
- **Event-Loop Polling (`gui.after`) & Thread Safety:** Tuân thủ nguyên tắc Tkinter chỉ cho phép cập nhật widget từ Main Thread.
- **Sliding Window Validation (`collections.deque(maxlen=30)`):** Đảm bảo đầu vào cho mô hình Random Forest luôn là chuỗi 30 frame liên tiếp sạch dữ liệu (`finite`, không `NaN`/`Inf`, đúng thứ tự `REAL_FEATURE_COLUMNS`).
- **Graceful Degradation & Resource Lifecycle (`threading.Event`, `try/finally`):** Đảm bảo đóng camera, hủy callback `after_cancel()`, và thu hồi tài nguyên MediaPipe an toàn khi tắt camera, mất kết nối hoặc đóng cửa sổ.
