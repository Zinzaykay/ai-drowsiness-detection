# === SỬA LẠI: Import tương đối Feature_Extractor từ package feature_extractor ===
from .feature_extractor import Feature_Extractor
import numpy as np
import cv2 as cv

class Head_Pose_Extractor(Feature_Extractor):

    def __init__(self):

        # Index các landmark dùng để tính head pose
        self.head_pose_indices = [
            1,    # Nose tip
            152,  # Chin
            263,  # Left eye
            33,   # Right eye
            287,  # Left mouth
            57    # Right mouth
        ]

        # Mô hình khuôn mặt 3D
        self.model_points = np.array([
            (0.0, 0.0, 0.0),            # Nose
            (0.0, -330.0, -65.0),       # Chin
            (-225.0, 170.0, -135.0),    # Left eye
            (225.0, 170.0, -135.0),     # Right eye
            (-150.0, -150.0, -125.0),  # Left mouth
            (150.0, -150.0, -125.0)     # Right mouth
        ], dtype=np.float64)


    def calculate_head_pose(
            self,
            face_landmarks,
            frame_width,
            frame_height
        ):

        # 1. Lấy 6 landmark theo đúng thứ tự training
        landmarks = self.get_landmark_points(
            face_landmarks,
            self.head_pose_indices
        )

        # 2. Chuyển tọa độ landmark sang tọa độ pixel
        image_points = np.array([
            (landmark.x * frame_width,
            landmark.y * frame_height)
            for landmark in landmarks
        ], dtype=np.float64)

        if frame_width <= 0 or frame_height <= 0 or not np.all(np.isfinite(image_points)):
            return np.nan, np.nan, np.nan

        # 3. Tạo camera matrix
        focal_length = frame_width

        camera_matrix = np.array([
            [focal_length, 0, frame_width / 2],
            [0, focal_length, frame_height / 2],
            [0, 0, 1]
        ], dtype=np.float64)

        # 4. Distortion coefficients
        dist_coeffs = np.zeros((4, 1))

        # 5. Tính rotation vector và translation vector
        try:
            success, rotation_vector, translation_vector = cv.solvePnP(
                self.model_points,
                image_points,
                camera_matrix,
                dist_coeffs,
                flags=cv.SOLVEPNP_ITERATIVE
            )
        except cv.error:
            return np.nan, np.nan, np.nan

        if not success:
            return np.nan, np.nan, np.nan

        # 6. Chuyển rotation vector thành rotation matrix
        rotation_matrix, _ = cv.Rodrigues(rotation_vector)

        # 7. Phân rã Rotation Matrix thành Euler angles
        angles, _, _, _, _, _ = cv.RQDecomp3x3(rotation_matrix)

        pitch = angles[0]
        yaw = angles[1]
        roll = angles[2]

        # 8. Chuẩn hóa Roll giống quá trình training
        roll = roll % 360.0

        return pitch, yaw, roll