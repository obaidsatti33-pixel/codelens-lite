"""Behaviour tests: they must pass before AND after refactoring."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shop.inventory import Inventory  # noqa: E402
from shop.orders import print_invoice, print_receipt, process_order  # noqa: E402


def make_inventory():
    inv = Inventory()
    inv.add_item("pen", 50, 2.0)
    inv.add_item("book", 10, 40.0)
    inv.add_item("lamp", 3, 120.0)
    return inv


class ShopTests(unittest.TestCase):
    def test_inventory_basics(self):
        inv = make_inventory()
        self.assertEqual(inv.total_value(), 50 * 2 + 10 * 40 + 3 * 120)
        self.assertEqual(inv.low_items(), ["lamp"])

    def test_gold_order(self):
        inv = make_inventory()
        result = process_order([{"name": "book", "qty": 2}], inv, "gold", None)
        self.assertEqual(result["total"], 64.0)
        self.assertEqual(inv.get_qty("book"), 8)

    def test_problems_are_reported(self):
        inv = make_inventory()
        order = [{"name": "ghost", "qty": 1}, {"name": "lamp", "qty": 9}]
        result = process_order(order, inv, "none", None)
        self.assertEqual(len(result["problems"]), 2)
        self.assertEqual(result["total"], 0)

    def test_coupon_and_big_order_discount(self):
        inv = make_inventory()
        order = [{"name": "book", "qty": 10}, {"name": "lamp", "qty": 2}]
        result = process_order(order, inv, "silver", "SAVE10")
        self.assertEqual(result["total"], 539.32)

    def test_printing(self):
        inv = make_inventory()
        result = process_order([{"name": "pen", "qty": 4}], inv, "none", None)
        self.assertIn("TOTAL 8.00", print_invoice(result))
        self.assertIn("PAID 8.00", print_receipt(result))


if __name__ == "__main__":
    unittest.main()
