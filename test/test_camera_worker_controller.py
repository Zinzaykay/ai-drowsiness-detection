"""
Unit tests for TASK 2: CameraWorker <-> AppController integration & Camera Lifecycle.
Tests queue communication, 5-feature validation, rolling buffer, predictor invocation,
camera start/stop/restart/disconnect/open-failure, no duplicate workers, and non-blocking GUI.
"""

import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.controller import AppController
from app.workers.camera_worker import CameraWorker


def _make_fake_landmarks(num_landmarks: int = 468):
    return [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(num_landmarks)]


def _make_mock_camera(
    start_ok: bool = True,
    has_face: bool = True,
    ear: float = 0.30,
    mar: float = 0.20,
    head_pose=(3.0, -2.0, 355.0),
    read_delay: float = 0.0,
):
    cam = MagicMock()
    cam.start.return_value = start_ok
    frame = np.zeros((480, 640, 3), dtype=np.uint8)

    def _read_frame():
        if read_delay > 0:
            time.sleep(read_delay)
        return frame.copy()

    cam.read_frame.side_effect = _read_frame
    cam.face_detector.convert_brg_to_rgb.return_value = frame
    cam.face_detector.convert_to_mediapipe_image.return_value = MagicMock()
    cam.landmarker.detect_for_video.return_value = MagicMock()
    cam.calculate_fps.return_value = 30.0

    landmarks = _make_fake_landmarks() if has_face else None

    def _if_detect_face(_result, _frame):
        cam.face_detector.face_landmarks = landmarks

    cam.face_detector.if_detect_face.side_effect = _if_detect_face
    cam.face_detector.face_landmarks = landmarks
    cam.get_ear.return_value = ear
    cam.get_mar.return_value = mar
    cam.get_yaw_pitch_roll.return_value = head_pose
    return cam


