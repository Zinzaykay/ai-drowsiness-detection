"""
Unit tests for AppController AI pipeline:
- DrowsinessPredictor safe initialization & error handling
- Rolling buffer (deque with window_size, REAL_FEATURE_COLUMNS order, NaN/Inf/missing filtering)
- Preprocessing synchronization (roll % 360.0)
- Predictor invocation (label 0 -> ALERT, label 1 -> DROWSY)
- AlertManager.handle_status() integration
- Camera stop / face loss buffer reset
"""

import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai.dataset import REAL_FEATURE_COLUMNS
from app.controller import AppController


def _make_frame_result(
    ear=0.30,
    mar=0.20,
    pitch=2.0,
    yaw=-3.0,
    roll=-10.0,
    has_face=True,
):
    return {
        "frame": "dummy_frame",
        "has_face": has_face,
        "ear": ear,
        "mar": mar,
        "pitch": pitch,
        "yaw": yaw,
        "roll": roll,
        "error": None,
    }


def _record_confirmed_yawn(detector, start):
    detector.update(0.70, timestamp=start)
    detector.update(0.70, timestamp=start + 0.60)
    detector.update(0.30, timestamp=start + 0.60)
    detector.update(0.30, timestamp=start + 1.10)


class TestAppControllerAIPipeline(unittest.TestCase):
    """Kiểm thử luồng xử lý AI trong AppController bằng dữ liệu giả lập."""

    def setUp(self):
        self.mock_gui = MagicMock()
        self.mock_alert_cls_patcher = patch("app.controller.AlertManager")
        self.mock_alert_cls = self.mock_alert_cls_patcher.start()
        self.mock_alert = self.mock_alert_cls.return_value

        self.controller = AppController(gui=self.mock_gui)
        self.assertIsNotNone(self.controller.predictor, "Model thật phải được nạp thành công")
        self.window_size = self.controller.predictor.window_size
        self.assertEqual(self.window_size, 30)

    def tearDown(self):
        self.mock_alert_cls_patcher.stop()

    def test_buffer_under_30_frames_does_not_call_predictor(self):
        """Buffer chưa đủ 30 frame: không gọi Predictor và không gọi AlertManager."""
        with patch.object(self.controller.predictor, "predict", wraps=self.controller.predictor.predict) as spy_predict:
            for _ in range(self.window_size - 1):
                self.controller.process_frame(_make_frame_result())

            self.assertEqual(len(self.controller._feature_buffer), self.window_size - 1)
            spy_predict.assert_not_called()
            self.mock_alert.handle_status.assert_not_called()

    def test_buffer_reaches_30_frames_calls_predictor_and_normalizes_roll(self):
        """Buffer đủ 30 frame: gọi Predictor với đúng thứ tự REAL_FEATURE_COLUMNS và roll % 360.0."""
        with patch.object(self.controller.predictor, "predict", return_value=(0, 0.12)) as mock_predict:
            for i in range(self.window_size):
                self.controller.process_frame(_make_frame_result(roll=-10.0 + i))

            self.assertEqual(len(self.controller._feature_buffer), self.window_size)
            mock_predict.assert_called_once()
            window_arg = mock_predict.call_args[0][0]
            self.assertEqual(len(window_arg), self.window_size)
            # Kiểm tra phần tử đầu tiên: roll=-10.0 -> 350.0, đúng thứ tự REAL_FEATURE_COLUMNS
            self.assertEqual(REAL_FEATURE_COLUMNS, ["ear", "mar", "pitch", "yaw", "roll"])
            self.assertEqual(window_arg[0], [0.30, 0.20, 2.0, -3.0, 350.0])

    def test_missing_feature_not_added_and_resets_buffer(self):
        """Thiếu một trong 5 đặc trưng: không đưa vào buffer và reset buffer."""
        for _ in range(5):
            self.controller.process_frame(_make_frame_result())
        self.assertEqual(len(self.controller._feature_buffer), 5)

        self.controller.process_frame(_make_frame_result(mar=None))
        self.assertEqual(len(self.controller._feature_buffer), 0)

    def test_nan_or_inf_not_added_and_resets_buffer(self):
        """Có NaN hoặc Inf: không đưa vào buffer và reset buffer."""
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            for _ in range(4):
                self.controller.process_frame(_make_frame_result())
            self.assertEqual(len(self.controller._feature_buffer), 4)

            self.controller.process_frame(_make_frame_result(pitch=bad_val))
            self.assertEqual(len(self.controller._feature_buffer), 0)

    def test_face_loss_resets_buffer(self):
        """Mất khuôn mặt: reset buffer."""
        for _ in range(10):
            self.controller.process_frame(_make_frame_result())
        self.assertEqual(len(self.controller._feature_buffer), 10)

        self.controller.process_frame(_make_frame_result(has_face=False))
        self.assertEqual(len(self.controller._feature_buffer), 0)
        self.mock_alert.handle_status.assert_not_called()

    def test_predictor_label_0_sets_alert_and_calls_alert_manager(self):
        """Predictor trả label 0 -> trạng thái ALERT và gọi alert_manager.handle_status('ALERT')."""
        with patch.object(self.controller.predictor, "predict", return_value=(0, 0.15)):
            for _ in range(self.window_size):
                self.controller.process_frame(_make_frame_result())

        self.assertEqual(self.controller.current_status, "ALERT")
        status_kwargs = self.mock_gui.update_status.call_args.kwargs
        self.assertEqual(status_kwargs["status_type"], "ALERT")
        self.assertIn("15.0%", status_kwargs["advice_text"])
        self.mock_alert.handle_status.assert_called_once_with("ALERT")

    def test_high_predictor_score_respects_state_machine_hold_before_drowsy(self):
        """A high model score does not bypass the configured state-machine hold."""
        with patch.object(self.controller.predictor, "predict", return_value=(1, 0.88)):
            for _ in range(self.window_size):
                self.controller.process_frame(_make_frame_result())

        self.assertEqual(self.controller.current_status, "ALERT")
        status_kwargs = self.mock_gui.update_status.call_args.kwargs
        self.assertEqual(status_kwargs["status_type"], "ALERT")
        self.assertIn("88.0%", status_kwargs["advice_text"])
        self.mock_alert.handle_status.assert_called_once_with("ALERT")

    def test_predictor_exception_does_not_crash(self):
        """Lỗi khi gọi predictor.predict không làm crash GUI hoặc polling loop."""
        with patch.object(self.controller.predictor, "predict", side_effect=RuntimeError("predict boom")):
            for _ in range(self.window_size):
                self.controller.process_frame(_make_frame_result())

        status_kwargs = self.mock_gui.update_status.call_args.kwargs
        self.assertEqual(status_kwargs["status_type"], "WARNING")
        self.assertIn("Lỗi dự đoán AI", status_kwargs["status_text"])

    def test_single_yawn_does_not_add_warning_evidence_and_mar_is_capped_for_rf(self):
        """A confirmed yawn is logged once; its high MAR cannot inflate the RF window."""
        _record_confirmed_yawn(self.controller.yawn_detector, time.monotonic() - 3.0)

        with patch.object(self.controller.predictor, "predict", return_value=(0, 0.32)) as mock_predict, \
             patch.object(self.controller.state_machine, "update", wraps=self.controller.state_machine.update) as mock_update:
            for _ in range(self.window_size):
                self.controller.process_frame(_make_frame_result(ear=0.08, mar=0.90))

        mock_predict.assert_called_once()
        mock_update.assert_called_once_with(0.32)
        self.assertEqual(self.controller.current_status, "ALERT")
        model_window = mock_predict.call_args.args[0]
        self.assertTrue(all(row[1] == 0.35 for row in model_window))
        self.assertTrue(all(row[0] == 0.08 for row in model_window))
        self.assertEqual(self.controller.yawn_detector.count(90.0), 1)

    def test_three_yawns_support_warning_but_never_raise_score_to_drowsy_threshold(self):
        now = time.monotonic()
        for start in (now - 75.0, now - 40.0, now - 5.0):
            _record_confirmed_yawn(self.controller.yawn_detector, start)
        self.assertEqual(self.controller.yawn_detector.count(90.0), 3)

        with patch.object(self.controller.predictor, "predict", return_value=(0, 0.32)), \
             patch.object(self.controller.state_machine, "update", wraps=self.controller.state_machine.update) as mock_update:
            for _ in range(self.window_size):
                self.controller.process_frame(_make_frame_result())

        mock_update.assert_called_once_with(0.45)
        self.assertLess(mock_update.call_args.args[0], 0.70)
        self.assertEqual(self.controller.current_status, "ALERT")

    def test_sustained_eye_closure_and_rf_score_can_reach_drowsy_through_holds(self):
        ticks = iter(index * 0.1 for index in range(100))
        fake_clock = SimpleNamespace(monotonic=lambda: next(ticks))

        with patch("app.state_machine.time", fake_clock), \
             patch.object(self.controller.predictor, "predict", return_value=(1, 0.65)):
            for _ in range(self.window_size + 30):
                self.controller.process_frame(_make_frame_result(ear=0.08, mar=0.20))

        self.assertEqual(self.controller.current_status, "DROWSY")
        self.assertAlmostEqual(self.controller.last_drowsy_score, 0.65)
        self.assertEqual(self.controller.state_machine.last_transition, ("WARNING", "DROWSY"))
        self.assertIn("Hỗ trợ PERCLOS: 100%", self.mock_gui.update_status.call_args.kwargs["advice_text"])

    def test_stop_camera_resets_buffer(self):
        """Tắt camera: buffer được reset."""
        for _ in range(12):
            self.controller.process_frame(_make_frame_result())
        self.assertEqual(len(self.controller._feature_buffer), 12)

        self.controller.stop_camera()
        self.assertEqual(len(self.controller._feature_buffer), 0)

    def test_missing_model_does_not_crash_app(self):
        """Model không load được: App không crash và thông báo AI chưa khả dụng."""
        gui = MagicMock()
        ctrl = AppController(gui=gui, model_path="ai/model/non_existent_model.joblib")
        self.assertIsNone(ctrl.predictor)
        self.assertIsNotNone(ctrl.predictor_error)
        gui.add_alert_log.assert_called()

        # process_frame vẫn hoạt động bình thường, cập nhật metrics và báo AI chưa khả dụng
        ctrl.process_frame(_make_frame_result())
        gui.update_metrics.assert_called_once()
        status_kwargs = gui.update_status.call_args.kwargs
        self.assertEqual(status_kwargs["status_type"], "WARNING")
        self.assertIn("AI chưa khả dụng", status_kwargs["status_text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
