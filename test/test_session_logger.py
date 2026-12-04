"""
Unit tests for SessionCSVLogger:
- Creates logs/sessions/session_YYYYMMDD_HHMMSS.csv
- Never overwrites previous session files
- Writes all 12 required columns accurately
- Non-blocking queue-based background writer flushes and closes cleanly
- Handles missing/None/NaN metrics and no-face events safely
"""

import csv
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.logger import CSV_COLUMNS, SessionCSVLogger


class TestSessionCSVLogger(unittest.TestCase):
    """Kiểm thử module ghi log CSV theo phiên chạy camera."""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.sessions_dir = Path(self.tmp_dir.name) / "sessions"
        self.logger = SessionCSVLogger(sessions_dir=self.sessions_dir)

    def tearDown(self):
        self.logger.stop_session(timeout=2.0)
        self.tmp_dir.cleanup()

    def test_session_file_naming_and_no_overwrite(self):
        """Mỗi phiên tạo file session_YYYYMMDD_HHMMSS.csv riêng và không ghi đè."""
        fixed_dt = datetime(2026, 12, 3, 14, 5, 30)
        path1 = self.logger.start_session(session_time=fixed_dt)
        self.assertEqual(path1.name, "session_20261203_140530.csv")
        self.logger.log_record(
            drowsy_score=0.12,
            predicted_label="ALERT",
            ear=0.31,
            mar=0.18,
            pitch=1.5,
            yaw=-2.0,
            roll=3.0,
            current_state="ALERT",
            event_label="NORMAL",
            face_detected=True,
        )
        self.logger.stop_session()

        # Bắt đầu phiên thứ 2 cùng giây không ghi đè file thứ 1
        path2 = self.logger.start_session(session_time=fixed_dt)
        self.assertNotEqual(path1, path2)
        self.assertTrue(path1.exists())
        self.assertTrue(path2.exists())
        self.logger.stop_session()

        with open(path1, newline="", encoding="utf-8") as f:
            rows1 = list(csv.reader(f))
        self.assertEqual(len(rows1), 2)

    def test_csv_columns_and_data_integrity_after_stop(self):
        """Đóng phiên phải flush toàn bộ dữ liệu với đúng 12 cột và xử lý None/NaN."""
        csv_path = self.logger.start_session()
        start = time.perf_counter()

        for i in range(5):
            ok = self.logger.log_record(
                drowsy_score=0.1 * i,
                predicted_label="ALERT" if i < 3 else "DROWSY",
                ear=0.30 - 0.02 * i,
                mar=0.20 + 0.05 * i,
                pitch=2.0 + i,
                yaw=-1.0,
                roll=0.5,
                current_state="ALERT" if i < 3 else "WARNING",
                event_label="YAWN",
                face_detected=True,
            )
            self.assertTrue(ok)

        # Bản ghi mất khuôn mặt / thiếu dữ liệu / NaN
        self.logger.log_record(
            drowsy_score=None,
            predicted_label=None,
            ear=float("nan"),
            mar=None,
            pitch=None,
            yaw=None,
            roll=None,
            current_state="WARNING",
            event_label="UNKNOWN",
            face_detected=False,
        )
        enqueue_elapsed = time.perf_counter() - start
        self.assertLess(enqueue_elapsed, 0.05)

        closed_path = self.logger.stop_session(timeout=2.0)
        self.assertEqual(closed_path, csv_path)
        self.assertFalse(self.logger.is_active)

        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = list(csv.DictReader(f))

        self.assertEqual(len(reader), 6)
        self.assertEqual(tuple(reader[0].keys()), CSV_COLUMNS)

        first = reader[0]
        self.assertEqual(first["predicted_label"], "ALERT")
        self.assertEqual(first["current_state"], "ALERT")
        self.assertEqual(first["event_label"], "YAWN")
        self.assertEqual(first["face_detected"], "True")
        self.assertGreaterEqual(float(first["elapsed_seconds"]), 0.0)

        no_face_row = reader[-1]
        self.assertEqual(no_face_row["drowsy_score"], "")
        self.assertEqual(no_face_row["predicted_label"], "")
        self.assertEqual(no_face_row["ear"], "")
        self.assertEqual(no_face_row["face_detected"], "False")
        self.assertEqual(no_face_row["current_state"], "WARNING")

    def test_log_when_inactive_returns_false(self):
        self.assertFalse(self.logger.log_record(current_state="ALERT"))
        self.assertIsNone(self.logger.stop_session())


if __name__ == "__main__":
    unittest.main(verbosity=2)
