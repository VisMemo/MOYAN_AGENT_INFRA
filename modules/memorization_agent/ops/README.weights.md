# Weights & Runtime Setup (Multimodal Ops)

This module uses real models for image and audio:

- Image (OpenCLIP)
  - Install: `pip install torch torchaudio open_clip_torch Pillow`
  - Device: auto-selects MPS (Apple Silicon) > CUDA > CPU
  - No weights file needed: open_clip_torch downloads model weights on first run (cached by HF). If offline, pre-cache or mount.

- Audio (ERes2NetV2 speaker embedding)
  - Expected weight path: `modules/memorization_agent/ops/models/pretrained_eres2netv2w24s4ep4.ckpt`
  - Dimensionality: 192 (already aligned in memory.config.yaml)
  - Install: `pip install torch torchaudio pydub speakerlab`
    - Note: if `speakerlab` is unavailable on PyPI for your environment, install from source following the ERes2NetV2 repo instructions, or pin a known-good wheel.
  - Device: auto-selects MPS (Apple Silicon) > CUDA > CPU

Notes
- If you place the ERes2NetV2 weight elsewhere, update the path in `voice_processing.py` accordingly.
- For Apple Silicon (M-series), ensure your PyTorch wheel includes MPS support. Verify in Python:
  ```py
  import torch
  print(torch.backends.mps.is_available())
  ```
- If running in offline environments, set up a local weights cache or pre-download.

