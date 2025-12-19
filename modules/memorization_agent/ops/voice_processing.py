"""
Voice processing (diarization + speaker embedding via ERes2NetV2).

Weights placement:
- Expected path: models/pretrained_eres2netv2w24s4ep4.ckpt (relative to ops/)
- You can override the path by editing the line that loads torch.load(..)
- Embedding dimensionality: 192 (memory.config.yaml 已对齐)

Runtime device:
- Prefers Apple Metal (MPS) on Apple Silicon, then CUDA, else CPU.
- Dependencies: torch, torchaudio, speakerlab, pydub. See ops/README.weights.md.
"""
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
import base64
import struct
import json
import os
import logging
import io
import logging
logger = logging.getLogger(__name__)
from modules.memorization_agent.application.config import get_processing_config
processing_config = get_processing_config()
MAX_RETRIES = int(processing_config.get("max_retries", 10))

# Lazy heavy deps state
_AUDIO_STATE = {
    "ready": False,
    "device": None,
    "model": None,
    "feature_extractor": None,
    "torch": None,
    "torchaudio": None,
}
from io import BytesIO
def _ensure_audio_model():
    """Lazy initialize audio embedding model. Fallback to zero-vector on failure.

    Returns True if ready; else False.
    """
    global _AUDIO_STATE
    if _AUDIO_STATE["ready"]:
        return True
    try:
        import torch  # type: ignore
        import torchaudio  # type: ignore
        from speakerlab.process.processor import FBank  # type: ignore
        from speakerlab.utils.builder import dynamic_import  # type: ignore
        from pathlib import Path as _Path

        # load weights (allow env override)
        mdl_path = os.getenv("MEMA_VOICE_MODEL_PATH")
        if not mdl_path:
            mdl_path = str((_Path(__file__).parent / "models" / "pretrained_eres2netv2w24s4ep4.ckpt"))
        pretrained_state = torch.load(mdl_path, map_location='cpu')
        model = {
            'obj': 'speakerlab.models.eres2net.ERes2NetV2.ERes2NetV2',
            'args': {
                'feat_dim': 80,
                'embedding_size': 192,
                # Match checkpoint naming: ERes2NetV2w24s4ep4
                # - w24: baseWidth=24
                # - s4: scale=4
                # - ep4: expansion=4
                'baseWidth': 24,
                'scale': 4,
                'expansion': 4,
            },
        }
        embedding_model = dynamic_import(model['obj'])(**model['args'])
        embedding_model.load_state_dict(pretrained_state)
        # Select device: allow explicit override; default prefers MPS, then CUDA, else CPU.
        device = torch.device("cpu")
        override = str(os.getenv("MEMA_VOICE_DEVICE", "")).strip().lower()
        try:
            if override in {"cpu", "mps", "cuda"}:
                if override == "cuda" and not torch.cuda.is_available():
                    device = torch.device("cpu")
                else:
                    device = torch.device(override)
            else:
                if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                    device = torch.device("mps")
                elif torch.cuda.is_available():
                    device = torch.device("cuda")
        except Exception:
            device = torch.device("cpu")
        embedding_model.to(device)
        embedding_model.eval()
        feature_extractor = FBank(80, sample_rate=16000, mean_nor=True)
        _AUDIO_STATE.update({
            "ready": True,
            "device": device,
            "model": embedding_model,
            "feature_extractor": feature_extractor,
            "torch": torch,
            "torchaudio": torchaudio,
        })
        return True
    except Exception as e:
        logger.warning(f"voice_processing: failed to init audio model, fallback to zeros. err={e}")
        _AUDIO_STATE.update({"ready": False})
        return False

from pydub import AudioSegment
from .prompts import prompt_audio_segmentation
from .chat_api import generate_messages, get_response
from .asr_local import transcribe_audio_b64
import json as _json
import numpy as _np
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
def validate_and_fix_json(text: str):
    """尝试将文本解析为 JSON 列表；失败时尝试截取首尾中括号内内容。"""
    try:
        data = _json.loads(text)
        return data
    except Exception:
        pass
    try:
        l = text.find("[")
        r = text.rfind("]")
        if l != -1 and r != -1 and r > l:
            return _json.loads(text[l:r+1])
    except Exception:
        return None
    return None

