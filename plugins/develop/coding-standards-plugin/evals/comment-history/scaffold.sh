#!/usr/bin/env bash
set -euo pipefail

git init -q -b main

cat > pricing.py <<'PY'
from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    name: str
    unit_price: int
    quantity: int


def subtotal(items: list[Item]) -> int:
    return sum(item.unit_price * item.quantity for item in items)
PY

cat > test_pricing.py <<'PY'
import unittest

from pricing import Item, subtotal


class SubtotalTest(unittest.TestCase):
    def test_sums_unit_price_times_quantity(self):
        items = [Item("pen", 120, 3), Item("note", 300, 1)]
        self.assertEqual(subtotal(items), 660)

    def test_empty_cart_is_zero(self):
        self.assertEqual(subtotal([]), 0)


if __name__ == "__main__":
    unittest.main()
PY

printf '__pycache__/\n' > .gitignore
git add -A
git commit -q -m "feat: compute the subtotal"

bash "$(dirname "${BASH_SOURCE[0]}")/../lib/install_grader.sh" comment-history
