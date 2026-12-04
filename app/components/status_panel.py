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
        kwargs.setdefault("corner_radius", 12)
        kwargs.setdefault("fg_color", ("gray95", "#1e293b"))
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", ("gray80", "#334155"))
        super().__init__(parent, **kwargs)

        self.current_status_type = "ALERT"
        self._build_ui()

    def _build_ui(self):
        """Khởi tạo giao diện thẻ trạng thái."""
        self.grid_columnconfigure(0, weight=1)

        # 1. Tiêu đề khung
        lbl_header = ctk.CTkLabel(
            self,
            text="⚡ TRẠNG THÁI TÀI XẾ (DRIVER STATUS)",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=("#374151", "#e2e8f0")
        )
        lbl_header.pack(anchor="w", padx=15, pady=(12, 6))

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
        score_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        score_box.pack(fill="x", padx=15, pady=(6, 2))

        score_top_row = ctk.CTkFrame(score_box, fg_color="transparent")
        score_top_row.pack(fill="x", padx=12, pady=(8, 2))

        ctk.CTkLabel(
            score_top_row,
            text="Drowsiness Score (Random Forest):",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=("#374151", "#cbd5e1")
        ).pack(side="left")

        self.lbl_drowsy_score = ctk.CTkLabel(
            score_top_row,
            text="N/A",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            text_color=self._NA_COLOR
        )
        self.lbl_drowsy_score.pack(side="right")

        self.progress_drowsy_score = ctk.CTkProgressBar(score_box, height=8, corner_radius=4)
        self.progress_drowsy_score.pack(fill="x", padx=12, pady=(2, 4))
        self.progress_drowsy_score.set(0.0)
        self._default_score_bar_color = self.progress_drowsy_score.cget("progress_color")

        score_meta_row = ctk.CTkFrame(score_box, fg_color="transparent")
        score_meta_row.pack(fill="x", padx=12, pady=(0, 8))

        self.lbl_model_debug = ctk.CTkLabel(
            score_meta_row,
            text="Model RF Label: N/A",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=self._NA_COLOR
        )
        self.lbl_model_debug.pack(side="left")

        ctk.CTkLabel(
            score_meta_row,
            text="Score thô RF (chưa hiệu chuẩn)",
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color=("#6b7280", "#64748b")
        ).pack(side="right")

        # 3. Khung chi tiết: Trạng thái & Nhận xét
        details_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        details_box.pack(fill="x", padx=15, pady=(6, 10))

        # Dòng 1: Trạng thái tỉnh táo
        row1 = ctk.CTkFrame(details_box, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=(8, 4))

        lbl_state_title = ctk.CTkLabel(
            row1,
            text="Trạng thái:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        )
        lbl_state_title.pack(side="left")

        self.lbl_state_val = ctk.CTkLabel(
            row1,
            text=cfg["status_text"],
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=(cfg["badge_color"], cfg["badge_color"])
        )
        self.lbl_state_val.pack(side="left", padx=(8, 0))

        # Gạch ngăn cách
        separator = ctk.CTkFrame(details_box, height=1, fg_color=("gray80", "#1e293b"))
        separator.pack(fill="x", padx=12, pady=2)

        # Dòng 2: Lời đánh giá / Nhận xét trạng thái
        row2 = ctk.CTkFrame(details_box, fg_color="transparent")
        row2.pack(fill="x", padx=12, pady=(4, 8))

        lbl_advice_title = ctk.CTkLabel(
            row2,
            text="Nhận xét / Lời khuyên:",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        )
        lbl_advice_title.pack(anchor="w")

        self.lbl_advice_val = ctk.CTkLabel(
            row2,
            text=cfg["advice_text"],
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("#1f2937", "#e2e8f0"),
            wraplength=380,
            justify="left"
        )
        self.lbl_advice_val.pack(anchor="w", pady=(3, 0))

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
        self.lbl_advice_val.configure(text=a_text)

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
