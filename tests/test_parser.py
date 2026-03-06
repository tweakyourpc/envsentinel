from __future__ import annotations

import unittest

from envsentinel.parser import EnvParseError, parse_env_text


class ParseEnvTextTests(unittest.TestCase):
    def test_parses_basic_lines(self) -> None:
        parsed = parse_env_text(
            """
            # comment
            APP_NAME=envsentinel
            PORT=8080
            """
        )
        self.assertEqual(parsed["APP_NAME"], "envsentinel")
        self.assertEqual(parsed["PORT"], "8080")

    def test_parses_quotes_comments_and_export(self) -> None:
        parsed = parse_env_text(
            """
            export PLAIN=value
            QUOTED_SINGLE='some value'
            QUOTED_DOUBLE="line\\nvalue"
            INLINE=trim-me   # trailing comment
            HASH_INSIDE=abc#123
            EMPTY_WITH_COMMENT=# only comment
            """
        )
        self.assertEqual(parsed["PLAIN"], "value")
        self.assertEqual(parsed["QUOTED_SINGLE"], "some value")
        self.assertEqual(parsed["QUOTED_DOUBLE"], "line\nvalue")
        self.assertEqual(parsed["INLINE"], "trim-me")
        self.assertEqual(parsed["HASH_INSIDE"], "abc#123")
        self.assertEqual(parsed["EMPTY_WITH_COMMENT"], "")

    def test_raises_when_line_is_invalid(self) -> None:
        with self.assertRaises(EnvParseError):
            parse_env_text("NOT_VALID", source="bad.env")

    def test_raises_on_duplicate_keys(self) -> None:
        with self.assertRaises(EnvParseError) as raised:
            parse_env_text("API_URL=https://a\nAPI_URL=https://b\n", source="dup.env")
        self.assertIn("Duplicate key", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
