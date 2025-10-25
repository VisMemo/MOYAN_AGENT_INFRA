#!/usr/bin/env python3
"""
Quick CoreML diagnostics for onnxruntime-silicon.

Usage:
    uv run python Experiment/coreml_diagnostics.py

The script:
1. Prints the available onnxruntime providers.
2. Builds a tiny ONNX graph (Add) on the fly.
3. Tries to run it with CoreMLExecutionProvider, falling back to CPU.
4. Reports success/failure with basic tensor output.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path


def build_test_model(path: Path) -> None:
    import onnx
    from onnx import helper, TensorProto

    node = helper.make_node(
        "Add",
        inputs=["A", "B"],
        outputs=["C"],
    )
    graph = helper.make_graph(
        [node],
        "CoreMLDiagnosticsGraph",
        inputs=[
            helper.make_tensor_value_info("A", TensorProto.FLOAT, [1, 3]),
            helper.make_tensor_value_info("B", TensorProto.FLOAT, [1, 3]),
        ],
        outputs=[
            helper.make_tensor_value_info("C", TensorProto.FLOAT, [1, 3])
        ],
        initializer=[
            helper.make_tensor("A", TensorProto.FLOAT, [1, 3], [1.0, 2.0, 3.0]),
            helper.make_tensor("B", TensorProto.FLOAT, [1, 3], [4.0, 5.0, 6.0]),
        ],
    )
    model = helper.make_model(graph, producer_name="coreml_diagnostics")
    onnx.checker.check_model(model)
    onnx.save(model, path)


def run_coreml_test() -> dict[str, object]:
    import numpy as np
    import onnxruntime as ort

    available = ort.get_available_providers()
    result: dict[str, object] = {
        "available_providers": available,
        "coreml_enabled": "CoreMLExecutionProvider" in available,
        "session_created": False,
        "provider_used": None,
        "output_sample": None,
        "error": None,
    }

    tmp_file = tempfile.NamedTemporaryFile(suffix=".onnx", delete=False)
    tmp_path = Path(tmp_file.name)
    tmp_file.close()

    try:
        build_test_model(tmp_path)

        providers = ["CoreMLExecutionProvider"]
        if "CoreMLExecutionProvider" not in available:
            providers = ["CPUExecutionProvider"]

        session = ort.InferenceSession(str(tmp_path), providers=providers)
        result["session_created"] = True
        result["provider_used"] = session.get_providers()

        output = session.run(
            None,
            {
                "A": np.array([[1.0, 2.0, 3.0]], dtype=np.float32),
                "B": np.array([[4.0, 5.0, 6.0]], dtype=np.float32),
            },
        )
        result["output_sample"] = [arr.tolist() for arr in output]
    except Exception as exc:
        result["error"] = str(exc)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return result


def main() -> None:
    try:
        diagnostics = run_coreml_test()
    except ModuleNotFoundError as exc:
        diagnostics = {"error": f"Missing dependency: {exc}"}
    print(json.dumps(diagnostics, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
