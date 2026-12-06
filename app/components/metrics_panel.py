"""
Component hiển thị các chỉ số AI theo thời gian thực (EAR, MAR, Pitch, Yaw, Roll).
"""

import customtkinter as ctk


class MetricsPanel(ctk.CTkFrame):
    """
    Component hiển thị các chỉ số thị giác máy tính:
    - EAR (Eye Aspect Ratio): Tỉ lệ mở mắt.
    - MAR (Mouth Aspect Ratio): Tỉ lệ mở miệng.
    - Pitch, Yaw, Roll: Các góc tư thế đầu (độ).

    Lưu ý kiến trúc: MetricsPanel chỉ đảm nhận hiển thị giá trị và thanh tiến trình.
    Việc xác định màu sắc (bình thường hay cảnh báo) do Controller/app_config quyết định và truyền vào,
    MetricsPanel không tự tiện so sánh ngưỡng.
    """

    _NA_COLOR = ("#6b7280", "#94a3b8")
    _DEFAULT_VALUE_COLOR = ("#10b981", "#34d399")

    def __init__(self, parent, **kwargs):
        kwargs.setdefault("fg_color", "transparent")
        super().__init__(parent, **kwargs)

        self._build_ui()

    def _build_ui(self):
        """Khởi tạo giao diện 2 cột cho EAR/MAR và hàng 3 cột cho Pitch/Yaw/Roll."""
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # 1. Khung hiển thị EAR (Mắt)
        ear_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        ear_box.grid(row=0, column=0, sticky="ew", padx=(0, 6), pady=0)

        ear_lbl_row = ctk.CTkFrame(ear_box, fg_color="transparent")
        ear_lbl_row.pack(fill="x", padx=8, pady=(6, 2))

        ctk.CTkLabel(
            ear_lbl_row,
            text="EAR (Mắt)",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        ).pack(side="left")

        self.lbl_ear_val = ctk.CTkLabel(
            ear_lbl_row,
            text="N/A",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=self._NA_COLOR
        )
        self.lbl_ear_val.pack(side="right")

        self.progress_ear = ctk.CTkProgressBar(ear_box, height=6, corner_radius=3)
        self.progress_ear.pack(fill="x", padx=8, pady=(0, 8))
        self.progress_ear.set(0.0)
        self._default_progress_color = self.progress_ear.cget("progress_color")

        # 2. Khung hiển thị MAR (Miệng)
        mar_box = ctk.CTkFrame(self, corner_radius=8, fg_color=("gray90", "#0f172a"))
        mar_box.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=0)

        mar_lbl_row = ctk.CTkFrame(mar_box, fg_color="transparent")
        mar_lbl_row.pack(fill="x", padx=8, pady=(6, 2))

        ctk.CTkLabel(
            mar_lbl_row,
            text="MAR (Miệng)",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        ).pack(side="left")

        self.lbl_mar_val = ctk.CTkLabel(
            mar_lbl_row,
            text="N/A",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=self._NA_COLOR
        )
        self.lbl_mar_val.pack(side="right")

        self.progress_mar = ctk.CTkProgressBar(mar_box, height=6, corner_radius=3)
        self.progress_mar.pack(fill="x", padx=8, pady=(0, 8))
        self.progress_mar.set(0.0)

        # 3. Hàng hiển thị góc đầu: Pitch, Yaw, Roll (dạng số có dấu, không dùng progress bar)
        pose_row = ctk.CTkFrame(self, fg_color="transparent")
        pose_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        pose_row.grid_columnconfigure((0, 1, 2), weight=1)

        self.lbl_pitch_val = self._create_pose_box(pose_row, column=0, title="Pitch", padx=(0, 4))
        self.lbl_yaw_val = self._create_pose_box(pose_row, column=1, title="Yaw", padx=(4, 4))
        self.lbl_roll_val = self._create_pose_box(pose_row, column=2, title="Roll", padx=(4, 0))

    def _create_pose_box(self, parent, column: int, title: str, padx: tuple) -> ctk.CTkLabel:
        """Tạo một ô hiển thị giá trị góc tư thế đầu (Pitch/Yaw/Roll)."""
        box = ctk.CTkFrame(parent, corner_radius=8, fg_color=("gray90", "#0f172a"))
        box.grid(row=0, column=column, sticky="ew", padx=padx, pady=0)

        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=6)

        ctk.CTkLabel(
            row,
            text=title,
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("#4b5563", "#94a3b8")
        ).pack(side="left")

        val_label = ctk.CTkLabel(
            row,
            text="N/A",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=self._NA_COLOR
        )
        val_label.pack(side="right")
        return val_label

    # ==========================================================================
    # CÁC PHƯƠNG THỨC PUBLIC API
    # ==========================================================================
    def reset(self):
        """Đặt lại toàn bộ 5 chỉ số về trạng thái N/A."""
        self.update_metrics()

    def _update_bar_metric(
        self,
        label: ctk.CTkLabel,
        progress_bar: ctk.CTkProgressBar,
        value: float,
        max_scale: float,
        color: str = None,
    ):
        """Cập nhật một chỉ số có thanh tiến trình (EAR hoặc MAR), hoặc reset về N/A nếu None."""
        if value is None:
            label.configure(text="N/A", text_color=self._NA_COLOR)
            progress_bar.set(0.0)
            progress_bar.configure(progress_color=self._default_progress_color)
            return

        active_color = color or self._DEFAULT_VALUE_COLOR
        label.configure(text=f"{value:.2f}", text_color=active_color)
        norm_val = min(max(value / max_scale, 0.0), 1.0)
        progress_bar.set(norm_val)
        progress_bar.configure(progress_color=color if color else self._default_progress_color)

    def _update_pose_metric(self, label: ctk.CTkLabel, value: float, color: str = None):
        """Cập nhật một chỉ số góc tư thế đầu (Pitch/Yaw/Roll), hoặc reset về N/A nếu None."""
        if value is None:
            label.configure(text="N/A", text_color=self._NA_COLOR)
            return

        active_color = color or self._DEFAULT_VALUE_COLOR
        label.configure(text=f"{value:+.1f}°", text_color=active_color)

    def update_metrics(
        self,
        ear: float = None,
        mar: float = None,
        ear_color: str = None,
        mar_color: str = None,
        pitch: float = None,
        yaw: float = None,
        roll: float = None,
        pitch_color: str = None,
        yaw_color: str = None,
        roll_color: str = None,
    ):
        """
        Cập nhật hiển thị các chỉ số EAR, MAR, Pitch, Yaw, Roll.
        Giá trị nào là None sẽ được hiển thị là 'N/A'.
        """
        self._update_bar_metric(self.lbl_ear_val, self.progress_ear, ear, 0.5, ear_color)
        self._update_bar_metric(self.lbl_mar_val, self.progress_mar, mar, 1.0, mar_color)
        self._update_pose_metric(self.lbl_pitch_val, pitch, pitch_color)
        self._update_pose_metric(self.lbl_yaw_val, yaw, yaw_color)
        self._update_pose_metric(self.lbl_roll_val, roll, roll_color)
