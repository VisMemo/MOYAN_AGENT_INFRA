from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Callable, Optional
from pathlib import Path
import json

from control_agent.contracts.schemas import DEVICE_EXECUTE_V1_1, MEMORY_SEARCH_V1_1
from control_agent.domain.models import Action


def _adapt_device_execute_v1_to_v1_1(params: Dict[str, Any], from_ver: str, to_ver: str) -> Dict[str, Any]:
    # v1.1 adds timeout_ms with default 30000 if missing
    if "timeout_ms" not in params:
        params["timeout_ms"] = 30000
    return params


@dataclass
class SchemaRegistry:
    """Minimal schema registry with validation helpers.

    Avoids external jsonschema dependency by validating key fields and simple types.
    """

    schemas: Dict[str, Dict[str, Dict[str, Any]]]
    adapters: Dict[str, Callable[[Dict[str, Any], str, str], Dict[str, Any]]]

    @classmethod
    def default(cls) -> "SchemaRegistry":
        # Try to load file-based schemas first, fallback to embedded
        base = {
            "device_execute": {"1.1": DEVICE_EXECUTE_V1_1},
            "memory_search": {"1.1": MEMORY_SEARCH_V1_1},
        }
        file_loaded = cls._load_from_files()
        merged: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for tool, versions in base.items():
            merged[tool] = {}
            # file override
            if file_loaded.get(tool):
                merged[tool].update(file_loaded[tool])
            merged[tool].update(versions)
            # set latest
            latest_ver = sorted(merged[tool].keys())[-1]
            merged[tool]["latest"] = merged[tool][latest_ver]

        return cls(
            schemas=merged,
            adapters={
                "device_execute": _adapt_device_execute_v1_to_v1_1,
            },
        )

    @staticmethod
    def _load_from_files() -> Dict[str, Dict[str, Dict[str, Any]]]:
        result: Dict[str, Dict[str, Dict[str, Any]]] = {}
        # path: modules/control_agent/docs/contracts/tools/v1.1/*.json
        here = Path(__file__).resolve()
        docs_dir = here.parent.parent / "docs" / "contracts" / "tools"
        if not docs_dir.exists():
            return result
        for ver_dir in docs_dir.iterdir():
            if not ver_dir.is_dir():
                continue
            version = ver_dir.name
            for f in ver_dir.glob("*.json"):
                tool = f.stem
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    result.setdefault(tool, {})[version] = data
                except Exception:
                    continue
        return result

    def get_schema(self, tool: str, version: str = "latest") -> Dict[str, Any]:
        tool_map = self.schemas.get(tool)
        if not tool_map:
            raise KeyError(f"unknown tool: {tool}")
        if version == "latest":
            return tool_map["latest"]
        if version not in tool_map:
            raise KeyError(f"unknown version for {tool}: {version}")
        return tool_map[version]

    # ---- validation helpers ----

    def validate_device_action(self, action: Action, version: str = "latest") -> None:
        schema = self.get_schema("device_execute", version)
        instance = {
            "action_id": action.action_id,
            "name": action.name,
            "target": action.target,
            "params": action.params,
            "timeout_ms": action.timeout_ms,
        }
        if not self._validate_with_jsonschema(instance, schema):
            self._validate(instance, schema, path="/")

    # For memory_search we keep only a placeholder (validation occurs at adapter boundary if needed)
    def validate_memory_search(self, params: Dict[str, Any], version: str = "latest") -> None:
        schema = self.get_schema("memory_search", version)
        if not self._validate_with_jsonschema(params, schema):
            self._validate(params, schema, path="/")

    # ---- minimal json-schema validator ----
    def _validate(self, instance: Any, schema: Dict[str, Any], path: str = "/") -> None:
        stype = schema.get("type")
        if stype:
            if not self._check_type(instance, stype):
                raise ValueError(f"type mismatch at {path}: expected {stype}")
        if stype == "object":
            props = schema.get("properties", {})
            required = schema.get("required", [])
            addl = schema.get("additionalProperties", True)
            # required
            for k in required:
                if k not in instance:
                    raise ValueError(f"missing required {path}{k}")
            # properties
            for k, v in instance.items():
                if k in props:
                    self._validate(v, props[k], path=f"{path}{k}/")
                else:
                    if addl is False:
                        raise ValueError(f"additionalProperties not allowed at {path}: {k}")
            return
        if stype == "array":
            items = schema.get("items")
            if items:
                for idx, elem in enumerate(instance):
                    self._validate(elem, items, path=f"{path}{idx}/")
            return
        # numbers
        if stype in ("integer", "number"):
            if "minimum" in schema and instance < schema["minimum"]:
                raise ValueError(f"minimum violation at {path}: {instance} < {schema['minimum']}")
            if "maximum" in schema and instance > schema["maximum"]:
                raise ValueError(f"maximum violation at {path}: {instance} > {schema['maximum']}")
        # enum
        if "enum" in schema:
            if instance not in schema["enum"]:
                raise ValueError(f"enum violation at {path}: {instance}")

    @staticmethod
    def _check_type(val: Any, stype: str) -> bool:
        mapping = {
            "object": dict,
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "array": list,
        }
        py = mapping.get(stype)
        if py is None:
            return True
        # Allow bool as int? Keep strict: bool is instance of bool, not int
        if stype == "integer" and isinstance(val, bool):
            return False
        return isinstance(val, py)

    # Prefer standard jsonschema if available (optional dependency)
    def _validate_with_jsonschema(self, instance: Any, schema: Dict[str, Any]) -> bool:
        try:
            import jsonschema  # type: ignore
            from jsonschema import Draft202012Validator  # type: ignore

            Draft202012Validator.check_schema(schema)
            validator = Draft202012Validator(schema)
            errors = sorted(validator.iter_errors(instance), key=lambda e: e.path)
            if errors:
                # Compose readable message with first error pointer
                e0 = errors[0]
                ptr = "/" + "/".join(str(p) for p in e0.path)
                # include validator keyword to aid matching in tests (e.g., additionalProperties)
                keyword = getattr(e0, 'validator', 'unknown')
                raise ValueError(f"jsonschema validation failed at {ptr}: {e0.message} (validator={keyword})")
            return True
        except ModuleNotFoundError:
            return False
        except Exception as e:
            # If jsonschema present but validator failed unexpectedly, treat as validation error
            raise ValueError(f"jsonschema validation failed: {e}")
