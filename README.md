# AI Driver Drowsiness Detection System (`ai-drowsiness-detection-1`)

Hệ thống giám sát và cảnh báo buồn ngủ tài xế theo thời gian thực qua webcam, phục vụ bài tập lớn môn Trí tuệ nhân tạo.

---

## A. Giới thiệu

### 1. Mục đích hệ thống

Ứng dụng theo dõi khuôn mặt tài xế qua webcam theo thời gian thực để phát hiện sớm các dấu hiệu mệt mỏi, mất tập trung hoặc ngủ gật (nhắm mắt kéo dài, ngáp nhiều, gật đầu), từ đó đưa ra cảnh báo trực quan trên giao diện và phát âm thanh nhắc nhở kịp thời.

### 2. Các chức năng chính

- **Nhận diện khuôn mặt & mốc đặc trưng:** Sử dụng MediaPipe `FaceLandmarker` để phát hiện khuôn mặt và vẽ các điểm mốc lên khung hình camera.
- **Trích xuất chỉ số thời gian thực:** Tính toán **EAR** (Eye Aspect Ratio), **MAR** (Mouth Aspect Ratio) và các góc tư thế đầu (**Pitch**, **Yaw**, **Roll**).
- **Dự đoán buồn ngủ bằng AI:** Mô hình **Random Forest** (`ai/model/drowsiness_rf.joblib`) dự đoán `Drowsiness Score` trên cửa sổ trượt gồm **30 frame** khuôn mặt hợp lệ liên tiếp.
- **Máy trạng thái 3 cấp độ (`ALERT` → `WARNING` → `DROWSY`):** Kết hợp điểm số AI với thời gian duy trì thực tế (`time.monotonic()`), ngưỡng hồi phục (hysteresis), bộ đếm ngáp (`YawnDetector`) và chỉ số `PERCLOS` để hạn chế báo động giả.
- **Cảnh báo âm thanh đa cấp độ:** Tự động phát âm thanh tương ứng khi chuyển lên `WARNING` hoặc `DROWSY` thông qua `pygame.mixer`.
- **Giao diện Desktop (GUI) & Ghi log phiên làm việc:** Hiển thị video trực tiếp, bảng trạng thái, chỉ số AI, lịch sử cảnh báo, chế độ Dark/Light Mode và tự động lưu log từng phiên chạy camera ra file CSV.

### 3. Công nghệ và thư viện sử dụng

- **Ngôn ngữ:** Python
- **Giao diện (GUI):** `customtkinter`, `tkinter` (tích hợp sẵn trong Python), `Pillow` (`PIL`)
- **Thị giác máy tính & Xử lý ảnh:** `opencv-python` (`cv2`), `mediapipe`, `numpy`
- **Machine Learning:** `scikit-learn` (`RandomForestClassifier`), `joblib`
- **Âm thanh:** `pygame` (`pygame.mixer`)
- **Phụ trợ huấn luyện, đánh giá & kiểm thử (`ai/`, `test/`):** `pandas`, `matplotlib`, `tqdm`, `pytest`

### 4. Cấu trúc thư mục quan trọng

```text
ai-drowsiness-detection-1/
├── main.py                      # Entry point khởi chạy ứng dụng GUI
├── app/                         # Tầng giao diện và điều phối (MVC)
│   ├── app_config.py            # Cấu hình đường dẫn, camera, ngưỡng AI & State Machine, giao diện
│   ├── controller.py            # Điều phối trung tâm (GUI, CameraWorker, AI, StateMachine, Alert, CSV)
│   ├── gui.py                   # Cửa sổ chính CustomTkinter
│   ├── state_machine.py         # Máy trạng thái 3 cấp độ (ALERT / WARNING / DROWSY)
│   ├── yawn_detector.py         # Bộ đếm sự kiện ngáp theo thời gian thực
│   ├── components/              # CameraView, StatusPanel, MetricsPanel, HistoryPanel
│   └── workers/camera_worker.py # Luồng nền đọc camera và trích xuất đặc trưng
├── detection/                   # Xử lý camera, MediaPipe FaceLandmarker và trích xuất EAR/MAR/HeadPose
├── ai/                          # Pipeline huấn luyện, đánh giá và suy luận mô hình
│   ├── features.py              # Trích xuất 9 đặc trưng cửa sổ 30 frame
│   ├── predict.py               # Lớp DrowsinessPredictor nạp model .joblib
│   └── model/drowsiness_rf.joblib
├── alert/                       # AlertManager & SoundPlayer phát âm thanh cảnh báo
├── assets/sound/                # File âm thanh cảnh báo (.mp3)
├── data/
│   └── face_landmarker.task     # Model MediaPipe FaceLandmarker
├── utils/logger.py              # Ghi log CSV theo từng phiên camera
├── logs/sessions/               # Thư mục lưu file log CSV (session_YYYYMMDD_HHMMSS.csv)
└── docs/                        # Tài liệu kỹ thuật, đánh giá mô hình và bàn giao
```

