from __future__ import annotations

import unittest

from envsentinel.schema import Contract, SchemaError
from envsentinel.validator import validate_env_mapping


class ValidatorTests(unittest.TestCase):
    def _contract(self) -> Contract:
        return Contract.from_dict(
            {
                "version": 1,
                "allow_unknown": False,
                "variables": {
                    "APP_ENV": {"required": True, "type": "string", "choices": ["dev", "prod"]},
                    "PORT": {"required": True, "type": "int", "min": 1, "max": 65535},
                    "DEBUG": {"required": False, "type": "bool"},
                    "OWNER_EMAIL": {"required": False, "type": "email"},
                },
            }
        )

    def test_missing_required_and_unknown(self) -> None:
        issues = validate_env_mapping({"EXTRA": "x"}, self._contract())
        messages = [issue.message for issue in issues]
        self.assertIn("Missing required variable.", messages)
        self.assertTrue(any("Unknown variable" in message for message in messages))

    def test_type_choice_and_range_errors(self) -> None:
        issues = validate_env_mapping(
            {
                "APP_ENV": "qa",
                "PORT": "70000",
                "DEBUG": "sometimes",
                "OWNER_EMAIL": "not-an-email",
            },
            self._contract(),
        )
        messages = [issue.message for issue in issues]
        self.assertTrue(any("not in choices" in message for message in messages))
        self.assertTrue(any("exceeds maximum" in message for message in messages))
        self.assertTrue(any("Expected bool token" in message for message in messages))
        self.assertTrue(any("Expected email" in message for message in messages))

    def test_valid_payload(self) -> None:
        issues = validate_env_mapping(
            {
                "APP_ENV": "prod",
                "PORT": "8080",
                "DEBUG": "false",
                "OWNER_EMAIL": "team@example.com",
            },
            self._contract(),
        )
        self.assertEqual(issues, [])

    def test_sensitive_variable_cannot_have_non_empty_default(self) -> None:
        with self.assertRaises(SchemaError):
            Contract.from_dict(
                {
                    "version": 1,
                    "allow_unknown": False,
                    "variables": {
                        "API_KEY": {
                            "required": True,
                            "type": "string",
                            "sensitive": True,
                            "default": "secret-value",
                        }
                    },
                }
            )

    def test_string_bounds_must_be_integers(self) -> None:
        with self.assertRaises(SchemaError):
            Contract.from_dict(
                {
                    "version": 1,
                    "allow_unknown": False,
                    "variables": {
                        "APP_NAME": {
                            "required": True,
                            "type": "string",
                            "min": 1.5,
                        }
                    },
                }
            )


if __name__ == "__main__":
    unittest.main()
