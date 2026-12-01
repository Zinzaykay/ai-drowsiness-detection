# Luồng xử lý tính toán Head Pose: Yaw, Pitch, Roll

## 1. Mục tiêu

Trong dự án **AI Drowsiness Detection**, phần Head Pose Estimation có
nhiệm vụ ước lượng hướng quay của đầu người trong mỗi frame camera. Kết
quả gồm ba góc:

-   **Yaw**: quay đầu sang trái hoặc phải.
-   **Pitch**: cúi đầu xuống hoặc ngẩng đầu lên.
-   **Roll**: nghiêng đầu sang trái hoặc phải theo trục trước--sau.

Các góc này có thể được sử dụng như những đặc trưng bổ sung để nhận biết
trạng thái buồn ngủ, chẳng hạn người lái xe cúi gằm hoặc nghiêng đầu
trong một khoảng thời gian.

> Lưu ý: dấu dương/âm của từng góc phụ thuộc quy ước trục tọa độ và cách
> chuyển ma trận quay sang Euler. Cần kiểm tra bằng camera thực tế trước
> khi diễn giải "dương là trái/phải" hoặc "dương là cúi/ngẩng".

------------------------------------------------------------------------

## 2. Kiến trúc các thành phần

Thiết kế đã thống nhất trong dự án:

-   `Feature_Extractor`: lớp cơ sở, cung cấp hàm dùng chung để lấy các
    landmark theo danh sách index.
-   `Head_Pose_Extractor`: kế thừa `Feature_Extractor`, chịu trách nhiệm
    tính tư thế đầu.
-   `Face_Detector`: nhận frame và phát hiện khuôn mặt, cung cấp dữ liệu
    landmarks.
-   `Camera`: quản lý việc lấy frame và phối hợp các bộ trích xuất đặc
    trưng.
-   `test.py`: chạy thử và kiểm tra kết quả.

Sơ đồ tổng quát:

``` text
test.py
   |
   v
Camera.get_yaw_pitch_roll(frame)
   |
   v
Head_Pose_Extractor.calculate_head_pose(...)
   |
   +----> Feature_Extractor.get_landmark_points(...)
   |
   v
Lấy tọa độ 2D của các landmark
   |
   v
Chuyển tọa độ normalized sang pixel
   |
   v
Ghép với các điểm 3D trên mô hình khuôn mặt
   |
   v
Tạo camera matrix và distortion coefficients
   |
   v
cv2.solvePnP()
   |
   v
Rotation vector
   |
   v
cv2.Rodrigues()
   |
   v
Rotation matrix
   |
   v
Chuyển rotation matrix sang Euler angles
   |
   v
Yaw, Pitch, Roll
```

------------------------------------------------------------------------

## 3. Các bước xử lý chi tiết

### Bước 1: Camera nhận frame

Camera lấy một frame từ webcam. Frame này là ảnh đầu vào cho bộ phát
hiện khuôn mặt.

Trong luồng xử lý hiện tại, `Camera` gọi hàm:

``` python
camera.get_yaw_pitch_roll(frame)
```

Hàm này đóng vai trò trung gian: lấy dữ liệu khuôn mặt từ
`Face_Detector`, sau đó chuyển dữ liệu cần thiết cho
`Head_Pose_Extractor`.

### Bước 2: Face Detector phát hiện khuôn mặt và trả về landmarks

MediaPipe được sử dụng để xác định các điểm landmark trên khuôn mặt.

Mỗi landmark thường có tọa độ chuẩn hóa:

-   `x`: tọa độ ngang, chuẩn hóa theo chiều rộng ảnh.
-   `y`: tọa độ dọc, chuẩn hóa theo chiều cao ảnh.
-   `z`: tọa độ tương đối theo chiều sâu, tùy mô hình và API.

Điểm quan trọng: `Head_Pose_Extractor` cần nhận được **danh sách
landmarks hợp lệ của một khuôn mặt**. Nếu không phát hiện được khuôn
mặt, dữ liệu truyền xuống có thể là `None` hoặc danh sách rỗng; khi đó
không được tiếp tục truy cập landmark theo index.

### Bước 3: Chọn 6 landmark đại diện

Danh sách index đã được chọn trong phần triển khai:

``` python
landmark_indices = [1, 152, 33, 263, 61, 291]
```

Các điểm tương ứng theo quy ước landmark của MediaPipe Face Mesh:

    Index Vị trí gần đúng                     Vai trò
  ------- ----------------------------------- ------------------------------
        1 Mũi                                 Điểm trung tâm khuôn mặt
      152 Cằm                                 Xác định phần dưới khuôn mặt
       33 Vùng mắt bên trái của ảnh/mô hình   Mốc phía mắt
      263 Vùng mắt còn lại                    Mốc phía mắt
       61 Khóe miệng bên trái                 Mốc ngang phía dưới
      291 Khóe miệng bên phải                 Mốc ngang phía dưới

