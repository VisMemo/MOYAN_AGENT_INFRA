from __future__ import annotations

"""Schema linter: fast checks for our JSON Schemas without external deps."""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple, Dict, Any
import json


@dataclass
class LintIssue:
    path: str
    message: str


def _lint_schema(schema: Dict[str, Any], path: str) -> List[LintIssue]:
    issues: List[LintIssue] = []
    if schema.get("type") != "object":
        issues.append(LintIssue(path, "root.type must be 'object'"))
    if "title" not in schema:
        issues.append(LintIssue(path, "title missing"))
    if "additionalProperties" not in schema:
        issues.append(LintIssue(path, "additionalProperties missing (should be explicit)"))
    props = schema.get("properties", {})
    req = schema.get("required", [])
    if not isinstance(props, dict):
        issues.append(LintIssue(path, "properties must be object"))
    else:
        for r in req:
            if r not in props:
                issues.append(LintIssue(path, f"required '{r}' not defined in properties"))
    return issues


def lint_all_schemas(root: Path) -> List[LintIssue]:
    issues: List[LintIssue] = []
    for ver_dir in (root / "docs" / "contracts" / "tools").glob("v*/"):
        for f in ver_dir.glob("*.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception as e:
                issues.append(LintIssue(str(f), f"invalid JSON: {e}"))
                continue
            issues.extend(_lint_schema(data, str(f)))
    return issues

