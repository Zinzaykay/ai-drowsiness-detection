import sys
from pathlib import Path

# === SỬA LẠI: Đảm bảo thư mục gốc của dự án nằm trong sys.path ===
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from detection.camera import Camera
import cv2 as cv

camera = Camera()
camera.start()
while True:
    frame = camera.get_processed_frame()
    ear = camera.get_ear()
    mar = camera.get_mar()
    yaw,pitch,roll = camera.get_yaw_pitch_roll(frame)
    print(f"Yaw = {yaw}")
    print(f"Pitch = {pitch}")
    print(f"Roll = {roll}")
    cv.imshow("FaceLandmark", frame)
    if cv.waitKey(1) & 0xFF == 27:
        break
camera.release()