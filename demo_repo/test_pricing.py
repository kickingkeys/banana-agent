import unittest
from pricing import apply_discount, cart_total


class TestPricing(unittest.TestCase):
    def test_discount_10_pct(self):
        self.assertEqual(apply_discount(100.0, 10), 90.0)

    def test_discount_zero(self):
        self.assertEqual(apply_discount(49.5, 0), 49.5)

    def test_cart_multiplies_qty(self):
        self.assertEqual(cart_total([(10.0, 3), (5.0, 2)]), 40.0)

    def test_cart_with_discount(self):
        self.assertEqual(cart_total([(25.0, 4)], discount_pct=20), 80.0)


if __name__ == "__main__":
    unittest.main()
