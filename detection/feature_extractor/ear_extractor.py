# === SỬA LẠI: Import tương đối Feature_Extractor từ package feature_extractor ===
from .feature_extractor import Feature_Extractor
import numpy as np

class Ear(Feature_Extractor) : 
    def __init__(self) :
        # index của landmark quanh mắt phải và trái , sử dụng cho việc lấy tọa độ landmark 
        self.RIGHT_EYE = [33, 160, 158, 133, 153, 144]

        self.LEFT_EYE = [362, 385, 387, 263, 373, 380]

    def calculate_ear(self, face_landmarks, RIGHT_OR_LEFT_EYE):
        # Lấy 6 landmark quanh mắt
        list_landmark_point_of_eye = self.get_landmark_points(
            face_landmarks,
            RIGHT_OR_LEFT_EYE
        )

        # Chuyển 6 landmark thành tọa độ (x, y)
        pts = np.array([
            [point.x, point.y]
            for point in list_landmark_point_of_eye
        ])

        # Kiểm tra tọa độ đầu vào
        if not np.all(np.isfinite(pts)):
            return np.nan   


        # Khoảng cách giữa P2 - P6
        v1 = np.linalg.norm(pts[1] - pts[5])

        # Khoảng cách giữa P3 - P5
        v2 = np.linalg.norm(pts[2] - pts[4])

        # Khoảng cách giữa P1 - P4
        h = np.linalg.norm(pts[0] - pts[3])

        # Kiểm tra mẫu số
        if not np.isfinite(h) or h <= 1e-6:
            return np.nan

        # Công thức EAR giống hệt code training
        ear = (v1 + v2) / (2.0 * h + 1e-6)

        return ear