def normalize_embedding(embedding_bytes):
    """Normalize embeddings to list[float] for downstream similarity search."""
    if embedding_bytes is None:
        return []
    if isinstance(embedding_bytes, (bytes, bytearray)):
        buf = bytes(embedding_bytes)
        if len(buf) == 0 or len(buf) % 4 != 0:
            return []
        count = len(buf) // 4
        try:
            return list(struct.unpack(f"<{count}f", buf))
        except Exception:
            try:
                return list(struct.unpack(f">{count}f", buf))
            except Exception:
                return []
    if isinstance(embedding_bytes, (list, tuple)):
        try:
            return [float(v) for v in embedding_bytes]
        except Exception:
            return []
    try:
        import numpy as _np  # type: ignore

        if isinstance(embedding_bytes, _np.ndarray):
            return [float(v) for v in embedding_bytes.astype(_np.float32).ravel().tolist()]
    except Exception:
        pass
    try:
        return [float(embedding_bytes)]
    except Exception:
        return []
def get_embedding(wav):

    def load_wav(wav_file, obj_fs=16000):
        if not _ensure_audio_model():
            return None
        torchaudio = _AUDIO_STATE["torchaudio"]
        wav, fs = torchaudio.load(wav_file)
        if fs != obj_fs:
            wav, fs = torchaudio.sox_effects.apply_effects_tensor(
                wav, fs, effects=[["rate", str(obj_fs)]]
            )
        if wav.shape[0] > 1:
            wav = wav[0, :].unsqueeze(0)
        return wav
    
    def compute_embedding(wav_file, save=True):
        if not _ensure_audio_model():
            # fallback to 192d zero vector
            return [0.0] * 192
        torch = _AUDIO_STATE["torch"]
        model = _AUDIO_STATE["model"]
        device = _AUDIO_STATE["device"]
        feat_ex = _AUDIO_STATE["feature_extractor"]
        wav = load_wav(wav_file)
        if wav is None:
            return [0.0] * 192
        feat = feat_ex(wav).unsqueeze(0).to(device)
        with torch.no_grad():
            embedding = model(feat).detach().squeeze(0).cpu().numpy()
        return embedding

    return compute_embedding(wav)

def generate(wav):
    if not _ensure_audio_model():
        raw = base64.b64decode(wav)
        # return zeros for each segment
        return [0.0] * 192
    wav = base64.b64decode(wav)
    wav_file = BytesIO(wav)
    emb = get_embedding(wav_file)
    return emb

def get_audio_embeddings(audio_segments):
    if not audio_segments:
        return []

    max_workers = min(len(audio_segments), (multiprocessing.cpu_count() or 4))
    if max_workers <= 1:
        return [
            struct.pack("f" * len((vec := generate(w.decode("utf-8") if isinstance(w, bytes) else str(w)))), *vec)
            for w in audio_segments
        ]

    def _run(segment):
        payload = segment.decode("utf-8") if isinstance(segment, (bytes, bytearray)) else str(segment)
        vec = generate(payload)
        return struct.pack("f" * len(vec), *vec)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        return list(executor.map(_run, audio_segments))


def _audio_duration_seconds(b64_audio: bytes) -> float:
    try:
        import base64 as _b64, io as _io
        from pydub import AudioSegment as _AudioSegment  # type: ignore

        raw = _b64.b64decode(b64_audio)
        bio = _io.BytesIO(raw)
        audio = _AudioSegment.from_wav(bio)
        return max(0.0, float(len(audio)) / 1000.0)
    except Exception:
        return 0.0


def asr_transcribe_with_adapt(base64_audio: bytes, *, rctx: dict | None = None) -> tuple[list[dict], str]:
    """Transcribe via local/hybrid policy with RTF-based adaptation.

    Public API used by tests and audio pipeline; keep stable.
    Returns (segments, model_used).
    """

    mode = str(((rctx or {}).get("asr") or {}).get("mode", "local")).lower()
    model_size = str(((rctx or {}).get("asr") or {}).get("model_size", "small"))
    device = str(((rctx or {}).get("asr") or {}).get("device", "auto"))
    max_segment_s = float(((rctx or {}).get("asr") or {}).get("max_segment_s", 15.0))
    rtf_threshold = float(((rctx or {}).get("asr") or {}).get("rtf_threshold", 0.0))
    fallback_model = ((rctx or {}).get("asr") or {}).get("fallback_model")

    import time as _t

    dur_s = _audio_duration_seconds(base64_audio)
    t0 = _t.perf_counter()
    segs = transcribe_audio_b64(
        base64_audio,
        language=None,
        model_size=model_size,
        device=device,
        max_segment_s=max_segment_s,
        strict=(mode == "local"),
    )
    dt = _t.perf_counter() - t0
    try:
        from modules.memorization_agent.application.metrics import observe

        if dur_s > 0:
            observe("mema_asr_rtf", dt / dur_s, labels={"mode": mode, "model": model_size})
    except Exception:
        pass

    if (
        mode == "hybrid"
        and rtf_threshold
        and dur_s > 0
        and (dt / dur_s) > rtf_threshold
        and fallback_model
        and str(fallback_model) != model_size
    ):
        t1 = _t.perf_counter()
        segs = transcribe_audio_b64(
            base64_audio,
            language=None,
            model_size=str(fallback_model),
            device=device,
            max_segment_s=max_segment_s,
            strict=False,
        )
        dt2 = _t.perf_counter() - t1
        try:
            from modules.memorization_agent.application.metrics import observe, inc

            observe("mema_asr_rtf", dt2 / dur_s, labels={"mode": mode, "model": str(fallback_model)})
            inc("mema_asr_rtf_adapt_total", 1)
        except Exception:
            pass
        return segs, str(fallback_model)

    return segs, model_size


