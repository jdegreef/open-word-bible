"""web/'s stylesheets close every block they open. A missing brace is not a
syntax error to a browser: every rule after it silently becomes part of the
block left open (once, the whole second half of style.css applied only on
phones, inside an @media block)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def unclosed(css):
    """The line of each block opened and never closed, and of each stray }."""
    css = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), css, flags=re.S)
    css = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', css)
    stack, stray, line = [], [], 1
    for c in css:
        if c == "\n":
            line += 1
        elif c == "{":
            stack.append(line)
        elif c == "}":
            if stack:
                stack.pop()
            else:
                stray.append(line)
    return stack, stray


class BraceTest(unittest.TestCase):
    def test_finds_a_missing_brace(self):
        self.assertEqual(unclosed("@media (x) {\n  a { b: c; }\n\nd { e: f; }\n"), ([1], []))

    def test_stylesheets_balance(self):
        for path in sorted((ROOT / "web").glob("*.css")):
            with self.subTest(path=path.name):
                self.assertEqual(unclosed(path.read_text(encoding="utf-8")), ([], []))


if __name__ == "__main__":
    unittest.main()
