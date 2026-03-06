"""Robust .env file parsing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class EnvParseError(ValueError):
    """Raised when a .env file contains invalid syntax."""

    source: str
    line_no: int
    message: str

    def __str__(self) -> str:
        return f"{self.source}:{self.line_no}: {self.message}"


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a .env file into a key/value mapping."""
    text = path.read_text(encoding="utf-8")
    return parse_env_text(text, source=str(path))


def parse_env_text(text: str, source: str = "<memory>") -> dict[str, str]:
    """Parse dotenv text into a key/value mapping."""
    values: dict[str, str] = {}
    first_seen_line: dict[str, int] = {}
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            raise EnvParseError(source=source, line_no=line_no, message="Expected KEY=VALUE format.")

        key_part, value_part = line.split("=", 1)
        key = key_part.strip()
        if not ENV_KEY_RE.match(key):
            raise EnvParseError(source=source, line_no=line_no, message=f"Invalid key: {key!r}")
        if key in first_seen_line:
            first_line = first_seen_line[key]
            raise EnvParseError(
                source=source,
                line_no=line_no,
                message=f"Duplicate key {key!r}; first defined on line {first_line}.",
            )

        try:
            value = _parse_value(value_part.strip())
        except ValueError as exc:
            raise EnvParseError(source=source, line_no=line_no, message=str(exc)) from exc
        values[key] = value
        first_seen_line[key] = line_no

    return values


def _parse_value(raw: str) -> str:
    if raw == "":
        return ""
    if raw[0] == "'":
        return _parse_single_quoted(raw)
    if raw[0] == '"':
        return _parse_double_quoted(raw)
    return _parse_unquoted(raw)


def _ensure_trailing_is_comment_or_space(rest: str) -> None:
    stripped = rest.strip()
    if stripped and not stripped.startswith("#"):
        raise ValueError("Unexpected characters after quoted value.")


def _parse_single_quoted(raw: str) -> str:
    end = raw.find("'", 1)
    if end == -1:
        raise ValueError("Unterminated single-quoted value.")
    value = raw[1:end]
    _ensure_trailing_is_comment_or_space(raw[end + 1 :])
    return value


def _parse_double_quoted(raw: str) -> str:
    chars: list[str] = []
    i = 1
    while i < len(raw):
        ch = raw[i]
        if ch == '"':
            _ensure_trailing_is_comment_or_space(raw[i + 1 :])
            return "".join(chars)
        if ch == "\\":
            i += 1
            if i >= len(raw):
                raise ValueError("Invalid trailing escape in double-quoted value.")
            escaped = raw[i]
            chars.append(_decode_escape(escaped))
            i += 1
            continue
        chars.append(ch)
        i += 1
    raise ValueError("Unterminated double-quoted value.")


def _decode_escape(ch: str) -> str:
    mapping = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "\\": "\\",
        '"': '"',
        "$": "$",
    }
    return mapping.get(ch, ch)


def _parse_unquoted(raw: str) -> str:
    comment_index = -1
    for idx, ch in enumerate(raw):
        if ch == "#" and (idx == 0 or raw[idx - 1].isspace()):
            comment_index = idx
            break
    value_part = raw if comment_index == -1 else raw[:comment_index]
    return value_part.rstrip()
