from __future__ import annotations

import unittest

from envsentinel.parser import parse_env_text
from envsentinel.renderer import render_env_example
from envsentinel.schema import Contract


class RendererTests(unittest.TestCase):
    def test_rendered_example_escapes_and_round_trips(self) -> None:
        contract = Contract.from_dict(
            {
                "version": 1,
                "allow_unknown": False,
                "variables": {
                    "APP_NAME": {"required": True, "type": "string", "default": "envsentinel"},
                    "GREETING": {"required": False, "type": "string", "default": "hello world"},
                    "HASHY": {"required": False, "type": "string", "default": "alpha # beta"},
                    "MULTILINE": {"required": False, "type": "string", "default": "line1\nline2"},
                    "API_TOKEN": {
                        "required": True,
                        "type": "string",
                        "sensitive": True,
                        "default": "",
                    },
                },
            }
        )

        rendered = render_env_example(contract)
        self.assertIn('GREETING="hello world"', rendered)
        self.assertIn('HASHY="alpha # beta"', rendered)
        self.assertIn('MULTILINE="line1\\nline2"', rendered)
        self.assertIn('API_TOKEN="<set-me>"', rendered)

        parsed = parse_env_text(rendered, source="generated.env.example")
        self.assertEqual(parsed["APP_NAME"], "envsentinel")
        self.assertEqual(parsed["GREETING"], "hello world")
        self.assertEqual(parsed["HASHY"], "alpha # beta")
        self.assertEqual(parsed["MULTILINE"], "line1\nline2")
        self.assertEqual(parsed["API_TOKEN"], "<set-me>")


if __name__ == "__main__":
    unittest.main()
