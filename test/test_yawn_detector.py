import unittest

from app.yawn_detector import YawnDetector


def _confirm_yawn(detector: YawnDetector, start: float) -> float:
    detector.update(0.70, timestamp=start)
    detector.update(0.70, timestamp=start + 0.60)
    detector.update(0.30, timestamp=start + 0.60)
    detector.update(0.30, timestamp=start + 1.10)
    return start + 1.10


class TestYawnDetector(unittest.TestCase):
    def test_one_sustained_yawn_is_confirmed_once_after_stable_close(self):
        detector = YawnDetector()
        self.assertFalse(detector.update(0.70, timestamp=0.0))
        self.assertFalse(detector.update(0.70, timestamp=0.60))
        self.assertFalse(detector.update(0.30, timestamp=0.60))
        self.assertFalse(detector.update(0.30, timestamp=1.09))
        self.assertTrue(detector.update(0.30, timestamp=1.10))
        self.assertFalse(detector.update(0.30, timestamp=1.70))
        self.assertEqual(detector.count(60.0, timestamp=1.70), 1)

    def test_short_opening_does_not_count(self):
        detector = YawnDetector()
        detector.update(0.70, timestamp=0.0)
        detector.update(0.70, timestamp=0.40)
        detector.update(0.30, timestamp=0.40)
        self.assertFalse(detector.update(0.30, timestamp=1.0))
        self.assertEqual(detector.count(timestamp=1.0), 0)

    def test_invalid_mar_or_missing_face_cancels_unconfirmed_event(self):
        for invalid_update in (
            lambda d: d.update(None, has_face=True, timestamp=0.7),
            lambda d: d.update(float("nan"), has_face=True, timestamp=0.7),
            lambda d: d.update(0.30, has_face=False, timestamp=0.7),
        ):
            detector = YawnDetector()
            detector.update(0.70, timestamp=0.0)
            detector.update(0.70, timestamp=0.60)
            invalid_update(detector)
            detector.update(0.30, timestamp=1.20)
            self.assertEqual(detector.count(timestamp=1.20), 0)

    def test_consecutive_yawns_count_in_rolling_windows_and_are_bounded(self):
        detector = YawnDetector(max_events=3)
        _confirm_yawn(detector, 0.0)
        _confirm_yawn(detector, 3.0)
        last_event = _confirm_yawn(detector, 6.0)

        self.assertEqual(detector.count(60.0, timestamp=last_event), 3)
        self.assertEqual(detector.count(90.0, timestamp=last_event), 3)
        self.assertEqual(detector.count(60.0, timestamp=last_event + 61.0), 0)

        _confirm_yawn(detector, 70.0)
        self.assertLessEqual(len(detector._confirmed_yawns), 3)

    def test_reset_clears_candidate_and_rolling_count(self):
        detector = YawnDetector()
        _confirm_yawn(detector, 0.0)
        detector.reset()
        self.assertEqual(detector.count(timestamp=2.0), 0)
        self.assertFalse(detector.update(0.30, timestamp=2.1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
