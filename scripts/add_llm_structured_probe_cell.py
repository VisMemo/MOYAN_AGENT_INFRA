#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import sys
from pathlib import Path


CELL_MARK = "# === LLM_STRUCTURED_PROBE ==="


CELL_CODE = """
# === LLM_STRUCTURED_PROBE ===
# Verify whether response_format/json_object causes empty output on GLM-4.5V (LiteLLM path)

from modules.memory.application.llm_adapter import build_llm_from_config
from IPython.display import display, JSON as DJ

def _pick_frames(ctx, k=2):
    sl = ctx.get('slice') or {}
    frames = list(sl.get('frames') or [])
    if not frames:
        raise ValueError('no frames in ctx.slice.frames')
    if len(frames) <= k:
        idxs = list(range(len(frames)))
    else:
        step = len(frames)/k
        idxs = [min(int(i*step), len(frames)-1) for i in range(k)]
    return [frames[i] for i in idxs]

def _messages_with_media(b64_list):
    # chat_api-style messages: user.content + user.media (will be mapped by adapter)
    sysm = {"role":"system","content":"You are a helpful visual assistant."}
    media = [{"type":"image","data_url":"data:image/jpeg;base64,"+b64} for b64 in b64_list]
    user = {
        "role":"user",
        "content":"Return strict JSON {\\"facts\\":[\\"...\\"]} describing the images (1-3 fluent Chinese sentences).",
        "media": media,
    }
    return [sysm, user]

adapter = build_llm_from_config('multimodal')
assert adapter is not None, 'LLM adapter not configured'

b64s = _pick_frames(ctx, 2)
msgs = _messages_with_media(b64s)

print('--- With response_format=json_object ---')
raw1 = adapter.generate(msgs, response_format={"type":"json_object"})
print((raw1 or '')[:400])
try:
    parsed1 = json.loads(raw1)
    display(DJ(parsed1))
except Exception as e:
    print('json.loads failed:', e)

print('\n--- Without response_format (free text) ---')
raw2 = adapter.generate(msgs, response_format=None)
print((raw2 or '')[:400])
try:
    parsed2 = json.loads(raw2)
    display(DJ(parsed2))
except Exception as e:
    # best-effort: extract first {...}
    s = raw2.find('{') if isinstance(raw2,str) else -1
    eidx = raw2.rfind('}') if isinstance(raw2,str) else -1
    if s!=-1 and eidx!=-1:
        try:
            display(DJ(json.loads(raw2[s:eidx+1])))
        except Exception as ee:
            print('json extract failed:', ee)
    else:
        print('no JSON detected in free text output')
""".strip()


def main(nb_path: str) -> None:
    p = Path(nb_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    cells = data.get("cells", [])

    new_cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {"tags": ["llm", "probe"]},
        "outputs": [],
        "source": CELL_CODE.splitlines(True),
    }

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
        print("Usage: python scripts/add_llm_structured_probe_cell.py <notebook.ipynb>")
        sys.exit(1)
    main(sys.argv[1])