Tên "trái/phải" có thể gây nhầm lẫn giữa trái/phải của người và
trái/phải trên ảnh. Vì vậy, khi giải thích hoặc kiểm tra, nên ưu tiên mô
tả vị trí theo index và xác nhận bằng hình ảnh landmark được vẽ lên
frame.

Sáu điểm này được dùng để tạo các cặp tương ứng giữa:

1.  Điểm 2D quan sát được trên ảnh camera.
2.  Điểm 3D tương ứng trên một mô hình khuôn mặt quy ước.

### Bước 4: Lấy landmark theo index

Lớp cơ sở `Feature_Extractor` chứa hàm dùng chung:

``` python
get_landmark_points(face_landmarks, indices)
```

Ý tưởng của hàm là duyệt qua danh sách `indices` và lấy landmark tương
ứng từ `face_landmarks`.

Ví dụ về logic:

``` python
def get_landmark_points(self, face_landmarks, indices):
    if face_landmarks is None:
        return None

    return [
        face_landmarks[i]
        for i in indices
    ]
```

Đây là logic minh họa. Cần bảo đảm kiểu dữ liệu `face_landmarks` đúng
với cấu trúc mà `Face_Detector` thực sự trả về.

### Bước 5: Chuyển tọa độ normalized sang pixel

Landmark của MediaPipe thường có tọa độ `x`, `y` chuẩn hóa trong khoảng
gần 0 đến 1. Trong khi đó, các thuật toán hình học của OpenCV cần tọa độ
theo hệ pixel của ảnh.

Với:

-   `W`: chiều rộng frame.
-   `H`: chiều cao frame.
-   `(x_n, y_n)`: tọa độ normalized của landmark.

Ta chuyển đổi:

\[ x\_{pixel} = x_n `\times `{=tex}W \]

\[ y\_{pixel} = y_n `\times `{=tex}H \]

Kết quả là tọa độ 2D của sáu điểm trên ảnh:

\[ image_points = {(x_1,y_1), (x_2,y_2), `\ldots`{=tex}, (x_6,y_6)} \]

Các điểm cần được sắp xếp đúng thứ tự tương ứng với danh sách điểm 3D ở
bước tiếp theo.

### Bước 6: Xây dựng mô hình điểm 3D

`cv2.solvePnP()` cần hai tập điểm tương ứng:

-   `image_points`: tọa độ 2D của các landmark trên ảnh.
-   `model_points`: tọa độ 3D quy ước của các vị trí tương ứng trên mô
    hình khuôn mặt.

Các điểm 3D không phải là tọa độ 3D thật được camera đo trực tiếp. Chúng
là một mô hình hình học tham chiếu, được quy ước để đại diện cho hình
dạng khuôn mặt.

Điều quan trọng nhất là thứ tự các điểm trong `model_points` phải khớp
chính xác với thứ tự trong `image_points`.

Ví dụ về quan hệ tương ứng:

    Thứ tự Landmark ảnh       Điểm mô hình 3D
  -------- ------------------ --------------------------------------
         1 Index 1 -- mũi     Điểm 3D đại diện cho mũi
         2 Index 152 -- cằm   Điểm 3D đại diện cho cằm
         3 Index 33           Điểm 3D tương ứng vùng mắt
         4 Index 263          Điểm 3D tương ứng vùng mắt còn lại
         5 Index 61           Điểm 3D tương ứng khóe miệng
         6 Index 291          Điểm 3D tương ứng khóe miệng còn lại

**Lưu ý:** Tọa độ số cụ thể của `model_points` cần lấy theo đúng mảng đã
viết trong `head_pose_extractor.py`. Không nên tự thay đổi tọa độ hoặc
thứ tự nếu chưa kiểm tra lại toàn bộ các cặp tương ứng.

### Bước 7: Tạo camera matrix và distortion coefficients

Để giải bài toán tư thế đầu, OpenCV cần thông tin mô hình camera.

Camera matrix có dạng:

\[ K =
```{=tex}
\begin{bmatrix}
f_x & 0 & c_x \\
0 & f_y & c_y \\
0 & 0 & 1
\end{bmatrix}
```
\]

Trong cách khởi tạo đơn giản đã được đề xuất cho dự án:

-   Dùng chiều rộng frame làm giá trị tiêu cự xấp xỉ.
-   Điểm chính ảnh đặt tại tâm frame.
-   Hệ số méo ảnh được giả định bằng 0.

Ví dụ về cấu trúc:

``` python
focal_length = frame_width

camera_matrix = np.array([
    [focal_length, 0, frame_width / 2],
    [0, focal_length, frame_height / 2],
    [0, 0, 1]
], dtype=np.float64)

dist_coeffs = np.zeros((4, 1))
```

