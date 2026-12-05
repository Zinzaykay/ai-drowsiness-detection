import tempfile
import tkinter
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import MagicMock, patch

from app import app_config
from app.controller import AppController
from app.state_machine import DrowsinessStateMachine


class FixedScorePredictor:
    window_size = 1

    def __init__(self, scores):
        self._scores = iter(scores)

    def predict(self, features):
        score = next(self._scores)
        return (1 if score >= 0.5 else 0), score


class TestRecoveryDisplayHold(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.gui = MagicMock()
        self.scheduled_callbacks = {}

        def schedule_callback(delay, callback):
            self.scheduled_callbacks["recovery-timer"] = callback
            return "recovery-timer"

        self.gui.after.side_effect = schedule_callback
        self.alert_patcher = patch("app.controller.AlertManager")
        self.alert_patcher.start()
        self.controller = AppController(
            gui=self.gui,
            sessions_dir=Path(self.temp_dir.name) / "sessions",
        )
        self.controller.is_camera_running = True

    def tearDown(self):
        self.controller.stop_camera()
        self.alert_patcher.stop()
        self.temp_dir.cleanup()

    def _show_recovery(self, transition):
        next_state = transition[1]
        self.controller.current_status = next_state
        self.controller.state_machine.state = next_state
        self.controller._present_ai_status(
            next_state,
            f"live {next_state}",
            f"live advice {next_state}",
            transition,
        )

    def _prepare_integrated_controller(self, scores):
        self.controller.state_machine = DrowsinessStateMachine(
            warning_hold_seconds=0,
            drowsy_hold_seconds=0,
            drowsy_recovery_seconds=0,
            warning_recovery_seconds=0,
        )
        self.controller.predictor = FixedScorePredictor(scores)
        self.controller._feature_buffer = deque(maxlen=1)

    def _run_scores(self, scores):
        self._prepare_integrated_controller(scores)
        states = []
        for _ in scores:
            self.controller.process_frame({
                "frame": None,
                "has_face": True,
                "ear": 0.3,
                "mar": 0.2,
                "pitch": 0.0,
                "yaw": 0.0,
                "roll": 0.0,
            })
            states.append(self.controller.state_machine.state)
        return states

    def test_all_recovery_transitions_use_configured_hold_and_correct_message(self):
        cases = (
            (("WARNING", "ALERT"), "ĐÃ HỒI PHỤC", "đã giảm"),
            (("DROWSY", "ALERT"), "ĐÃ HỒI PHỤC", "đã giảm"),
            (("DROWSY", "WARNING"), "TRẠNG THÁI ĐÃ CẢI THIỆN", "vẫn còn dấu hiệu mệt mỏi"),
        )
        for transition, expected_text, expected_advice in cases:
            with self.subTest(transition=transition):
                self.gui.reset_mock()
                self.controller._cancel_recovery_display()
                self.controller.current_status = transition[1]
                self.controller.state_machine.state = transition[1]
                self._show_recovery(transition)

                self.assertEqual(self.controller.current_status, transition[1])
                self.assertEqual(self.controller.state_machine.state, transition[1])
                self.gui.after.assert_called_once_with(
                    int(app_config.RECOVERY_DISPLAY_HOLD_SECONDS[transition] * 1000),
                    unittest.mock.ANY,
                )
                displayed = self.gui.update_status.call_args.kwargs
                self.assertEqual(displayed["status_type"], transition[1])
                self.assertIn(expected_text, displayed["status_text"])
                self.assertIn(expected_advice, displayed["advice_text"].lower())

    def test_alert_warning_alert_state_machine_and_controller_integration(self):
        states = self._run_scores((0.5, 0.1))

        self.assertEqual(states, ["WARNING", "ALERT"])
        self.assertEqual(self.controller.current_status, "ALERT")
        self.assertEqual(self.controller.state_machine.state, "ALERT")
        self.assertIn("ĐÃ HỒI PHỤC", self.gui.update_status.call_args.kwargs["status_text"])
        self.assertEqual(self.gui.after.call_args.args[0], 3000)

    def test_alert_warning_drowsy_alert_state_machine_and_controller_integration(self):
        states = self._run_scores((0.5, 0.8, 0.1))

        self.assertEqual(states, ["WARNING", "DROWSY", "ALERT"])
        self.assertEqual(self.controller.state_machine.state, "ALERT")
        self.assertIn("ĐÃ HỒI PHỤC", self.gui.update_status.call_args.kwargs["status_text"])
        self.assertEqual(self.gui.after.call_args.args[0], 4000)

    def test_alert_warning_drowsy_warning_state_machine_and_controller_integration(self):
        states = self._run_scores((0.5, 0.8, 0.4))

        self.assertEqual(states, ["WARNING", "DROWSY", "WARNING"])
        self.assertEqual(self.controller.state_machine.state, "WARNING")
        self.assertIn(
            "TRẠNG THÁI ĐÃ CẢI THIỆN",
            self.gui.update_status.call_args.kwargs["status_text"],
        )
        self.assertIn(
            "vẫn còn dấu hiệu mệt mỏi",
            self.gui.update_status.call_args.kwargs["advice_text"],
        )
        self.assertEqual(self.gui.after.call_args.args[0], 3000)

    def test_new_drowsy_state_cancels_old_recovery_and_stale_callback_is_ignored(self):
        self._run_scores((0.5, 0.1))
        stale_callback = self.gui.after.call_args.args[1]

        self.controller.predictor = FixedScorePredictor((0.5, 0.8))
        self._run_frame()
        self._run_frame()

        self.gui.after_cancel.assert_called_once_with("recovery-timer")
        self.assertEqual(self.gui.update_status.call_args.kwargs["status_type"], "DROWSY")
        self.controller.alert_manager.handle_status.assert_called_with("DROWSY")

        call_count = self.gui.update_status.call_count
        stale_callback()
        self.assertEqual(self.gui.update_status.call_count, call_count)

    def test_new_warning_during_recovery_hold_supersedes_recovery_message(self):
        self._run_scores((0.5, 0.1))
        stale_callback = self.gui.after.call_args.args[1]

        self.controller.predictor = FixedScorePredictor((0.5,))
        self._run_frame()

        self.gui.after_cancel.assert_called_once_with("recovery-timer")
        self.assertEqual(self.controller.state_machine.state, "WARNING")
        self.assertEqual(self.gui.update_status.call_args.kwargs["status_type"], "WARNING")
        call_count = self.gui.update_status.call_count
        stale_callback()
        self.assertEqual(self.gui.update_status.call_count, call_count)

    def test_new_drowsy_during_drowsy_to_warning_hold_supersedes_recovery_message(self):
        self._run_scores((0.5, 0.8, 0.4))
        stale_callback = self.gui.after.call_args.args[1]

        self.controller.predictor = FixedScorePredictor((0.8,))
        self._run_frame()

        self.gui.after_cancel.assert_called_once_with("recovery-timer")
        self.assertEqual(self.controller.state_machine.state, "DROWSY")
        self.assertEqual(self.gui.update_status.call_args.kwargs["status_type"], "DROWSY")
        self.controller.alert_manager.handle_status.assert_called_with("DROWSY")
        call_count = self.gui.update_status.call_count
        stale_callback()
        self.assertEqual(self.gui.update_status.call_count, call_count)

    def test_camera_stop_cancels_recovery_timer_and_old_callback_does_not_update_gui(self):
        self._run_scores((0.5, 0.8, 0.1))
        stale_callback = self.gui.after.call_args.args[1]

        self.controller.stop_camera()
        self.gui.after_cancel.assert_called_once_with("recovery-timer")
        self.assertFalse(self.controller.is_camera_running)
        self.assertEqual(self.controller.state_machine.state, "ALERT")
        self.assertEqual(
            self.gui.update_status.call_args.kwargs,
            {"status_type": "ALERT"},
        )
        call_count = self.gui.update_status.call_count
        stale_callback()
        self.assertEqual(self.gui.update_status.call_count, call_count)
        self.assertIsNone(self.controller._recovery_display_state)

    def test_tk_cancellation_error_is_safe_and_unexpected_error_is_logged(self):
        self._run_scores((0.5, 0.1))
        self.gui.after_cancel.side_effect = tkinter.TclError("already gone")
        self.controller._cancel_recovery_display()
        self.assertIsNone(self.controller._recovery_display_after_id)

        self._run_scores((0.5, 0.1))
        self.gui.after_cancel.side_effect = RuntimeError("unexpected cancellation failure")
        with patch("app.controller.logger.exception") as log_exception:
            self.controller._cancel_recovery_display()
        log_exception.assert_called_once()
        self.assertIsNone(self.controller._recovery_display_after_id)

    def _run_frame(self):
        self.controller.process_frame({
            "frame": None,
            "has_face": True,
            "ear": 0.3,
            "mar": 0.2,
            "pitch": 0.0,
            "yaw": 0.0,
            "roll": 0.0,
        })

    def test_recovery_expiry_restores_latest_live_status(self):
        self._show_recovery(("WARNING", "ALERT"))
        callback = self.gui.after.call_args.args[1]
        self.controller._present_ai_status("ALERT", "Live ALERT", "Latest RF score: 0.12", None)

        callback()
        self.assertEqual(
            self.gui.update_status.call_args.kwargs,
            {
                "status_type": "ALERT",
                "status_text": "Live ALERT",
                "advice_text": "Latest RF score: 0.12",
            },
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