---

## B. Yêu cầu hệ thống

- **Hệ điều hành:** Windows 10 / Windows 11 (khuyến nghị, đồng bộ với cấu hình giao diện và hướng dẫn PowerShell).
- **Phiên bản Python tương thích:** **Python 3.11** (xác minh từ bytecode `cpython-311` trong dự án; khuyến nghị dùng Python 3.11 để tương thích ổn định với `mediapipe`, `scikit-learn`, `pygame` và `customtkinter`).
- **Thư viện Python:**
  > **Lưu ý:** Dự án hiện **chưa có file `requirements.txt`** trong thư mục gốc, vì vậy cần cài đặt trực tiếp các gói bằng lệnh `pip install` ở mục **C**.
- **Tài nguyên bắt buộc (đã có sẵn trong repository):**
  - `data/face_landmarker.task`
  - `ai/model/drowsiness_rf.joblib`
  - `assets/sound/Alarm Sound Effect.mp3`
  - `assets/sound/Nhạc báo thức dậy đi ông cháu ơi.mp3`
- **Phần cứng:**
  - Webcam tích hợp hoặc camera USB ngoài (mặc định `CAMERA_INDEX = 0` trong `app/app_config.py`).
  - Loa hoặc tai nghe để nghe âm thanh cảnh báo.

---

## C. Hướng dẫn cài đặt (Windows PowerShell)

### Bước 1: Tải mã nguồn và mở thư mục dự án

Clone repository hoặc giải nén file `.zip`, sau đó mở **Windows PowerShell** tại thư mục gốc của project:

```powershell
cd path\to\ai-drowsiness-detection-1
```

### Bước 2: Tạo môi trường ảo (Virtual Environment)

```powershell
python -m venv .venv
```

_(Nếu máy cài nhiều phiên bản Python, dùng `py -3.11 -m venv .venv` để tạo đúng môi trường Python 3.11)._

### Bước 3: Kích hoạt môi trường ảo trên Windows PowerShell

```powershell
.\.venv\Scripts\Activate.ps1
```

