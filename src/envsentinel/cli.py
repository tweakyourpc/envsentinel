"""EnvSentinel CLI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlparse

from . import __version__
from .parser import EnvParseError, parse_env_file
from .renderer import render_env_example
from .schema import SchemaError, load_contract
from .validator import FileValidationResult, ValidationIssue, validate_env_file

BOOL_TRUE_VALUES = {"1", "true", "yes", "on"}
BOOL_FALSE_VALUES = {"0", "false", "no", "off"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="envsentinel",
        description="Contract-driven .env validation for local dev and CI pipelines.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_cmd = subparsers.add_parser(
        "init", help="Generate a starter contract from an existing .env file."
    )
    init_cmd.add_argument("--from-env", dest="from_env", default=".env", help="Input .env file.")
    init_cmd.add_argument(
        "--schema", default="envsentinel.json", help="Output contract path (JSON)."
    )
    init_cmd.add_argument(
        "--allow-unknown",
        action="store_true",
        help="Allow environment variables outside the contract.",
    )
    init_cmd.add_argument("--force", action="store_true", help="Overwrite schema when it exists.")

    check_cmd = subparsers.add_parser("check", help="Validate .env files against a contract.")
    check_cmd.add_argument("--schema", default="envsentinel.json", help="Contract path (JSON).")
    check_cmd.add_argument(
        "--env",
        action="append",
        default=[],
        help="Path to .env file. Repeat for multiple files. Defaults to .env.",
    )
    check_cmd.add_argument(
        "--env-glob",
        action="append",
        default=[],
        help="Glob pattern for .env files. Repeat for multiple patterns.",
    )
    check_cmd.add_argument(
        "--env-dir",
        action="append",
        default=[],
        help="Directory to recursively discover .env files. Repeat for multiple directories.",
    )
    check_cmd.add_argument(
        "--exclude-env-glob",
        action="append",
        default=[],
        help="Exclude files matched by this glob pattern. Repeat as needed.",
    )
    check_cmd.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    check_cmd.add_argument("--junit", help="Write JUnit XML report to this path.")
    check_cmd.add_argument("--quiet", action="store_true", help="Suppress PASS lines.")

    example_cmd = subparsers.add_parser(
        "example", help="Generate .env.example from an existing contract."
    )
    example_cmd.add_argument("--schema", default="envsentinel.json", help="Contract path (JSON).")
    example_cmd.add_argument("--output", default=".env.example", help="Output .env.example path.")
    example_cmd.add_argument("--force", action="store_true", help="Overwrite output file.")

    return parser


def main(argv: list[str] | None = None, stdout: Any = None, stderr: Any = None) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            return _run_init(args, stdout=out, stderr=err)
        if args.command == "check":
            return _run_check(args, stdout=out, stderr=err)
        if args.command == "example":
            return _run_example(args, stdout=out, stderr=err)
        print(f"Unknown command: {args.command}", file=err)
        return 2
    except (SchemaError, EnvParseError, OSError, ValueError) as exc:
        if args.command == "check" and getattr(args, "junit", None):
            failure_result = FileValidationResult(
                path="<runtime>",
                issues=[ValidationIssue(kind="error", key=None, message=str(exc))],
            )
            _write_junit_report([failure_result], Path(args.junit))

        if args.command == "check" and getattr(args, "json", False):
            print(json.dumps(_error_payload(str(exc)), indent=2), file=out)
        else:
            print(f"Error: {exc}", file=err)
        return 2


def _run_init(args: argparse.Namespace, stdout: Any, stderr: Any) -> int:
    source_path = Path(args.from_env)
    schema_path = Path(args.schema)
    if schema_path.exists() and not args.force:
        print(
            f"Error: {schema_path} already exists. Use --force to overwrite.",
            file=stderr,
        )
        return 2

    env = parse_env_file(source_path)
    payload: dict[str, Any] = {
        "version": 1,
        "allow_unknown": bool(args.allow_unknown),
        "variables": {},
    }
    for key, value in sorted(env.items()):
        sensitive = _is_sensitive_key(key)
        payload["variables"][key] = {
            "required": True,
            "type": _guess_type(value),
            "description": "",
            "default": "" if sensitive else value,
            "sensitive": sensitive,
        }

    schema_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote contract: {schema_path}", file=stdout)
    return 0


def _run_check(args: argparse.Namespace, stdout: Any, stderr: Any) -> int:
    contract = load_contract(Path(args.schema))
    env_files = _resolve_env_files(args)
    if not env_files:
        raise ValueError("No env files selected after applying include/exclude filters.")

    results: list[FileValidationResult] = []
    for env_file in env_files:
        if not env_file.exists():
            results.append(
                FileValidationResult(
                    path=str(env_file),
                    issues=[
                        ValidationIssue(
                            kind="error",
                            key=None,
                            message=f"File not found: {env_file}",
                        )
                    ],
                )
            )
            continue
        results.append(validate_env_file(path=env_file, contract=contract))

    summary = _summarize_results(results)
    if args.json:
        print(json.dumps(_results_payload(results), indent=2), file=stdout)
    else:
        _print_human_results(results, quiet=args.quiet, stdout=stdout)
        _print_human_summary(summary, stdout=stdout)

    if args.junit:
        _write_junit_report(results, Path(args.junit))

    ok = all(result.passed for result in results)
    return 0 if ok else 1


def _run_example(args: argparse.Namespace, stdout: Any, stderr: Any) -> int:
    contract = load_contract(Path(args.schema))
    output_path = Path(args.output)
    if output_path.exists() and not args.force:
        print(
            f"Error: {output_path} already exists. Use --force to overwrite.",
            file=stderr,
        )
        return 2

    output_path.write_text(render_env_example(contract), encoding="utf-8")
    print(f"Wrote example: {output_path}", file=stdout)
    return 0


def _results_payload(results: list[FileValidationResult]) -> dict[str, Any]:
    summary = _summarize_results(results)
    return {
        "ok": summary["files_failed"] == 0,
        "errors": [],
        "summary": summary,
        "files": [
            {
                "path": result.path,
                "passed": result.passed,
                "issues": [
                    {"kind": issue.kind, "key": issue.key, "message": issue.message}
                    for issue in result.issues
                ],
            }
            for result in results
        ],
    }


def _error_payload(message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "errors": [{"kind": "error", "message": message}],
        "summary": _empty_summary(),
        "files": [],
    }


def _resolve_env_files(args: argparse.Namespace) -> list[Path]:
    env_files: list[Path] = []
    if args.env:
        env_files.extend(Path(item) for item in args.env)

    if args.env_glob:
        for pattern in args.env_glob:
            matches = _glob_files(pattern)
            if not matches:
                raise ValueError(f"No files matched --env-glob pattern {pattern!r}.")
            env_files.extend(matches)

    if args.env_dir:
        for directory in args.env_dir:
            matches = _discover_env_files(directory)
            if not matches:
                raise ValueError(f"No env files found under --env-dir {directory!r}.")
            env_files.extend(matches)

    if not args.env and not args.env_glob and not args.env_dir:
        env_files.append(Path(".env"))

    excluded_paths: set[str] = set()
    for pattern in args.exclude_env_glob:
        excluded_paths.update(_path_key(path) for path in _glob_files(pattern))

    deduped: list[Path] = []
    seen_paths: set[str] = set()
    for env_file in env_files:
        key = _path_key(env_file)
        if key in excluded_paths or key in seen_paths:
            continue
        seen_paths.add(key)
        deduped.append(env_file)
    return deduped


def _glob_files(pattern: str) -> list[Path]:
    try:
        matches = [path for path in Path(".").glob(pattern) if path.is_file()]
    except (NotImplementedError, ValueError) as exc:
        raise ValueError(f"Invalid glob pattern {pattern!r}: {exc}") from exc
    return sorted(matches, key=lambda item: str(item))


def _discover_env_files(directory: str) -> list[Path]:
    root = Path(directory)
    if not root.exists():
        raise ValueError(f"Directory not found for --env-dir {directory!r}.")
    if not root.is_dir():
        raise ValueError(f"Path is not a directory for --env-dir {directory!r}.")

    matches: list[Path] = []
    for path in root.rglob(".env*"):
        if not path.is_file():
            continue
        if not _is_discoverable_env_name(path.name):
            continue
        matches.append(path)
    return sorted(matches, key=lambda item: str(item))


def _is_discoverable_env_name(name: str) -> bool:
    if name == ".env":
        return True
    if name.startswith(".env."):
        return not (name.endswith(".example") or name.endswith(".sample"))
    return False


def _path_key(path: Path) -> str:
    return str(path.resolve())


def _empty_summary() -> dict[str, int]:
    return {
        "files_total": 0,
        "files_passed": 0,
        "files_failed": 0,
        "issues_total": 0,
        "errors_total": 0,
    }


def _summarize_results(results: list[FileValidationResult]) -> dict[str, int]:
    files_total = len(results)
    files_failed = sum(1 for result in results if not result.passed)
    files_passed = files_total - files_failed
    issues_total = sum(len(result.issues) for result in results)
    errors_total = sum(
        1
        for result in results
        for issue in result.issues
        if issue.kind == "error"
    )
    return {
        "files_total": files_total,
        "files_passed": files_passed,
        "files_failed": files_failed,
        "issues_total": issues_total,
        "errors_total": errors_total,
    }


def _write_junit_report(results: list[FileValidationResult], path: Path) -> None:
    total = len(results)
    failures = sum(1 for result in results if not result.passed)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<testsuite name="envsentinel.check" tests="{total}" '
            f'failures="{failures}" errors="0">'
        ),
    ]
    for result in results:
        case_name = _xml_attr(result.path)
        lines.append(f'  <testcase classname="envsentinel.check" name="{case_name}">')
        if not result.passed:
            details = []
            for issue in result.issues:
                key_prefix = f"[{issue.key}] " if issue.key else ""
                details.append(f"{issue.kind.upper()}: {key_prefix}{issue.message}")
            message = _xml_attr(f"{len(result.issues)} issue(s)")
            body = _xml_text("\n".join(details))
            lines.append(f'    <failure message="{message}">{body}</failure>')
        lines.append("  </testcase>")
    lines.append("</testsuite>")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _xml_attr(text: str) -> str:
    return _escape_xml(text, for_attr=True)


def _xml_text(text: str) -> str:
    return _escape_xml(text)


def _escape_xml(text: str, for_attr: bool = False) -> str:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if for_attr:
        escaped = escaped.replace('"', "&quot;").replace("'", "&apos;")
    return escaped


def _print_human_results(results: list[FileValidationResult], quiet: bool, stdout: Any) -> None:
    for result in results:
        if result.passed:
            if not quiet:
                print(f"PASS {result.path}", file=stdout)
            continue
        print(f"FAIL {result.path}", file=stdout)
        for issue in result.issues:
            key_prefix = f"[{issue.key}] " if issue.key else ""
            print(f"  - {issue.kind.upper()}: {key_prefix}{issue.message}", file=stdout)


def _print_human_summary(summary: dict[str, int], stdout: Any) -> None:
    print(
        (
            f"Summary: {summary['files_total']} file(s), "
            f"{summary['files_passed']} passed, "
            f"{summary['files_failed']} failed, "
            f"{summary['issues_total']} issue(s)."
        ),
        file=stdout,
    )


def _guess_type(value: str) -> str:
    lowered = value.lower()
    if lowered in BOOL_TRUE_VALUES or lowered in BOOL_FALSE_VALUES:
        return "bool"
    if _looks_like_int(value):
        return "int"
    if _looks_like_float(value):
        return "float"
    if _looks_like_url(value):
        return "url"
    if EMAIL_RE.fullmatch(value):
        return "email"
    return "string"


def _looks_like_int(value: str) -> bool:
    try:
        int(value)
        return True
    except ValueError:
        return False


def _looks_like_float(value: str) -> bool:
    if _looks_like_int(value):
        return False
    try:
        float(value)
        return True
    except ValueError:
        return False


def _looks_like_url(value: str) -> bool:
    parsed = urlparse(value)
    return bool(parsed.scheme and parsed.netloc)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    tokens = ("secret", "token", "password", "key", "private", "credential")
    return any(token in lowered for token in tokens)


def run() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    run()
