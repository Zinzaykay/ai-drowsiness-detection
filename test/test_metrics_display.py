"""
Unit tests for 5-metric display (EAR, MAR, Pitch, Yaw, Roll) across
MetricsPanel, DrowsinessGUI, and AppController.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app_config
from app.components.camera_view import CameraView
from app.controller import AppController
from app.gui import DrowsinessGUI


class TestAppControllerMetrics(unittest.TestCase):
    """Kiểm thử AppController.process_frame() và test_change_status() với mock GUI."""

    def setUp(self):
        self.mock_gui = MagicMock()
        with patch("app.controller.AlertManager"):
            self.controller = AppController(gui=self.mock_gui)

    def test_process_frame_all_five_metrics(self):
        """Mock result có đủ 5 đặc trưng (bao gồm giá trị âm/dương và vượt ngưỡng)."""
        result = {
            "frame": "dummy_frame",
            "has_face": True,
            "ear": 0.20,      # < 0.25 -> đỏ
            "mar": 0.72,      # > 0.65 -> đỏ
            "pitch": -25.4,   # |pitch| > 20.0 -> đỏ
            "yaw": 12.3,      # |yaw| <= 25.0 -> xanh
            "roll": -4.5,     # xanh
            "fps": 29.5,
            "error": None,
        }

        self.controller.process_frame(result)

        self.mock_gui.update_camera_frame.assert_called_once_with("dummy_frame")
        self.mock_gui.update_fps.assert_called_once_with(29.5)
        self.mock_gui.update_metrics.assert_called_once_with(
            ear=0.20,
            mar=0.72,
            pitch=-25.4,
            yaw=12.3,
            roll=-4.5,
            ear_color="#ef4444",
            mar_color="#ef4444",
            pitch_color="#ef4444",
            yaw_color="#10b981",
            roll_color="#10b981",
        )
        # Không tự kết luận buồn ngủ khi chưa có Predictor
        status_call = self.mock_gui.update_status.call_args.kwargs
        self.assertEqual(status_call["status_type"], "ALERT")
        self.assertIn("Đang giám sát", status_call["status_text"])

    def test_process_frame_only_ear_like_current_camera_worker(self):
        """Trường hợp CameraWorker hiện tại chỉ trả về EAR."""
        result = {
            "frame": "dummy_frame",
            "has_face": True,
            "landmarks": "dummy_landmarks",
            "ear": 0.31,
            "fps": 30.0,
            "error": None,
        }

        self.controller.process_frame(result)

        self.mock_gui.update_metrics.assert_called_once_with(
            ear=0.31,
            mar=None,
            pitch=None,
            yaw=None,
            roll=None,
            ear_color="#10b981",
            mar_color=None,
            pitch_color=None,
            yaw_color=None,
            roll_color=None,
        )

    def test_process_frame_missing_some_metrics(self):
        """Trường hợp thiếu một vài giá trị (kể cả thiếu EAR)."""
        result = {
            "frame": "dummy_frame",
            "has_face": True,
            "mar": 0.30,
            "yaw": -10.0,
            "error": None,
        }

        self.controller.process_frame(result)

        self.mock_gui.update_metrics.assert_called_once_with(
            ear=None,
            mar=0.30,
            pitch=None,
            yaw=-10.0,
            roll=None,
            ear_color=None,
            mar_color="#10b981",
            pitch_color=None,
            yaw_color="#10b981",
            roll_color=None,
        )
        status_call = self.mock_gui.update_status.call_args.kwargs
        self.assertIn("EAR: N/A", status_call["advice_text"])

    def test_process_frame_no_face_resets_all_five(self):
        """Trường hợp has_face=False phải reset cả 5 chỉ số về None."""
        result = {
            "frame": "dummy_frame",
            "has_face": False,
            "ear": 0.30,
            "mar": 0.20,
            "pitch": 5.0,
            "yaw": 5.0,
            "roll": 5.0,
            "error": None,
        }

        self.controller.process_frame(result)

        self.mock_gui.update_metrics.assert_called_once_with(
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
        status_call = self.mock_gui.update_status.call_args.kwargs
        self.assertEqual(status_call["status_type"], "WARNING")
        self.assertEqual(status_call["status_text"], "Không phát hiện khuôn mặt")

    def test_demo_status_buttons(self):
        """Đảm bảo test_change_status cho ALERT, WARNING, DROWSY hoạt động bình thường."""
        with patch.object(self.controller.session_logger, "log_record") as log_record:
            for level in ("ALERT", "WARNING", "DROWSY"):
                self.mock_gui.reset_mock()
                self.assertTrue(self.controller.test_change_status(level))
                self.mock_gui.update_status.assert_called_once()
                self.mock_gui.update_metrics.assert_called_once()
                self.mock_gui.set_footer_status.assert_called_once()

            log_record.assert_not_called()

    def test_demo_is_blocked_while_camera_is_running(self):
        state_before = self.controller.state_machine.state
        status_before = self.controller.current_status
        self.controller.is_camera_running = True

        with patch.object(self.controller.session_logger, "log_record") as log_record:
            self.assertFalse(self.controller.test_change_status("DROWSY"))
            log_record.assert_not_called()

        self.assertEqual(self.controller.state_machine.state, state_before)
        self.assertEqual(self.controller.current_status, status_before)
        self.mock_gui.update_status.assert_not_called()
        self.mock_gui.update_drowsiness_score.assert_not_called()
        self.controller.alert_manager.test_play.assert_not_called()

    def test_starting_camera_clears_demo_values_before_ai_results(self):
        class IdleWorker:
            MAX_QUEUE_SIZE = 2

            def __init__(self, camera_index=0, result_queue=None):
                self.running = False

            def start(self):
                self.running = True

            def stop(self, timeout=2.0):
                self.running = False

            def is_running(self):
                return self.running

        self.assertTrue(self.controller.test_change_status("DROWSY"))
        self.mock_gui.reset_mock()

        with patch("app.controller.CameraWorker", IdleWorker):
            self.controller.start_camera()
            self.mock_gui.update_status.assert_called_once_with(status_type="ALERT")
            self.mock_gui.update_metrics.assert_called_once_with(
                ear=None,
                mar=None,
                pitch=None,
                yaw=None,
                roll=None,
            )
            self.mock_gui.reset_mock()
            self.controller.stop_camera()

        self.mock_gui.update_status.assert_called_once_with(status_type="ALERT")
        self.mock_gui.update_metrics.assert_not_called()
        self.mock_gui.update_drowsiness_score.assert_any_call(score=None, model_label=None)

    def test_camera_view_disables_demo_buttons_using_controller_camera_state(self):
        class FakeCameraView:
            pass

        view = FakeCameraView()
        view.is_camera_on = False
        view.btn_toggle_camera = MagicMock()
        view.cam_badge_live = MagicMock()
        view.lbl_cam_meta = MagicMock()
        view._render_placeholder = MagicMock()
        view.demo_buttons = tuple(MagicMock() for _ in range(3))

        CameraView.set_camera_state(view, True)
        for button in view.demo_buttons:
            button.configure.assert_called_with(state="disabled")

        for button in view.demo_buttons:
            button.reset_mock()
        CameraView.set_camera_state(view, False)
        for button in view.demo_buttons:
            button.configure.assert_called_with(state="normal")


class TestMetricsPanelAndGUI(unittest.TestCase):
    """Kiểm thử giao diện MetricsPanel và DrowsinessGUI (khởi tạo ẩn)."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.gui = DrowsinessGUI()
            cls.gui.withdraw()
            with patch("app.controller.AlertManager"):
                cls.controller = AppController(gui=cls.gui)
            cls.gui.set_controller(cls.controller)
        except Exception as exc:
            raise unittest.SkipTest(f"Tkinter display not available: {exc}")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "gui") and cls.gui is not None:
            cls.gui.destroy()

    def test_01_initial_state_is_na(self):
        panel = self.gui.metrics_panel
        self.assertEqual(panel.lbl_ear_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_mar_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_pitch_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_yaw_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_roll_val.cget("text"), "N/A")
        self.assertEqual(panel.progress_ear.get(), 0.0)
        self.assertEqual(panel.progress_mar.get(), 0.0)

    def test_update_and_partial_na_and_reset(self):
        panel = self.gui.metrics_panel

        # 1. Cập nhật đủ 5 chỉ số (gồm âm và dương)
        self.gui.update_metrics(
            ear=0.30,
            mar=0.25,
            ear_color="#10b981",
            mar_color="#10b981",
            pitch=-12.5,
            yaw=8.2,
            roll=0.0,
            pitch_color="#10b981",
            yaw_color="#10b981",
            roll_color="#10b981",
        )
        self.assertEqual(panel.lbl_ear_val.cget("text"), "0.30")
        self.assertEqual(panel.lbl_mar_val.cget("text"), "0.25")
        self.assertEqual(panel.lbl_pitch_val.cget("text"), "-12.5°")
        self.assertEqual(panel.lbl_yaw_val.cget("text"), "+8.2°")
        self.assertEqual(panel.lbl_roll_val.cget("text"), "+0.0°")

        # 2. Chỉ cập nhật EAR -> 4 chỉ số còn lại phải chuyển về N/A, không giữ giá trị cũ
        self.gui.update_metrics(ear=0.20, ear_color="#ef4444")
        self.assertEqual(panel.lbl_ear_val.cget("text"), "0.20")
        self.assertEqual(panel.lbl_mar_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_pitch_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_yaw_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_roll_val.cget("text"), "N/A")
        self.assertEqual(panel.progress_mar.get(), 0.0)

        # 3. Reset khi không phát hiện khuôn mặt
        self.controller.process_frame({"frame": None, "has_face": False, "error": None})
        self.assertEqual(panel.lbl_ear_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_mar_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_pitch_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_yaw_val.cget("text"), "N/A")
        self.assertEqual(panel.lbl_roll_val.cget("text"), "N/A")
        self.assertEqual(panel.progress_ear.get(), 0.0)
        self.assertEqual(panel.progress_mar.get(), 0.0)

    def test_gui_demo_buttons_with_real_gui(self):
        panel = self.gui.metrics_panel
        for level in ("ALERT", "WARNING", "DROWSY"):
            self.gui._on_test_status(level)
            self.assertNotEqual(panel.lbl_ear_val.cget("text"), "N/A")
            self.assertNotEqual(panel.lbl_mar_val.cget("text"), "N/A")
            self.assertNotEqual(panel.lbl_pitch_val.cget("text"), "N/A")
            self.assertNotEqual(panel.lbl_yaw_val.cget("text"), "N/A")
            self.assertNotEqual(panel.lbl_roll_val.cget("text"), "N/A")


if __name__ == "__main__":
    unittest.main(verbosity=2)
