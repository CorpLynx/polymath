"""JSON Schema for structured output, in the strict subset that grammar-constrained decoding accepts.

Claude's JSON outputs (and OpenAI's strict mode) take standard JSON Schema with limits: every object needs
`additionalProperties: false`, numeric and length constraints are rejected or ignored, and each optional
property makes the grammar bigger (Claude 5.5 and earlier allow 24 optional and 16 union-typed properties per
request). So every property is sent as required (Pydantic still fills defaults if a model leaves one out), and
dropped constraints are appended to the field's description so the model can still follow them. Pydantic
validates the reply against the full model afterwards.
"""

from __future__ import annotations

import copy
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

SUPPORTED_FORMATS = {
    "date-time",
    "time",
    "date",
    "duration",
    "email",
    "hostname",
    "uri",
    "ipv4",
    "ipv6",
    "uuid",
}
# Validation-only keywords the decoder rejects or ignores; they're moved into the description.
UNSUPPORTED = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "maxItems",
    "uniqueItems",
    "minProperties",
    "maxProperties",
}
NOISE = {"title", "default", "examples"}


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The camelCase JSON Schema of `model`, made strict. Raises ValueError for shapes that can't be sent."""
    return copy.deepcopy(_cached(model))


@lru_cache(maxsize=128)
def _cached(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema(by_alias=True, mode="validation")
    result = _strict(schema, model.__name__)
    assert isinstance(result, dict)
    return result


def _strict(node: Any, where: str) -> Any:
    if isinstance(node, list):
        return [_strict(item, where) for item in node]
    if not isinstance(node, dict):
        return node
    out: dict[str, Any] = {}
    notes: list[str] = []
    for key, value in node.items():
        if key in ("$defs", "properties"):
            out[key] = {name: _strict(sub, f"{where}.{name}") for name, sub in value.items()}
        elif key in ("items", "anyOf", "allOf"):
            out[key] = _strict(value, where)
        elif key == "oneOf":
            out["anyOf"] = _strict(value, where)
        elif key == "additionalProperties":
            if value not in (False, {}):
                raise ValueError(f"{where}: maps can't be sent as structured output; use a list of objects")
        elif key in NOISE:
            continue
        elif key in UNSUPPORTED or (key == "minItems" and value > 1):
            notes.append(f"{key}: {value}")
        elif key == "format" and value not in SUPPORTED_FORMATS:
            notes.append(f"format: {value}")
        else:
            out[key] = value
    if ("enum" in out or "const" in out) and "type" in out:
        del out["type"]  # the literal says it all; the SDKs send it this way too
    if out.get("type") == "object" or "properties" in out:
        out.setdefault("properties", {})
        out["additionalProperties"] = False
        out["required"] = list(out["properties"])
    if notes:
        description = out.get("description")
        constraint = "{" + ", ".join(notes) + "}"
        out["description"] = f"{description}\n\n{constraint}" if description else constraint
    return out


def complexity(schema: dict[str, Any]) -> tuple[int, int]:
    """(optional properties, union-typed properties) in a strict schema, for comparing with decoder limits."""
    optional = unions = 0

    def walk(node: Any) -> None:
        nonlocal optional, unions
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        props = node.get("properties")
        if isinstance(props, dict):
            optional += len(set(props) - set(node.get("required", [])))
            for sub in props.values():
                if "anyOf" in sub or isinstance(sub.get("type"), list):
                    unions += 1
        for key, value in node.items():
            if key in ("$defs", "properties"):
                walk(list(value.values()))
            elif key in ("items", "anyOf", "allOf"):
                walk(value)

    walk(schema)
    return optional, unions
