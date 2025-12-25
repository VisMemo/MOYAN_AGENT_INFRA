from __future__ import annotations

"""
CLIP-based scene classification operator (real implementation).

Dependencies (install):
  - pip install open_clip_torch torch torchvision Pillow

Configuration via routing_ctx.scene (build_routing_ctx injects defaults):
  scene: {
    clip_model: 'ViT-B/32',
    pretrained: 'laion2b_s34b_b79k',
    labels: ['living room','kitchen',...],
    max_frames: 200,
    top_k: 1
  }

Output schema:
  {
    "scenes": [ {"label": "living room", "score": 0.91, "segment_index": 0}, ... ]
  }
"""

from typing import Any, Dict, List, Tuple
import os

try:
    import torch  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    torch = None  # type: ignore

try:
    import numpy as np  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    np = None  # type: ignore


_CLIP = None


def _resolve_pretrained_path(model_name: str, pretrained: str | None) -> str | None:
    """Resolve a local pretrained weights file for OpenCLIP.

    Accepts either a direct file path, a directory containing 'open_clip_model.safetensors',
    or attempts to locate in common cache roots:
      - .cache/open_clip/{model_name}-{pretrained}/open_clip_model.safetensors (repo root)
      - ~/.cache/open_clip/{model_name}-{pretrained}/open_clip_model.safetensors
    """
    cand = os.getenv("MEMA_CLIP_PRETRAINED") or (pretrained or "")
    cand = os.path.expanduser(str(cand)) if cand else ""
    # direct file
    if cand and os.path.isfile(cand):
        return cand
    # a directory -> append default filename
    if cand and os.path.isdir(cand):
        p = os.path.join(cand, "open_clip_model.safetensors")
        if os.path.isfile(p):
            return p
    # try candidate cache roots
    if pretrained and not os.path.sep in str(pretrained):
        rel = f"{model_name}-{pretrained}"
        for root in (os.path.join(".cache", "open_clip"), os.path.expanduser(os.path.join("~", ".cache", "open_clip"))):
            p = os.path.join(root, rel, "open_clip_model.safetensors")
            if os.path.isfile(p):
                return p
    return None


def _get_clip(model_name: str, pretrained: str | None):
    global _CLIP
    if _CLIP is not None:
        return _CLIP
    import open_clip  # type: ignore
    # Prefer local file if available to avoid remote downloads.
    local_path = _resolve_pretrained_path(model_name, pretrained)
    if local_path and os.path.isfile(local_path):
        # create model without remote weights
        model, _, preprocess = open_clip.create_model_and_transforms(model_name, pretrained=None)
        # load local state dict (safetensors preferred)
        try:
            if str(local_path).endswith('.safetensors'):
                import safetensors.torch as st  # type: ignore
                state_dict = st.load_file(str(local_path))
            else:
                state_dict = torch.load(str(local_path), map_location='cpu')
            model.load_state_dict(state_dict, strict=False)
        except Exception as e:
            raise RuntimeError(f"Failed to load CLIP weights from local file: {local_path}: {e}") from e
    else:
        # allow identifier or HF tag; may download if not cached
        model, _, preprocess = open_clip.create_model_and_transforms(model_name, pretrained=pretrained)
    tokenizer = open_clip.get_tokenizer(model_name)
    _CLIP = (model.eval(), preprocess, tokenizer)
    return _CLIP


def _decode_b64_to_pil(b64s: str):
    import base64
    from PIL import Image  # type: ignore
    import io
    data = base64.b64decode(b64s)
    return Image.open(io.BytesIO(data)).convert("RGB")


def _sample_indices(n: int, cap: int) -> List[int]:
    if n <= cap:
        return list(range(n))
    step = n / float(cap)
    return [int(i * step) for i in range(cap)]


def clip_scene_operator(ctx: Dict[str, Any]) -> Dict[str, Any]:
    rctx = ctx.get("routing_ctx", {}) or {}
    scfg = rctx.get("scene") or {}
    frames = (ctx.get("slice", {}) or {}).get("frames") or []
    segments = (ctx.get("slice", {}) or {}).get("segments") or []
    if not isinstance(frames, list) or not frames or not isinstance(segments, list) or not segments:
        return {"scenes": []}
    if torch is None or np is None:
        ctx.setdefault("_diag", {})["scene_status"] = "missing_dependency"
        return {"scenes": []}

    # normalize model name: open_clip expects 'ViT-B-32'
    model_name = str(scfg.get("clip_model") or 'ViT-B-32').replace('/', '-')
    pretrained = str(scfg.get("pretrained") or 'laion2b_s34b_b79k')
    labels = list(scfg.get("labels") or ["living room","kitchen","bedroom","bathroom"])
    max_frames = int(scfg.get("max_frames") or 200)

    device = 'cpu'
    try:
        if torch.cuda.is_available():
            device = 'cuda'
    except Exception:
        device = 'cpu'
    try:
        model, preprocess, tokenizer = _get_clip(model_name, pretrained)
    except ModuleNotFoundError as exc:
        ctx.setdefault("_diag", {})["scene_status"] = "open_clip_missing"
        ctx.setdefault("_diag", {})["scene_error"] = str(exc)
        return {"scenes": []}
    except Exception as exc:
        ctx.setdefault("_diag", {})["scene_status"] = "open_clip_failed"
        ctx.setdefault("_diag", {})["scene_error"] = str(exc)
        return {"scenes": []}
    try:
        model = model.to(device)
    except Exception:
        device = 'cpu'
        model = model.to(device)

    # prepare text features
    prompts = [f"a photo of a {l}" for l in labels]
    with torch.no_grad():
        text_tokens = tokenizer(prompts)
        text_tokens = text_tokens.to(device)
        text_features = model.encode_text(text_tokens)
        text_features = text_features / text_features.norm(dim=-1, keepdim=True)

    # frame->segment index
    frame_to_seg = {}
    for seg in segments:
        sidx = int(seg.get("index", 0))
        fs = int(seg.get("frame_start", 0))
        fe = int(seg.get("frame_end", -1))
        for f in range(fs, fe + 1):
            frame_to_seg[f] = sidx

    # sample frames globally to cap compute, then aggregate per segment
    idxs = _sample_indices(len(frames), max_frames)
    per_seg_scores: Dict[int, List[np.ndarray]] = {}
    for fi in idxs:
        try:
            img = _decode_b64_to_pil(frames[fi])
            image = preprocess(img).unsqueeze(0).to(device)
            with torch.no_grad():
                img_feat = model.encode_image(image)
                img_feat = img_feat / img_feat.norm(dim=-1, keepdim=True)
                # cosine sim ~ dot product
                logits = (img_feat @ text_features.T).squeeze(0)
                probs = logits.softmax(dim=-1).detach().cpu().numpy()
            sidx = frame_to_seg.get(fi)
            if sidx is None:
                continue
            per_seg_scores.setdefault(int(sidx), []).append(probs)
        except Exception:
            continue

    scenes: List[Dict[str, Any]] = []
    for sidx, arrs in per_seg_scores.items():
        try:
            avg = np.mean(np.stack(arrs, axis=0), axis=0)
            lid = int(np.argmax(avg))
            scenes.append({"label": labels[lid], "score": float(avg[lid]), "segment_index": int(sidx)})
        except Exception:
            continue

    return {"scenes": scenes}
