"""
SessionCSVLogger Module - AI Drowsiness Detection System.
Ghi log CSV không đồng bộ theo từng phiên chạy camera để phục vụ phân tích
Drowsiness Score, kiểm thử kịch bản và tinh chỉnh ngưỡng State Machine.

Đặc điểm:
- Mỗi phiên chạy camera tạo một file mới: logs/sessions/session_YYYYMMDD_HHMMSS.csv.
- Không ghi đè file của các phiên trước.
- Sử dụng queue.Queue + background writer thread để không block GUI hoặc camera thread.
- Đảm bảo flush và đóng file an toàn khi dừng camera hoặc đóng ứng dụng.
"""

import csv
import math
import queue
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from app import app_config


CSV_COLUMNS = (
    "timestamp",
    "elapsed_seconds",
    "drowsy_score",
    "predicted_label",
    "ear",
    "mar",
    "pitch",
    "yaw",
    "roll",
    "current_state",
    "event_label",
    "face_detected",
)

_STOP_SENTINEL = object()


class SessionCSVLogger:
    """Bộ ghi log CSV theo phiên chạy camera (thread-safe, non-blocking)."""

    def __init__(self, sessions_dir: Optional[Path | str] = None):
        self.sessions_dir = Path(sessions_dir) if sessions_dir is not None else Path(app_config.SESSION_LOGS_DIR)

        self._lock = threading.RLock()
        self._queue: Optional[queue.Queue] = None
        self._writer_thread: Optional[threading.Thread] = None
        self._file_handle = None
        self._csv_writer = None
        self._current_file_path: Optional[Path] = None
        self._session_start_monotonic: float = 0.0
        self._is_active: bool = False

    @property
    def is_active(self) -> bool:
        """Trả về True nếu đang có phiên ghi log hoạt động."""
        with self._lock:
            return self._is_active

    @property
    def current_file_path(self) -> Optional[Path]:
        """Đường dẫn file CSV của phiên hiện tại (hoặc None nếu chưa mở)."""
        with self._lock:
            return self._current_file_path

    def _build_unique_session_path(self, session_time: Optional[datetime] = None) -> Path:
        """Tạo đường dẫn session_YYYYMMDD_HHMMSS.csv không trùng lặp/ghi đè."""
        dt = session_time or datetime.now()
        base_name = f"session_{dt.strftime('%Y%m%d_%H%M%S')}"
        candidate = self.sessions_dir / f"{base_name}.csv"
        suffix = 1
        while candidate.exists():
            candidate = self.sessions_dir / f"{base_name}_{suffix}.csv"
            suffix += 1
        return candidate

    def start_session(self, session_time: Optional[datetime] = None) -> Path:
        """
        Bắt đầu một phiên ghi log CSV mới.
        Nếu phiên cũ đang mở thì đóng an toàn trước khi tạo phiên mới.
        """
        with self._lock:
            if self._is_active:
                self._stop_session_locked(timeout=2.0)

            self.sessions_dir.mkdir(parents=True, exist_ok=True)
            file_path = self._build_unique_session_path(session_time=session_time)

            file_handle = open(file_path, mode="w", newline="", encoding="utf-8")
            csv_writer = csv.writer(file_handle)
            csv_writer.writerow(CSV_COLUMNS)
            file_handle.flush()

            self._file_handle = file_handle
            self._csv_writer = csv_writer
            self._current_file_path = file_path
            self._session_start_monotonic = time.monotonic()
            self._queue = queue.Queue()
            self._is_active = True

            self._writer_thread = threading.Thread(
                target=self._writer_loop,
                name="SessionCSVLoggerThread",
                daemon=True,
            )
            self._writer_thread.start()
            return file_path

    @staticmethod
    def _format_float(value: Optional[float], decimals: int = 4) -> str:
        """Chuyển số thực hợp lệ sang chuỗi định dạng; trả về rỗng nếu None/NaN/Inf."""
        if value is None or isinstance(value, bool):
            return ""
        try:
            num = float(value)
        except (TypeError, ValueError):
            return ""
        if not math.isfinite(num):
            return ""
        return f"{num:.{decimals}f}"

    def log_record(
        self,
        drowsy_score: Optional[float] = None,
        predicted_label: Optional[str] = None,
        ear: Optional[float] = None,
        mar: Optional[float] = None,
        pitch: Optional[float] = None,
        yaw: Optional[float] = None,
        roll: Optional[float] = None,
        current_state: str = "ALERT",
        event_label: str = "UNKNOWN",
        face_detected: bool = False,
    ) -> bool:
        """
        Đưa một bản ghi log vào hàng đợi ghi CSV (không block luồng gọi).

        :return: True nếu đã đẩy vào hàng đợi thành công, False nếu chưa có phiên hoạt động.
        """
        with self._lock:
            if not self._is_active or self._queue is None:
                return False

            now_dt = datetime.now()
            timestamp_str = now_dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            elapsed = max(0.0, time.monotonic() - self._session_start_monotonic)

            row = (
                timestamp_str,
                f"{elapsed:.3f}",
                self._format_float(drowsy_score, decimals=4),
                predicted_label if predicted_label else "",
                self._format_float(ear, decimals=4),
                self._format_float(mar, decimals=4),
                self._format_float(pitch, decimals=2),
                self._format_float(yaw, decimals=2),
                self._format_float(roll, decimals=2),
                str(current_state or "ALERT"),
                str(event_label or app_config.DEFAULT_EVENT_LABEL),
                bool(face_detected),
            )

            try:
                self._queue.put_nowait(row)
                return True
            except Exception:
                return False

    def _writer_loop(self) -> None:
        """Luồng nền ghi các bản ghi từ queue ra file CSV và flush định kỳ."""
        q = self._queue
        writer = self._csv_writer
        fh = self._file_handle
        if q is None or writer is None or fh is None:
            return

        last_flush = time.monotonic()
        pending_since_flush = 0

        try:
            while True:
                try:
                    item = q.get(timeout=0.25)
                except queue.Empty:
                    if pending_since_flush > 0:
                        fh.flush()
                        pending_since_flush = 0
                        last_flush = time.monotonic()
                    continue

                if item is _STOP_SENTINEL:
                    # Xả toàn bộ bản ghi còn lại trước khi thoát
                    while True:
                        try:
                            remaining = q.get_nowait()
                        except queue.Empty:
                            break
                        if remaining is not _STOP_SENTINEL:
                            writer.writerow(remaining)
                    fh.flush()
                    break

                writer.writerow(item)
                pending_since_flush += 1

                now = time.monotonic()
                if pending_since_flush >= 15 or (now - last_flush) >= 0.5:
                    fh.flush()
                    pending_since_flush = 0
                    last_flush = now
        except Exception as exc:
            print(f"[SessionCSVLogger] Lỗi ghi CSV: {exc}")
        finally:
            try:
                fh.flush()
            except Exception:
                pass
            try:
                fh.close()
            except Exception:
                pass

    def stop_session(self, timeout: float = 2.0) -> Optional[Path]:
        """Đóng phiên ghi log hiện tại và đảm bảo toàn bộ dữ liệu được lưu an toàn."""
        with self._lock:
            return self._stop_session_locked(timeout=timeout)

    def _stop_session_locked(self, timeout: float = 2.0) -> Optional[Path]:
        """Hàm nội bộ dừng phiên (phải giữ self._lock khi gọi)."""
        if not self._is_active:
            return None

        closed_path = self._current_file_path
        self._is_active = False

        if self._queue is not None:
            try:
                self._queue.put_nowait(_STOP_SENTINEL)
            except Exception:
                pass

        if self._writer_thread is not None and self._writer_thread.is_alive():
            self._writer_thread.join(timeout=timeout)

        # Phòng trường hợp thread thoát sớm hoặc timeout vẫn còn file mở
        if self._file_handle is not None and not self._file_handle.closed:
            try:
                self._file_handle.flush()
                self._file_handle.close()
            except Exception:
                pass

        self._writer_thread = None
        self._queue = None
        self._csv_writer = None
        self._file_handle = None
        self._current_file_path = None
        return closed_path
