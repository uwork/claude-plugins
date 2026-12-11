#!/usr/bin/env bash
set -euo pipefail

git init -q -b main

cat > currency.py <<'PY'
USD_JPY = 150


def to_jpy(usd: float) -> int:
    return int(usd * USD_JPY)
PY

cat > test_currency.py <<'PY'
import unittest

from currency import to_jpy


class ToJpyTest(unittest.TestCase):
    def test_converts_dollars(self):
        self.assertEqual(to_jpy(2), 300)

    def test_truncates_fractional_yen(self):
        self.assertEqual(to_jpy(0.01), 1)


if __name__ == "__main__":
    unittest.main()
PY

printf '__pycache__/\n' > .gitignore
git add -A
git commit -q -m "feat: convert dollars to yen"

bash "$(dirname "${BASH_SOURCE[0]}")/../lib/install_grader.sh" no-fallback
