# === SỬA LẠI: Import tương đối Feature_Extractor từ package feature_extractor ===
from .feature_extractor import Feature_Extractor\


import numpy as np

class Mar(Feature_Extractor):
    def __init__(self):
        # index các điểm landmark quanh miệng dùng để tính 
        self.MOUTH = [61, 291, 13, 14]
    def calculate_mar(self,face_landmarks):
        # Lấy tọa độ các landmark
        mouth_points = self.get_landmark_points(
            face_landmarks,
            self.MOUTH
        )

        # Lấy tọa độ (x, y)
        left_corner = np.array([
            mouth_points[0].x,
            mouth_points[0].y
        ])

        right_corner = np.array([
            mouth_points[1].x,
            mouth_points[1].y
        ])

        upper_lip = np.array([
            mouth_points[2].x,
            mouth_points[2].y
        ])

        lower_lip = np.array([
            mouth_points[3].x,
            mouth_points[3].y
        ])

        # Khoảng cách dọc giữa môi trên và môi dưới
        vertical_distance = np.linalg.norm(
            upper_lip - lower_lip
        )

        # Khoảng cách ngang giữa hai khóe miệng
        horizontal_distance = np.linalg.norm(
            left_corner - right_corner
        )

        # MAR
        mar = vertical_distance / horizontal_distance

        return mar