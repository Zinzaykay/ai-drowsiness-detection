"""
Unit Tests cho Alert Module - AI Drowsiness Detection System.
Kiểm tra quy tắc phát âm thanh theo chuyển trạng thái 3 cấp độ:
- ALERT -> WARNING: Phát âm thanh WARNING.
- WARNING -> DROWSY: Dừng WARNING và phát âm thanh DROWSY.
- DROWSY -> WARNING / WARNING -> ALERT / DROWSY -> ALERT:
  Không phát âm thanh mới, KHÔNG cắt ngang âm thanh đang phát.
- Phân biệt system_state với playing_sound_status.
- Chống phát chồng / phát lặp khi trạng thái dao động liên tục.
"""

import os
import sys
import time
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app_config
from alert.alert_manager import AlertManager, _STATUS_SOUND_MAP


class MockSoundPlayer:
    """Mock SoundPlayer để kiểm tra logic AlertManager mà không phát âm thanh thực."""

    def __init__(self):
        self._playing = False
        self._current_file = None
        self.play_count = 0
        self.stop_count = 0
        self.cleanup_called = False
        self.played_files = []

    def play(self, sound_path):
        self._playing = True
        self._current_file = str(sound_path)
        self.played_files.append(str(sound_path))
        self.play_count += 1
        return True

    def stop(self):
        self._playing = False
        self._current_file = None
        self.stop_count += 1

    def is_playing(self):
        return self._playing

    def finish_playback(self):
        """Giả lập âm thanh phát xong tự nhiên."""
        self._playing = False
        self._current_file = None

    def cleanup(self):
        self.stop()
        self.cleanup_called = True


class TestSoundMapping(unittest.TestCase):
    """Kiểm tra ánh xạ trạng thái tới file âm thanh."""

    def test_warning_maps_to_correct_sound(self):
        sound_path = _STATUS_SOUND_MAP["WARNING"]
        self.assertEqual(sound_path, app_config.WARNING_SOUND_PATH)
        self.assertTrue(sound_path.exists(), f"File không tồn tại: {sound_path}")

    def test_drowsy_maps_to_correct_sound(self):
        sound_path = _STATUS_SOUND_MAP["DROWSY"]
        self.assertEqual(sound_path, app_config.DROWSY_SOUND_PATH)
        self.assertTrue(sound_path.exists(), f"File không tồn tại: {sound_path}")

    def test_alert_maps_to_no_sound(self):
        self.assertIsNone(_STATUS_SOUND_MAP["ALERT"])


