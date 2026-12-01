# === SỬA LẠI: Import tương đối Feature_Extractor từ package feature_extractor ===
from .feature_extractor import Feature_Extractor
import numpy as np
import cv2 as cv

class Head_Pose_Extractor(Feature_Extractor):

    def __init__(self):

        # Index các landmark dùng để tính head pose
        self.head_pose_indices = [
            1,      # Nose tip
            152,    # Chin
            33,     # Left eye
            263,    # Right eye
            61,     # Left mouth
            291     # Right mouth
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

        # 1. Lấy 6 landmark cần thiết
        landmarks = self.get_landmark_points(
            face_landmarks,
            self.head_pose_indices
        )

        # 2. Chuyển landmark thành tọa độ 2D
        image_points = np.array([
            (landmark.x, landmark.y)
            for landmark in landmarks
        ], dtype=np.float64)

        # 3. Chuyển tọa độ chuẩn hóa của MediaPipe
        #    sang tọa độ pixel của frame

        image_points[:, 0] *= frame_width
        image_points[:, 1] *= frame_height

        # 4. Tạo camera matrix

        focal_length = frame_width

        center = (
            frame_width / 2,
            frame_height / 2
        )

        camera_matrix = np.array([
            [focal_length, 0, center[0]],
            [0, focal_length, center[1]],
            [0, 0, 1]
        ], dtype=np.float64)

        # 5. Hệ số distortion
        dist_coeffs = np.zeros((4, 1))

        # 6. Tính rotation và translation
        success, rotation_vector, translation_vector = cv.solvePnP(
            self.model_points,
            image_points,
            camera_matrix,
            dist_coeffs
        )

        if not success:
            return None

        # 7. Chuyển rotation vector thành rotation matrix

        rotation_matrix, _ = cv.Rodrigues(
            rotation_vector
        )

        # 8. Tính Euler angles

        yaw, pitch, roll = self._calculate_euler_angles(
            rotation_matrix
        )

        return yaw, pitch, roll

    def _calculate_euler_angles(self, rotation_matrix):

        sy = np.sqrt(
            rotation_matrix[0, 0] ** 2 +
            rotation_matrix[1, 0] ** 2
        )

        singular = sy < 1e-6

        if not singular:

            x = np.arctan2(
                rotation_matrix[2, 1],
                rotation_matrix[2, 2]
            )

            y = np.arctan2(
                -rotation_matrix[2, 0],
                sy
            )

            z = np.arctan2(
                rotation_matrix[1, 0],
                rotation_matrix[0, 0]
            )

        else:

            x = np.arctan2(
                -rotation_matrix[1, 2],
                rotation_matrix[1, 1]
            )

            y = np.arctan2(
                -rotation_matrix[2, 0],
                sy
            )

            z = 0

        pitch = np.degrees(x)
        yaw = np.degrees(y)
        roll = np.degrees(z)

        return yaw, pitch, roll