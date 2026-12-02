"""
Controller Module - AI Drowsiness Detection System.
Đóng vai trò điều phối trung tâm (MVC):
Kết nối giữa Giao diện người dùng (GUI) và các module xử lý (CameraWorker, Detection).
"""

import math
import queue
import time
from collections import deque
from pathlib import Path
from typing import Optional

from ai.dataset import REAL_FEATURE_COLUMNS
from ai.predict import DrowsinessPredictor
from app import app_config
from app.workers.camera_worker import CameraWorker
from alert.alert_manager import AlertManager


class AppController:
    """
    Lớp điều khiển trung tâm của ứng dụng.
    Quản lý trạng thái, điều phối dữ liệu giữa GUI và CameraWorker.
    """

    # Chu kỳ polling queue (ms) – cân bằng giữa độ mượt GUI và tải CPU
    POLL_INTERVAL_MS = 30

    def __init__(self, gui=None, model_path=None):
        """
        Khởi tạo Controller.
        :param gui: Thể hiện của lớp DrowsinessGUI.
        :param model_path: Đường dẫn file model Random Forest (.joblib). Mặc định lấy từ app_config.RF_MODEL_PATH.
        """
        self.gui = gui

        # Trạng thái camera và hệ thống
        self.is_camera_running = False
        self.current_status = "ALERT"

        # Quản lý cơ chế chống spam log (Anti-Spam & Cooldown)
        self.last_logged_status = None
        self.last_alert_time = 0.0
        self.alert_cooldown = 5.0

        # CameraWorker và queue
        self._camera_worker: Optional[CameraWorker] = None
        self._result_queue: queue.Queue = queue.Queue(maxsize=CameraWorker.MAX_QUEUE_SIZE)
        self._poll_after_id = None  # ID của callback after() đang chờ

        # Khởi tạo AI Predictor và rolling buffer
        self._model_path = Path(model_path) if model_path is not None else Path(app_config.RF_MODEL_PATH)
        self.predictor: Optional[DrowsinessPredictor] = None
        self.predictor_error: Optional[str] = None
        self.drowsiness_classifier = None
        self._feature_buffer: deque = deque(maxlen=30)
        self._init_predictor()

        # Khởi tạo AlertManager để quản lý âm thanh cảnh báo
        self.alert_manager = AlertManager()

    def _init_predictor(self):
        """Nạp DrowsinessPredictor an toàn; không làm crash App nếu lỗi."""
        try:
            if not self._model_path.exists():
                raise FileNotFoundError(f"Không tìm thấy model AI tại: {self._model_path}")
            self.predictor = DrowsinessPredictor(str(self._model_path))
            self.drowsiness_classifier = self.predictor
            self.predictor_error = None
            window_size = int(getattr(self.predictor, "window_size", 30))
            self._feature_buffer = deque(maxlen=window_size)
        except Exception as exc:
            self.predictor = None
            self.drowsiness_classifier = None
            self.predictor_error = f"AI Predictor chưa khả dụng: {exc}"
            self._feature_buffer = deque(maxlen=30)
            if self.gui:
                self.gui.add_alert_log(level="WARNING", message=self.predictor_error)

    def _reset_feature_buffer(self):
        """Xóa toàn bộ dữ liệu trong rolling buffer."""
        self._feature_buffer.clear()

    def set_gui(self, gui):
        """Gán đối tượng GUI cho controller."""
        self.gui = gui
        if self.gui and self.predictor_error:
            self.gui.add_alert_log(level="WARNING", message=self.predictor_error)

    # ==========================================================================
    # QUẢN LÝ CAMERA (CAMERA CONTROLS)
    # ==========================================================================
    def toggle_camera(self):
        """Bật hoặc Tắt Camera khi người dùng nhấn nút trên giao diện."""
        if not self.is_camera_running:
            self.start_camera()
        else:
            self.stop_camera()

    def start_camera(self):
        """
        Khởi động CameraWorker trên background thread.
        1. Kiểm tra camera đã chạy chưa.
        2. Tạo CameraWorker mới với queue.
        3. Khởi chạy worker thread.
        4. Bắt đầu polling queue bằng gui.after().
        5. Cập nhật trạng thái GUI.
        """
        if self.is_camera_running:
            return
        if self._camera_worker is not None and self._camera_worker.is_running():
            return

        # Tạo queue mới để tránh dữ liệu cũ từ session trước và reset buffer
        self._result_queue = queue.Queue(maxsize=CameraWorker.MAX_QUEUE_SIZE)
        self._reset_feature_buffer()

        # Tạo và khởi chạy CameraWorker
        self._camera_worker = CameraWorker(
            camera_index=app_config.CAMERA_INDEX,
            result_queue=self._result_queue,
        )
        self._camera_worker.start()

        self.is_camera_running = True

        if self.gui:
            self.gui.set_camera_state(True)
            self.gui.set_footer_status("● Trạng thái hệ thống: Camera đang hoạt động")
            self.gui.add_alert_log(
                level="ALERT",
                message="Đã khởi động camera giám sát.",
            )

        # Bắt đầu polling queue trên Main Thread
        self._poll_camera_queue()

    def stop_camera(self):
        """
        Dừng CameraWorker và giải phóng tài nguyên.
        1. Hủy polling callback.
        2. Gửi tín hiệu dừng tới CameraWorker.
        3. Cập nhật GUI về trạng thái camera tắt.
        """
        # Hủy polling trước
        self._cancel_polling()

        self.is_camera_running = False
        self._reset_feature_buffer()

        # Dừng worker (daemon thread, timeout ngắn để không block GUI)
        if self._camera_worker is not None:
            self._camera_worker.stop(timeout=1.0)
            self._camera_worker = None

        if self.gui:
            self.gui.set_camera_state(False)
            self.gui.set_footer_status("● Trạng thái hệ thống: Sẵn sàng | Camera đang tắt")
            self.gui.add_alert_log(
                level="ALERT",
                message="Đã dừng camera giám sát.",
            )

    # ==========================================================================
    # POLLING QUEUE (chạy trên Main Thread qua gui.after())
    # ==========================================================================
    def _poll_camera_queue(self):
        """
        Lấy kết quả mới nhất từ queue và xử lý.
        Tự đăng ký lại qua gui.after() nếu camera vẫn hoạt động.
        """
        if not self.is_camera_running or self.gui is None:
            return

        # Đọc tất cả kết quả trong queue, chỉ giữ kết quả mới nhất
        latest_result = None
        try:
            while True:
                latest_result = self._result_queue.get_nowait()
        except queue.Empty:
            pass

        # Xử lý kết quả mới nhất (nếu có)
        if latest_result is not None:
            self.process_frame(latest_result)

        # Kiểm tra worker còn sống không (phát hiện crash bất ngờ)
        if self._camera_worker is not None and not self._camera_worker.is_running():
            # Worker đã chết bất ngờ
            self.is_camera_running = False
            self._reset_feature_buffer()
            if self.gui:
                self.gui.set_camera_state(False)
                self.gui.set_footer_status("● Trạng thái hệ thống: Camera đã dừng đột ngột")
                self.gui.add_alert_log(
                    level="WARNING",
                    message="Camera worker đã dừng đột ngột.",
                )
            self._camera_worker = None
            return

        # Đăng ký polling tiếp nếu camera vẫn hoạt động
        if self.is_camera_running:
            self._poll_after_id = self.gui.after(self.POLL_INTERVAL_MS, self._poll_camera_queue)

    def _cancel_polling(self):
        """Hủy callback after() đang chờ nếu có."""
        if self._poll_after_id is not None and self.gui is not None:
            try:
                self.gui.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None

    # ==========================================================================
    # XỬ LÝ KẾT QUẢ TỪ CAMERA WORKER
    # ==========================================================================
    def _get_metric_colors(self, ear=None, mar=None, pitch=None, yaw=None, roll=None) -> dict:
        """Xác định màu hiển thị cho từng chỉ số dựa trên ngưỡng cấu hình."""
        return {
            "ear_color": ("#ef4444" if ear < app_config.EAR_THRESHOLD else "#10b981") if ear is not None else None,
            "mar_color": ("#ef4444" if mar > app_config.MAR_THRESHOLD else "#10b981") if mar is not None else None,
            "pitch_color": (
                "#ef4444" if abs(pitch) > app_config.HEAD_PITCH_THRESHOLD else "#10b981"
            ) if pitch is not None else None,
            "yaw_color": (
                "#ef4444" if abs(yaw) > app_config.HEAD_YAW_THRESHOLD else "#10b981"
            ) if yaw is not None else None,
            "roll_color": "#10b981" if roll is not None else None,
        }

    def _extract_valid_features(self, result: dict) -> Optional[list]:
        """
        Trích xuất đúng 5 đặc trưng theo thứ tự REAL_FEATURE_COLUMNS từ result.
        Trả về None nếu thiếu bất kỳ đặc trưng nào hoặc có NaN/Inf/giá trị không hợp lệ.
        Áp dụng chuẩn hóa roll = roll % 360.0 tương thích với ai/dataset.py.
        """
        values = []
        for col in REAL_FEATURE_COLUMNS:
            raw = result.get(col)
            if raw is None or isinstance(raw, bool):
                return None
            try:
                val = float(raw)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(val):
                return None
            if col == "roll":
                val = val % 360.0
            values.append(val)
        return values

    def _log_status_with_cooldown(self, status_level: str, message: str):
        """Ghi log lên GUI có kiểm soát cooldown để tránh spam mỗi frame."""
        if not self.gui:
            return
        now = time.time()
        is_status_changed = (status_level != self.last_logged_status)
        is_cooldown_expired = (now - self.last_alert_time >= self.alert_cooldown)

        if is_status_changed or (status_level in ["WARNING", "DROWSY"] and is_cooldown_expired):
            self.gui.add_alert_log(level=status_level, message=message)
            self.last_logged_status = status_level
            self.last_alert_time = now

    def _predict_and_handle(self, ear_text: str):
        """
        Chạy DrowsinessPredictor khi rolling buffer đã đủ window_size frame,
        cập nhật GUI và điều phối AlertManager.
        """
        if self.predictor is None:
            self.gui.update_status(
                status_type="WARNING",
                status_text="AI chưa khả dụng – Chỉ hiển thị chỉ số",
                advice_text=f"EAR: {ear_text} | {self.predictor_error or 'Không thể nạp model AI.'}",
            )
            return

        required = self._feature_buffer.maxlen or int(getattr(self.predictor, "window_size", 30))
        if len(self._feature_buffer) < required:
            self.gui.update_status(
                status_type="ALERT",
                status_text="Đang giám sát – Thu thập dữ liệu AI",
                advice_text=f"EAR: {ear_text} | Đã thu thập {len(self._feature_buffer)}/{required} frame hợp lệ.",
            )
            return

        try:
            label, probability = self.predictor.predict(list(self._feature_buffer))
        except Exception as exc:
            self.gui.update_status(
                status_type="WARNING",
                status_text="Lỗi dự đoán AI",
                advice_text=f"Không thể chạy mô hình dự đoán: {exc}",
            )
            self._log_status_with_cooldown("WARNING", f"Lỗi dự đoán AI: {exc}")
            return

        status = "DROWSY" if int(label) == 1 else "ALERT"
        self.current_status = status
        prob_pct = probability * 100.0

        if status == "DROWSY":
            status_text = "CẢNH BÁO: PHÁT HIỆN BUỒN NGỦ!"
            advice_text = f"Xác suất DROWSY: {prob_pct:.1f}% ({probability:.3f}) | Hãy tập trung hoặc dừng xe nghỉ ngơi!"
        else:
            status_text = "Tỉnh táo – Đang giám sát AI"
            advice_text = f"Xác suất DROWSY: {prob_pct:.1f}% ({probability:.3f}) | Trạng thái bình thường."

        self.gui.update_status(
            status_type=status,
            status_text=status_text,
            advice_text=advice_text,
        )
        self._log_status_with_cooldown(status, f"{status_text} (DROWSY={prob_pct:.1f}%)")

        if self.alert_manager:
            self.alert_manager.handle_status(status)

    def process_frame(self, result: dict):
        """
        Nhận dictionary kết quả từ CameraWorker và cập nhật GUI,
        đồng thời đưa dữ liệu hợp lệ vào rolling buffer cho AI Predictor.

        :param result: Dictionary chứa frame, has_face, landmarks, ear, mar, pitch, yaw, roll, error.
        """
        if self.gui is None:
            return

        # Kiểm tra lỗi nghiêm trọng
        error = result.get("error")
        if error is not None:
            self.gui.set_footer_status(f"● Lỗi: {error}")
            self.gui.add_alert_log(level="WARNING", message=str(error))
            # Nếu không có frame → dừng camera
            if result.get("frame") is None:
                self.stop_camera()
            return

        # Cập nhật frame camera lên GUI
        frame = result.get("frame")
        if frame is not None:
            self.gui.update_camera_frame(frame)

        # Cập nhật FPS lên GUI
        fps = result.get("fps")
        if fps is not None and hasattr(self.gui, "update_fps"):
            self.gui.update_fps(fps)

        # Cập nhật metrics (5 trường tùy chọn: ear, mar, pitch, yaw, roll)
        has_face = bool(result.get("has_face", False))

        if has_face:
            ear = result.get("ear")
            mar = result.get("mar")
            pitch = result.get("pitch")
            yaw = result.get("yaw")
            roll = result.get("roll")

            colors = self._get_metric_colors(ear=ear, mar=mar, pitch=pitch, yaw=yaw, roll=roll)

            self.gui.update_metrics(
                ear=ear,
                mar=mar,
                pitch=pitch,
                yaw=yaw,
                roll=roll,
                **colors,
            )

            ear_text = f"{ear:.3f}" if ear is not None else "N/A"
            valid_features = self._extract_valid_features(result)
            if valid_features is None:
                # Thiếu đặc trưng hoặc có NaN/Inf → xóa buffer để tránh ghép cửa sổ gián đoạn
                self._reset_feature_buffer()
                if self.predictor is None:
                    self.gui.update_status(
                        status_type="WARNING",
                        status_text="AI chưa khả dụng – Phát hiện khuôn mặt",
                        advice_text=f"EAR: {ear_text} | {self.predictor_error or 'Không thể nạp model AI.'}",
                    )
                else:
                    self.gui.update_status(
                        status_type="ALERT",
                        status_text="Đang giám sát – Chờ đủ 5 đặc trưng",
                        advice_text=f"EAR: {ear_text} | Chưa đủ 5 đặc trưng hợp lệ (EAR, MAR, Pitch, Yaw, Roll) để dự đoán AI.",
                    )
                return

            self._feature_buffer.append(valid_features)
            self._predict_and_handle(ear_text)
        else:
            # Không có khuôn mặt → xóa buffer và reset cả 5 chỉ số về N/A
            self._reset_feature_buffer()
            self.gui.update_metrics(
                ear=None,
                mar=None,
                ear_color=None,
                mar_color=None,
                pitch=None,
                yaw=None,
                roll=None,
                pitch_color=None,
                yaw_color=None,
                roll_color=None,
            )
            self.gui.update_status(
                status_type="WARNING",
                status_text="Không phát hiện khuôn mặt",
                advice_text="Đảm bảo khuôn mặt nằm trong khung hình camera và đủ ánh sáng.",
            )

    # ==========================================================================
    # CẬP NHẬT TRẠNG THÁI & CHỈ SỐ AI
    # ==========================================================================
    def update_driver_status(
        self,
        status_level,
        status_text=None,
        advice_text=None,
        ear=None,
        mar=None,
        pitch=None,
        yaw=None,
        roll=None,
    ):
        """
        Cập nhật trạng thái tài xế và chỉ số lên giao diện.
        Quyết định màu sắc chỉ số theo ngưỡng trong app_config và lọc spam log.
        """
        status_level = status_level.upper()
        if status_level not in app_config.STATUS_CONFIG:
            status_level = "ALERT"

        self.current_status = status_level

        # 1. Controller quyết định màu sắc chỉ số dựa trên ngưỡng cấu hình
        colors = self._get_metric_colors(ear=ear, mar=mar, pitch=pitch, yaw=yaw, roll=roll)

        # 2. Cập nhật lên GUI
        if self.gui:
            self.gui.update_status(
                status_type=status_level,
                status_text=status_text,
                advice_text=advice_text,
            )
            self.gui.update_metrics(
                ear=ear,
                mar=mar,
                pitch=pitch,
                yaw=yaw,
                roll=roll,
                **colors,
            )

            # 3. Cơ chế ghi log có kiểm soát (Tránh ghi log lặp lại mỗi frame)
            now = time.time()
            is_status_changed = (status_level != self.last_logged_status)
            is_cooldown_expired = (now - self.last_alert_time >= self.alert_cooldown)

            if is_status_changed or (status_level in ["WARNING", "DROWSY"] and is_cooldown_expired):
                cfg = app_config.STATUS_CONFIG[status_level]
                log_msg = status_text if status_text else cfg["status_text"]
                self.gui.add_alert_log(level=status_level, message=log_msg)

                self.last_logged_status = status_level
                self.last_alert_time = now

    def test_change_status(self, status_level):
        """
        Hàm hỗ trợ kiểm thử giao diện (Demo Mode):
        Mô phỏng thay đổi giữa các trạng thái ALERT, WARNING, DROWSY kèm các chỉ số mẫu.
        Đồng thời phát âm thanh kiểm thử qua AlertManager (bỏ qua cooldown).
        """
        status_level = status_level.upper()

        if status_level == "ALERT":
            self.update_driver_status(
                status_level="ALERT",
                status_text="Bình thường - Đang tập trung",
                advice_text="Tài xế đang chú ý quan sát đường đi, không có dấu hiệu mệt mỏi.",
                ear=0.33,
                mar=0.18,
                pitch=2.0,
                yaw=-1.5,
                roll=0.5,
            )
        elif status_level == "WARNING":
            self.update_driver_status(
                status_level="WARNING",
                status_text="Có dấu hiệu mệt mỏi / Mất tập trung",
                advice_text="Phát hiện chớp mắt chậm hoặc ngáp liên tục. Vui lòng giữ tập trung!",
                ear=0.22,
                mar=0.68,
                pitch=18.5,
                yaw=22.0,
                roll=6.0,
            )
        elif status_level == "DROWSY":
            self.update_driver_status(
                status_level="DROWSY",
                status_text="CỰC KỲ NGUY HIỂM - ĐANG NGỦ GẬT!",
                advice_text="CẢNH BÁO NGUY CƠ TAI NẠN CAO! Dừng xe tại trạm dừng gần nhất để nghỉ ngơi!",
                ear=0.14,
                mar=0.78,
                pitch=28.0,
                yaw=-30.0,
                roll=12.0,
            )

        # Phát âm thanh kiểm thử (bỏ qua cooldown)
        if self.alert_manager:
            self.alert_manager.test_play(status_level)

        if self.gui:
            self.gui.set_footer_status(f"● Chế độ Test Demo: Đã chuyển sang trạng thái {status_level}")

    def clear_history(self):
        """Xóa toàn bộ lịch sử cảnh báo."""
        if self.gui:
            self.gui.clear_alert_history()
            self.gui.set_footer_status("● Lịch sử cảnh báo đã được làm sạch.")

    # ==========================================================================
    # QUẢN LÝ VÒNG ĐỜI
    # ==========================================================================
    def on_closing(self):
        """
        Xử lý dọn dẹp khi người dùng đóng ứng dụng:
        1. Dừng camera worker và giải phóng tài nguyên.
        2. Dừng âm thanh và giải phóng tài nguyên âm thanh.
        3. Hủy các callback after() đang chờ.
        4. Đóng GUI an toàn.
        """
        # Dừng camera (bao gồm hủy polling + giải phóng worker)
        if self.is_camera_running or self._camera_worker is not None:
            self.stop_camera()
        else:
            self._cancel_polling()

        # Dừng âm thanh và giải phóng tài nguyên
        if self.alert_manager:
            self.alert_manager.cleanup()

        # Đóng GUI
        if self.gui:
            try:
                self.gui.destroy()
            except Exception:
                pass