class TestAlertManagerTransitionRules(unittest.TestCase):
    """Kiểm tra toàn bộ bảng quy tắc chuyển trạng thái âm thanh."""

    def setUp(self):
        self.manager = AlertManager(cooldown=2.0)
        self.mock_player = MockSoundPlayer()
        self.manager._player = self.mock_player

    def test_alert_to_warning_plays_warning(self):
        """ALERT -> WARNING: phát âm thanh WARNING."""
        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 1)
        self.assertEqual(self.mock_player._current_file, str(app_config.WARNING_SOUND_PATH))
        self.assertEqual(self.manager.system_state, "WARNING")
        self.assertEqual(self.manager.playing_sound_status, "WARNING")

    def test_warning_to_drowsy_stops_warning_and_plays_drowsy(self):
        """WARNING -> DROWSY: dừng WARNING và phát DROWSY."""
        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 1)

        self.manager.handle_status("DROWSY")
        self.assertGreaterEqual(self.mock_player.stop_count, 1)
        self.assertEqual(self.mock_player.play_count, 2)
        self.assertEqual(self.mock_player._current_file, str(app_config.DROWSY_SOUND_PATH))
        self.assertEqual(self.manager.system_state, "DROWSY")
        self.assertEqual(self.manager.playing_sound_status, "DROWSY")

    def test_drowsy_to_warning_does_not_play_new_or_interrupt_drowsy(self):
        """DROWSY -> WARNING: không phát âm thanh mới và không cắt ngang DROWSY đang phát."""
        self.manager.handle_status("WARNING")
        self.manager.handle_status("DROWSY")
        play_count_before = self.mock_player.play_count
        stop_count_before = self.mock_player.stop_count

        self.manager.handle_status("WARNING")

        self.assertEqual(self.mock_player.play_count, play_count_before)
        self.assertEqual(self.mock_player.stop_count, stop_count_before)
        self.assertTrue(self.mock_player.is_playing())
        self.assertEqual(self.manager.system_state, "WARNING")
        self.assertEqual(self.manager.playing_sound_status, "DROWSY")

    def test_warning_to_alert_does_not_interrupt_warning(self):
        """WARNING -> ALERT: không phát âm thanh mới, cho WARNING phát hết."""
        self.manager.handle_status("WARNING")
        self.assertTrue(self.mock_player.is_playing())

        self.manager.handle_status("ALERT")

        self.assertEqual(self.mock_player.play_count, 1)
        self.assertEqual(self.mock_player.stop_count, 0)
        self.assertTrue(self.mock_player.is_playing())
        self.assertEqual(self.manager.system_state, "ALERT")
        self.assertEqual(self.manager.playing_sound_status, "WARNING")

        # Khi âm thanh phát hết tự nhiên
        self.mock_player.finish_playback()
        self.assertIsNone(self.manager.playing_sound_status)
        self.assertEqual(self.manager.system_state, "ALERT")

    def test_drowsy_to_alert_does_not_interrupt_drowsy(self):
        """DROWSY -> ALERT: không phát âm thanh mới, cho DROWSY phát hết."""
        self.manager.handle_status("WARNING")
        self.manager.handle_status("DROWSY")
        stop_before = self.mock_player.stop_count

        self.manager.handle_status("ALERT")

        self.assertEqual(self.mock_player.play_count, 2)
        self.assertEqual(self.mock_player.stop_count, stop_before)
        self.assertTrue(self.mock_player.is_playing())
        self.assertEqual(self.manager.system_state, "ALERT")
        self.assertEqual(self.manager.playing_sound_status, "DROWSY")

    def test_rapid_oscillation_does_not_replay_or_overlap(self):
        """Dao động liên tục ALERT <-> WARNING không phát lặp/chồng âm thanh."""
        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 1)

        # Giảm về ALERT rồi lên lại WARNING ngay (khi đang phát hoặc trong cooldown)
        self.manager.handle_status("ALERT")
        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 1)

        # Dù âm thanh kết thúc sớm trong cooldown, lên WARNING lần nữa vẫn bị chặn bởi cooldown
        self.mock_player.finish_playback()
        self.manager.handle_status("ALERT")
        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 1)

    def test_drowsy_playing_not_interrupted_by_alert_then_warning(self):
        """Nếu DROWSY vẫn đang phát sau khi hạ ALERT -> WARNING thì không cắt ngang DROWSY."""
        self.manager.handle_status("WARNING")
        self.manager.handle_status("DROWSY")
        self.assertEqual(self.manager.playing_sound_status, "DROWSY")

        self.manager.handle_status("ALERT")
        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 2)
        self.assertEqual(self.manager.playing_sound_status, "DROWSY")

    def test_repeated_same_state_does_not_replay(self):
        """Giữ nguyên cùng trạng thái WARNING hoặc DROWSY không phát lại âm thanh."""
        self.manager._cooldown = 0.05
        self.manager.handle_status("WARNING")
        self.mock_player.finish_playback()
        time.sleep(0.08)

        self.manager.handle_status("WARNING")
        self.assertEqual(self.mock_player.play_count, 1)

    def test_reset_stops_sound_for_camera_stop(self):
        """reset() (khi dừng camera giữa lúc đang phát) phải dừng âm thanh sạch sẽ."""
        self.manager.handle_status("WARNING")
        self.assertTrue(self.mock_player.is_playing())

        self.manager.reset()
        self.assertFalse(self.mock_player.is_playing())
        self.assertEqual(self.manager.system_state, "ALERT")
        self.assertIsNone(self.manager.playing_sound_status)

    def test_invalid_status_ignored(self):
        self.manager.handle_status("INVALID")
        self.assertEqual(self.mock_player.play_count, 0)
        self.assertEqual(self.manager.system_state, "ALERT")


class TestAlertManagerTestPlay(unittest.TestCase):
    """Kiểm tra phương thức test_play() (kiểm thử GUI, bỏ qua cooldown)."""

    def setUp(self):
        self.manager = AlertManager(cooldown=10.0)
        self.mock_player = MockSoundPlayer()
        self.manager._player = self.mock_player

    def test_test_play_bypasses_cooldown(self):
        self.manager.test_play("WARNING")
        self.manager.test_play("WARNING")
        self.manager.test_play("WARNING")
        self.assertEqual(self.mock_player.play_count, 3)

    def test_test_play_alert_stops_sound(self):
        self.manager.test_play("DROWSY")
        self.assertTrue(self.mock_player.is_playing())

        self.manager.test_play("ALERT")
        self.assertFalse(self.mock_player.is_playing())

    def test_test_play_switch_drowsy_to_warning(self):
        self.manager.test_play("DROWSY")
        self.manager.test_play("WARNING")
        self.assertEqual(self.mock_player.play_count, 2)
        self.assertEqual(self.manager.current_status, "WARNING")


class TestAlertManagerSafety(unittest.TestCase):
    """Kiểm tra xử lý an toàn khi file không tồn tại hoặc cleanup."""

    def setUp(self):
        self.manager = AlertManager()

    def test_missing_sound_file_no_crash(self):
        mock_player = MockSoundPlayer()
        mock_player.play = MagicMock(return_value=False)
        self.manager._player = mock_player

        self.manager.handle_status("WARNING")
        self.manager.test_play("DROWSY")
        self.assertIsNone(self.manager.playing_sound_status)

    def test_cleanup_releases_resources(self):
        mock_player = MockSoundPlayer()
        self.manager._player = mock_player

        self.manager.test_play("WARNING")
        self.manager.cleanup()

        self.assertTrue(mock_player.cleanup_called)
        self.assertFalse(mock_player.is_playing())


if __name__ == "__main__":
    unittest.main(verbosity=2)
