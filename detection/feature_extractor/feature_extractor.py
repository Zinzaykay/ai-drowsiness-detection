import numpy as np
class Feature_Extractor: 
    def get_landmark_points(self,face_landmarks, indices):
        return [
            face_landmarks[i]
            for i in indices
        ]


