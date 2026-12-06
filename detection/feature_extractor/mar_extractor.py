# === SỬA LẠI: Import tương đối Feature_Extractor từ package feature_extractor ===
from .feature_extractor import Feature_Extractor\


import numpy as np

class Mar(Feature_Extractor):
    def __init__(self):
        # index các điểm landmark quanh miệng dùng để tính 
        self.MOUTH =  [
            78,
            81,
            13,
            311,
            308,
            402,
            14,
            178
        ]

        
    def calculate_mar(self, face_landmarks):
        # 1. Lấy 8 landmark quanh miệng
        mouth_points = self.get_landmark_points(
            face_landmarks,
            self.MOUTH
        )

        # 2. Chuyển landmark thành tọa độ (x, y)
        pts = np.array([
            [point.x, point.y]
            for point in mouth_points
        ])

        # 3. Kiểm tra tọa độ landmark có hợp lệ không
        if not np.all(np.isfinite(pts)):
            return np.nan

        # 4. Tính 3 khoảng cách dọc
        v1 = np.linalg.norm(pts[1] - pts[7])
        v2 = np.linalg.norm(pts[2] - pts[6])
        v3 = np.linalg.norm(pts[3] - pts[5])

        # 5. Tính khoảng cách ngang
        h = np.linalg.norm(pts[0] - pts[4])

        # 6. Kiểm tra mẫu số
        if not np.isfinite(h) or h <= 1e-6:
            return np.nan

        # 7. Kiểm tra các khoảng cách dọc
        if not np.all(np.isfinite([v1, v2, v3])):
            return np.nan

        # 8. Công thức MAR giống training
        mar = (v1 + v2 + v3) / (3.0 * h + 1e-6)

        return mar