"""
DrowsinessStateMachine Module - AI Drowsiness Detection System.
Triển khai máy trạng thái 3 cấp độ: ALERT -> WARNING -> DROWSY.

Đặc điểm thiết kế:
- Kết hợp Drowsiness Score (score thô từ Random Forest trong [0.0, 1.0])
  với thời gian duy trì điều kiện theo đồng hồ thời gian thực (time.monotonic()).
- Có ngưỡng kích hoạt riêng cho WARNING và DROWSY (WARNING < DROWSY).
- Có hysteresis (ngưỡng hồi phục thấp hơn ngưỡng kích hoạt) để chống nhấp nháy.
- Không nhảy trạng thái chỉ vì score tăng đột ngột trong một vài frame.
- Buộc đi tuần tự qua WARNING khi tăng mức từ ALERT lên DROWSY.
"""

import math
import time
from typing import Optional

from app import app_config


VALID_STATES = ("ALERT", "WARNING", "DROWSY")


class DrowsinessStateMachine:
    """Máy trạng thái 3 cấp độ phát hiện buồn ngủ với hysteresis và hold timer."""

    def __init__(
        self,
        warning_enter_threshold: Optional[float] = None,
        drowsy_enter_threshold: Optional[float] = None,
        warning_exit_threshold: Optional[float] = None,
        drowsy_exit_threshold: Optional[float] = None,
        warning_hold_seconds: Optional[float] = None,
        drowsy_hold_seconds: Optional[float] = None,
        drowsy_recovery_seconds: Optional[float] = None,
        warning_recovery_seconds: Optional[float] = None,
    ):
        cfg = app_config.STATE_MACHINE_CONFIG

        self.warning_enter_threshold = float(
            cfg["WARNING_ENTER_THRESHOLD"] if warning_enter_threshold is None else warning_enter_threshold
        )
        self.drowsy_enter_threshold = float(
            cfg["DROWSY_ENTER_THRESHOLD"] if drowsy_enter_threshold is None else drowsy_enter_threshold
        )
        self.warning_exit_threshold = float(
            cfg["WARNING_EXIT_THRESHOLD"] if warning_exit_threshold is None else warning_exit_threshold
        )
        self.drowsy_exit_threshold = float(
            cfg["DROWSY_EXIT_THRESHOLD"] if drowsy_exit_threshold is None else drowsy_exit_threshold
        )

        self.warning_hold_seconds = float(
            cfg["WARNING_HOLD_SECONDS"] if warning_hold_seconds is None else warning_hold_seconds
        )
        self.drowsy_hold_seconds = float(
            cfg["DROWSY_HOLD_SECONDS"] if drowsy_hold_seconds is None else drowsy_hold_seconds
        )
        self.drowsy_recovery_seconds = float(
            cfg["DROWSY_RECOVERY_SECONDS"] if drowsy_recovery_seconds is None else drowsy_recovery_seconds
        )
        self.warning_recovery_seconds = float(
            cfg["WARNING_RECOVERY_SECONDS"] if warning_recovery_seconds is None else warning_recovery_seconds
        )

        self._validate_config()

        self.state: str = "ALERT"
        self.last_transition: Optional[tuple[str, str]] = None
        self.pending_target: Optional[str] = None
        self.pending_elapsed: float = 0.0

        # Các mốc thời gian monotonic cho điều kiện tăng mức / hồi phục
        self._upward_since: Optional[float] = None
        self._downward_since: Optional[float] = None
        self._full_recovery_since: Optional[float] = None

    def _validate_config(self) -> None:
        """Kiểm tra tính hợp lệ của các ngưỡng và thời gian duy trì."""
        if not (0.0 <= self.warning_exit_threshold < self.warning_enter_threshold < self.drowsy_enter_threshold <= 1.0):
            raise ValueError(
                "Ngưỡng không hợp lệ: cần 0 <= warning_exit < warning_enter < drowsy_enter <= 1."
            )
        if not (0.0 <= self.drowsy_exit_threshold < self.drowsy_enter_threshold <= 1.0):
            raise ValueError(
                "Ngưỡng DROWSY không hợp lệ: cần 0 <= drowsy_exit < drowsy_enter <= 1."
            )
        if self.warning_exit_threshold > self.drowsy_exit_threshold:
            raise ValueError(
                "Ngưỡng hồi phục không hợp lệ: warning_exit_threshold phải <= drowsy_exit_threshold."
            )
        durations = (
            self.warning_hold_seconds,
            self.drowsy_hold_seconds,
            self.drowsy_recovery_seconds,
            self.warning_recovery_seconds,
        )
        if any(d < 0.0 for d in durations):
            raise ValueError("Thời gian duy trì trạng thái phải >= 0.")

    def _reset_timers(self) -> None:
        """Xóa các bộ đếm thời gian chuyển trạng thái đang chờ."""
        self._upward_since = None
        self._downward_since = None
        self._full_recovery_since = None
        self.pending_target = None
        self.pending_elapsed = 0.0

    def pause_timers(self) -> None:
        """
        Tạm hủy các bộ đếm chuyển trạng thái đang tích lũy (ví dụ khi mất khuôn mặt)
        nhưng vẫn giữ nguyên trạng thái hiện tại.
        """
        self._reset_timers()
        self.last_transition = None

    def reset(self) -> None:
        """Đặt lại State Machine về trạng thái ban đầu ALERT (dùng khi bắt đầu/dừng phiên)."""
        self.state = "ALERT"
        self.last_transition = None
        self._reset_timers()

    def _transition_to(self, next_state: str) -> None:
        """Thực hiện chuyển trạng thái và reset các timer đang chờ."""
        prev_state = self.state
        self.state = next_state
        self.last_transition = (prev_state, next_state)
        self._reset_timers()

    def update(self, score: Optional[float], timestamp: Optional[float] = None) -> str:
        """
        Cập nhật State Machine với Drowsiness Score mới nhất.

        :param score: Drowsiness Score thô trong [0.0, 1.0] từ Random Forest.
        :param timestamp: Mốc thời gian monotonic (giây). Mặc định dùng time.monotonic().
        :return: Trạng thái hiện tại ("ALERT", "WARNING", hoặc "DROWSY").
        """
        now = time.monotonic() if timestamp is None else float(timestamp)
        self.last_transition = None

        if score is None or isinstance(score, bool):
            self._reset_timers()
            return self.state

        try:
            numeric_score = float(score)
        except (TypeError, ValueError):
            self._reset_timers()
            return self.state

        if not math.isfinite(numeric_score):
            self._reset_timers()
            return self.state

        s = max(0.0, min(1.0, numeric_score))

        if self.state == "ALERT":
            self._handle_alert_state(s, now)
        elif self.state == "WARNING":
            self._handle_warning_state(s, now)
        elif self.state == "DROWSY":
            self._handle_drowsy_state(s, now)

        return self.state

    def _handle_alert_state(self, score: float, now: float) -> None:
        """Từ ALERT chỉ có thể tăng lên WARNING khi score >= warning_enter đủ lâu."""
        if score >= self.warning_enter_threshold:
            if self._upward_since is None:
                self._upward_since = now
            elapsed = max(0.0, now - self._upward_since)
            if elapsed >= self.warning_hold_seconds:
                self._transition_to("WARNING")
                # The high score may have remained above the DROWSY threshold
                # throughout the WARNING hold. Start the next hold at this
                # transition instead of waiting for one extra camera update.
                if score >= self.drowsy_enter_threshold:
                    self._upward_since = now
            else:
                self.pending_target = "WARNING"
                self.pending_elapsed = elapsed
        else:
            self._reset_timers()

    def _handle_warning_state(self, score: float, now: float) -> None:
        """Từ WARNING có thể lên DROWSY hoặc hồi phục về ALERT."""
        if score >= self.drowsy_enter_threshold:
            self._downward_since = None
            self._full_recovery_since = None
            if self._upward_since is None:
                self._upward_since = now
            elapsed = max(0.0, now - self._upward_since)
            if elapsed >= self.drowsy_hold_seconds:
                self._transition_to("DROWSY")
            else:
                self.pending_target = "DROWSY"
                self.pending_elapsed = elapsed
        elif score < self.warning_exit_threshold:
            self._upward_since = None
            self._full_recovery_since = None
            if self._downward_since is None:
                self._downward_since = now
            elapsed = max(0.0, now - self._downward_since)
            if elapsed >= self.warning_recovery_seconds:
                self._transition_to("ALERT")
            else:
                self.pending_target = "ALERT"
                self.pending_elapsed = elapsed
        else:
            # Vùng đệm hysteresis [warning_exit, drowsy_enter) -> giữ nguyên WARNING
            self._reset_timers()

    def _handle_drowsy_state(self, score: float, now: float) -> None:
        """Từ DROWSY chỉ hạ khi duy trì hồi phục ổn định dưới drowsy_exit_threshold."""
        if score < self.warning_exit_threshold:
            if self._downward_since is None:
                self._downward_since = now
            if self._full_recovery_since is None:
                self._full_recovery_since = now
            full_elapsed = max(0.0, now - self._full_recovery_since)
            if full_elapsed >= self.drowsy_recovery_seconds:
                self._transition_to("ALERT")
            else:
                self.pending_target = "ALERT"
                self.pending_elapsed = full_elapsed
        elif score < self.drowsy_exit_threshold:
            self._full_recovery_since = None
            if self._downward_since is None:
                self._downward_since = now
            elapsed = max(0.0, now - self._downward_since)
            if elapsed >= self.drowsy_recovery_seconds:
                self._transition_to("WARNING")
            else:
                self.pending_target = "WARNING"
                self.pending_elapsed = elapsed
        else:
            # Score vẫn >= drowsy_exit_threshold -> giữ nguyên DROWSY
            self._reset_timers()