Đây là mô hình camera đơn giản để thử nghiệm, không phải thông số hiệu
chuẩn chính xác của webcam. Nếu cần độ chính xác cao hơn, có thể hiệu
chuẩn camera để xác định tiêu cự và distortion coefficients thực tế.

### Bước 8: Dùng `cv2.solvePnP()` để tìm tư thế đầu

Đây là bước cốt lõi của thuật toán.

Bài toán Perspective-n-Point (PnP) tìm tư thế của vật thể 3D so với
camera dựa trên:

-   Các điểm 3D đã biết trên mô hình.
-   Các vị trí 2D tương ứng trên ảnh.
-   Thông số camera.

Trong OpenCV:

``` python
success, rotation_vector, translation_vector = cv.solvePnP(
    model_points,
    image_points,
    camera_matrix,
    dist_coeffs
)
```

Ý nghĩa:

-   `success`: cho biết quá trình giải có thành công hay không.
-   `rotation_vector`: biểu diễn phép quay của mô hình so với camera.
-   `translation_vector`: biểu diễn phép tịnh tiến của mô hình so với
    camera.

Nếu `success` là `False`, không nên tiếp tục chuyển đổi rotation vector
như thể kết quả hợp lệ.

### Bước 9: Chuyển rotation vector thành rotation matrix

`solvePnP()` trả về rotation vector. Để thuận tiện cho việc phân tích
góc quay, ta chuyển nó thành ma trận quay bằng công cụ Rodrigues của
OpenCV:

``` python
rotation_matrix, _ = cv.Rodrigues(rotation_vector)
```

Ma trận quay thu được biểu diễn hướng của hệ tọa độ mô hình khuôn mặt so
với hệ tọa độ camera.

### Bước 10: Chuyển rotation matrix thành Euler angles

Từ rotation matrix, ta tính ba góc Euler:

-   Pitch
-   Yaw
-   Roll

Theo quy ước trục thường dùng trong cách triển khai đang hướng tới:

-   X: Pitch
-   Y: Yaw
-   Z: Roll

Các góc thường được đổi từ radian sang độ:

\[ angle\_{degree} = angle\_{radian}
`\times `{=tex}`\frac{180}{\pi}`{=tex} \]

Sau bước này, hàm trả về ba giá trị:

``` python
yaw, pitch, roll
```

**Chú ý quan trọng:** Thứ tự phân rã Euler, quy ước trục, thứ tự nhân ma
trận và dấu của góc có thể làm thay đổi kết quả. Vì vậy, cần đối chiếu
với chính công thức chuyển rotation matrix trong code hiện tại. Không
nên chỉ dựa vào tên biến để kết luận chiều quay.

------------------------------------------------------------------------

## 4. Phân chia trách nhiệm giữa các file

  -----------------------------------------------------------------------
  File / class                        Trách nhiệm
  ----------------------------------- -----------------------------------
  `camera.py` -- `Camera`             Nhận frame, gọi Face Detector,
                                      chuyển landmarks cho bộ trích xuất
                                      head pose và trả kết quả

  `face_detector.py` --               Phát hiện khuôn mặt bằng MediaPipe
  `Face_Detector`                     và cung cấp landmarks

  `feature_extractor.py` --           Chứa hàm dùng chung
  `Feature_Extractor`                 `get_landmark_points()`

  `head_pose_extractor.py` --         Chọn landmark, chuyển tọa độ, chuẩn
  `Head_Pose_Extractor`               bị dữ liệu PnP và tính
                                      yaw/pitch/roll

  `test.py`                           Chạy thử luồng xử lý và quan sát
                                      kết quả
  -----------------------------------------------------------------------

Nên khởi tạo `Head_Pose_Extractor` một lần khi tạo đối tượng `Camera`,
thay vì khởi tạo lại ở mỗi frame. Mỗi frame chỉ cần truyền dữ liệu
landmarks mới vào bộ trích xuất.

------------------------------------------------------------------------

## 5. Luồng dữ liệu qua các hàm

Luồng gọi hàm ở mức tổng quát:

``` python
# test.py
yaw, pitch, roll = camera.get_yaw_pitch_roll(frame)
```

``` python
# camera.py – ý tưởng xử lý
def get_yaw_pitch_roll(self, frame):
    # 1. Lấy landmarks từ Face_Detector
    # 2. Kiểm tra có phát hiện được khuôn mặt hay không
    # 3. Truyền landmarks và kích thước frame cho Head_Pose_Extractor
    # 4. Nhận và trả về yaw, pitch, roll
    pass
```

