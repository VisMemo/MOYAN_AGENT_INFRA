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
os.environ.setdefault("ORT_LOG_SEVERITY_LEVEL", "4")
os.environ.setdefault("INSIGHTFACE_LOG_LEVEL", "ERROR")
os.environ.setdefault("INSIGHTFACE_SUPPRESS_VERBOSE", "1")

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import logging
from modules.memorization_agent.ops.src.face_extraction import extract_faces
from modules.memorization_agent.ops.src.face_clustering import cluster_faces
from modules.memorization_agent.ops.video_processing import process_video_clip
from modules.memorization_agent.application.config import get_processing_config

logger = logging.getLogger(__name__)

# Unified processing config
processing_config = get_processing_config()
cluster_size = int(processing_config.get("cluster_size", 8))
cluster_min_size = int(processing_config.get("face_cluster_min_size", 3))
cluster_distance_threshold = float(processing_config.get("face_cluster_distance_threshold", 0.5))

# Lazy init for heavy model (insightface)
_FACE_APP = None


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
        # best-effort
        yield

def _ensure_face_app():
    global _FACE_APP
    if _FACE_APP is not None:
        return _FACE_APP
    try:
        os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")
        try:
            import onnxruntime as _ort  # type: ignore

            try:
                _ort.set_default_logger_severity(4)
            except Exception:
                pass
        except Exception:
            pass
        try:
            logging.getLogger("insightface").setLevel(logging.ERROR)
            logging.getLogger("onnxruntime").setLevel(logging.ERROR)
        except Exception:
            pass
        from insightface.app import FaceAnalysis  # type: ignore
        providers_env = os.getenv("INSIGHTFACE_PROVIDERS")
        if providers_env:
            providers = [p.strip() for p in providers_env.split(",") if p.strip()]
        else:
            providers = ["CoreMLExecutionProvider", "CPUExecutionProvider"]
        with _suppress_native_output():
            app = FaceAnalysis(name="buffalo_l", providers=providers)
            # 使用 CoreML/CPU provider，ctx_id=-1 代表自动选择
            try:
                app.prepare(ctx_id=-1, providers=providers)
            except TypeError:
                app.prepare(ctx_id=-1)
        _FACE_APP = app
        return _FACE_APP
    except Exception as e:
        logger.warning(f"face_processing: failed to initialize FaceAnalysis, fallback to no-op. err={e}")
        _FACE_APP = None
        return None

class Face:
    def __init__(self, frame_id, bounding_box, face_emb, cluster_id, extra_data):
        self.frame_id = frame_id
        self.bounding_box = bounding_box
        self.face_emb = face_emb
        self.cluster_id = cluster_id
        self.extra_data = extra_data

def get_face(frames):
    app = _ensure_face_app()
    if app is None:
        return []
    extracted_faces = extract_faces(app, frames)
    faces = [Face(frame_id=f['frame_id'], bounding_box=f['bounding_box'], face_emb=f['face_emb'], cluster_id=f['cluster_id'], extra_data=f['extra_data']) for f in extracted_faces]
    return faces

def cluster_face(faces):
    faces_json = [
        {
            "frame_id": f.frame_id,
            "bounding_box": f.bounding_box,
            "face_emb": f.face_emb,
            "cluster_id": f.cluster_id,
            "extra_data": f.extra_data,
        }
        for f in faces
    ]
    clustered_faces = cluster_faces(faces_json, int(cluster_min_size), float(cluster_distance_threshold))
    faces = [
        Face(
            frame_id=f["frame_id"],
            bounding_box=f["bounding_box"],
            face_emb=f["face_emb"],
            cluster_id=f["cluster_id"],
            extra_data=f["extra_data"],
        )
        for f in clustered_faces
    ]
    return faces

