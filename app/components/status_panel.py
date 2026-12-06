"""
Component hiển thị trạng thái tỉnh táo, Drowsiness Score (Random Forest)
và lời nhận xét/đánh giá của tài xế.
"""

import customtkinter as ctk
from app import app_config


class StatusPanel(ctk.CTkFrame):
    """
    Component hiển thị trạng thái tài xế (Driver Status):
    - Badge trạng thái lớn (Icon + ALERT/WARNING/DROWSY)
    - Drowsiness Score realtime từ model Random Forest (chưa hiệu chuẩn) + nhãn dự đoán model
    - Dòng trạng thái tỉnh táo
    - Dòng nhận xét / lời khuyên an toàn
    """

    _NA_COLOR = ("#6b7280", "#94a3b8")

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("width", 380)
        kwargs.setdefault("height", 305)
        kwargs.setdefault("corner_radius", 12)
        kwargs.setdefault("fg_color", ("gray95", "#1e293b"))
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", ("gray80", "#334155"))
        super().__init__(parent, **kwargs)

        # Live AI text must not change the size requested from the parent layout.
        self.pack_propagate(False)
        self.current_status_type = "ALERT"
        self._last_responsive_signature = None
        self._last_layout_key = None
        self._last_responsive_size_bucket = None
        self._pending_resize_size = None
        self._resize_after_id = None
        self._build_ui()
        self.bind("<Configure>", self._on_resize, add="+")

    def destroy(self):
        after_id = self._resize_after_id
        self._resize_after_id = None
        if after_id is not None:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass
        super().destroy()

    def _build_ui(self):
        """Khởi tạo giao diện thẻ trạng thái."""
        self.grid_columnconfigure(0, weight=1)

        self._font_header = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self._font_badge = ctk.CTkFont(family="Segoe UI", size=16, weight="bold")
        self._font_score_title = ctk.CTkFont(family="Segoe UI", size=12, weight="bold")
        self._font_score_value = ctk.CTkFont(family="Consolas", size=13, weight="bold")
        self._font_score_meta = ctk.CTkFont(family="Consolas", size=11)
        self._font_score_note = ctk.CTkFont(family="Segoe UI", size=10)
        self._font_state = ctk.CTkFont(family="Segoe UI", size=12, weight="bold")
        self._font_advice_title = ctk.CTkFont(family="Segoe UI", size=12, weight="bold")
        self._font_advice = ctk.CTkFont(family="Segoe UI", size=12)

        # 1. Tiêu đề khung
        self.lbl_header = ctk.CTkLabel(
            self,
            text="⚡ TRẠNG THÁI TÀI XẾ (DRIVER STATUS)",
            font=self._font_header,
            height=20,
            text_color=("#374151", "#e2e8f0")
        )
        self.lbl_header.pack(anchor="w", padx=15, pady=(10, 4))

        # 2. Badge lớn hiển thị trạng thái nổi bật
        cfg = app_config.STATUS_CONFIG["ALERT"]
        self.status_badge_frame = ctk.CTkFrame(
            self,
            corner_radius=8,
            fg_color=cfg["badge_color"],
            height=40
        )
        self.status_badge_frame.pack(fill="x", padx=15, pady=(2, 4))
        self.status_badge_frame.pack_propagate(False)

        self.lbl_status_badge = ctk.CTkLabel(
            self.status_badge_frame,
            text=f"{cfg['icon']}  {cfg['title']}",
            font=self._font_badge,
            text_color="#ffffff"
        )
        self.lbl_status_badge.pack(expand=True)

        # 2B. Khung hiển thị Drowsiness Score realtime từ Random Forest
        self.score_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        self.score_box.pack(fill="x", padx=15, pady=(4, 2))

        self.score_top_row = ctk.CTkFrame(self.score_box, fg_color="transparent")
        self.score_top_row.pack(fill="x", padx=12, pady=(6, 2))

        self.lbl_score_title = ctk.CTkLabel(
            self.score_top_row,
            text="Drowsiness Score (Random Forest):",
            font=self._font_score_title,
            height=18,
            text_color=("#374151", "#cbd5e1")
        )
        self.lbl_score_title.pack(side="left")

        self.lbl_drowsy_score = ctk.CTkLabel(
            self.score_top_row,
            text="N/A",
            font=self._font_score_value,
            height=18,
            text_color=self._NA_COLOR
        )
        self.lbl_drowsy_score.pack(side="right")

        self.progress_drowsy_score = ctk.CTkProgressBar(self.score_box, height=8, corner_radius=4)
        self.progress_drowsy_score.pack(fill="x", padx=12, pady=(2, 3))
        self.progress_drowsy_score.set(0.0)
        self._default_score_bar_color = self.progress_drowsy_score.cget("progress_color")

        self.score_meta_row = ctk.CTkFrame(self.score_box, fg_color="transparent")
        self.score_meta_row.pack(fill="x", padx=12, pady=(0, 6))

        self.lbl_model_debug = ctk.CTkLabel(
            self.score_meta_row,
            text="Model RF Label: N/A",
            font=self._font_score_meta,
            height=16,
            text_color=self._NA_COLOR
        )
        self.lbl_model_debug.pack(side="left")

        self.lbl_score_note = ctk.CTkLabel(
            self.score_meta_row,
            text="Score thô RF (chưa hiệu chuẩn)",
            font=self._font_score_note,
            height=16,
            text_color=("#6b7280", "#64748b")
        )
        self.lbl_score_note.pack(side="right")

        # 3. Khung chi tiết: Trạng thái & Nhận xét
        self.details_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        self.details_box.pack(fill="both", expand=True, padx=15, pady=(4, 8))

        # Dòng 1: Trạng thái tỉnh táo
        self.state_row = ctk.CTkFrame(self.details_box, fg_color="transparent", height=38)
        self.state_row.pack(fill="x", padx=12, pady=(6, 2))
        self.state_row.pack_propagate(False)

        self.lbl_state_title = ctk.CTkLabel(
            self.state_row,
            text="Trạng thái:",
            font=self._font_state,
            height=18,
            text_color=("#4b5563", "#94a3b8")
        )
        self.lbl_state_title.pack(side="left")

        self.lbl_state_val = ctk.CTkLabel(
            self.state_row,
            text=cfg["status_text"],
            font=self._font_state,
            height=18,
            text_color=(cfg["badge_color"], cfg["badge_color"]),
            wraplength=224,
            justify="left",
            anchor="w",
        )
        self.lbl_state_val.pack(side="left", padx=(8, 0))

        # Gạch ngăn cách
        self.separator = ctk.CTkFrame(self.details_box, height=1, fg_color=("gray80", "#1e293b"))
        self.separator.pack(fill="x", padx=12, pady=2)

        # Dòng 2: Lời đánh giá / Nhận xét trạng thái
        self.advice_row = ctk.CTkFrame(self.details_box, fg_color="transparent")
        self.advice_row.pack(fill="both", expand=True, padx=12, pady=(2, 6))

        self.lbl_advice_title = ctk.CTkLabel(
            self.advice_row,
            text="Nhận xét / Lời khuyên:",
            font=self._font_advice_title,
            height=18,
            text_color=("#4b5563", "#94a3b8")
        )
        self.lbl_advice_title.pack(anchor="w")

        self.advice_textbox = ctk.CTkTextbox(
            self.advice_row,
            width=200,
            height=36,
            corner_radius=0,
            border_width=0,
            fg_color="transparent",
            activate_scrollbars=True,
            font=self._font_advice,
            text_color=("#1f2937", "#e2e8f0"),
            wrap="word",
        )
        self.advice_textbox.pack(fill="both", expand=True, pady=(2, 0))
        self._set_advice_text(cfg["advice_text"])
        self.advice_textbox.configure(state="disabled")

    @staticmethod
    def _responsive_layout(width: int, height: int) -> dict:
        """Return bounded font and spacing values for the panel's logical size."""
        width_scale = width / 430.0
        height_scale = height / 340.0
        raw_scale = min(1.4, max(1.0, min(width_scale, height_scale)))
        scale = round(raw_scale * 10) / 10
        compact = scale == 1.0 and height < 295

        padding = round(10 * scale) if compact else round(12 * scale)
        outer_padding = round(12 * scale) if compact else round(15 * scale)
        title_reserve = round(88 * scale)
        available_width = width - 2 * outer_padding - 2 * padding - title_reserve - 12
        return {
            "scale": scale,
            "compact": compact,
            "padding": padding,
            "outer_padding": outer_padding,
            "header_font": round(13 * scale),
            "badge_font": round(16 * scale),
            "score_title_font": round(12 * scale),
            "score_value_font": round(13 * scale),
            "score_meta_font": round(11 * scale),
            "score_note_font": round(10 * scale),
            "state_font": round(12 * scale),
            "advice_font": round(12 * scale),
            "advice_height": 34 if compact else round(44 * scale),
            "state_row_height": 34 if compact else round(40 * scale),
            "badge_height": 34 if compact else round(40 * scale),
            "wraplength": max(160, (available_width // 16) * 16),
        }

    def _get_widget_scaling(self) -> float:
        try:
            scaling = float(ctk.ScalingTracker.get_widget_scaling(self))
            return scaling if scaling > 0 else 1.0
        except Exception:
            return 1.0

    def _on_resize(self, event):
        """Coalesce resize events and update layout in logical coordinates."""
        if event.width < 100 or event.height < 100:
            return

        scaling = self._get_widget_scaling()
        logical_w = max(1, round(event.width / scaling))
        logical_h = max(1, round(event.height / scaling))

        size_bucket = (logical_w // 8, logical_h // 16)
        if size_bucket == self._last_responsive_size_bucket:
            return
        self._last_responsive_size_bucket = size_bucket
        self._pending_resize_size = (logical_w, logical_h)

        if self._resize_after_id is None:
            self._resize_after_id = self.after_idle(self._flush_pending_resize)

    def _flush_pending_resize(self):
        self._resize_after_id = None
        if self._pending_resize_size is None:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        logical_w, logical_h = self._pending_resize_size
        self._apply_responsive_layout(logical_w, logical_h)

    @staticmethod
    def _set_font_size(font_obj: ctk.CTkFont, size: int):
        if font_obj.cget("size") != size:
            font_obj.configure(size=size)

    def _apply_responsive_layout(self, width: int, height: int):
        layout = self._responsive_layout(width, height)
        signature = tuple(sorted(layout.items()))
        if signature == self._last_responsive_signature:
            return
        self._last_responsive_signature = signature

        layout_key = tuple((k, v) for k, v in signature if k != "wraplength")
        if layout_key == self._last_layout_key:
            self.lbl_state_val.configure(wraplength=layout["wraplength"])
            return
        self._last_layout_key = layout_key

        scale = layout["scale"]
        compact = layout["compact"]
        padding = layout["padding"]
        outer_padding = layout["outer_padding"]

        self._set_font_size(self._font_header, layout["header_font"])
        self._set_font_size(self._font_badge, layout["badge_font"])
        self._set_font_size(self._font_score_title, layout["score_title_font"])
        self._set_font_size(self._font_score_value, layout["score_value_font"])
        self._set_font_size(self._font_score_meta, layout["score_meta_font"])
        self._set_font_size(self._font_score_note, layout["score_note_font"])
        self._set_font_size(self._font_state, layout["state_font"])
        self._set_font_size(self._font_advice_title, layout["advice_font"])
        self._set_font_size(self._font_advice, layout["advice_font"])

        header_pady = (6, 2) if compact else (round(10 * scale), round(4 * scale))
        badge_pady = (2, 2) if compact else (round(2 * scale), round(4 * scale))
        score_pady = (2, 2) if compact else (round(4 * scale), round(2 * scale))
        score_top_pady = (4, 1) if compact else (round(6 * scale), round(2 * scale))
        progress_pady = (1, 2) if compact else (round(2 * scale), round(3 * scale))
        score_meta_pady = (0, 4) if compact else (0, round(6 * scale))
        details_pady = (2, 6) if compact else (round(4 * scale), round(8 * scale))
        state_pady = (4, 1) if compact else (round(6 * scale), round(2 * scale))
        advice_pady = (1, 4) if compact else (round(2 * scale), round(6 * scale))

        self.lbl_header.configure(height=round(20 * scale))
        self.lbl_header.pack_configure(padx=outer_padding, pady=header_pady)
        self.status_badge_frame.configure(height=layout["badge_height"])
        self.status_badge_frame.pack_configure(padx=outer_padding, pady=badge_pady)

        self.score_box.pack_configure(padx=outer_padding, pady=score_pady)
        self.lbl_score_title.configure(height=round(18 * scale))
        self.lbl_drowsy_score.configure(height=round(18 * scale))
        self.score_top_row.pack_configure(padx=padding, pady=score_top_pady)
        self.progress_drowsy_score.configure(height=6 if compact else round(8 * scale))
        self.progress_drowsy_score.pack_configure(padx=padding, pady=progress_pady)
        self.lbl_model_debug.configure(height=round(16 * scale))
        self.lbl_score_note.configure(height=round(16 * scale))
        self.score_meta_row.pack_configure(padx=padding, pady=score_meta_pady)

        self.details_box.pack_configure(padx=outer_padding, pady=details_pady)
        self.state_row.configure(height=layout["state_row_height"])
        self.state_row.pack_configure(padx=padding, pady=state_pady)
        self.lbl_state_title.configure(height=round(18 * scale))
        self.lbl_state_val.configure(wraplength=layout["wraplength"])
        self.lbl_state_val.pack_configure(padx=(round(8 * scale), 0))
        self.separator.pack_configure(padx=padding, pady=1 if compact else round(2 * scale))
        self.lbl_advice_title.configure(height=round(18 * scale))
        self.advice_row.pack_configure(padx=padding, pady=advice_pady)

    # ==========================================================================
    # CÁC PHƯƠNG THỨC PUBLIC API
    # ==========================================================================
    def update_status(self, status_type, status_text=None, advice_text=None):
        """
        Cập nhật toàn bộ khung trạng thái (ALERT / WARNING / DROWSY).
        :param status_type: "ALERT" | "WARNING" | "DROWSY"
        :param status_text: Dòng mô tả trạng thái tỉnh táo (nếu None sẽ lấy mặc định từ app_config)
        :param advice_text: Lời nhận xét / đánh giá (nếu None sẽ lấy mặc định từ app_config)
        """
        status_type = status_type.upper()
        if status_type not in app_config.STATUS_CONFIG:
            status_type = "ALERT"

        cfg = app_config.STATUS_CONFIG[status_type]
        self.current_status_type = status_type

        # 1. Cập nhật Badge
        self.status_badge_frame.configure(fg_color=cfg["badge_color"])
        self.lbl_status_badge.configure(text=f"{cfg['icon']}  {cfg['title']}")

        # 2. Cập nhật dòng trạng thái tỉnh táo
        s_text = status_text if status_text else cfg["status_text"]
        self.lbl_state_val.configure(text=s_text, text_color=cfg["badge_color"])

        # 3. Cập nhật dòng nhận xét
        a_text = advice_text if advice_text else cfg["advice_text"]
        self._set_advice_text(a_text)

    def _set_advice_text(self, text: str):
        self.advice_textbox.configure(state="normal")
        self.advice_textbox.delete("1.0", "end")
        self.advice_textbox.insert("1.0", text)
        self.advice_textbox.configure(state="disabled")

    def update_drowsiness_score(self, score=None, model_label=None, color=None):
        """
        Cập nhật hiển thị Drowsiness Score thô từ Random Forest và nhãn dự đoán model.
        :param score: Giá trị float trong [0.0, 1.0] hoặc None nếu chưa có dự đoán.
        :param model_label: Nhãn dự đoán nhị phân của model ("ALERT" / "DROWSY") hoặc None.
        :param color: Màu hiển thị do Controller quyết định.
        """
        if score is None:
            self.lbl_drowsy_score.configure(text="N/A", text_color=self._NA_COLOR)
            self.progress_drowsy_score.set(0.0)
            self.progress_drowsy_score.configure(progress_color=self._default_score_bar_color)
        else:
            clamped = max(0.0, min(1.0, float(score)))
            active_color = color or "#10b981"
            self.lbl_drowsy_score.configure(
                text=f"{clamped * 100.0:.1f}% ({clamped:.3f})",
                text_color=active_color
            )
            self.progress_drowsy_score.set(clamped)
            self.progress_drowsy_score.configure(progress_color=active_color)

        if model_label:
            label_color = "#ef4444" if str(model_label).upper() == "DROWSY" else "#10b981"
            self.lbl_model_debug.configure(
                text=f"Model RF Label: {str(model_label).upper()}",
                text_color=label_color
            )
        else:
            self.lbl_model_debug.configure(
                text="Model RF Label: N/A",
                text_color=self._NA_COLOR
            )