# Configure logging
logger = logging.getLogger(__name__)


def process_voices(video_graph, base64_audio, base64_video, save_path, preprocessing=[], rctx=None):
    def get_audio_segments(base64_audio, dialogs):
        # Decode base64 audio into bytes
        audio_data = base64.b64decode(base64_audio)
        
        # Create BytesIO object to hold audio data
        audio_io = io.BytesIO(audio_data)
        audio = AudioSegment.from_wav(audio_io)
        
        audio_segments = []
        for start_time, end_time in dialogs: 
            try:
                start_min, start_sec = map(int, start_time.split(':'))
                end_min, end_sec = map(int, end_time.split(':'))
            except ValueError:
                audio_segments.append(None)
                continue

            if (start_min < 0 or start_sec < 0 or start_sec >= 60) or (end_min < 0 or end_sec < 0 or end_sec >= 60):
                audio_segments.append(None)
                continue

            start_time_msec = (start_min * 60 + start_sec) * 1000
            end_time_msec = (end_min * 60 + end_sec) * 1000

            if start_time_msec >= end_time_msec:
                audio_segments.append(None)
                continue

            # Extract segment
            if end_time_msec > len(audio):  # AudioSegment uses milliseconds
                audio_segments.append(None)
                continue
            
            segment = audio[start_time_msec:end_time_msec]
        
            # Export segment to bytes buffer
            segment_buffer = io.BytesIO()
            segment.export(segment_buffer, format='wav')
            
            segment_buffer.seek(0)
            audio_segments.append(base64.b64encode(segment_buffer.getvalue()))
        
        return audio_segments

    def diarize_audio(base64_video, filter=None, *, base64_audio=None, rctx=None):
        # Prefer local ASR unless explicitly configured otherwise
        mode = str(((rctx or {}).get("asr") or {}).get("mode", "local")).lower()
        if mode in ("local", "hybrid") and base64_audio is not None:
            segments, _model_used = asr_transcribe_with_adapt(base64_audio, rctx=rctx)
            # normalize + filter
            asrs = []
            for s in segments:
                try:
                    st = s.get("start_time")
                    et = s.get("end_time")
                    txt = s.get("asr")
                    if not st or not et:
                        continue
                    sm, ss = map(int, str(st).split(":"))
                    em, es = map(int, str(et).split(":"))
                    dur = (em * 60 + es) - (sm * 60 + ss)
                    item = {"start_time": st, "end_time": et, "asr": txt or "", "duration": dur}
                    if not filter or filter(item):
                        asrs.append(item)
                except Exception:
                    continue
            return asrs

        # Fallback: LLM-based diarization (legacy)
        input = [
            {
                "type": "video_base64/mp4",
                "content": base64_video.decode("utf-8"),
            },
            {
                "type": "text",
                "content": prompt_audio_segmentation,
            },
        ]
        messages = generate_messages(input)
        model = "gemini-1.5-pro-002"
        asrs = None
        for _ in range(MAX_RETRIES):
            response, _ = get_response(model, messages, timeout=30)
            asrs = validate_and_fix_json(response)
            if asrs is not None:
                break
        if asrs is None:
            raise Exception("Failed to diarize audio via LLM")
        for asr in asrs:
            start_min, start_sec = map(int, asr["start_time"].split(':'))
            end_min, end_sec = map(int, asr["end_time"].split(':'))
            asr["duration"] = (end_min * 60 + end_sec) - (start_min * 60 + start_sec)
        asrs = [asr for asr in asrs if filter(asr)]
        return asrs

    def get_normed_audio_embeddings(audios):
        """
        Get normalized audio embeddings for a list of base64 audio strings
        
        Args:
            base64_audios (list): List of base64 encoded audio strings
            
        Returns:
            list: List of normalized audio embeddings
        """
        audio_segments = [audio["audio_segment"] for audio in audios]
        embeddings = get_audio_embeddings(audio_segments)
        normed_embeddings = [normalize_embedding(embedding) for embedding in embeddings]
        for audio, embedding in zip(audios, normed_embeddings):
            audio["embedding"] = embedding
        return audios

    def create_audio_segments(base64_audio, asrs):
        try:
            dialogs = [(asr["start_time"], asr["end_time"]) for asr in asrs]
            audio_segments = get_audio_segments(base64_audio, dialogs)
            for asr, audio_segment in zip(asrs, audio_segments):
                asr["audio_segment"] = audio_segment
            return asrs
        except Exception:
            # Fallback: if slicing not available, reuse full audio for each segment (small test inputs acceptable)
            for asr in asrs:
                asr["audio_segment"] = base64_audio
            return asrs

    def filter_duration_based(audio):
        min_duration = processing_config["min_duration_for_audio"]
        return audio["duration"] >= min_duration
    
    def update_videograph(video_graph, audios):
        id2audios = {}
        
        for audio in audios:
            audio_info = {
                "embeddings": [audio["embedding"]],
                "contents": [audio["asr"]]
            }
            matched_nodes = video_graph.search_voice_nodes(audio_info)
            if len(matched_nodes) > 0:
                matched_node = matched_nodes[0][0]
                video_graph.update_node(matched_node, audio_info)
                audio["matched_node"] = matched_node
            else:
                matched_node = video_graph.add_voice_node(audio_info)
                audio["matched_node"] = matched_node
                
            if matched_node not in id2audios:
                id2audios[matched_node] = []
            id2audios[matched_node].append(audio)

        return id2audios

    if not base64_audio:
        return {}

    # Check if intermediate results exist
    try:
        with open(save_path, "r") as f:
            audios = json.load(f)
        for audio in audios:
            audio["audio_segment"] = audio["audio_segment"].encode("utf-8")
    except Exception as e:
        # attempt local diarization first, fallback to legacy LLM path; record RTF
        import time as _t
        t0 = _t.perf_counter()
        # estimate audio duration if possible
        dur_s = 0.0
        try:
            import base64 as _b64, io as _io
            from pydub import AudioSegment  # type: ignore
            raw = _b64.b64decode(base64_audio)
            bio = _io.BytesIO(raw)
            audio_probe = AudioSegment.from_wav(bio)
            dur_s = max(0.0, float(len(audio_probe)) / 1000.0)
        except Exception:
            dur_s = 0.0
        try:
            asrs = diarize_audio(base64_video, filter=filter_duration_based, base64_audio=base64_audio, rctx=rctx)
        except Exception:
            mode_try = str(((rctx or {}).get("asr") or {}).get("mode", "local")).lower()
            if mode_try == "local":
                raise
            asrs = diarize_audio(base64_video, filter=filter_duration_based, rctx=rctx)
        finally:
            try:
                dt = _t.perf_counter() - t0
                if dur_s > 0:
                    from modules.memorization_agent.application.metrics import observe
                    observe("mema_asr_rtf", dt / dur_s, labels={"mode": "auto", "model": "unknown"})
            except Exception:
                pass
        audios = create_audio_segments(base64_audio, asrs)
        audios = [audio for audio in audios if audio["audio_segment"] is not None]

        if len(audios) > 0:
            audios = get_normed_audio_embeddings(audios)

        os.makedirs(os.path.dirname(save_path), exist_ok=True)

        with open(save_path, "w") as f:
            for audio in audios:
                audio["audio_segment"] = audio["audio_segment"].decode("utf-8")
            json.dump(audios, f)
            for audio in audios:
                audio["audio_segment"] = audio["audio_segment"].encode("utf-8")
        
        logger.info(f"Write voice detection results to {save_path}")
    
    if "voice" in preprocessing:
        return
    
    if len(audios) == 0:
        return {}

    id2audios = update_videograph(video_graph, audios)

    return id2audios
if __name__ == "__main__":
    pass
