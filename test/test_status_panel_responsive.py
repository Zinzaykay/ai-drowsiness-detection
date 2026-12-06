import unittest
from unittest.mock import patch

import customtkinter as ctk

from app import app_config
from app.components.status_panel import StatusPanel
from app.gui import DrowsinessGUI


class TestStatusPanelResponsiveLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = ctk.CTk()
            cls.root.geometry("390x420")
            cls.panel = StatusPanel(cls.root)
            cls.panel.pack(fill="both", expand=True)
            cls.root.update()
        except Exception as exc:
            if hasattr(cls, "root"):
                cls.root.destroy()
            raise unittest.SkipTest(f"Tkinter display not available: {exc}")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "root"):
            cls.root.destroy()

    def test_small_layout_stays_close_to_current_font_sizes(self):
        layout = StatusPanel._responsive_layout(390, 270)
        self.assertEqual(layout["scale"], 1.0)
        self.assertEqual(layout["badge_font"], 16)
        self.assertEqual(layout["state_font"], 12)

    def test_large_layout_increases_fonts_spacing_and_wrap_width(self):
        small = StatusPanel._responsive_layout(390, 270)
        large = StatusPanel._responsive_layout(800, 600)

        self.assertGreater(large["badge_font"], small["badge_font"])
        self.assertGreaterEqual(large["badge_font"], 20)
        self.assertGreater(large["state_font"], small["state_font"])
        self.assertGreater(large["padding"], small["padding"])
        self.assertGreater(large["wraplength"], small["wraplength"])

    def test_real_panel_resizes_fonts_padding_wrap_and_long_text(self):
        self.root.geometry("390x420")
        self.root.update()

        with patch.object(self.panel, "_responsive_layout") as layout_calculation:
            self.root.geometry("391x420")
            self.root.update()
            layout_calculation.assert_not_called()

        self.root.geometry("390x420")
        self.root.update()
        small_badge_font = self.panel.lbl_status_badge.cget("font").cget("size")
        small_wraplength = self.panel.advice_textbox.winfo_width()
        small_padding = self.panel.lbl_header.pack_info()["padx"]
        small_signature = self.panel._last_responsive_signature

        self.panel.update_status(
            "WARNING",
            status_text="Có dấu hiệu mệt mỏi " * 3,
            advice_text="Tiếp tục tập trung quan sát đường đi và nghỉ ngơi khi cần. " * 3,
        )
        self.root.update_idletasks()
        self.assertEqual(self.panel._last_responsive_signature, small_signature)
        self.assertGreaterEqual(
            self.panel.advice_textbox.winfo_height(),
            self.panel.advice_textbox.winfo_reqheight(),
        )
        self.assertGreaterEqual(
            self.panel.lbl_state_val.winfo_height(),
            self.panel.lbl_state_val.winfo_reqheight(),
        )
        self.assertGreaterEqual(
            self.panel.advice_textbox.winfo_height(),
            self.panel.advice_textbox.winfo_reqheight(),
        )

        self.root.geometry("800x600")
        self.root.update()

        large_badge_font = self.panel.lbl_status_badge.cget("font").cget("size")
        large_wraplength = self.panel.advice_textbox.winfo_width()
        large_padding = self.panel.lbl_header.pack_info()["padx"]

        self.assertGreater(large_badge_font, small_badge_font)
        self.assertGreater(large_wraplength, small_wraplength)
        self.assertGreater(large_padding, small_padding)
        self.assertGreaterEqual(
            self.panel.lbl_state_val.winfo_height(),
            self.panel.lbl_state_val.winfo_reqheight(),
        )
        self.assertGreaterEqual(
            self.panel.advice_textbox.winfo_height(),
            self.panel.advice_textbox.winfo_reqheight(),
        )

        self.root.attributes("-fullscreen", True)
        self.root.update()
        fullscreen_wraplength = self.panel.advice_textbox.winfo_width()
        self.assertGreaterEqual(fullscreen_wraplength, large_wraplength)

        self.root.attributes("-fullscreen", False)
        scaling = ctk.ScalingTracker.get_widget_scaling(self.panel) or 1.0
        for width, height in ((520, 420), (900, 700), (640, 500), (1024, 768), (390, 420)):
            self.root.geometry(f"{width}x{height}")
            self.root.update()
            self.assertEqual(self.panel.winfo_width(), round(width * scaling))
            self.assertGreater(self.panel.advice_textbox.winfo_width(), 0)
        self.assertEqual(
            self.panel.lbl_status_badge.cget("font").cget("size"),
            small_badge_font,
        )

    def test_state_changes_keep_panel_geometry_fixed(self):
        self.root.geometry("390x420")
        self.root.update()
        stable_geometry = (
            self.panel.winfo_width(),
            self.panel.winfo_height(),
            self.panel.winfo_reqwidth(),
            self.panel.winfo_reqheight(),
            self.panel.advice_textbox.winfo_height(),
            self.panel.advice_textbox.winfo_reqheight(),
        )

        updates = (
            ("ALERT", "Ổn định", "Tập trung quan sát đường đi."),
            ("WARNING", "Có dấu hiệu mệt mỏi", "Nghỉ ngơi khi cần. " * 12),
            ("DROWSY", "CẢNH BÁO: BUỒN NGỦ", "Dừng xe an toàn để nghỉ ngơi. " * 20),
        )
        for index in range(30):
            self.panel.update_status(*updates[index % len(updates)])
            self.panel.update_drowsiness_score(
                score=(index % 10) / 10,
                model_label="DROWSY" if index % 2 else "ALERT",
            )
            self.root.update_idletasks()
            current_geometry = (
                self.panel.winfo_width(),
                self.panel.winfo_height(),
                self.panel.winfo_reqwidth(),
                self.panel.winfo_reqheight(),
                self.panel.advice_textbox.winfo_height(),
                self.panel.advice_textbox.winfo_reqheight(),
            )
            self.assertEqual(current_geometry, stable_geometry)
        self.assertIn(
            "Dừng xe an toàn",
            self.panel.advice_textbox.get("1.0", "end-1c"),
        )


class TestFullGUIResizeVisibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.gui = DrowsinessGUI()
            cls.gui.update()
        except Exception as exc:
            if hasattr(cls, "gui"):
                cls.gui.destroy()
            raise unittest.SkipTest(f"Tkinter display not available: {exc}")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "gui") and cls.gui is not None:
            cls.gui.destroy()

    def _assert_right_column_visible(self):
        sp = self.gui.status_panel
        mp = self.gui.metrics_panel
        hp = self.gui.history_panel

        self.assertGreaterEqual(sp.advice_textbox.winfo_height(), sp.advice_textbox.winfo_reqheight())
        self.assertGreater(sp.advice_textbox.winfo_width(), 100)
        self.assertGreaterEqual(sp.lbl_state_val.winfo_height(), sp.lbl_state_val.winfo_reqheight())
        self.assertGreaterEqual(mp.winfo_height(), mp.winfo_reqheight())
        self.assertGreater(hp.winfo_height(), 50)

    def test_right_column_stays_unclipped_across_resolutions_and_fullscreen(self):
        for geom in ("1280x720", "1024x600", "1366x768", "1280x720"):
            self.gui.geometry(geom)
            self.gui.update()
            for level in app_config.STATUS_CONFIG:
                self.gui.update_status(level)
                self.gui.update_idletasks()
                self._assert_right_column_visible()

        self.gui.attributes("-fullscreen", True)
        self.gui.update()
        self._assert_right_column_visible()

        self.gui.attributes("-fullscreen", False)
        self.gui.geometry("1280x720")
        self.gui.update()
        self._assert_right_column_visible()

    def test_camera_frame_fits_viewport_without_dpi_zoom_crop(self):
        import numpy as np

        self.gui.camera_view.set_camera_state(True)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)

        for is_fullscreen in (False, True, False):
            self.gui.attributes("-fullscreen", is_fullscreen)
            if not is_fullscreen:
                self.gui.geometry("1280x720")
            self.gui.update()
            self.gui.camera_view.update_frame(frame)
            vc = self.gui.camera_view.video_container
            ref = self.gui.camera_view._image_reference
            scaling = ctk.ScalingTracker.get_widget_scaling(vc) or 1.0
            rendered_w, rendered_h = ref._get_scaled_size(scaling)
            self.assertLessEqual(rendered_w, vc.winfo_width())
            self.assertLessEqual(rendered_h, vc.winfo_height())

        self.gui.camera_view.set_camera_state(False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