``` python
# head_pose_extractor.py – ý tưởng xử lý
def calculate_head_pose(self, face_landmarks, frame_width, frame_height):
    # 1. Lấy 6 landmark theo index
    # 2. Chuyển tọa độ normalized sang pixel
    # 3. Chuẩn bị model_points và image_points
    # 4. Tạo camera_matrix và dist_coeffs
    # 5. Gọi cv.solvePnP()
    # 6. Chuyển rotation_vector thành rotation_matrix
    # 7. Tính Euler angles
    # 8. Trả về yaw, pitch, roll
    pass
```

Đây là **pseudocode mô tả trách nhiệm**, không phải bản code hoàn chỉnh
để thay thế trực tiếp các file hiện tại. Chữ ký hàm thực tế cần khớp với
code đang có trong dự án.

------------------------------------------------------------------------

## 6. Lỗi đã gặp khi chạy `test.py` ngày 01/12/2026

Traceback cho thấy luồng gọi:

``` text
test.py
  -> camera.get_yaw_pitch_roll(frame)
      -> head_pose_extractor.calculate_head_pose(...)
          -> self.get_landmark_points(...)
              -> face_landmarks[i]
```

Thông báo lỗi:

``` text
TypeError: 'NoneType' object is not subscriptable
```

Lỗi xảy ra tại:

``` python
face_landmarks[i]
```

Điều đó cho biết `face_landmarks` đang là `None` tại thời điểm hàm
`get_landmark_points()` truy cập index.

Đây chưa phải lỗi của công thức yaw/pitch/roll hay `solvePnP()`. Nguyên
nhân cần kiểm tra ở luồng dữ liệu trước đó:

1.  MediaPipe có phát hiện được khuôn mặt trong frame hay không?
2.  `Face_Detector` trả về kiểu dữ liệu gì khi phát hiện được mặt và khi
    không phát hiện được mặt?
3.  `Camera.get_yaw_pitch_roll()` có truyền đúng biến landmarks vào
    `calculate_head_pose()` không?
4.  Có đang truyền toàn bộ kết quả MediaPipe trong khi hàm trích xuất
    mong đợi danh sách landmarks của một khuôn mặt, hoặc ngược lại, hay
    không?

Cách xử lý đúng là kiểm tra dữ liệu trước khi truy cập landmark:

``` python
if face_landmarks is None:
    return None
```

Đồng thời, tầng `Camera` hoặc tầng gọi hàm cần xử lý trường hợp không có
kết quả. Khi đó không nên cố unpack một giá trị `None` thành ba biến:

``` python
yaw, pitch, roll = camera.get_yaw_pitch_roll(frame)
```

Có thể kiểm tra trước:

``` python
head_pose = camera.get_yaw_pitch_roll(frame)

if head_pose is not None:
    yaw, pitch, roll = head_pose
else:
    # Frame hiện tại chưa có kết quả head pose hợp lệ
    pass
```

------------------------------------------------------------------------

## 7. Checklist kiểm tra khi hoàn thiện

-   [ ] `Face_Detector` trả về đúng cấu trúc landmarks.
-   [ ] Có kiểm tra trường hợp không phát hiện được khuôn mặt.
-   [ ] Danh sách index là `[1, 152, 33, 263, 61, 291]`.
-   [ ] Sáu điểm 2D và sáu điểm 3D có cùng thứ tự.
-   [ ] Tọa độ normalized được chuyển đúng sang pixel bằng chiều rộng và
    chiều cao frame.
-   [ ] `camera_matrix` có kích thước và kiểu dữ liệu phù hợp.
-   [ ] `solvePnP()` trả về `success=True` trước khi dùng rotation
    vector.
-   [ ] Rotation vector được chuyển thành rotation matrix bằng
    `cv.Rodrigues()`.
-   [ ] Công thức Euler angles có quy ước trục và thứ tự nhất quán.
-   [ ] Kiểm tra thực tế bằng cách quay trái/phải, cúi/ngẩng và nghiêng
    đầu.
-   [ ] Xác định rõ quy ước dấu của yaw, pitch và roll trước khi dùng
    chúng cho thuật toán phát hiện buồn ngủ.

## 8. Tóm tắt bản chất thuật toán

Có thể hiểu toàn bộ quá trình theo ba ý chính:

1.  **Quan sát khuôn mặt trên ảnh 2D:** MediaPipe tìm các landmark và ta
    lấy sáu điểm đại diện.
2.  **Ước lượng tư thế trong không gian 3D:** So sánh vị trí 2D trên ảnh
    với mô hình điểm 3D quy ước bằng `solvePnP()`.
3.  **Biểu diễn tư thế bằng ba góc:** Chuyển phép quay thu được thành
    Euler angles để có yaw, pitch và roll.

Như vậy, MediaPipe cung cấp các mốc khuôn mặt, còn OpenCV giải bài toán
hình học để ước lượng hướng quay của đầu.