class TestCameraWorkerControllerIntegration(unittest.TestCase):
    """Kiểm thử giao tiếp queue, rolling buffer, và vòng đời camera giữa Worker & Controller."""

    def setUp(self):
        self.mock_gui = MagicMock()
        self.mock_gui.after.return_value = "after_id_1"
        self.sessions_dir = tempfile.TemporaryDirectory()
        self.alert_patcher = patch("app.controller.AlertManager")
        self.mock_alert_cls = self.alert_patcher.start()
        self.controller = AppController(gui=self.mock_gui, sessions_dir=self.sessions_dir.name)
        self.assertIsNotNone(self.controller.predictor)

    def tearDown(self):
        if self.controller.is_camera_running or self.controller._camera_worker is not None:
            self.controller.stop_camera()
        self.alert_patcher.stop()
        self.sessions_dir.cleanup()

    def test_worker_sends_valid_5_features_via_queue_to_controller(self):
        """Worker gửi dict đủ 5 đặc trưng qua queue; Controller nhận, validate và tăng buffer."""
        worker = CameraWorker(result_queue=self.controller._result_queue)
        worker._camera = _make_mock_camera(
            has_face=True, ear=0.32, mar=0.18, head_pose=(4.0, -5.0, 350.0)
        )

        # Worker xử lý 1 frame và đẩy vào queue
        res = worker._process_frame()
        worker._enqueue_result(res)

        # Controller poll queue 1 lần
        self.controller.is_camera_running = True
        self.controller._poll_camera_queue()

        self.assertEqual(len(self.controller._feature_buffer), 1)
        self.assertEqual(self.controller._feature_buffer[0], [0.32, 0.18, 4.0, -5.0, 350.0])

        # Poll lần 2 khi queue rỗng: không xử lý trùng frame cũ
        self.controller._poll_camera_queue()
        self.assertEqual(len(self.controller._feature_buffer), 1)

    def test_buffer_increments_and_calls_predictor_at_30_frames(self):
        """Buffer tăng từng frame và chỉ gọi Predictor khi đạt đủ 30 frames."""
        worker = CameraWorker(result_queue=self.controller._result_queue)
        worker._camera = _make_mock_camera(has_face=True)
        self.controller.is_camera_running = True

        with patch.object(self.controller.predictor, "predict", return_value=(0, 0.1)) as mock_predict:
            for expected_len in range(1, 30):
                worker._enqueue_result(worker._process_frame())
                self.controller._poll_camera_queue()
                self.assertEqual(len(self.controller._feature_buffer), expected_len)
                mock_predict.assert_not_called()

            # Frame thứ 30
            worker._enqueue_result(worker._process_frame())
            self.controller._poll_camera_queue()
            self.assertEqual(len(self.controller._feature_buffer), 30)
            mock_predict.assert_called_once()

    def test_buffer_resets_on_face_loss_and_nan_inf(self):
        """Buffer reset khi mất khuôn mặt hoặc có dữ liệu NaN/Inf từ Worker."""
        worker = CameraWorker(result_queue=self.controller._result_queue)
        cam = _make_mock_camera(has_face=True)
        worker._camera = cam
        self.controller.is_camera_running = True

        for _ in range(5):
            worker._enqueue_result(worker._process_frame())
            self.controller._poll_camera_queue()
        self.assertEqual(len(self.controller._feature_buffer), 5)

        # Mất khuôn mặt
        cam.face_detector.if_detect_face.side_effect = lambda _r, _f: setattr(
            cam.face_detector, "face_landmarks", None
        )
        worker._enqueue_result(worker._process_frame())
        self.controller._poll_camera_queue()
        self.assertEqual(len(self.controller._feature_buffer), 0)

        # Có lại khuôn mặt, tích lũy 3 frame rồi gặp NaN
        cam.face_detector.if_detect_face.side_effect = lambda _r, _f: setattr(
            cam.face_detector, "face_landmarks", _make_fake_landmarks()
        )
        for _ in range(3):
            worker._enqueue_result(worker._process_frame())
            self.controller._poll_camera_queue()
        self.assertEqual(len(self.controller._feature_buffer), 3)

        cam.get_mar.return_value = float("nan")
        worker._enqueue_result(worker._process_frame())
        self.controller._poll_camera_queue()
        self.assertEqual(len(self.controller._feature_buffer), 0)

    def test_start_stop_restart_no_duplicate_workers(self):
        """Start 2 lần không tạo worker trùng; Stop rồi Start lại tạo worker mới sạch sẽ."""
        created_workers = []

        class FakeWorker:
            MAX_QUEUE_SIZE = 2

            def __init__(self, camera_index=0, result_queue=None):
                self.camera_index = camera_index
                self.result_queue = result_queue
                self._running = False
                self.stop_called = False
                created_workers.append(self)

            def start(self):
                self._running = True

            def stop(self, timeout=2.0):
                self.stop_called = True
                self._running = False

            def is_running(self):
                return self._running

        with patch("app.controller.CameraWorker", FakeWorker):
            self.controller.start_camera()
            self.controller.start_camera()  # Gọi lần 2 khi đang chạy
            self.assertEqual(len(created_workers), 1)
            self.assertTrue(self.controller.is_camera_running)

            self.controller.stop_camera()
            self.assertTrue(created_workers[0].stop_called)
            self.assertFalse(self.controller.is_camera_running)
            self.assertIsNone(self.controller._camera_worker)

            # Start lại sau khi stop
            self.controller.start_camera()
            self.assertEqual(len(created_workers), 2)
            self.assertTrue(created_workers[1].is_running())

    def test_camera_open_failure_stops_controller_cleanly(self):
        """Khi camera không mở được, Worker gửi lỗi qua queue và Controller dừng camera."""
        fail_cam = _make_mock_camera(start_ok=False)

        with patch("app.workers.camera_worker.Camera", return_value=fail_cam):
            self.controller.start_camera()
            # Chờ worker thread đẩy lỗi vào queue
            deadline = time.time() + 2.0
            while self.controller._result_queue.empty() and time.time() < deadline:
                time.sleep(0.01)

            self.controller._poll_camera_queue()

        self.assertFalse(self.controller.is_camera_running)
        self.assertIsNone(self.controller._camera_worker)
        self.mock_gui.set_camera_state.assert_called_with(False)
        self.assertEqual(list(Path(self.sessions_dir.name).glob("*.csv")), [])

    def test_successful_start_and_restart_create_closed_non_overwritten_sessions(self):
        workers = []

        class FrameWorker:
            MAX_QUEUE_SIZE = 2

            def __init__(self, camera_index=0, result_queue=None):
                self.result_queue = result_queue
                self._running = False
                workers.append(self)

            def start(self):
                self._running = True
                self.result_queue.put({
                    "frame": "first-frame",
                    "has_face": False,
                    "error": None,
                })

            def stop(self, timeout=2.0):
                self._running = False

            def is_running(self):
                return self._running

        with patch("app.controller.CameraWorker", FrameWorker):
            self.controller.start_camera()
            first_path = self.controller.session_logger.current_file_path
            self.assertIsNotNone(first_path)
            self.assertTrue(first_path.exists())
            self.controller.stop_camera()
            self.assertFalse(self.controller.session_logger.is_active)

            self.controller.start_camera()
            second_path = self.controller.session_logger.current_file_path
            self.assertIsNotNone(second_path)
            self.assertTrue(second_path.exists())
            self.assertNotEqual(first_path, second_path)
            self.controller.stop_camera()

        self.assertTrue(first_path.exists())
        self.assertTrue(second_path.exists())
        self.assertFalse(self.controller.session_logger.is_active)

    def test_camera_disconnect_emits_error_and_stops_cleanly(self):
        """Khi camera disconnect (read_frame trả None liên tiếp), Worker báo lỗi và thoát."""
        cam = _make_mock_camera(start_ok=True)
        cam.read_frame.side_effect = lambda: None

        with patch("app.workers.camera_worker.Camera", return_value=cam), \
             patch.object(CameraWorker, "MAX_CONSECUTIVE_READ_FAILURES", 3):
            self.controller.start_camera()
            deadline = time.time() + 2.0
            while self.controller._result_queue.empty() and time.time() < deadline:
                time.sleep(0.01)

            self.controller._poll_camera_queue()

        self.assertFalse(self.controller.is_camera_running)
        self.assertIsNone(self.controller._camera_worker)
        cam.release.assert_called()

    def test_on_closing_stops_running_camera_and_destroys_gui(self):
        """Đóng ứng dụng khi camera đang chạy phải dừng worker và hủy polling an toàn."""
        cam = _make_mock_camera(start_ok=True, read_delay=0.02)

        with patch("app.workers.camera_worker.Camera", return_value=cam):
            self.controller.start_camera()
            self.assertTrue(self.controller.is_camera_running)
            self.controller.on_closing()

        self.assertFalse(self.controller.is_camera_running)
        self.assertIsNone(self.controller._camera_worker)
        self.mock_gui.after_cancel.assert_called()
        self.mock_gui.destroy.assert_called_once()

    def test_gui_not_blocked_during_slow_camera_processing(self):
        """start_camera() trả về ngay lập tức (< 50ms) dù read_frame() mất nhiều thời gian."""
        slow_cam = _make_mock_camera(start_ok=True, read_delay=0.25)

        with patch("app.workers.camera_worker.Camera", return_value=slow_cam):
            t0 = time.perf_counter()
            self.controller.start_camera()
            elapsed = time.perf_counter() - t0

            self.assertLess(elapsed, 0.05)
            self.assertEqual(threading.current_thread().name, "MainThread")
            self.controller.stop_camera()


if __name__ == "__main__":
    unittest.main(verbosity=2)
