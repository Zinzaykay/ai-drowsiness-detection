"""
CameraWorker – Background thread xử lý camera, face detection và feature extraction.

Luồng hoạt động:
    Camera.read_frame() → Face Detection → EAR/MAR/HeadPose → Queue → Controller → GUI

Worker chạy trên một thread riêng, đẩy kết quả qua queue.Queue để
Controller (Main Thread) polling bằng gui.after() mà không block Tkinter.
"""

import math
import threading
import queue
import time
import traceback
from typing import Optional

from detection.camera import Camera


class CameraWorker:
    """
    Quản lý vòng đời camera và pipeline detection trên background thread.

    Sử dụng:
        - threading.Thread cho background processing.
        - threading.Event cho tín hiệu dừng an toàn.
        - queue.Queue (có giới hạn) để truyền kết quả về Main Thread.
    """

    # Kích thước tối đa của queue – giữ nhỏ để ưu tiên frame mới nhất
    MAX_QUEUE_SIZE = 2
    # Số lần đọc frame thất bại liên tiếp tối đa trước khi coi là mất kết nối camera
    MAX_CONSECUTIVE_READ_FAILURES = 30

    def __init__(self, camera_index: int = 0, result_queue: Optional[queue.Queue] = None):
        """
        Khởi tạo CameraWorker.

        :param camera_index: Index của camera (0 = webcam mặc định).
        :param result_queue: Queue để đẩy kết quả. Nếu None sẽ tự tạo.
        """
        self.camera_index = camera_index
        self.result_queue: queue.Queue = result_queue or queue.Queue(maxsize=self.MAX_QUEUE_SIZE)

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._camera: Optional[Camera] = None

        # Timestamp tăng đơn điệu cho MediaPipe VIDEO mode
        self._timestamp_ms: int = 0

    # ===========================================================================
    # PUBLIC API
    # ===========================================================================
    def start(self) -> None:
        """Khởi chạy worker thread. Không gọi lại nếu đã đang chạy."""
        if self.is_running():
            return

        self._stop_event.clear()
        self._timestamp_ms = 0

        self._thread = threading.Thread(
            target=self._worker_loop,
            name="CameraWorkerThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """
        Gửi tín hiệu dừng và chờ thread kết thúc.

        :param timeout: Thời gian chờ tối đa (giây).
                        Thread là daemon nên sẽ tự chết khi process kết thúc.
        """
        self._stop_event.set()

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

        self._thread = None

    def is_running(self) -> bool:
        """Kiểm tra worker thread có đang chạy không."""
        return self._thread is not None and self._thread.is_alive()

    # ===========================================================================
    # WORKER LOOP (chạy trên background thread)
    # ===========================================================================
    def _worker_loop(self) -> None:
        """
        Vòng lặp chính của worker thread.
        Mở camera + landmarker một lần, xử lý frame liên tục cho đến khi nhận
        tín hiệu dừng, sau đó giải phóng tài nguyên.
        """
        try:
            # Khởi tạo Camera (bên trong đã tạo Face_Detector + Ear)
            self._camera = Camera(camera_id=self.camera_index)

            if not self._camera.start():
                # Camera không mở được → gửi lỗi qua queue và thoát
                self._enqueue_result(self._build_result(
                    error="Không thể mở camera. Kiểm tra kết nối thiết bị.",
                ))
                return

            consecutive_failures = 0
            # Vòng lặp đọc và xử lý frame
            while not self._stop_event.is_set():
                result = self._process_frame()
                if result is not None:
                    consecutive_failures = 0
                    self._enqueue_result(result)
                else:
                    consecutive_failures += 1
                    if consecutive_failures >= self.MAX_CONSECUTIVE_READ_FAILURES:
                        self._enqueue_result(self._build_result(
                            error="Mất kết nối camera. Không thể đọc frame từ thiết bị.",
                        ))
                        break
                    time.sleep(0.01)

        except Exception as e:
            # Lỗi không mong đợi → thông báo qua queue
            error_msg = f"CameraWorker lỗi: {e}\n{traceback.format_exc()}"
            print(f"[CameraWorker] {error_msg}")
            self._enqueue_result(self._build_result(error=error_msg))
        finally:
            self._cleanup()

    @staticmethod
    def _sanitize_feature(value) -> Optional[float]:
        """Chuyển giá trị đặc trưng sang float hợp lệ; trả về None nếu là None, bool hoặc NaN/Inf."""
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return num if math.isfinite(num) else None

    @staticmethod
    def _build_result(
        frame=None,
        has_face: bool = False,
        landmarks=None,
        ear: Optional[float] = None,
        mar: Optional[float] = None,
        pitch: Optional[float] = None,
        yaw: Optional[float] = None,
        roll: Optional[float] = None,
        fps: Optional[float] = None,
        error: Optional[str] = None,
    ) -> dict:
        """Tạo dictionary kết quả thống nhất với contract của AppController."""
        result = {
            "frame": frame,
            "has_face": has_face,
            "landmarks": landmarks,
            "ear": ear,
            "mar": mar,
            "pitch": pitch,
            "yaw": yaw,
            "roll": roll,
            "error": error,
        }
        if fps is not None:
            result["fps"] = fps
        return result

    def _process_frame(self) -> Optional[dict]:
        """
        Đọc một frame từ camera, chạy face detection + trích xuất đủ 5 đặc trưng
        (EAR, MAR, Pitch, Yaw, Roll).

        :return: Dictionary kết quả hoặc None nếu không đọc được frame.
        """
        if self._camera is None:
            return None

        # 1. Đọc frame từ camera
        frame = self._camera.read_frame()
        if frame is None:
            return None

        try:
            # 2. Chạy face detection (vẽ landmarks lên frame + lưu face_landmarks)
            #    Sử dụng timestamp tăng đơn điệu để đảm bảo MediaPipe VIDEO mode hoạt động đúng
            rgb_frame = self._camera.face_detector.convert_brg_to_rgb(frame)
            mp_image = self._camera.face_detector.convert_to_mediapipe_image(rgb_frame)

            self._timestamp_ms += 33  # ~30fps, luôn tăng đơn điệu
            result = self._camera.landmarker.detect_for_video(mp_image, self._timestamp_ms)

            # Vẽ landmarks lên frame và cập nhật face_detector.face_landmarks
            self._camera.face_detector.if_detect_face(result, frame)

            # 3. Kiểm tra có khuôn mặt không
            has_face = self._camera.face_detector.face_landmarks is not None

            # 4. Tính đủ 5 đặc trưng (EAR, MAR, Pitch, Yaw, Roll) nếu có khuôn mặt
            ear_value = None
            mar_value = None
            pitch_value = None
            yaw_value = None
            roll_value = None
            landmarks = None

            if has_face:
                landmarks = self._camera.face_detector.face_landmarks

                try:
                    ear_value = self._sanitize_feature(self._camera.get_ear())
                except Exception as e:
                    print(f"[CameraWorker] Lỗi tính EAR: {e}")

                try:
                    mar_value = self._sanitize_feature(self._camera.get_mar())
                except Exception as e:
                    print(f"[CameraWorker] Lỗi tính MAR: {e}")

                try:
                    # Lưu ý: Camera.get_yaw_pitch_roll() trả về (pitch, yaw, roll)
                    head_pose = self._camera.get_yaw_pitch_roll(frame)
                    if head_pose is not None:
                        raw_pitch, raw_yaw, raw_roll = head_pose
                        pitch_value = self._sanitize_feature(raw_pitch)
                        yaw_value = self._sanitize_feature(raw_yaw)
                        roll_value = self._sanitize_feature(raw_roll)
                except Exception as e:
                    print(f"[CameraWorker] Lỗi tính Head Pose (solvePnP): {e}")

            # 5. Cập nhật FPS thực tế của pipeline
            fps_value = self._camera.calculate_fps()

            return self._build_result(
                frame=frame,
                has_face=has_face,
                landmarks=landmarks,
                ear=ear_value,
                mar=mar_value,
                pitch=pitch_value,
                yaw=yaw_value,
                roll=roll_value,
                fps=fps_value,
                error=None,
            )

        except Exception as e:
            # Lỗi xử lý frame đơn lẻ → vẫn trả frame gốc để GUI hiển thị
            print(f"[CameraWorker] Lỗi xử lý frame: {e}")
            fps_value = self._camera.calculate_fps() if self._camera else 0.0
            return self._build_result(
                frame=frame,
                has_face=False,
                fps=fps_value,
                error=None,  # Không lan truyền lỗi frame đơn lẻ
            )

    def _enqueue_result(self, result: dict) -> None:
        """
        Đẩy kết quả vào queue, loại bỏ frame cũ nếu queue đầy.
        Ưu tiên frame mới nhất thay vì để dữ liệu cũ tích tụ.
        """
        try:
            self.result_queue.put_nowait(result)
        except queue.Full:
            # Queue đầy → bỏ frame cũ nhất, đẩy frame mới
            try:
                self.result_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.result_queue.put_nowait(result)
            except queue.Full:
                pass  # Edge case cực hiếm, bỏ qua

    def _cleanup(self) -> None:
        """Giải phóng tài nguyên camera và MediaPipe landmarker."""
        if self._camera is not None:
            try:
                self._camera.release()
            except Exception as e:
                print(f"[CameraWorker] Lỗi khi giải phóng camera: {e}")
            finally:
                self._camera = None
