"""
AlertManager Module - AI Drowsiness Detection System.
Quản lý logic phát âm thanh cảnh báo theo chuyển trạng thái:
- ALERT -> WARNING: Phát âm thanh WARNING.
- WARNING -> DROWSY: Dừng WARNING và phát âm thanh DROWSY.
- DROWSY -> WARNING / WARNING -> ALERT / DROWSY -> ALERT:
  Không phát âm thanh mới và KHÔNG cắt ngang âm thanh đang phát.
- Phân biệt trạng thái cảnh báo của hệ thống (system_state) với
  trạng thái đang phát âm thanh (playing_sound_status).
"""

import threading
import time
from typing import Optional

from app import app_config
from alert.sound import SoundPlayer


_SEVERITY_ORDER = {
    "ALERT": 0,
    "WARNING": 1,
    "DROWSY": 2,
}

_STATUS_SOUND_MAP = {
    "ALERT": None,
    "WARNING": app_config.WARNING_SOUND_PATH,
    "DROWSY": app_config.DROWSY_SOUND_PATH,
}


class AlertManager:
    """
    Lớp quản lý âm thanh cảnh báo buồn ngủ theo chuyển trạng thái 3 cấp độ.
    """

    DEFAULT_COOLDOWN = 5.0

    def __init__(self, cooldown: Optional[float] = None):
        self._player = SoundPlayer()
        self._cooldown = self.DEFAULT_COOLDOWN if cooldown is None else float(cooldown)
        self._lock = threading.RLock()

        # Phân biệt trạng thái hệ thống vs trạng thái âm thanh đang phát
        self._system_state: str = "ALERT"
        self._playing_sound_status: Optional[str] = None
        self._last_play_times: dict[str, float] = {}

    def _sync_playing_state(self) -> Optional[str]:
        """Đồng bộ trạng thái âm thanh đang phát thực tế từ SoundPlayer."""
        if not self._player.is_playing():
            self._playing_sound_status = None
        return self._playing_sound_status

    @property
    def system_state(self) -> str:
        """Trạng thái cảnh báo hiện tại của hệ thống (ALERT / WARNING / DROWSY)."""
        with self._lock:
            return self._system_state

    @property
    def current_status(self) -> str:
        """Alias tương thích ngược cho system_state."""
        with self._lock:
            return self._system_state

    @property
    def playing_sound_status(self) -> Optional[str]:
        """Trạng thái của âm thanh đang phát thực tế (WARNING / DROWSY / None)."""
        with self._lock:
            return self._sync_playing_state()

    def handle_status(self, status: str) -> None:
        """
        Xử lý cập nhật trạng thái từ State Machine / Controller.

        Quy tắc chuyển trạng thái:
        - ALERT -> WARNING: Phát WARNING (nếu chưa phát WARNING/DROWSY và qua cooldown).
        - WARNING -> DROWSY (hoặc ALERT -> DROWSY): Dừng WARNING và phát DROWSY.
        - Giảm cấp (DROWSY -> WARNING, WARNING -> ALERT, DROWSY -> ALERT):
          Không phát âm thanh mới, giữ nguyên âm thanh đang phát cho tới khi hết.
        - Không đổi trạng thái: Không phát lại hoặc cắt ngang.
        """
        status = str(status).upper()
        if status not in _SEVERITY_ORDER:
            return

        with self._lock:
            prev_state = self._system_state
            self._system_state = status
            active_sound = self._sync_playing_state()

            # Chỉ phản ứng khi có chuyển trạng thái thực sự
            if status == prev_state:
                return

            prev_severity = _SEVERITY_ORDER[prev_state]
            new_severity = _SEVERITY_ORDER[status]

            # Giảm cấp trạng thái -> không phát âm thanh mới, không cắt ngang âm thanh đang phát
            if new_severity < prev_severity:
                return

            now = time.monotonic()

            if status == "WARNING":
                # Không cắt ngang nếu WARNING hoặc DROWSY vẫn đang phát
                if active_sound in ("WARNING", "DROWSY"):
                    return
                last_warn_time = self._last_play_times.get("WARNING")
                if last_warn_time is not None and (now - last_warn_time) < self._cooldown:
                    return
                self._play_for_status("WARNING", now)

            elif status == "DROWSY":
                # Nếu DROWSY đang phát thì không phát chồng/ngắt lại
                if active_sound == "DROWSY":
                    return
                # Nếu không phải đang chuyển từ WARNING đang phát, kiểm tra cooldown của DROWSY
                if active_sound != "WARNING":
                    last_drowsy_time = self._last_play_times.get("DROWSY")
                    if last_drowsy_time is not None and (now - last_drowsy_time) < self._cooldown:
                        return
                # Dừng WARNING (nếu đang phát) và ưu tiên phát DROWSY
                if active_sound == "WARNING":
                    self._player.stop()
                    self._playing_sound_status = None
                self._play_for_status("DROWSY", now)

    def test_play(self, status: str) -> None:
        """
        Phát âm thanh phục vụ nút kiểm thử nhanh trên GUI (bỏ qua cooldown).
        """
        status = str(status).upper()
        if status not in _SEVERITY_ORDER:
            return

        with self._lock:
            self._system_state = status
            if status == "ALERT":
                self._player.stop()
                self._playing_sound_status = None
                return

            self._play_for_status(status, time.monotonic())

    def stop(self) -> None:
        """Dừng âm thanh đang phát (dùng khi tắt camera hoặc dừng khẩn cấp)."""
        with self._lock:
            self._player.stop()
            self._playing_sound_status = None

    def reset(self) -> None:
        """Dừng âm thanh và đưa AlertManager về trạng thái sạch ban đầu."""
        with self._lock:
            self.stop()
            self._system_state = "ALERT"
            self._last_play_times.clear()

    def cleanup(self) -> None:
        """Giải phóng tài nguyên của SoundPlayer khi đóng ứng dụng."""
        with self._lock:
            self._player.stop()
            self._player.cleanup()
            self._playing_sound_status = None

    def is_playing(self) -> bool:
        """Kiểm tra xem có âm thanh đang phát hay không."""
        with self._lock:
            return self._sync_playing_state() is not None

    def _play_for_status(self, status: str, now: float) -> None:
        """Phát file âm thanh tương ứng với trạng thái WARNING hoặc DROWSY."""
        sound_path = _STATUS_SOUND_MAP.get(status)
        if sound_path is None:
            return

        success = self._player.play(sound_path)
        if success:
            self._playing_sound_status = status
            self._last_play_times[status] = now
