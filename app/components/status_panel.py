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
        kwargs.setdefault("height", 328)
        kwargs.setdefault("corner_radius", 12)
        kwargs.setdefault("fg_color", ("gray95", "#1e293b"))
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", ("gray80", "#334155"))
        super().__init__(parent, **kwargs)

        # Live AI text must not change the size requested from the parent layout.
        self.pack_propagate(False)
        self.current_status_type = "ALERT"
        self._last_responsive_signature = None
        self._last_responsive_size_bucket = None
        self._build_ui()
        self.bind("<Configure>", self._on_resize, add="+")

    def _build_ui(self):
        """Khởi tạo giao diện thẻ trạng thái."""
        self.grid_columnconfigure(0, weight=1)

        # 1. Tiêu đề khung
        self.lbl_header = ctk.CTkLabel(
            self,
            text="⚡ TRẠNG THÁI TÀI XẾ (DRIVER STATUS)",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=("#374151", "#e2e8f0")
        )
        self.lbl_header.pack(anchor="w", padx=15, pady=(12, 6))

        # 2. Badge lớn hiển thị trạng thái nổi bật
        cfg = app_config.STATUS_CONFIG["ALERT"]
        self.status_badge_frame = ctk.CTkFrame(
            self,
            corner_radius=8,
            fg_color=cfg["badge_color"],
            height=44
        )
        self.status_badge_frame.pack(fill="x", padx=15, pady=4)
        self.status_badge_frame.pack_propagate(False)

        self.lbl_status_badge = ctk.CTkLabel(
            self.status_badge_frame,
            text=f"{cfg['icon']}  {cfg['title']}",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color="#ffffff"
        )
        self.lbl_status_badge.pack(expand=True)

        # 2B. Khung hiển thị Drowsiness Score realtime từ Random Forest
        self.score_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        self.score_box.pack(fill="x", padx=15, pady=(6, 2))

        self.score_top_row = ctk.CTkFrame(self.score_box, fg_color="transparent")
        self.score_top_row.pack(fill="x", padx=12, pady=(8, 2))

        self.lbl_score_title = ctk.CTkLabel(
            self.score_top_row,
            text="Drowsiness Score (Random Forest):",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=("#374151", "#cbd5e1")
        )
        self.lbl_score_title.pack(side="left")

        self.lbl_drowsy_score = ctk.CTkLabel(
            self.score_top_row,
            text="N/A",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            text_color=self._NA_COLOR
        )
        self.lbl_drowsy_score.pack(side="right")

        self.progress_drowsy_score = ctk.CTkProgressBar(self.score_box, height=8, corner_radius=4)
        self.progress_drowsy_score.pack(fill="x", padx=12, pady=(2, 4))
        self.progress_drowsy_score.set(0.0)
        self._default_score_bar_color = self.progress_drowsy_score.cget("progress_color")

        self.score_meta_row = ctk.CTkFrame(self.score_box, fg_color="transparent")
        self.score_meta_row.pack(fill="x", padx=12, pady=(0, 8))

        self.lbl_model_debug = ctk.CTkLabel(
            self.score_meta_row,
            text="Model RF Label: N/A",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=self._NA_COLOR
        )
        self.lbl_model_debug.pack(side="left")

        ctk.CTkLabel(
            self.score_meta_row,
            text="Score thô RF (chưa hiệu chuẩn)",
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color=("#6b7280", "#64748b")
        ).pack(side="right")

        # 3. Khung chi tiết: Trạng thái & Nhận xét
        self.details_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        self.details_box.pack(fill="x", padx=15, pady=(6, 10))

        # Dòng 1: Trạng thái tỉnh táo
        self.state_row = ctk.CTkFrame(self.details_box, fg_color="transparent", height=48)
        self.state_row.pack(fill="x", padx=12, pady=(8, 4))
        self.state_row.pack_propagate(False)

        self.lbl_state_title = ctk.CTkLabel(
            self.state_row,
            text="Trạng thái:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        )
        self.lbl_state_title.pack(side="left")

        self.lbl_state_val = ctk.CTkLabel(
            self.state_row,
            text=cfg["status_text"],
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=(cfg["badge_color"], cfg["badge_color"])
        )
        self.lbl_state_val.pack(side="left", padx=(8, 0))

        # Gạch ngăn cách
        self.separator = ctk.CTkFrame(self.details_box, height=1, fg_color=("gray80", "#1e293b"))
        self.separator.pack(fill="x", padx=12, pady=2)

        # Dòng 2: Lời đánh giá / Nhận xét trạng thái
        self.advice_row = ctk.CTkFrame(self.details_box, fg_color="transparent", height=98)
        self.advice_row.pack(fill="x", padx=12, pady=(4, 8))
        self.advice_row.pack_propagate(False)

        self.lbl_advice_title = ctk.CTkLabel(
            self.advice_row,
            text="Nhận xét / Lời khuyên:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        )
        self.lbl_advice_title.pack(anchor="w")

        self.advice_textbox = ctk.CTkTextbox(
            self.advice_row,
            width=340,
            height=52,
            corner_radius=0,
            border_width=0,
            fg_color="transparent",
            activate_scrollbars=True,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("#1f2937", "#e2e8f0"),
            wrap="word",
        )
        self.advice_textbox.pack(fill="both", expand=True, pady=(3, 0))
        self._set_advice_text(cfg["advice_text"])
        self.advice_textbox.configure(state="disabled")

    @staticmethod
    def _responsive_layout(width: int, height: int) -> dict:
        """Return bounded font and spacing values for the panel's current size."""
        raw_scale = min(1.45, max(1.0, 0.55 * width / 430.0 + 0.45 * height / 300.0))
        scale = round(raw_scale * 20) / 20
        padding = round(12 * scale)
        outer_padding = round(15 * scale)
        available_width = width - 2 * outer_padding - 2 * padding - 12
        return {
            "scale": scale,
            "padding": padding,
            "outer_padding": outer_padding,
            "header_font": round(13 * scale),
            "badge_font": round(16 * scale),
            "score_title_font": round(12 * scale),
            "score_value_font": round(13 * scale),
            "state_font": round(12 * scale),
            "advice_font": round(12 * scale),
            "advice_height": round(52 * scale),
            "state_row_height": round(48 * scale),
            "advice_row_height": round(86 * scale),
            "badge_height": round(44 * scale),
            "wraplength": max(220, (available_width // 8) * 8),
        }

    def _on_resize(self, event):
        """Resize text and spacing once per distinct panel layout."""
        if event.width < 100 or event.height < 100:
            return

        size_bucket = (event.width // 8, event.height // 16)
        if size_bucket == self._last_responsive_size_bucket:
            return
        self._last_responsive_size_bucket = size_bucket

        layout = self._responsive_layout(event.width, event.height)
        signature = tuple(sorted(layout.items()))
        if signature == self._last_responsive_signature:
            return
        self._last_responsive_signature = signature

        scale = layout["scale"]
        padding = layout["padding"]
        outer_padding = layout["outer_padding"]

        self.lbl_header.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["header_font"], weight="bold")
        )
        self.lbl_header.pack_configure(
            padx=outer_padding,
            pady=(round(12 * scale), round(6 * scale)),
        )
        self.status_badge_frame.configure(height=layout["badge_height"])
        self.status_badge_frame.pack_configure(padx=outer_padding, pady=round(4 * scale))
        self.lbl_status_badge.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["badge_font"], weight="bold")
        )

        self.score_box.pack_configure(
            padx=outer_padding,
            pady=(round(6 * scale), round(2 * scale)),
        )
        self.score_top_row.pack_configure(
            padx=padding,
            pady=(round(8 * scale), round(2 * scale)),
        )
        self.lbl_score_title.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["score_title_font"], weight="bold")
        )
        self.lbl_drowsy_score.configure(
            font=ctk.CTkFont(family="Consolas", size=layout["score_value_font"], weight="bold")
        )
        self.progress_drowsy_score.configure(height=round(8 * scale))
        self.progress_drowsy_score.pack_configure(
            padx=padding,
            pady=(round(2 * scale), round(4 * scale)),
        )
        self.score_meta_row.pack_configure(
            padx=padding,
            pady=(0, round(8 * scale)),
        )

        self.details_box.pack_configure(
            padx=outer_padding,
            pady=(round(6 * scale), round(10 * scale)),
        )
        self.state_row.pack_configure(
            padx=padding,
            pady=(round(8 * scale), round(4 * scale)),
        )
        self.state_row.configure(height=layout["state_row_height"])
        self.lbl_state_title.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["state_font"], weight="bold")
        )
        self.lbl_state_val.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["state_font"], weight="bold"),
            wraplength=layout["wraplength"],
        )
        self.lbl_state_val.pack_configure(padx=(round(8 * scale), 0))
        self.separator.pack_configure(padx=padding, pady=round(2 * scale))
        self.advice_row.pack_configure(
            padx=padding,
            pady=(round(4 * scale), round(8 * scale)),
        )
        self.advice_row.configure(height=layout["advice_row_height"])
        self.lbl_advice_title.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["advice_font"], weight="bold")
        )
        self.advice_textbox.configure(
            font=ctk.CTkFont(family="Segoe UI", size=layout["advice_font"]),
            height=layout["advice_height"],
        )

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
