from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

from envsentinel.cli import main
from envsentinel import __version__


class CliTests(unittest.TestCase):
    def test_version_flag(self) -> None:
        out = io.StringIO()
        with self.assertRaises(SystemExit) as raised:
            with redirect_stdout(out):
                main(["--version"])
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), f"envsentinel {__version__}")

    def test_init_check_and_example_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            schema_path = root / "envsentinel.json"
            example_path = root / ".env.example"

            env_path.write_text(
                "\n".join(
                    [
                        "APP_ENV=dev",
                        "PORT=8000",
                        "ADMIN_EMAIL=team@example.com",
                        "DEBUG=true",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            out = io.StringIO()
            err = io.StringIO()
            code = main(
                ["init", "--from-env", str(env_path), "--schema", str(schema_path)],
                stdout=out,
                stderr=err,
            )
            self.assertEqual(code, 0)
            self.assertIn("Wrote contract", out.getvalue())
            self.assertTrue(schema_path.exists())

            out = io.StringIO()
            err = io.StringIO()
            code = main(
                ["check", "--schema", str(schema_path), "--env", str(env_path)],
                stdout=out,
                stderr=err,
            )
            self.assertEqual(code, 0)
            self.assertIn("PASS", out.getvalue())
            self.assertIn("Summary:", out.getvalue())

            out = io.StringIO()
            err = io.StringIO()
            code = main(
                [
                    "example",
                    "--schema",
                    str(schema_path),
                    "--output",
                    str(example_path),
                ],
                stdout=out,
                stderr=err,
            )
            self.assertEqual(code, 0)
            self.assertTrue(example_path.exists())

    def test_init_redacts_sensitive_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            schema_path = root / "envsentinel.json"
            env_path.write_text("API_KEY=super-secret\n", encoding="utf-8")

            out = io.StringIO()
            err = io.StringIO()
            code = main(
                ["init", "--from-env", str(env_path), "--schema", str(schema_path)],
                stdout=out,
                stderr=err,
            )
            self.assertEqual(code, 0)

            payload = json.loads(schema_path.read_text(encoding="utf-8"))
            rule = payload["variables"]["API_KEY"]
            self.assertTrue(rule["sensitive"])
            self.assertEqual(rule["default"], "")

    def test_check_json_failure_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            schema_path = root / "envsentinel.json"
            env_path.write_text("APP_ENV=dev\n", encoding="utf-8")
            schema_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "allow_unknown": False,
                        "variables": {
                            "APP_ENV": {"required": True, "type": "string"},
                            "PORT": {"required": True, "type": "int"},
                        },
                    }
                ),
                encoding="utf-8",
            )

            out = io.StringIO()
            err = io.StringIO()
            code = main(
                [
                    "check",
                    "--schema",
                    str(schema_path),
                    "--env",
                    str(env_path),
                    "--json",
                ],
                stdout=out,
                stderr=err,
            )
            self.assertEqual(code, 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["files"][0]["passed"], False)
            self.assertEqual(payload["errors"], [])
            self.assertEqual(payload["summary"]["files_total"], 1)
            self.assertEqual(payload["summary"]["files_failed"], 1)

    def test_check_json_runtime_error_output(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        code = main(
            ["check", "--schema", "/tmp/does-not-exist-envsentinel.json", "--json"],
            stdout=out,
            stderr=err,
        )
        self.assertEqual(code, 2)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["files"], [])
        self.assertTrue(payload["errors"])
        self.assertEqual(payload["summary"]["files_total"], 0)
        self.assertEqual(err.getvalue(), "")

    def test_check_writes_junit_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            schema_path = root / "envsentinel.json"
            junit_path = root / "reports" / "envsentinel.junit.xml"
            env_path.write_text("APP_ENV=dev\n", encoding="utf-8")
            schema_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "allow_unknown": False,
                        "variables": {
                            "APP_ENV": {"required": True, "type": "string"},
                            "PORT": {"required": True, "type": "int"},
                        },
                    }
                ),
                encoding="utf-8",
            )

            out = io.StringIO()
            err = io.StringIO()
            code = main(
                [
                    "check",
                    "--schema",
                    str(schema_path),
                    "--env",
                    str(env_path),
                    "--junit",
                    str(junit_path),
                ],
                stdout=out,
                stderr=err,
            )
            self.assertEqual(code, 1)
            self.assertTrue(junit_path.exists())
            junit_text = junit_path.read_text(encoding="utf-8")
            self.assertIn("<testsuite", junit_text)
            self.assertIn("<failure", junit_text)

    def test_check_supports_env_glob_and_excludes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "envsentinel.json"
            keep_path = root / ".env.keep"
            skip_path = root / ".env.skip"
            keep_path.write_text("APP_ENV=dev\n", encoding="utf-8")
            skip_path.write_text("APP_ENV=qa\n", encoding="utf-8")
            schema_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "allow_unknown": False,
                        "variables": {
                            "APP_ENV": {
                                "required": True,
                                "type": "string",
                                "choices": ["dev", "prod"],
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )

            out = io.StringIO()
            err = io.StringIO()
            current = Path.cwd()
            try:
                os.chdir(root)
                code = main(
                    [
                        "check",
                        "--schema",
                        str(schema_path),
                        "--env-glob",
                        ".env.*",
                        "--exclude-env-glob",
                        ".env.skip",
                    ],
                    stdout=out,
                    stderr=err,
                )
            finally:
                os.chdir(current)

            self.assertEqual(code, 0)
            output = out.getvalue()
            self.assertIn("PASS .env.keep", output)
            self.assertNotIn(".env.skip", output)

    def test_check_env_glob_requires_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "envsentinel.json"
            schema_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "allow_unknown": False,
                        "variables": {"APP_ENV": {"required": True, "type": "string"}},
                    }
                ),
                encoding="utf-8",
            )

            out = io.StringIO()
            err = io.StringIO()
            current = Path.cwd()
            try:
                os.chdir(root)
                code = main(
                    [
                        "check",
                        "--schema",
                        str(schema_path),
                        "--env-glob",
                        ".env.*",
                    ],
                    stdout=out,
                    stderr=err,
                )
            finally:
                os.chdir(current)

            self.assertEqual(code, 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("No files matched --env-glob pattern", err.getvalue())

    def test_check_supports_env_dir_recursive_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            services = root / "services"
            api_dir = services / "api"
            web_dir = services / "web"
            api_dir.mkdir(parents=True)
            web_dir.mkdir(parents=True)

            schema_path = root / "envsentinel.json"
            schema_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "allow_unknown": False,
                        "variables": {"APP_ENV": {"required": True, "type": "string"}},
                    }
                ),
                encoding="utf-8",
            )

            (api_dir / ".env.dev").write_text("APP_ENV=dev\n", encoding="utf-8")
            (web_dir / ".env").write_text("APP_ENV=prod\n", encoding="utf-8")
            (web_dir / ".env.example").write_text("APP_ENV=\n", encoding="utf-8")

            out = io.StringIO()
            err = io.StringIO()
            current = Path.cwd()
            try:
                os.chdir(root)
                code = main(
                    [
                        "check",
                        "--schema",
                        str(schema_path),
                        "--env-dir",
                        "services",
                    ],
                    stdout=out,
                    stderr=err,
                )
            finally:
                os.chdir(current)

            self.assertEqual(code, 0)
            output = out.getvalue()
            self.assertIn("PASS services/api/.env.dev", output)
            self.assertIn("PASS services/web/.env", output)
            self.assertNotIn(".env.example", output)

    def test_check_env_dir_requires_existing_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "envsentinel.json"
            schema_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "allow_unknown": False,
                        "variables": {"APP_ENV": {"required": True, "type": "string"}},
                    }
                ),
                encoding="utf-8",
            )

            out = io.StringIO()
            err = io.StringIO()
            current = Path.cwd()
            try:
                os.chdir(root)
                code = main(
                    [
                        "check",
                        "--schema",
                        str(schema_path),
                        "--env-dir",
                        "missing-dir",
                    ],
                    stdout=out,
                    stderr=err,
                )
            finally:
                os.chdir(current)

            self.assertEqual(code, 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("Directory not found for --env-dir", err.getvalue())


if __name__ == "__main__":
    unittest.main()
