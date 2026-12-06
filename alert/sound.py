"""
SoundPlayer Module - AI Drowsiness Detection System.
Quản lý việc phát và dừng âm thanh cảnh báo sử dụng pygame.mixer.
Đảm bảo thread-safe và không chặn luồng chính của Tkinter.
"""

import threading
from pathlib import Path
from typing import Optional

import pygame


class SoundPlayer:
    """
    Lớp quản lý phát âm thanh cảnh báo.
    Sử dụng pygame.mixer để phát file MP3/WAV trên luồng audio nền của SDL,
    tránh block luồng chính của GUI (Tkinter).
    """

    def __init__(self):
        """Khởi tạo SoundPlayer và hệ thống âm thanh pygame.mixer."""
        self._initialized = False
        self._lock = threading.Lock()
        self._current_sound_path: Optional[Path] = None
        self._init_mixer()

    def _init_mixer(self):
        """
        Khởi tạo pygame.mixer một lần duy nhất.
        Nếu mixer đã được khởi tạo trước đó thì bỏ qua.
        """
        if self._initialized:
            return

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=2048)
            self._initialized = True
        except pygame.error as e:
            print(f"[SoundPlayer] Lỗi khởi tạo pygame.mixer: {e}")
            self._initialized = False

    @property
    def current_sound_path(self) -> Optional[Path]:
        """Trả về đường dẫn file âm thanh đang phát (hoặc None nếu đã dừng)."""
        if not self.is_playing():
            return None
        return self._current_sound_path

    def play(self, sound_path: str | Path) -> bool:
        """
        Phát file âm thanh được chỉ định.
        Dừng âm thanh hiện tại (nếu có) trước khi phát file mới.

        :param sound_path: Đường dẫn tới file âm thanh (hỗ trợ MP3, WAV).
        :return: True nếu phát thành công, False nếu thất bại.
        """
        sound_path = Path(sound_path)

        if not sound_path.exists():
            print(f"[SoundPlayer] File âm thanh không tồn tại: {sound_path}")
            return False

        with self._lock:
            if not self._initialized:
                self._init_mixer()
                if not self._initialized:
                    print("[SoundPlayer] Không thể phát âm thanh: mixer chưa khởi tạo.")
                    return False

            try:
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
                pygame.mixer.music.load(str(sound_path))
                pygame.mixer.music.play()
                self._current_sound_path = sound_path
                return True
            except pygame.error as e:
                self._current_sound_path = None
                print(f"[SoundPlayer] Lỗi phát âm thanh '{sound_path.name}': {e}")
                return False

    def stop(self):
        """Dừng âm thanh đang phát."""
        with self._lock:
            self._current_sound_path = None
            if not self._initialized:
                return

            try:
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
            except pygame.error as e:
                print(f"[SoundPlayer] Lỗi dừng âm thanh: {e}")

    def is_playing(self) -> bool:
        """
        Kiểm tra xem có âm thanh đang được phát hay không (thread-safe).

        :return: True nếu đang phát, False nếu không.
        """
        with self._lock:
            if not self._initialized:
                return False

            try:
                busy = bool(pygame.mixer.music.get_busy())
                if not busy:
                    self._current_sound_path = None
                return busy
            except pygame.error:
                self._current_sound_path = None
                return False

    def cleanup(self):
        """
        Giải phóng tài nguyên âm thanh một cách an toàn.
        Dừng nhạc và tắt mixer.
        """
        with self._lock:
            self._current_sound_path = None
            if not self._initialized:
                return

            try:
                pygame.mixer.music.stop()
                pygame.mixer.quit()
            except pygame.error as e:
                print(f"[SoundPlayer] Lỗi khi giải phóng tài nguyên: {e}")
            finally:
                self._initialized = False