Nếu PowerShell báo lỗi chặn chạy script (`running scripts is disabled on this system`), chạy lệnh sau rồi kích hoạt lại:

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
.\.venv\Scripts\Activate.ps1
```

### Bước 4: Cài đặt các thư viện cần thiết

Cập nhật `pip` và cài đặt các thư viện chạy ứng dụng chính:

```powershell
python -m pip install --upgrade pip
pip install customtkinter pillow opencv-python mediapipe numpy scikit-learn joblib pygame pandas
```

Nếu PowerShell báo lỗi (`An Application Control policy has blocked`):

- Mở Window Security -> App & Browser Control -> Smart App Control -> Off

_(Tùy chọn)_ Nếu muốn chạy thêm các script huấn luyện/đánh giá trong `ai/` hoặc bộ kiểm thử trong `test/`, cài thêm:

```powershell
pip install pandas matplotlib tqdm pytest
```

### Bước 5: Kiểm tra sự tồn tại của model và tài nguyên

Chạy lệnh sau trong PowerShell để chắc chắn các file bắt buộc đều tồn tại (tất cả phải trả về `True`):

```powershell
Test-Path data\face_landmarker.task
Test-Path ai\model\drowsiness_rf.joblib
Test-Path "assets\sound\Alarm Sound Effect.mp3"
Test-Path "assets\sound\Nhạc báo thức dậy đi ông cháu ơi.mp3"
```

### Bước 6: Xử lý một số lỗi cài đặt phổ biến

- **Lỗi `No module named ...` khi chạy app:** Kiểm tra xem dòng lệnh PowerShell đã có tiền tố `(.venv)` hay chưa. Nếu chưa, chạy lại `.\.venv\Scripts\Activate.ps1`.
- **Lỗi cài đặt `mediapipe` hoặc `pygame`:** Đảm bảo đang sử dụng Python 3.11 (64-bit) thay vì các phiên bản quá mới chưa có wheel tương thích.
- **Cảnh báo lệch phiên bản `scikit-learn`:** Khi nạp `drowsiness_rf.joblib`, nếu phiên bản `scikit-learn` khác với lúc train, `DrowsinessPredictor` sẽ hiện cảnh báo `Model lưu bằng sklearn ..., đang chạy ...`. Ứng dụng vẫn hoạt động bình thường, nhưng để sát nhất với kết quả đánh giá, có thể cài lại đúng phiên bản hoặc huấn luyện lại model bằng `python -m ai.train`.

---

## D. Hướng dẫn khởi chạy

### 1. Lệnh chạy ứng dụng

Từ thư mục gốc `ai-drowsiness-detection-1` (khi đã kích hoạt `.venv`), chạy:

```powershell
python main.py
```

### 2. Các bước khởi động camera

1. Khi cửa sổ **AI Driver Drowsiness Detection System** hiện lên, bấm nút **`▶ BẬT CAMERA`** ở phía dưới khung hình bên trái.
2. Quan sát góc trên bên phải khung camera chuyển từ `● ĐANG TẮT` sang `● ĐANG HOẠT ĐỘNG`.
3. Nút bấm sẽ đổi thành **`⏹ TẮT CAMERA`**.

### 3. Cách kiểm tra ứng dụng đã hoạt động bình thường

- **Khung hình camera:** Hiển thị video trực tiếp từ webcam, có các điểm chấm màu xanh lá trên khuôn mặt, dòng chữ `Face Detected` (màu xanh) và `FPS: ...`.
- **Bảng chỉ số (`MetricsPanel`):** Các giá trị `EAR (Mắt)`, `MAR (Miệng)`, `Pitch`, `Yaw`, `Roll` cập nhật số thực liên tục thay vì `N/A`.
- **Chỉ số AI (`StatusPanel`):** Trong vài giây đầu hệ thống thu thập đủ 30 frame hợp lệ (`Đang thu thập X/30 frame hợp lệ`). Sau đó, `Drowsiness Score (Random Forest)` hiển thị giá trị phần trăm và `Model RF Label` hiển thị `ALERT` hoặc `DROWSY`.
- **Ghi log CSV:** Dòng trạng thái `CSV Log` phía dưới khung camera hiển thị tên file log đang ghi (ví dụ: `session_YYYYMMDD_HHMMSS.csv`).

---

## E. Hướng dẫn sử dụng

### 1. Giới thiệu giao diện

Giao diện gồm 3 phần chính:

- **Thanh tiêu đề (Header):** Hiển thị tên hệ thống, đồng hồ thời gian thực và công tắc **`Dark Mode`** để chuyển đổi giữa giao diện Tối/Sáng.
- **Cột trái (`CameraView`):**
  - Khung hiển thị video trực tiếp từ webcam.
  - Nút **`▶ BẬT CAMERA`** / **`⏹ TẮT CAMERA`**.
  - Nhóm nút **`Demo trạng thái`** (`🟢 Alert`, `⚠️ Warn`, `🚨 Drowsy`): dùng để thử nhanh giao diện và âm thanh cảnh báo khi **camera đang tắt** (các nút này tự động bị khóa khi camera đang bật).
  - Thông số kỹ thuật (`Res: 640x480 | FPS: ...`).
  - Menu **`Nhãn test (CSV)`** (`UNKNOWN`, `NORMAL`, `BLINK`, `EYE_CLOSED`, `YAWN`, `HEAD_NOD`): chỉ dùng để gắn nhãn ngữ cảnh khi thu thập log CSV, **không can thiệp** vào kết quả dự đoán của AI.
  - Nhãn trạng thái **`CSV Log`**.
- **Cột phải (`StatusPanel`, `MetricsPanel`, `HistoryPanel`):**
  - **Trạng thái tài xế:** Badge trạng thái lớn (`TỈNH TÁO (ALERT)`, `CẢNH BÁO (WARNING)`, `NGỦ GẬT (DROWSY)`), thanh tiến trình `Drowsiness Score (Random Forest)`, nhãn dự đoán `Model RF Label` và lời khuyên an toàn.
  - **Các chỉ số thị giác máy tính:** `EAR (Mắt)`, `MAR (Miệng)` kèm thanh tiến trình và 3 góc đầu `Pitch`, `Yaw`, `Roll`.
  - **Lịch sử cảnh báo (`ALERT LOGS`):** Danh sách các sự kiện chuyển trạng thái, xác nhận ngáp và thông báo hệ thống; có nút **`🗑 Xóa`** để xóa nhanh danh sách hiển thị trên giao diện.
- **Thanh chân trang (Footer):** Hiển thị trạng thái kết nối và lỗi hệ thống (nếu có).

### 2. Bắt đầu và dừng nhận diện

- **Bắt đầu:** Nhấn **`▶ BẬT CAMERA`**. Hệ thống tự động reset bộ đệm AI, máy trạng thái, bộ đếm ngáp và tạo file log CSV mới sau khi nhận frame đầu tiên.
- **Dừng:** Nhấn **`⏹ TẮT CAMERA`** (hoặc bấm nút đóng cửa sổ `[X]`). Hệ thống sẽ dừng luồng camera, tắt âm thanh đang phát và đóng file log CSV an toàn.

- **Lưu ý:** Camera nên để ở góc hướng từ dưới lên cổ 1 góc 45 độ (nếu để ngang mặt hoặc cao hơn thì khi cúi đầu xuống camera sẽ không thể xác định được khuôn mặt)

### 3. Cách hệ thống phát hiện dấu hiệu buồn ngủ

1. Mỗi frame có khuôn mặt hợp lệ sẽ trích xuất 5 giá trị (`ear`, `mar`, `pitch`, `yaw`, `roll`) và đưa vào bộ đệm trượt `30` frame.
2. Khi đủ 30 frame, `DrowsinessPredictor` tính 9 đặc trưng cửa sổ và đưa qua mô hình Random Forest để lấy `drowsy_score` trong `[0.0, 1.0]`.
3. `DrowsinessStateMachine` chuyển đổi trạng thái theo 3 cấp độ với ngưỡng và thời gian duy trì thực tế (cấu hình trong `app/app_config.py`):
   - `ALERT` → `WARNING`: khi `score >= 0.45` duy trì liên tục `>= 1.0` giây (hoặc được hỗ trợ bởi `>= 3` lần ngáp xác nhận trong 90 giây khi `score` từ `0.30` đến dưới `0.45`).
   - `WARNING` → `DROWSY`: khi `score >= 0.70` duy trì liên tục `>= 2.0` giây (hoặc được hỗ trợ khi `PERCLOS >= 50%` và `score` từ `0.45` đến dưới `0.70`).
   - Hồi phục (`DROWSY` → `WARNING` → `ALERT`): yêu cầu `score < 0.50` trong `1.5` giây để hạ từ `DROWSY`, và `score < 0.30` trong `1.2` giây để về `ALERT`.

### 4. Cách thức cảnh báo âm thanh

- **Chuyển lên `WARNING`:** Phát `assets/sound/Alarm Sound Effect.mp3` (có thời gian chờ `cooldown = 5.0` giây giữa các lần phát và không cắt ngang nếu âm thanh đang kêu).
- **Chuyển lên `DROWSY`:** Dừng âm thanh `WARNING` (nếu đang phát) và ưu tiên phát `assets/sound/Nhạc báo thức dậy đi ông cháu ơi.mp3`.
- **Khi trạng thái giảm cấp (`DROWSY` → `WARNING` / `ALERT`):** Không phát âm thanh mới và giữ nguyên âm thanh đang phát cho tới khi hết.
- **Khi tắt camera hoặc nhấn demo `🟢 Alert`:** Dừng âm thanh ngay lập tức.

### 5. Xem và lưu kết quả / log

- **Xem trực tiếp:** Theo dõi tại khung **LỊCH SỬ CẢNH BÁO (ALERT LOGS)** trên giao diện.
- **Lưu file CSV:** Mỗi lần bấm **BẬT CAMERA**, hệ thống tự động tạo 1 file riêng tại:
  ```text
  logs/sessions/session_YYYYMMDD_HHMMSS.csv
  ```
  File ghi lại `timestamp`, `elapsed_seconds`, `drowsy_score`, `predicted_label`, `ear`, `mar`, `pitch`, `yaw`, `roll`, `current_state`, `event_label`, `face_detected`. Xem chi tiết cấu trúc cột tại [logs/README.md](logs/README.md).

---

## F. Xử lý sự cố

| Sự cố                                                                                                  | Nguyên nhân có thể                                                                                                       | Cách khắc phục                                                                                                                                                                 |
| :----------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Không mở được camera** (`Không thể mở camera. Kiểm tra kết nối thiết bị.` hoặc `Mất kết nối camera`) | Webcam đang bị ứng dụng khác (Zoom, Meet, Teams, Camera Windows...) chiếm dụng; chưa cấp quyền Camera; sai chỉ số camera | Đóng các ứng dụng khác đang dùng webcam; kiểm tra quyền Camera trong Windows Settings; nếu dùng camera USB ngoài, sửa `CAMERA_INDEX = 1` (hoặc `2`) trong `app/app_config.py`. |
| **Không nhận diện được khuôn mặt** (`No Face Detected` trên video)                                     | Ánh sáng yếu, ngược sáng, ngồi lệch khỏi khung hình hoặc đeo khẩu trang/kính râm che mắt                                 | Bật thêm đèn, ngồi chính diện trước webcam, bỏ vật che mặt. Khi mất khuôn mặt, hệ thống tự xóa bộ đệm 30 frame và tạm dừng bộ đếm chuyển trạng thái.                           |
| **Không phát được âm thanh** (`Lỗi khởi tạo pygame.mixer` hoặc `File âm thanh không tồn tại`)          | Máy tính chưa bật thiết bị âm thanh/loa, bị tắt tiếng hoặc thiếu file `.mp3`                                             | Kiểm tra loa/tai nghe và âm lượng Windows; xác nhận 2 file trong `assets/sound/` còn nguyên vẹn.                                                                               |
| **`AI Predictor chưa khả dụng: Không tìm thấy model AI`**                                              | Thiếu file `ai/model/drowsiness_rf.joblib`                                                                               | Kiểm tra lại đường dẫn `ai/model/drowsiness_rf.joblib`. Nếu bị xóa và có sẵn `data/features/train_features.csv`, có thể tạo lại bằng `python -m ai.train`.                     |
| **Lỗi liên quan `face_landmarker.task` khi bật camera**                                                | Thiếu hoặc hỏng file `data/face_landmarker.task`                                                                         | Đảm bảo file `data/face_landmarker.task` tồn tại đúng đường dẫn và tải lại từ repository nếu bị hỏng.                                                                          |
| **`Drowsiness Score` hiển thị `N/A` khi mới bật camera**                                               | Bình thường                                                                                                              | Hệ thống cần thu thập đủ **30 frame** có khuôn mặt hợp lệ trước khi mô hình Random Forest bắt đầu dự đoán.                                                                     |
| **Lỗi `ModuleNotFoundError`**                                                                          | Chưa kích hoạt `.venv` hoặc cài thiếu thư viện                                                                           | Kích hoạt `.\.venv\Scripts\Activate.ps1` và chạy lại lệnh `pip install` ở mục **C**.                                                                                           |