def process_faces(
    video_graph,
    base64_frames,
    save_path,
    preprocessing=[],
    *,
    segments=None,
    stride: int = 1,
    max_frames_per_segment: int = 0,
):
    """
    Process video frames to detect, cluster and track faces.

    Args:
        video_graph: Graph object to store face embeddings and relationships
        base64_frames (list): List of base64 encoded video frames to process

    Returns:
        dict: Mapping of face IDs to lists of face detections, where each face detection contains:
            - frame_id (int): Frame number where face was detected
            - bounding_box (list): Face bounding box coordinates [x1,y1,x2,y2]
            - face_emb (list): Face embedding vector
            - cluster_id (int): ID of face cluster from initial clustering
            - extra_data (dict): Additional face detection metadata
            - matched_node (int): ID of matched face node in video graph

    The function:
    1. Splits frames into batches and processes them in parallel to detect faces
    2. Clusters detected faces to group similar faces together
    3. Converts face detections to JSON format
    4. Updates video graph with face embeddings and relationships
    5. Returns mapping of face IDs to face detections
    """
    batch_size = max(len(base64_frames) // cluster_size, 4) if len(base64_frames) > 0 else 4
    
    def _process_batch(params):
        """
        Process a batch of video frames to detect faces.

        Args:
            params (tuple): A tuple containing:
                - frames (list): List of video frames to process
                - offset (int): Frame offset to add to detected face frame IDs

        Returns:
            list: List of detected faces with adjusted frame IDs

        The function:
        1. Extracts frames and offset from input params
        2. Creates face detection request for the batch
        3. Gets face detection response from service
        4. Adjusts frame IDs of detected faces by adding offset
        5. Returns list of detected faces
        """
        frames = params[0]
        offset = params[1]
        faces = get_face(frames)
        for face in faces:
            face.frame_id += offset
        return faces

    def get_embeddings(base64_frames, batch_size):
        num_batches = (len(base64_frames) + batch_size - 1) // batch_size
        batched_frames = [
            (base64_frames[i * batch_size : (i + 1) * batch_size], i * batch_size)
            for i in range(num_batches)
        ]

        faces = []

        # parallel process the batches
        with ThreadPoolExecutor(max_workers=num_batches) as executor:
            # Do not emit a secondary batch-level progress bar; keep UI clean for per-frame bar
            for batch_faces in executor.map(_process_batch, batched_frames):
                faces.extend(batch_faces)

        faces = cluster_face(faces)
        return faces

    def _select_indices_by_segments(all_len: int, segments_list, stride_val: int, max_per_seg: int):
        sel: list[int] = []
        for seg in (segments_list or []):
            fs = int(seg.get("frame_start", 0)); fe = int(seg.get("frame_end", -1))
            if fe < fs:
                continue
            idxs = list(range(fs, fe + 1, max(1, int(stride_val or 1))))
            if max_per_seg and max_per_seg > 0 and len(idxs) > max_per_seg:
                step = max(1, int(len(idxs) / max_per_seg))
                idxs = idxs[::step][:max_per_seg]
            sel.extend(idxs)
        # ensure bounds and uniqueness while preserving order
        seen = set()
        out = []
        for i in sel:
            if 0 <= i < all_len and i not in seen:
                out.append(i); seen.add(i)
        return out

    def establish_mapping(faces, key="cluster_id", filter=None):
        mapping = {}
        for face in faces:
            if key not in face.keys():
                raise ValueError(f"key {key} not found in faces")
            if filter and not filter(face):
                continue
            id = face[key]
            if id not in mapping:
                mapping[id] = []
            mapping[id].append(face)
        # sort the faces in each cluster by detection score and quality score
        for id in mapping:
            mapping[id] = sorted(
                mapping[id],
                key=lambda x: (
                    float(x["extra_data"]["face_detection_score"]),
                    float(x["extra_data"]["face_quality_score"]),
                ),
                reverse=True,
            )
        return mapping

    def filter_score_based(face):
        dthresh = processing_config["face_detection_score_threshold"]
        qthresh = processing_config["face_quality_score_threshold"]
        return float(face["extra_data"]["face_detection_score"]) > dthresh and float(face["extra_data"]["face_quality_score"]) > qthresh

    def update_videograph(video_graph, tempid2faces):
        id2faces = {}
        for tempid, faces in tempid2faces.items():
            if tempid == -1:
                continue
            if len(faces) == 0:
                continue
            face_info = {
                "embeddings": [face["face_emb"] for face in faces],
                "contents": [face["extra_data"]["face_base64"] for face in faces],
            }
            matched_nodes = video_graph.search_img_nodes(face_info)
            if len(matched_nodes) > 0:
                matched_node = matched_nodes[0][0]
                video_graph.update_node(matched_node, face_info)
                for face in faces:
                    face["matched_node"] = matched_node
            else:
                matched_node = video_graph.add_img_node(face_info)
                for face in faces:
                    face["matched_node"] = matched_node
            if matched_node not in id2faces:
                id2faces[matched_node] = []
            id2faces[matched_node].extend(faces)
        
        for id, faces in id2faces.items():
            id2faces[id] = sorted(
                faces,
                key=lambda x: (
                    float(x["extra_data"]["face_detection_score"]),
                    float(x["extra_data"]["face_quality_score"]),
                ),
                reverse=True
            )
        return id2faces
    
    # Check if intermediate results exist (cache).
    # IMPORTANT: Do not cache "empty results" when the face model is unavailable, otherwise a transient
    # dependency failure (e.g., missing onnxruntime) permanently masks faces until cache is manually deleted.
    faces_json: list[dict] | None = None
    legacy_empty = False
    try:
        with open(save_path, "r") as f:
            payload = json.load(f)
        if isinstance(payload, dict):
            # v1 cache format
            if str(payload.get("schema") or "") == "faces_cache_v1":
                faces_json = list(payload.get("faces") or [])
            else:
                faces_json = list(payload.get("faces") or [])
        elif isinstance(payload, list):
            faces_json = list(payload)
            legacy_empty = len(faces_json) == 0
        else:
            faces_json = []
            legacy_empty = True
    except Exception:
        faces_json = None

    if faces_json is None or legacy_empty:
        # Ensure the heavy model is actually usable before we spend time and write caches.
        app = _ensure_face_app()
        if app is None:
            return {}

        # Optional stride/segment-limited path to reduce compute while keeping frame_id aligned
        faces = []
        if segments or (stride and stride > 1) or (max_frames_per_segment and max_frames_per_segment > 0):
            idxs = _select_indices_by_segments(len(base64_frames), segments or [], stride, max_frames_per_segment)
            # Build (frame_idx, frame_input) pairs so downstream preserves original indices
            pairs = [(i, base64_frames[i]) for i in idxs]
            faces = get_face(pairs)
            faces = cluster_face(faces)
        else:
            faces = get_embeddings(base64_frames, batch_size)

        faces_json = [
            {
                "frame_id": face.frame_id,
                "bounding_box": face.bounding_box,
                "face_emb": face.face_emb,
                "cluster_id": int(face.cluster_id),
                "extra_data": face.extra_data,
            }
            for face in faces
        ]

        dir_path = os.path.dirname(save_path)
        if dir_path:
            os.makedirs(dir_path, exist_ok=True)
        with open(save_path, "w") as f:
            json.dump({"schema": "faces_cache_v1", "faces": faces_json}, f)
            
    if "face" in preprocessing:
        return

    if len(faces_json) == 0:
        return {}

    tempid2faces = establish_mapping(faces_json, key="cluster_id", filter=filter_score_based)
    if len(tempid2faces) == 0:
        return {}

    id2faces = update_videograph(video_graph, tempid2faces)

    return id2faces

def main():
    _, frames, _ = process_video_clip(
        "/mnt/hdfs/foundation/longlin.kylin/mmagent/data/video_clips/CZ_2/-OCrS_r5GHc/11.mp4"
    )
    process_faces(None, frames, "data/temp/face_detection_results.json", preprocessing=["face"])

if __name__ == "__main__":
    main()
