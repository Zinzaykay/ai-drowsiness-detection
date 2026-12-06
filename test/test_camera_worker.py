"""
Unit tests for CameraWorker 5-feature extraction and CameraWorker -> AppController integration.
Uses mocked Camera and landmarks so tests do not depend on a physical webcam.
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2 as cv
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.controller import AppController
from app.workers.camera_worker import CameraWorker
from detection.feature_extractor.head_pose_extractor import Head_Pose_Extractor


def _make_fake_landmarks(num_landmarks: int = 468):
    """Tạo danh sách landmark giả lập tương thích MediaPipe Face Landmarker."""
    return [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(num_landmarks)]


def _make_mock_camera(
    has_face: bool = True,
    ear: float = 0.28,
    mar: float = 0.22,
    head_pose=(4.5, -6.0, 355.0),
):
    """Tạo đối tượng Camera giả lập cho CameraWorker."""
    cam = MagicMock()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    cam.read_frame.return_value = frame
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


class TestCameraWorkerFeatures(unittest.TestCase):
    """Kiểm thử trích xuất 5 đặc trưng và xử lý lỗi trong CameraWorker."""

    def test_process_frame_with_face_returns_all_5_features(self):
        """Có khuôn mặt: Worker trả đủ 5 đặc trưng EAR, MAR, Pitch, Yaw, Roll."""
        worker = CameraWorker()
        worker._camera = _make_mock_camera(
            has_face=True,
            ear=0.31,
            mar=0.19,
            head_pose=(5.0, -4.0, 352.0),
        )

        result = worker._process_frame()

        self.assertIsNotNone(result)
        self.assertTrue(result["has_face"])
        self.assertIsNone(result["error"])
        self.assertAlmostEqual(result["ear"], 0.31)
        self.assertAlmostEqual(result["mar"], 0.19)
        self.assertAlmostEqual(result["pitch"], 5.0)
        self.assertAlmostEqual(result["yaw"], -4.0)
        self.assertAlmostEqual(result["roll"], 352.0)

    def test_process_frame_without_face_returns_none_for_all_5_features(self):
        """Không có khuôn mặt: cả 5 đặc trưng đều phải là None."""
        worker = CameraWorker()
        worker._camera = _make_mock_camera(has_face=False)

        result = worker._process_frame()

        self.assertIsNotNone(result)
        self.assertFalse(result["has_face"])
        self.assertIsNone(result["landmarks"])
        self.assertIsNone(result["ear"])
        self.assertIsNone(result["mar"])
        self.assertIsNone(result["pitch"])
        self.assertIsNone(result["yaw"])
        self.assertIsNone(result["roll"])
        self.assertIsNone(result["error"])

    def test_nan_and_inf_features_are_sanitized_to_none(self):
        """Đặc trưng NaN hoặc Inf được chuyển an toàn thành None, không crash."""
        worker = CameraWorker()
        worker._camera = _make_mock_camera(
            has_face=True,
            ear=float("nan"),
            mar=float("inf"),
            head_pose=(float("-inf"), 2.0, float("nan")),
        )

        result = worker._process_frame()

        self.assertIsNotNone(result)
        self.assertTrue(result["has_face"])
        self.assertIsNone(result["ear"])
        self.assertIsNone(result["mar"])
        self.assertIsNone(result["pitch"])
        self.assertAlmostEqual(result["yaw"], 2.0)
        self.assertIsNone(result["roll"])

    def test_solvepnp_error_handled_safely_without_crashing(self):
        """Lỗi solvePnP (cv.error) được xử lý an toàn, pitch/yaw/roll về None, EAR/MAR giữ nguyên."""
        worker = CameraWorker()
        cam = _make_mock_camera(has_face=True, ear=0.29, mar=0.21)
        cam.get_yaw_pitch_roll.side_effect = cv.error("solvePnP failed")
        worker._camera = cam

        result = worker._process_frame()

        self.assertIsNotNone(result)
        self.assertTrue(result["has_face"])
        self.assertAlmostEqual(result["ear"], 0.29)
        self.assertAlmostEqual(result["mar"], 0.21)
        self.assertIsNone(result["pitch"])
        self.assertIsNone(result["yaw"])
        self.assertIsNone(result["roll"])
        self.assertIsNone(result["error"])

    def test_head_pose_extractor_handles_solvepnp_cv_error(self):
        """Head_Pose_Extractor.calculate_head_pose trả về NaN khi cv.solvePnP ném cv.error."""
        extractor = Head_Pose_Extractor()
        landmarks = _make_fake_landmarks()

        with patch("detection.feature_extractor.head_pose_extractor.cv.solvePnP", side_effect=cv.error("bad pnp")):
            pitch, yaw, roll = extractor.calculate_head_pose(landmarks, 640, 480)

        self.assertTrue(np.isnan(pitch))
        self.assertTrue(np.isnan(yaw))
        self.assertTrue(np.isnan(roll))


class TestWorkerToControllerIntegration(unittest.TestCase):
    """Kiểm thử luồng tích hợp CameraWorker._process_frame() -> AppController.process_frame()."""

    def setUp(self):
        self.mock_gui = MagicMock()
        self.alert_patcher = patch("app.controller.AlertManager")
        self.mock_alert_cls = self.alert_patcher.start()
        self.controller = AppController(gui=self.mock_gui)
        self.assertIsNotNone(self.controller.predictor)

    def tearDown(self):
        self.alert_patcher.stop()

    def test_worker_to_controller_30_frames_triggers_predictor(self):
        """Controller nhận đủ 5 đặc trưng từ Worker, tích lũy 30 frame và gọi Predictor."""
        worker = CameraWorker()
        worker._camera = _make_mock_camera(
            has_face=True,
            ear=0.30,
            mar=0.20,
            head_pose=(3.0, -2.0, 358.0),
        )

        with patch.object(self.controller.predictor, "predict", return_value=(0, 0.1)) as mock_predict:
            for _ in range(29):
                frame_result = worker._process_frame()
                self.controller.process_frame(frame_result)

            self.assertEqual(len(self.controller._feature_buffer), 29)
            mock_predict.assert_not_called()

            # Frame thứ 30 kích hoạt Predictor
            frame_result = worker._process_frame()
            self.controller.process_frame(frame_result)

            self.assertEqual(len(self.controller._feature_buffer), 30)
            mock_predict.assert_called_once()
            metrics_kwargs = self.mock_gui.update_metrics.call_args.kwargs
            self.assertAlmostEqual(metrics_kwargs["ear"], 0.30)
            self.assertAlmostEqual(metrics_kwargs["mar"], 0.20)
            self.assertAlmostEqual(metrics_kwargs["pitch"], 3.0)
            self.assertAlmostEqual(metrics_kwargs["yaw"], -2.0)
            self.assertAlmostEqual(metrics_kwargs["roll"], 358.0)

    def test_invalid_feature_from_worker_resets_controller_buffer(self):
        """Frame có đặc trưng lỗi từ Worker (ví dụ solvePnP lỗi) làm reset rolling buffer."""
        worker = CameraWorker()
        worker._camera = _make_mock_camera(has_face=True)

        for _ in range(5):
            self.controller.process_frame(worker._process_frame())
        self.assertEqual(len(self.controller._feature_buffer), 5)

        # Giả lập lỗi solvePnP ở frame tiếp theo
        worker._camera.get_yaw_pitch_roll.side_effect = cv.error("solvePnP error")
        self.controller.process_frame(worker._process_frame())

        self.assertEqual(len(self.controller._feature_buffer), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
