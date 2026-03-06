"""Schema loading and validation for EnvSentinel contracts."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

SUPPORTED_TYPES = {"string", "int", "float", "bool", "url", "email"}


@dataclass(frozen=True)
class VariableRule:
    """Validation rules for one environment variable."""

    name: str
    required: bool = False
    var_type: str = "string"
    description: str = ""
    default: Any = None
    sensitive: bool = False
    pattern: str | None = None
    choices: tuple[str, ...] | None = None
    min_value: float | int | None = None
    max_value: float | int | None = None

    @staticmethod
    def from_dict(name: str, raw: dict[str, Any]) -> "VariableRule":
        if not isinstance(raw, dict):
            raise SchemaError(f"Variable {name!r} must be an object.")

        required = _as_bool(raw.get("required", False), field=f"{name}.required")
        var_type = raw.get("type", "string")
        if not isinstance(var_type, str):
            raise SchemaError(f"{name}.type must be a string.")
        if var_type not in SUPPORTED_TYPES:
            raise SchemaError(
                f"{name}.type must be one of {sorted(SUPPORTED_TYPES)}, got {var_type!r}."
            )

        description = raw.get("description", "")
        if not isinstance(description, str):
            raise SchemaError(f"{name}.description must be a string.")

        sensitive = _as_bool(raw.get("sensitive", False), field=f"{name}.sensitive")
        pattern = raw.get("pattern")
        if pattern is not None and not isinstance(pattern, str):
            raise SchemaError(f"{name}.pattern must be a string when provided.")
        if pattern:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise SchemaError(f"{name}.pattern is not valid regex: {exc}") from exc

        choices_raw = raw.get("choices")
        choices: tuple[str, ...] | None = None
        if choices_raw is not None:
            if not isinstance(choices_raw, list) or not all(
                isinstance(choice, str) for choice in choices_raw
            ):
                raise SchemaError(f"{name}.choices must be a list of strings.")
            choices = tuple(choices_raw)
            if not choices:
                raise SchemaError(f"{name}.choices cannot be empty.")

        min_value = raw.get("min")
        if min_value is not None and not isinstance(min_value, (int, float)):
            raise SchemaError(f"{name}.min must be numeric.")
        max_value = raw.get("max")
        if max_value is not None and not isinstance(max_value, (int, float)):
            raise SchemaError(f"{name}.max must be numeric.")
        if min_value is not None and max_value is not None and min_value > max_value:
            raise SchemaError(f"{name}.min cannot be greater than {name}.max.")
        if var_type in {"string", "int"}:
            if min_value is not None and not isinstance(min_value, int):
                raise SchemaError(f"{name}.min must be an integer for type {var_type!r}.")
            if max_value is not None and not isinstance(max_value, int):
                raise SchemaError(f"{name}.max must be an integer for type {var_type!r}.")

        default = raw.get("default")
        if sensitive and default is not None:
            if not isinstance(default, str) or default != "":
                raise SchemaError(
                    f"{name}.default must be null or empty string when {name}.sensitive is true."
                )

        return VariableRule(
            name=name,
            required=required,
            var_type=var_type,
            description=description,
            default=default,
            sensitive=sensitive,
            pattern=pattern,
            choices=choices,
            min_value=min_value,
            max_value=max_value,
        )


@dataclass(frozen=True)
class Contract:
    """Top-level env contract."""

    version: int
    allow_unknown: bool
    variables: dict[str, VariableRule]

    @staticmethod
    def from_dict(raw: dict[str, Any]) -> "Contract":
        if not isinstance(raw, dict):
            raise SchemaError("Contract must be a JSON object.")

        version = raw.get("version", 1)
        if not isinstance(version, int):
            raise SchemaError("version must be an integer.")

        allow_unknown = _as_bool(raw.get("allow_unknown", False), field="allow_unknown")

        variables_raw = raw.get("variables")
        if not isinstance(variables_raw, dict):
            raise SchemaError("variables must be an object keyed by env variable name.")

        variables: dict[str, VariableRule] = {}
        for key, value in variables_raw.items():
            if not isinstance(key, str):
                raise SchemaError("All variable names must be strings.")
            variables[key] = VariableRule.from_dict(name=key, raw=value)

        if not variables:
            raise SchemaError("Contract must define at least one variable.")

        return Contract(version=version, allow_unknown=allow_unknown, variables=variables)


class SchemaError(ValueError):
    """Raised when contract loading fails."""


def load_contract(path: Path) -> Contract:
    """Load and validate a JSON contract file."""
    if not path.exists():
        raise SchemaError(f"Contract file not found: {path}")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SchemaError(f"Contract JSON parse failed: {exc}") from exc

    return Contract.from_dict(payload)


def _as_bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    raise SchemaError(f"{field} must be true or false.")
