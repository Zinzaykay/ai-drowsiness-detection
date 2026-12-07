"""
Controller Module - AI Drowsiness Detection System.
Đóng vai trò điều phối trung tâm (MVC):
Kết nối giữa Giao diện người dùng (GUI) và các module xử lý
(CameraWorker, DrowsinessPredictor, DrowsinessStateMachine, AlertManager, SessionCSVLogger).
"""

import logging
import math
import queue
import time
import tkinter
from collections import deque
from pathlib import Path
from typing import Optional

from ai.dataset import REAL_FEATURE_COLUMNS
from ai.features import EAR_LOW_THRESHOLD
from ai.predict import DrowsinessPredictor
from alert.alert_manager import AlertManager
from app import app_config
from app.state_machine import DrowsinessStateMachine
from app.yawn_detector import YawnDetector
from app.workers.camera_worker import CameraWorker
from utils.logger import SessionCSVLogger


logger = logging.getLogger(__name__)


class AppController:
    """
    Lớp điều khiển trung tâm của ứng dụng.
    Quản lý trạng thái, điều phối dữ liệu giữa GUI, AI Predictor,
    State Machine 3 cấp độ, AlertManager và SessionCSVLogger.
    """

    # Chu kỳ polling queue (ms) – cân bằng giữa độ mượt GUI và tải CPU
    POLL_INTERVAL_MS = 30
    PERCLOS_DROWSY_SUPPORT_THRESHOLD = 0.50

    def __init__(self, gui=None, model_path=None, sessions_dir=None):
        """
        Khởi tạo Controller.
        :param gui: Thể hiện của lớp DrowsinessGUI.
        :param model_path: Đường dẫn file model Random Forest (.joblib). Mặc định lấy từ app_config.RF_MODEL_PATH.
        :param sessions_dir: Thư mục lưu log CSV phiên chạy camera. Mặc định lấy từ app_config.SESSION_LOGS_DIR.
        """
        self.gui = gui

        # Trạng thái camera và hệ thống
        self.is_camera_running = False
        self.current_status = "ALERT"
        self.last_drowsy_score: Optional[float] = None
        self.last_model_label: Optional[str] = None
        self.event_label: str = app_config.DEFAULT_EVENT_LABEL
        self._recovery_display_after_id = None
        self._recovery_display_generation = 0
        self._recovery_display_state: Optional[str] = None
        self._last_ai_presentation = None

        # Theo dõi chuyển trạng thái phát hiện mặt/đặc trưng để tránh spam CSV khi mất mặt
        self._last_face_detected: Optional[bool] = None
        self._last_features_valid: Optional[bool] = None

        # Quản lý cơ chế chống spam log GUI (Anti-Spam & Cooldown)
        self.last_logged_status = None
        self.last_alert_time = 0.0
        self.alert_cooldown = 5.0
        self._is_clearing_history = False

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
        self.yawn_detector = YawnDetector()

        # Khởi tạo State Machine 3 cấp độ, AlertManager và SessionCSVLogger
        self.state_machine = DrowsinessStateMachine()
        self.alert_manager = AlertManager()
        self.session_logger = SessionCSVLogger(sessions_dir=sessions_dir)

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

    def set_event_label(self, label: str):
        """
        Cập nhật nhãn tình huống kiểm thử (chỉ phục vụ ghi nhận vào log CSV,
        không can thiệp vào kết quả dự đoán hoặc cảnh báo của model).
        """
        cleaned = str(label).strip().upper()
        if cleaned in app_config.EVENT_LABELS:
            self.event_label = cleaned
        else:
            self.event_label = app_config.DEFAULT_EVENT_LABEL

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
        Khởi động CameraWorker trên background thread; mở phiên CSV sau frame đầu tiên.
        """
        if self.is_camera_running:
            return
        if self._camera_worker is not None and self._camera_worker.is_running():
            return

        # Đồng bộ nhãn kiểm thử đang chọn trên GUI (nếu có)
        if self.gui and hasattr(self.gui, "get_event_label"):
            selected_label = self.gui.get_event_label()
            if isinstance(selected_label, str) and selected_label in app_config.EVENT_LABELS:
                self.event_label = selected_label

        # Tạo queue mới và reset buffer, state machine, alert manager cho phiên mới
        self._result_queue = queue.Queue(maxsize=CameraWorker.MAX_QUEUE_SIZE)
        self._reset_feature_buffer()
        self._cancel_recovery_display()
        self._last_ai_presentation = None
        self.yawn_detector.reset()
        self.state_machine.reset()
        if self.alert_manager:
            self.alert_manager.reset()

        self.current_status = "ALERT"
        self.last_drowsy_score = None
        self.last_model_label = None
        self._last_face_detected = None
        self._last_features_valid = None
        self.last_logged_status = None

        # Tạo và khởi chạy CameraWorker
        self._camera_worker = CameraWorker(
            camera_index=app_config.CAMERA_INDEX,
            result_queue=self._result_queue,
        )
        self._camera_worker.start()

        self.is_camera_running = True

        if self.gui:
            self.gui.set_camera_state(True)
            self.gui.update_status(status_type="ALERT")
            self.gui.update_metrics(
                ear=None,
                mar=None,
                pitch=None,
                yaw=None,
                roll=None,
            )
            if hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=None, model_label=None)
            if hasattr(self.gui, "set_csv_log_status"):
                self.gui.set_csv_log_status("CSV Log: Đang chờ frame camera")
            self.gui.set_footer_status("● Trạng thái hệ thống: Camera đang khởi động")
            self.gui.add_alert_log(
                level="ALERT",
                message="Đang khởi động camera giám sát.",
            )

        # Bắt đầu polling queue trên Main Thread
        self._poll_camera_queue()

    def stop_camera(self):
        """
        Dừng CameraWorker, dừng âm thanh đang phát, đóng file CSV an toàn
        và giải phóng tài nguyên.
        """
        # Hủy polling trước
        self._cancel_polling()
        self._cancel_recovery_display()

        self.is_camera_running = False
        self._last_ai_presentation = None
        self._reset_feature_buffer()
        self.yawn_detector.reset()
        self.state_machine.reset()
        self.current_status = "ALERT"
        self.last_drowsy_score = None
        self.last_model_label = None
        self._last_face_detected = None
        self._last_features_valid = None
        self.last_logged_status = None

        # Dừng âm thanh cảnh báo đang phát (nếu có) khi người dùng tắt camera
        if self.alert_manager:
            self.alert_manager.reset()

        # Dừng worker (daemon thread, timeout ngắn để không block GUI)
        if self._camera_worker is not None:
            self._camera_worker.stop(timeout=1.0)
            self._camera_worker = None

        # Flush và đóng file CSV phiên hiện tại
        closed_log_path = self.session_logger.stop_session(timeout=2.0)

        if self.gui:
            self.gui.set_camera_state(False)
            self.gui.update_status(status_type="ALERT")
            if hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=None, model_label=None)
            if hasattr(self.gui, "set_csv_log_status"):
                self.gui.set_csv_log_status("CSV Log: Chưa ghi")
            self.gui.set_footer_status("● Trạng thái hệ thống: Sẵn sàng | Camera đang tắt")
            self.gui.add_alert_log(
                level="ALERT",
                message=(
                    f"Đã dừng camera và lưu log: {closed_log_path.name}."
                    if closed_log_path
                    else "Đã dừng camera giám sát."
                ),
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
            if (
                self.is_camera_running
                and latest_result.get("frame") is not None
                and self.session_logger
                and not self.session_logger.is_active
            ):
                self._start_camera_session_log()
            self.process_frame(latest_result)

        # Kiểm tra worker còn sống không (phát hiện crash/ngắt bất ngờ)
        if self.is_camera_running and self._camera_worker is not None and not self._camera_worker.is_running():
            self.is_camera_running = False
            self._reset_feature_buffer()
            self._cancel_recovery_display()
            self._last_ai_presentation = None
            self.yawn_detector.reset()
            self.state_machine.reset()
            self.current_status = "ALERT"
            self.last_drowsy_score = None
            self.last_model_label = None
            if self.alert_manager:
                self.alert_manager.reset()
            self.session_logger.stop_session(timeout=2.0)

            if self.gui:
                self.gui.set_camera_state(False)
                self.gui.update_status(status_type="ALERT")
                if hasattr(self.gui, "update_drowsiness_score"):
                    self.gui.update_drowsiness_score(score=None, model_label=None)
                if hasattr(self.gui, "set_csv_log_status"):
                    self.gui.set_csv_log_status("CSV Log: Chưa ghi")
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
        after_id = self._poll_after_id
        self._poll_after_id = None
        if after_id is not None and self.gui is not None:
            try:
                self.gui.after_cancel(after_id)
            except tkinter.TclError:
                logger.debug("Camera polling callback %s was already unavailable", after_id)
            except Exception:
                logger.exception("Failed to cancel camera polling callback %s", after_id)

    def _start_camera_session_log(self):
        """Open a CSV session only after the camera has delivered a real frame."""
        try:
            log_path = self.session_logger.start_session()
        except Exception as exc:
            if self.gui:
                if hasattr(self.gui, "set_csv_log_status"):
                    self.gui.set_csv_log_status("CSV Log: Lỗi tạo file")
                self.gui.add_alert_log(
                    level="WARNING",
                    message=f"Không thể khởi tạo file log CSV: {exc}",
                )
            return None

        if self.gui:
            if hasattr(self.gui, "set_csv_log_status"):
                self.gui.set_csv_log_status(f"CSV Log: {log_path.name}")
            self.gui.set_footer_status("● Trạng thái hệ thống: Camera đang hoạt động")
            self.gui.add_alert_log(
                level="ALERT",
                message=f"Camera đã hoạt động; bắt đầu ghi log {log_path.name}.",
            )
        return log_path

    def _cancel_recovery_display(self):
        """Cancel the current GUI-only recovery timer and invalidate its callback."""
        self._recovery_display_generation += 1
        after_id = self._recovery_display_after_id
        self._recovery_display_after_id = None
        self._recovery_display_state = None
        if after_id is not None and self.gui is not None:
            try:
                self.gui.after_cancel(after_id)
            except tkinter.TclError:
                logger.debug("Recovery display callback %s was already unavailable", after_id)
            except Exception:
                logger.exception("Failed to cancel recovery display callback %s", after_id)

    def _finish_recovery_display(self, generation: int):
        """Restore the latest live AI presentation when a recovery hold expires."""
        if generation != self._recovery_display_generation:
            return
        self._recovery_display_after_id = None
        self._recovery_display_state = None
        if not self.is_camera_running or self.gui is None or self._last_ai_presentation is None:
            return
        try:
            self.gui.update_status(**self._last_ai_presentation)
        except tkinter.TclError:
            logger.debug("Recovery display callback ran after the GUI became unavailable")
        except Exception:
            logger.exception("Failed to restore the current AI status after recovery hold")

    def _start_recovery_display(self, transition: tuple[str, str]) -> bool:
        """Show a recovery message without changing the actual state-machine state."""
        duration = app_config.RECOVERY_DISPLAY_HOLD_SECONDS.get(transition)
        if duration is None or self.gui is None or not self.is_camera_running:
            return False

        previous_state, next_state = transition
        if next_state == "WARNING":
            status_text = "TRẠNG THÁI ĐÃ CẢI THIỆN"
            advice_text = (
                "Mức nguy hiểm đã giảm nhưng vẫn còn dấu hiệu mệt mỏi. "
                "Tiếp tục tập trung và nghỉ ngơi nếu cảm thấy buồn ngủ."
            )
        elif previous_state == "DROWSY":
            status_text = "ĐÃ HỒI PHỤC SAU CẢNH BÁO NGỦ GẬT"
            advice_text = (
                "Các dấu hiệu buồn ngủ đã giảm. Tiếp tục tập trung quan sát "
                "đường đi và dừng xe nghỉ nếu thấy mệt."
            )
        else:
            status_text = "ĐÃ HỒI PHỤC"
            advice_text = "Các dấu hiệu buồn ngủ đã giảm. Tiếp tục tập trung quan sát đường đi."

        self._cancel_recovery_display()
        generation = self._recovery_display_generation
        self._recovery_display_state = next_state
        try:
            self._recovery_display_after_id = self.gui.after(
                round(duration * 1000),
                lambda: self._finish_recovery_display(generation),
            )
        except tkinter.TclError:
            self._recovery_display_state = None
            self._recovery_display_after_id = None
            logger.debug("Could not schedule recovery display while the GUI is closing")
            return False
        except Exception:
            self._recovery_display_state = None
            self._recovery_display_after_id = None
            logger.exception("Failed to schedule recovery display callback")
            return False

        self.gui.update_status(
            status_type=next_state,
            status_text=status_text,
            advice_text=advice_text,
        )
        return True

    def _present_ai_status(
        self,
        state: str,
        status_text: str,
        advice_text: str,
        transition: Optional[tuple[str, str]],
    ):
        """Apply a recovery hold, or show the live state immediately."""
        self._last_ai_presentation = {
            "status_type": state,
            "status_text": status_text,
            "advice_text": advice_text,
        }
        if transition and self._start_recovery_display(transition):
            return

        if self._recovery_display_state is not None:
            if state == self._recovery_display_state:
                return
            # A newly active WARNING/DROWSY state supersedes the recovery copy.
            self._cancel_recovery_display()

        self.gui.update_status(**self._last_ai_presentation)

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

    def _get_score_color(self, score: float) -> str:
        """Xác định màu cho Drowsiness Score dựa trên ngưỡng State Machine."""
        cfg = app_config.STATE_MACHINE_CONFIG
        if score >= cfg["DROWSY_ENTER_THRESHOLD"]:
            return "#ef4444"
        if score >= cfg["WARNING_ENTER_THRESHOLD"]:
            return "#f59e0b"
        return "#10b981"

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

    @staticmethod
    def _prepare_predictor_features(features: list) -> list:
        """Keep a yawn's high MAR from acting like repeated frame-level evidence."""
        prepared = list(features)
        mar_index = REAL_FEATURE_COLUMNS.index("mar")
        # RF window features include MAR max. Cap mouth-opening frames at the
        # detector's closed-mouth boundary; the raw MAR remains available for
        # event detection, display, and CSV metrics.
        prepared[mar_index] = min(prepared[mar_index], YawnDetector.END_MAR)
        return prepared

    def _get_window_perclos(self) -> float:
        """Calculate PERCLOS with the same EAR threshold used by RF features."""
        if not self._feature_buffer:
            return 0.0
        closed_frames = sum(row[0] < EAR_LOW_THRESHOLD for row in self._feature_buffer)
        return closed_frames / len(self._feature_buffer)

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

    def _log_csv_if_active(
        self,
        drowsy_score: Optional[float] = None,
        predicted_label: Optional[str] = None,
        ear: Optional[float] = None,
        mar: Optional[float] = None,
        pitch: Optional[float] = None,
        yaw: Optional[float] = None,
        roll: Optional[float] = None,
        current_state: Optional[str] = None,
        face_detected: bool = False,
    ) -> None:
        """Ghi 1 bản ghi vào SessionCSVLogger nếu phiên ghi log đang hoạt động."""
        if self.session_logger and self.session_logger.is_active:
            self.session_logger.log_record(
                drowsy_score=drowsy_score,
                predicted_label=predicted_label,
                ear=ear,
                mar=mar,
                pitch=pitch,
                yaw=yaw,
                roll=roll,
                current_state=current_state or self.current_status,
                event_label=self.event_label,
                face_detected=face_detected,
            )

    def _predict_and_handle(self, ear_text: str, raw_metrics: Optional[dict] = None):
        """
        Chạy DrowsinessPredictor khi rolling buffer đã đủ window_size frame,
        cập nhật State Machine 3 cấp độ, GUI, AlertManager và ghi log CSV.
        """
        metrics = raw_metrics or {}

        if self.predictor is None:
            self._cancel_recovery_display()
            if hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=None, model_label=None)
            self.gui.update_status(
                status_type="WARNING",
                status_text="AI chưa khả dụng – Chỉ hiển thị chỉ số",
                advice_text=f"EAR: {ear_text} | {self.predictor_error or 'Không thể nạp model AI.'}",
            )
            return

        required = self._feature_buffer.maxlen or int(getattr(self.predictor, "window_size", 30))
        if len(self._feature_buffer) < required:
            self._cancel_recovery_display()
            if hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=None, model_label=None)
            self.gui.update_status(
                status_type="ALERT",
                status_text="Đang giám sát – Thu thập dữ liệu AI",
                advice_text=f"EAR: {ear_text} | Đã thu thập {len(self._feature_buffer)}/{required} frame hợp lệ.",
            )
            return

        try:
            label, probability = self.predictor.predict(list(self._feature_buffer))
        except Exception as exc:
            self._cancel_recovery_display()
            self.state_machine.pause_timers()
            if hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=None, model_label=None)
            self.gui.update_status(
                status_type="WARNING",
                status_text="Lỗi dự đoán AI",
                advice_text=f"Không thể chạy mô hình dự đoán: {exc}",
            )
            self._log_status_with_cooldown("WARNING", f"Lỗi dự đoán AI: {exc}")
            return

        drowsy_score = max(0.0, min(1.0, float(probability)))
        model_label = "DROWSY" if int(label) == 1 else "ALERT"

        # Three confirmed yawns can support WARNING only when the RF score is
        # already in its recovery band. The support floor cannot reach DROWSY.
        warning_support = (
            self.yawn_detector.count(YawnDetector.WARNING_WINDOW_SECONDS)
            >= YawnDetector.WARNING_COUNT
            and app_config.STATE_MACHINE_CONFIG["WARNING_EXIT_THRESHOLD"]
            <= drowsy_score
            < app_config.STATE_MACHINE_CONFIG["WARNING_ENTER_THRESHOLD"]
        )
        perclos = self._get_window_perclos()
        perclos_support = (
            app_config.STATE_MACHINE_CONFIG["WARNING_ENTER_THRESHOLD"]
            <= drowsy_score
            < app_config.STATE_MACHINE_CONFIG["DROWSY_ENTER_THRESHOLD"]
            and perclos >= self.PERCLOS_DROWSY_SUPPORT_THRESHOLD
        )
        state_score = drowsy_score
        if warning_support:
            state_score = max(
                state_score,
                app_config.STATE_MACHINE_CONFIG["WARNING_ENTER_THRESHOLD"],
            )
        if perclos_support:
            state_score = max(
                state_score,
                app_config.STATE_MACHINE_CONFIG["DROWSY_ENTER_THRESHOLD"],
            )

        # Update the state machine using RF score, with the bounded yawn support above.
        state = self.state_machine.update(state_score)
        transition = self.state_machine.last_transition
        self.current_status = state
        self.last_drowsy_score = drowsy_score
        self.last_model_label = model_label

        score_pct = drowsy_score * 100.0
        score_color = self._get_score_color(drowsy_score)

        # Cập nhật Drowsiness Score realtime & nhãn dự đoán model trên GUI
        if hasattr(self.gui, "update_drowsiness_score"):
            self.gui.update_drowsiness_score(
                score=drowsy_score,
                model_label=model_label,
                color=score_color,
            )

        if state == "DROWSY":
            status_text = "CẢNH BÁO: PHÁT HIỆN BUỒN NGỦ!"
            advice_text = (
                f"Drowsiness Score (RF): {score_pct:.1f}% ({drowsy_score:.3f}) | "
                f"Nhãn model: {model_label} | Hãy tập trung hoặc dừng xe nghỉ ngơi!"
            )
        elif state == "WARNING":
            status_text = "CẢNH BÁO SỚM: CÓ DẤU HIỆU BUỒN NGỦ"
            advice_text = (
                f"Drowsiness Score (RF): {score_pct:.1f}% ({drowsy_score:.3f}) | "
                f"Nhãn model: {model_label} | Chú ý giữ tỉnh táo và quan sát đường!"
            )
        else:
            status_text = "Tỉnh táo – Đang giám sát AI"
            advice_text = (
                f"Drowsiness Score (RF): {score_pct:.1f}% ({drowsy_score:.3f}) | "
                f"Nhãn model: {model_label} | Trạng thái bình thường."
            )

        yawns_60s = self.yawn_detector.count(YawnDetector.WINDOW_SECONDS)
        if yawns_60s:
            advice_text += f" | Ngáp đã xác nhận/60s: {yawns_60s}"
        if warning_support:
            advice_text += " | Hỗ trợ WARNING: 3 ngáp/90s"
        if perclos_support:
            advice_text += f" | Hỗ trợ PERCLOS: {perclos:.0%}"

        self._present_ai_status(state, status_text, advice_text, transition)

        # Ghi nhận sự kiện chuyển trạng thái lên HistoryPanel (luôn ghi khi chuyển trạng thái)
        if transition is not None:
            prev_state, next_state = transition
            self.gui.add_alert_log(
                level=next_state,
                message=(
                    f"Chuyển trạng thái {prev_state} → {next_state} "
                    f"(RF Score={score_pct:.1f}%, Model={model_label})"
                ),
            )
            self.last_logged_status = next_state
            self.last_alert_time = time.time()
        else:
            self._log_status_with_cooldown(
                state,
                f"{status_text} (RF Score={score_pct:.1f}%, Model={model_label})",
            )

        # Điều phối âm thanh theo quy tắc chuyển trạng thái 3 cấp độ
        if self.alert_manager:
            self.alert_manager.handle_status(state)

        # Ghi log CSV cho mỗi lần model đưa ra dự đoán
        self._log_csv_if_active(
            drowsy_score=drowsy_score,
            predicted_label=model_label,
            ear=metrics.get("ear"),
            mar=metrics.get("mar"),
            pitch=metrics.get("pitch"),
            yaw=metrics.get("yaw"),
            roll=metrics.get("roll"),
            current_state=state,
            face_detected=True,
        )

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
            self._cancel_recovery_display()
            self.yawn_detector.update(None, has_face=False)
            self.gui.set_footer_status(f"● Lỗi: {error}")
            self.gui.add_alert_log(level="WARNING", message=str(error))
            self._log_csv_if_active(
                current_state=self.current_status,
                face_detected=False,
            )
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

            yawn_confirmed = self.yawn_detector.update(mar, has_face=True)
            if yawn_confirmed:
                yawns_60s = self.yawn_detector.count(YawnDetector.WINDOW_SECONDS)
                yawns_90s = self.yawn_detector.count(YawnDetector.WARNING_WINDOW_SECONDS)
                fatigue_note = " Có dấu hiệu mệt mỏi (>=2/60s)." if yawns_60s >= YawnDetector.FATIGUE_COUNT else ""
                warning_note = " Hỗ trợ WARNING (>=3/90s)." if yawns_90s >= YawnDetector.WARNING_COUNT else ""
                self.gui.add_alert_log(
                    level="INFO",
                    message=(
                        f"YAWN_CONFIRMED | {yawns_60s} lần/60s, {yawns_90s} lần/90s."
                        f"{fatigue_note}{warning_note}"
                    ),
                )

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
                self._cancel_recovery_display()
                self._reset_feature_buffer()
                self.state_machine.pause_timers()
                if hasattr(self.gui, "update_drowsiness_score"):
                    self.gui.update_drowsiness_score(score=None, model_label=None)

                # Chỉ ghi 1 bản ghi chuyển trạng thái thiếu dữ liệu hợp lệ (tránh spam mỗi frame)
                if self._last_features_valid is not False or self._last_face_detected is not True:
                    self._log_csv_if_active(
                        ear=ear,
                        mar=mar,
                        pitch=pitch,
                        yaw=yaw,
                        roll=roll,
                        current_state=self.current_status,
                        face_detected=True,
                    )
                self._last_face_detected = True
                self._last_features_valid = False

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

            self._last_face_detected = True
            self._last_features_valid = True
            self._feature_buffer.append(self._prepare_predictor_features(valid_features))
            self._predict_and_handle(
                ear_text,
                raw_metrics={
                    "ear": ear,
                    "mar": mar,
                    "pitch": pitch,
                    "yaw": yaw,
                    "roll": roll,
                },
            )
        else:
            # Không có khuôn mặt → xóa buffer, tạm dừng bộ đếm chuyển mức và reset chỉ số
            self._cancel_recovery_display()
            self.yawn_detector.update(None, has_face=False)
            self._reset_feature_buffer()
            self.state_machine.pause_timers()
            if hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=None, model_label=None)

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

            # Ghi nhận 1 bản ghi khi chuyển sang trạng thái mất khuôn mặt
            if self._last_face_detected is not False:
                self._log_csv_if_active(
                    current_state=self.current_status,
                    face_detected=False,
                )
            self._last_face_detected = False
            self._last_features_valid = None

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
        if self.is_camera_running:
            return False

        status_level = str(status_level).upper()
        if status_level not in app_config.STATUS_CONFIG:
            return False
        self._cancel_recovery_display()

        if status_level == "ALERT":
            if self.gui and hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=0.12, model_label="ALERT", color="#10b981")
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
            if self.gui and hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=0.55, model_label="DROWSY", color="#f59e0b")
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
            if self.gui and hasattr(self.gui, "update_drowsiness_score"):
                self.gui.update_drowsiness_score(score=0.88, model_label="DROWSY", color="#ef4444")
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
        return True

    def clear_history(self):
        """Xóa toàn bộ lịch sử cảnh báo trên GUI một cách an toàn."""
        if self._is_clearing_history:
            return
        self._is_clearing_history = True
        try:
            if self.gui:
                self.gui.clear_alert_history()
                self.gui.set_footer_status("● Lịch sử cảnh báo đã được làm sạch.")
        except tkinter.TclError:
            logger.debug("GUI was unavailable while clearing alert history")
        except Exception:
            logger.exception("Failed to clear alert history")
        finally:
            self._is_clearing_history = False

    # ==========================================================================
    # QUẢN LÝ VÒNG ĐỜI
    # ==========================================================================
    def on_closing(self):
        """
        Xử lý dọn dẹp khi người dùng đóng ứng dụng:
        1. Dừng camera worker, đóng log CSV và giải phóng tài nguyên.
        2. Dừng âm thanh và giải phóng tài nguyên âm thanh.
        3. Hủy các callback after() đang chờ.
        4. Đóng GUI an toàn.
        """
        # Dừng camera (bao gồm hủy polling + đóng log CSV + giải phóng worker)
        if self.is_camera_running or self._camera_worker is not None:
            self.stop_camera()
        else:
            self._cancel_polling()
            self._cancel_recovery_display()
            self.session_logger.stop_session(timeout=2.0)

        # Dừng âm thanh và giải phóng tài nguyên
        if self.alert_manager:
            self.alert_manager.cleanup()

        # Đóng GUI
        if self.gui:
            try:
                self.gui.destroy()
            except tkinter.TclError:
                logger.debug("GUI was already destroyed during application shutdown")
            except Exception:
                logger.exception("Failed to destroy the GUI during application shutdown")
