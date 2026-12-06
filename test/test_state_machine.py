"""
Unit tests for DrowsinessStateMachine:
- Two separate thresholds (WARNING < DROWSY)
- Hysteresis recovery thresholds preventing flickering
- Monotonic real-time hold durations (independent of frame count)
- Sequential transition ALERT -> WARNING -> DROWSY (no sudden jump from ALERT to DROWSY)
- Recovery paths DROWSY -> WARNING -> ALERT and DROWSY -> ALERT
- Short blink / yawn / spike resistance
- Pause timers on missing/NaN score
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.state_machine import DrowsinessStateMachine


class TestDrowsinessStateMachine(unittest.TestCase):
    """Kiểm thử toàn diện cho máy trạng thái 3 cấp độ."""

    def setUp(self):
        self.sm = DrowsinessStateMachine(
            warning_enter_threshold=0.45,
            drowsy_enter_threshold=0.70,
            warning_exit_threshold=0.30,
            drowsy_exit_threshold=0.50,
            warning_hold_seconds=1.0,
            drowsy_hold_seconds=2.0,
            drowsy_recovery_seconds=1.5,
            warning_recovery_seconds=1.2,
        )

    def test_normal_blink_or_brief_spike_does_not_trigger_warning(self):
        """Chớp mắt bình thường / tăng score đột ngột trong vài frame không chuyển trạng thái."""
        self.assertEqual(self.sm.update(0.10, timestamp=0.0), "ALERT")
        # Tăng đột ngột lên 0.90 trong 0.5s (< warning_hold_seconds=1.0s)
        self.assertEqual(self.sm.update(0.90, timestamp=0.1), "ALERT")
        self.assertEqual(self.sm.update(0.90, timestamp=0.5), "ALERT")
        # Quay lại bình thường
        self.assertEqual(self.sm.update(0.15, timestamp=0.6), "ALERT")
        self.assertIsNone(self.sm.last_transition)

    def test_short_eye_closure_or_yawn_does_not_jump_straight_to_drowsy(self):
        """Nhắm mắt ngắn hoặc ngáp (~1.5s) không thể nhảy thẳng từ ALERT lên DROWSY."""
        # Bắt đầu ở 0.0s với score rất cao (0.85)
        self.assertEqual(self.sm.update(0.85, timestamp=0.0), "ALERT")
        self.assertEqual(self.sm.update(0.85, timestamp=0.9), "ALERT")
        # Đủ 1.0s -> phải đi qua WARNING trước, KHÔNG nhảy thẳng DROWSY
        self.assertEqual(self.sm.update(0.85, timestamp=1.0), "WARNING")
        self.assertEqual(self.sm.last_transition, ("ALERT", "WARNING"))
        # Sau thêm 0.8s (tổng ~1.8s) hồi phục xuống 0.15 -> vẫn chỉ tới WARNING, chưa bao giờ lên DROWSY
        self.assertEqual(self.sm.update(0.85, timestamp=1.5), "WARNING")
        self.assertEqual(self.sm.update(0.15, timestamp=1.8), "WARNING")

    def test_alert_to_warning_to_drowsy_requires_sustained_monotonic_time(self):
        """Chuyển ALERT -> WARNING -> DROWSY phụ thuộc thời gian thực, không phụ thuộc số frame."""
        # Nhiều frame trong thời gian ngắn (<1s) không đủ chuyển WARNING
        for i in range(50):
            t = i * 0.01  # tối đa 0.49s
            self.assertEqual(self.sm.update(0.80, timestamp=t), "ALERT")

        # Đủ 1.0s -> WARNING
        self.assertEqual(self.sm.update(0.80, timestamp=1.0), "WARNING")
        self.assertEqual(self.sm.last_transition, ("ALERT", "WARNING"))

        # Giữ >= 0.70 trong 1.9s nữa -> vẫn WARNING
        self.assertEqual(self.sm.update(0.80, timestamp=2.9), "WARNING")
        # Đủ 2.0s trong WARNING (t=3.0) -> DROWSY
        self.assertEqual(self.sm.update(0.80, timestamp=3.0), "DROWSY")
        self.assertEqual(self.sm.last_transition, ("WARNING", "DROWSY"))

    def test_drowsy_to_warning_to_alert_with_hysteresis_and_hold(self):
        """Chuyển DROWSY -> WARNING -> ALERT phải duy trì điều kiện hồi phục ổn định."""
        # Đưa lên DROWSY
        self.sm.update(0.85, timestamp=0.0)
        self.sm.update(0.85, timestamp=1.0)
        self.sm.update(0.85, timestamp=3.0)
        self.assertEqual(self.sm.state, "DROWSY")

        # Score giảm về 0.40 (< drowsy_exit=0.50, >= warning_exit=0.30)
        self.assertEqual(self.sm.update(0.40, timestamp=3.5), "DROWSY")
        self.assertEqual(self.sm.update(0.40, timestamp=4.9), "DROWSY")
        # Đủ 1.5s hồi phục (3.5 + 1.5 = 5.0) -> WARNING
        self.assertEqual(self.sm.update(0.40, timestamp=5.0), "WARNING")
        self.assertEqual(self.sm.last_transition, ("DROWSY", "WARNING"))

        # Score giảm tiếp xuống 0.10 (< warning_exit=0.30)
        self.assertEqual(self.sm.update(0.10, timestamp=5.2), "WARNING")
        self.assertEqual(self.sm.update(0.10, timestamp=6.3), "WARNING")
        # Đủ 1.2s hồi phục (5.2 + 1.2 = 6.4) -> ALERT
        self.assertEqual(self.sm.update(0.10, timestamp=6.4), "ALERT")
        self.assertEqual(self.sm.last_transition, ("WARNING", "ALERT"))

    def test_drowsy_direct_recovery_to_alert_when_sustained_low(self):
        """Khi từ DROWSY tỉnh táo hẳn (< warning_exit) đủ lâu, có thể hạ DROWSY -> ALERT."""
        self.sm.update(0.85, timestamp=0.0)
        self.sm.update(0.85, timestamp=1.0)
        self.sm.update(0.85, timestamp=3.0)
        self.assertEqual(self.sm.state, "DROWSY")

        self.assertEqual(self.sm.update(0.10, timestamp=4.0), "DROWSY")
        self.assertEqual(self.sm.update(0.10, timestamp=5.4), "DROWSY")
        self.assertEqual(self.sm.update(0.10, timestamp=5.5), "ALERT")
        self.assertEqual(self.sm.last_transition, ("DROWSY", "ALERT"))

    def test_oscillation_around_thresholds_does_not_flicker(self):
        """Score dao động liên tục quanh ngưỡng không làm trạng thái nhấp nháy."""
        # 1. Dao động quanh ngưỡng WARNING (0.40 <-> 0.50) từ ALERT
        t = 0.0
        for step in range(20):
            score = 0.50 if step % 2 == 0 else 0.40
            self.assertEqual(self.sm.update(score, timestamp=t), "ALERT")
            t += 0.3

        # 2. Vào WARNING rồi dao động trong vùng đệm [0.32, 0.68] -> giữ ổn định WARNING
        self.sm.update(0.55, timestamp=10.0)
        self.assertEqual(self.sm.update(0.55, timestamp=11.0), "WARNING")
        for step in range(20):
            score = 0.68 if step % 2 == 0 else 0.32
            self.assertEqual(self.sm.update(score, timestamp=11.5 + step * 0.3), "WARNING")

        # 3. Vào DROWSY rồi dao động quanh drowsy_enter [0.55, 0.78] -> giữ ổn định DROWSY
        self.sm.update(0.75, timestamp=20.0)
        self.assertEqual(self.sm.update(0.75, timestamp=22.0), "DROWSY")
        for step in range(20):
            score = 0.78 if step % 2 == 0 else 0.55
            self.assertEqual(self.sm.update(score, timestamp=22.5 + step * 0.3), "DROWSY")

    def test_pause_timers_and_invalid_scores(self):
        """Mất khuôn mặt hoặc score NaN/None phải hủy timer đang chờ nhưng giữ trạng thái."""
        self.sm.update(0.60, timestamp=0.0)
        self.assertEqual(self.sm.pending_target, "WARNING")

        # Pause khi mất khuôn mặt
        self.sm.pause_timers()
        self.assertIsNone(self.sm.pending_target)
        self.assertEqual(self.sm.state, "ALERT")

        # Tiếp tục ở t=10.0 không bị tính gộp 10s trước đó
        self.assertEqual(self.sm.update(0.60, timestamp=10.0), "ALERT")
        self.assertEqual(self.sm.update(float("nan"), timestamp=10.5), "ALERT")
        self.assertIsNone(self.sm.pending_target)

    def test_invalid_threshold_config_raises(self):
        with self.assertRaises(ValueError):
            DrowsinessStateMachine(warning_enter_threshold=0.8, drowsy_enter_threshold=0.6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
