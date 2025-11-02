# Copyright (2025) Bytedance Ltd. and/or its affiliates

# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at

#     http://www.apache.org/licenses/LICENSE-2.0

# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
import os
os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")

import cv2
import numpy as np
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
import base64
import contextlib
import io
from contextlib import contextmanager


@contextmanager
def _suppress_native_output():
    import os as _os
    try:
        devnull = open(_os.devnull, 'w')
        old_out, old_err = _os.dup(1), _os.dup(2)
        _os.dup2(devnull.fileno(), 1)
        _os.dup2(devnull.fileno(), 2)
        try:
            yield
        finally:
            _os.dup2(old_out, 1)
            _os.dup2(old_err, 2)
            _os.close(old_out)
            _os.close(old_err)
            devnull.close()
    except Exception:
        yield

def test(frames, results):
    print("request recieved. now responding.")
    results.put('1')

def extract_faces(face_app, image_list, num_workers=4):
    lock = Lock()
    faces = []  # 初始化结果列表

    def process_image(args):
        frame_idx, img_input = args
        try:
            # 支持两种输入：文件路径 或 base64 字符串
            img = None
            try:
                if isinstance(img_input, str) and os.path.exists(img_input):
                    img = cv2.imread(img_input, cv2.IMREAD_COLOR)
                else:
                    img_bytes = base64.b64decode(img_input)
                    img_array = np.frombuffer(img_bytes, dtype=np.uint8)
                    img = cv2.imdecode(img_array, cv2.IMREAD_COLOR)
            except Exception:
                img = None

            if img is None:
                return []

            with _suppress_native_output():
                detected_faces = face_app.get(img)
            frame_faces = []

            for face in detected_faces:
                bbox = [int(x) for x in face.bbox.astype(int).tolist()]
                dscore = face.det_score
                embedding = [float(x) for x in face.normed_embedding.tolist()]

                embedding_np = np.array(face.embedding)
                qscore = np.linalg.norm(embedding_np, ord=2)

                height = bbox[3] - bbox[1]
                width = bbox[2] - bbox[0]
                aspect_ratio = height / width

                face_type = "ortho" if 1 < aspect_ratio < 1.5 else "side"

                # Clamp bbox into image bounds to avoid empty crops
                h, w = img.shape[:2]
                x1, y1, x2, y2 = bbox
                x1 = max(0, min(x1, w - 1))
                x2 = max(0, min(x2, w))
                y1 = max(0, min(y1, h - 1))
                y2 = max(0, min(y2, h))
                if x2 <= x1 or y2 <= y1 or (x2 - x1) < 8 or (y2 - y1) < 8:
                    # Skip invalid or too small bbox
                    continue
                face_img = img[y1:y2, x1:x2]
                if face_img is None or face_img.size == 0:
                    # Defensive: skip empty crops
                    continue
                ok, buffer = cv2.imencode('.jpg', face_img)
                if not ok:
                    continue
                face_base64 = base64.b64encode(buffer).decode('utf-8')

                face_info = {
                    "frame_id": frame_idx,
                    "bounding_box": [x1, y1, x2, y2],
                    "face_emb": embedding,
                    "cluster_id": -1,
                    "extra_data": {
                        "face_type": face_type,
                        "face_base64": face_base64,
                        "face_detection_score": str(dscore),
                        "face_quality_score": str(qscore)
                    },
                }
                
                frame_faces.append(face_info)

            return frame_faces

        except Exception as e:
            print(f"处理图片 {frame_idx} 时出错: {str(e)}")
            return []

    # Accept either a plain list of images (base64/path) or a list of (frame_idx, image) pairs.
    # If pairs are provided, preserve the external frame_idx to keep alignment with original timeline.
    try:
        if image_list and isinstance(image_list[0], (list, tuple)) and len(image_list[0]) == 2 and isinstance(image_list[0][0], int):
            indexed_inputs = list(image_list)  # already (idx, img)
        else:
            indexed_inputs = list(enumerate(image_list))
    except Exception:
        indexed_inputs = list(enumerate(image_list))

    with ThreadPoolExecutor(max_workers=num_workers) as executor:
        results_iter = executor.map(process_image, indexed_inputs)
        try:
            from tqdm import tqdm  # type: ignore

            iterator = tqdm(results_iter, total=len(image_list))
        except Exception:
            iterator = results_iter
        for frame_faces in iterator:
            faces.extend(frame_faces)

    return faces
