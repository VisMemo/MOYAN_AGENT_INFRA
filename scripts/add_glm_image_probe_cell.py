#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import sys
from pathlib import Path


CELL_MARK = "# === GLM_IMAGE_PROBE ==="


CELL_CODE = """
# === GLM_IMAGE_PROBE ===
# Quick probe: send one base64 frame to GLM-4.5V and print caption

import os, json, base64, requests
from IPython.display import JSON as _DJ, display as _disp

def _pick_frame(ctx, index=None):
    sl = ctx.get('slice') or {}
    frames = list(sl.get('frames') or [])
    if not frames:
        raise ValueError('no frames in ctx.slice.frames')
    if index is None:
        index = len(frames)//2
    index = max(0, min(len(frames)-1, int(index)))
    return frames[index]

b64 = _pick_frame(ctx)
api_key = os.getenv('ZHIPUAI_API_KEY') or os.getenv('GLM_API_KEY')
if not api_key:
    print('Missing ZHIPUAI_API_KEY/GLM_API_KEY in environment.')
else:
    url = 'https://open.bigmodel.cn/api/coding/paas/v4/chat/completions'
    headers = {
        'Authorization': 'Bearer ' + api_key,
        'Content-Type': 'application/json'
    }
    payload = {
        'model': 'GLM-4.5V',
        'messages': [
            {
                'role': 'user',
                'content': [
                    { 'type': 'image_url', 'image_url': { 'url': 'data:image/jpeg;base64,' + b64 } },
                    { 'type': 'text', 'text': 'Describe the image in one short Chinese sentence. Return strict JSON: {"caption":"..."}.' }
                ]
            }
        ],
        'max_tokens': 128,
        'temperature': 0.0
    }
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=40)
        print('status:', r.status_code)
        data = {}
        try:
            data = r.json()
        except Exception:
            print('non-json response:', r.text[:300])
        content = ''
        try:
            content = (data.get('choices') or [{}])[0].get('message', {}).get('content', '')
        except Exception:
            content = ''
        print('raw content:', (content or '')[:300])
        parsed = None
        if content:
            try:
                parsed = json.loads(content)
            except Exception:
                s = content.find('{'); e = content.rfind('}')
                if s != -1 and e != -1:
                    try:
                        parsed = json.loads(content[s:e+1])
                    except Exception:
                        parsed = None
        if parsed is not None:
            _disp(_DJ(parsed))
        else:
            print('full response snippet:', json.dumps(data, ensure_ascii=False)[:600])
    except Exception as e:
        print('request failed:', e)
""".strip()


def main(nb_path: str) -> None:
    p = Path(nb_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    cells = data.get("cells", [])

    new_cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {"tags": ["viz", "glm_probe"]},
        "outputs": [],
        "source": CELL_CODE.splitlines(True),
    }

    # If an old probe exists, replace; else append at the end
    updated = False
    for c in cells:
        if c.get("cell_type") == "code" and any(
            isinstance(line, str) and CELL_MARK in line for line in c.get("source", [])
        ):
            c["source"] = CELL_CODE.splitlines(True)
            updated = True
            break

    if not updated:
        cells.append(new_cell)
    data["cells"] = cells
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Patched notebook: {p}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/add_glm_image_probe_cell.py <notebook.ipynb>")
        sys.exit(1)
    main(sys.argv[1])

