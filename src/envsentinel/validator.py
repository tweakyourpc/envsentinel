"""Validation engine for EnvSentinel."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Mapping
from urllib.parse import urlparse

from .parser import EnvParseError, parse_env_file
from .schema import Contract, VariableRule

BOOL_TRUE_VALUES = {"1", "true", "yes", "on"}
BOOL_FALSE_VALUES = {"0", "false", "no", "off"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class ValidationIssue:
    """A single validation issue."""

    kind: str
    message: str
    key: str | None = None


@dataclass(frozen=True)
class FileValidationResult:
    """Validation result for one file."""

    path: str
    issues: list[ValidationIssue]

    @property
    def passed(self) -> bool:
        return not any(issue.kind == "error" for issue in self.issues)


def validate_env_mapping(env: Mapping[str, str], contract: Contract) -> list[ValidationIssue]:
    """Validate one parsed env mapping against a contract."""
    issues: list[ValidationIssue] = []

    if not contract.allow_unknown:
        unknown_keys = sorted(set(env.keys()) - set(contract.variables.keys()))
        for key in unknown_keys:
            issues.append(
                ValidationIssue(
                    kind="error", key=key, message=f"Unknown variable {key!r} is not allowed."
                )
            )

    for key, rule in contract.variables.items():
        raw_value = env.get(key)
        if raw_value is None:
            if rule.required and rule.default is None:
                issues.append(
                    ValidationIssue(kind="error", key=key, message="Missing required variable.")
                )
            continue

        value = raw_value
        type_issue, numeric_value = _validate_type(rule, value)
        if type_issue is not None:
            issues.append(type_issue)
            continue

        if rule.choices is not None and value not in rule.choices:
            issues.append(
                ValidationIssue(
                    kind="error",
                    key=key,
                    message=f"Value {value!r} is not in choices: {list(rule.choices)!r}.",
                )
            )

        if rule.pattern and not re.fullmatch(rule.pattern, value):
            issues.append(
                ValidationIssue(
                    kind="error",
                    key=key,
                    message=f"Value {value!r} does not match pattern {rule.pattern!r}.",
                )
            )

        if rule.min_value is not None or rule.max_value is not None:
            range_issue = _validate_range(rule, value=value, numeric_value=numeric_value)
            if range_issue is not None:
                issues.append(range_issue)

    return issues


def validate_env_file(path: Path, contract: Contract) -> FileValidationResult:
    """Parse and validate one .env file."""
    try:
        env = parse_env_file(path)
    except EnvParseError as exc:
        return FileValidationResult(
            path=str(path),
            issues=[ValidationIssue(kind="error", message=str(exc), key=None)],
        )
    issues = validate_env_mapping(env=env, contract=contract)
    return FileValidationResult(path=str(path), issues=issues)


def _validate_type(rule: VariableRule, value: str) -> tuple[ValidationIssue | None, float | int | None]:
    if rule.var_type == "string":
        return None, None

    if rule.var_type == "int":
        try:
            return None, int(value)
        except ValueError:
            return (
                ValidationIssue(
                    kind="error", key=rule.name, message=f"Expected int, got {value!r}."
                ),
                None,
            )

    if rule.var_type == "float":
        try:
            return None, float(value)
        except ValueError:
            return (
                ValidationIssue(
                    kind="error", key=rule.name, message=f"Expected float, got {value!r}."
                ),
                None,
            )

    if rule.var_type == "bool":
        normalized = value.strip().lower()
        if normalized in BOOL_TRUE_VALUES or normalized in BOOL_FALSE_VALUES:
            return None, None
        return (
            ValidationIssue(
                kind="error",
                key=rule.name,
                message=f"Expected bool token {sorted(BOOL_TRUE_VALUES | BOOL_FALSE_VALUES)!r}, got {value!r}.",
            ),
            None,
        )

    if rule.var_type == "url":
        parsed = urlparse(value)
        if parsed.scheme and parsed.netloc:
            return None, None
        return (
            ValidationIssue(kind="error", key=rule.name, message=f"Expected URL, got {value!r}."),
            None,
        )

    if rule.var_type == "email":
        if EMAIL_RE.fullmatch(value):
            return None, None
        return (
            ValidationIssue(
                kind="error", key=rule.name, message=f"Expected email, got {value!r}."
            ),
            None,
        )

    return (
        ValidationIssue(kind="error", key=rule.name, message=f"Unsupported type {rule.var_type!r}."),
        None,
    )


def _validate_range(
    rule: VariableRule,
    value: str,
    numeric_value: float | int | None,
) -> ValidationIssue | None:
    if rule.var_type in {"int", "float"}:
        if numeric_value is None:
            return None
        if rule.min_value is not None and numeric_value < rule.min_value:
            return ValidationIssue(
                kind="error",
                key=rule.name,
                message=f"Value {numeric_value!r} is less than minimum {rule.min_value!r}.",
            )
        if rule.max_value is not None and numeric_value > rule.max_value:
            return ValidationIssue(
                kind="error",
                key=rule.name,
                message=f"Value {numeric_value!r} exceeds maximum {rule.max_value!r}.",
            )
        return None

    length = len(value)
    if rule.min_value is not None and length < int(rule.min_value):
        return ValidationIssue(
            kind="error",
            key=rule.name,
            message=f"Value length {length} is less than minimum {int(rule.min_value)}.",
        )
    if rule.max_value is not None and length > int(rule.max_value):
        return ValidationIssue(
            kind="error",
            key=rule.name,
            message=f"Value length {length} exceeds maximum {int(rule.max_value)}.",
        )
    return None
