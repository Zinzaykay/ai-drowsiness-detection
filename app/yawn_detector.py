"""Event-based yawn detection from mouth aspect ratio (MAR)."""

import math
import time
from collections import deque
from typing import Optional


class YawnDetector:
    """Count completed yawns once, using time-based onset and release checks."""

    START_MAR = 0.65
    END_MAR = 0.35
    MIN_OPEN_SECONDS = 0.6
    END_STABLE_SECONDS = 0.5
    COOLDOWN_SECONDS = 1.0
    WINDOW_SECONDS = 60.0
    WARNING_WINDOW_SECONDS = 90.0
    FATIGUE_COUNT = 2
    WARNING_COUNT = 3

    def __init__(
        self,
        start_mar: float = START_MAR,
        end_mar: float = END_MAR,
        min_open_seconds: float = MIN_OPEN_SECONDS,
        end_stable_seconds: float = END_STABLE_SECONDS,
        cooldown_seconds: float = COOLDOWN_SECONDS,
        max_events: int = 32,
    ):
        if not 0.0 <= end_mar < start_mar:
            raise ValueError("Yawn end MAR must be below the start MAR.")
        if min(min_open_seconds, end_stable_seconds, cooldown_seconds) < 0.0:
            raise ValueError("Yawn detector durations must be non-negative.")
        if max_events < 1:
            raise ValueError("max_events must be at least 1.")

        self.start_mar = float(start_mar)
        self.end_mar = float(end_mar)
        self.min_open_seconds = float(min_open_seconds)
        self.end_stable_seconds = float(end_stable_seconds)
        self.cooldown_seconds = float(cooldown_seconds)
        self._confirmed_yawns = deque(maxlen=int(max_events))
        self._last_confirmed_at: Optional[float] = None
        self._reset_candidate()

    def _reset_candidate(self) -> None:
        self._active = False
        self._qualified = False
        self._high_since: Optional[float] = None
        self._close_since: Optional[float] = None

    def reset(self) -> None:
        """Reset detector state and rolling counts for a new camera session."""
        self._reset_candidate()
        self._confirmed_yawns.clear()
        self._last_confirmed_at = None

    def _prune(self, now: float) -> None:
        cutoff = now - self.WARNING_WINDOW_SECONDS
        while self._confirmed_yawns and self._confirmed_yawns[0] < cutoff:
            self._confirmed_yawns.popleft()

    def count(self, window_seconds: float = WINDOW_SECONDS, timestamp: Optional[float] = None) -> int:
        """Return confirmed yawns in a rolling time window."""
        now = time.monotonic() if timestamp is None else float(timestamp)
        if not math.isfinite(now) or not math.isfinite(float(window_seconds)) or window_seconds < 0:
            return 0
        self._prune(now)
        cutoff = now - float(window_seconds)
        return sum(event_time >= cutoff for event_time in self._confirmed_yawns)

    def update(
        self,
        mar: Optional[float],
        has_face: bool = True,
        timestamp: Optional[float] = None,
    ) -> bool:
        """Process one frame and return True only when a yawn has ended and is confirmed."""
        now = time.monotonic() if timestamp is None else float(timestamp)
        if not math.isfinite(now):
            self._reset_candidate()
            return False
        self._prune(now)

        if not has_face or mar is None or isinstance(mar, bool):
            self._reset_candidate()
            return False
        try:
            mouth_ratio = float(mar)
        except (TypeError, ValueError):
            self._reset_candidate()
            return False
        if not math.isfinite(mouth_ratio) or mouth_ratio < 0.0:
            self._reset_candidate()
            return False

        if not self._active:
            if mouth_ratio > self.start_mar:
                if (
                    self._last_confirmed_at is not None
                    and now - self._last_confirmed_at < self.cooldown_seconds
                ):
                    return False
                self._active = True
                self._high_since = now
            return False

        if mouth_ratio > self.start_mar:
            if self._high_since is None:
                self._high_since = now
            if now - self._high_since >= self.min_open_seconds - 1e-9:
                self._qualified = True
            self._close_since = None
            return False

        self._high_since = None
        if mouth_ratio < self.end_mar:
            if self._close_since is None:
                self._close_since = now
            if now - self._close_since >= self.end_stable_seconds - 1e-9:
                confirmed = self._qualified
                self._reset_candidate()
                if confirmed:
                    self._confirmed_yawns.append(now)
                    self._last_confirmed_at = now
                return confirmed
        else:
            # Keep the candidate through the MAR hysteresis band, but require a
            # fresh continuous high-MAR interval before it qualifies.
            self._close_since = None
        return False
