import unittest
from strategy import signal, exit_reason, qty_for, ema, rsi, scale_factor

class T(unittest.TestCase):
    def test_uptrend_buy(self):
        closes = [1.0 + i * 0.0006 + (0.0012 if i % 2 else -0.0012) for i in range(80)]
        self.assertEqual(signal("EUR-USD.MASSIVE_FX", closes).side, "buy")
    def test_downtrend_sell(self):
        closes = [1.2 - i * 0.0006 + (0.0012 if i % 2 else -0.0012) for i in range(80)]
        self.assertEqual(signal("EUR-USD.MASSIVE_FX", closes).side, "sell")
    def test_flat_no_trade(self):
        closes = [1.1] * 80
        self.assertEqual(signal("EUR-USD.MASSIVE_FX", closes).side, "flat")
    def test_short_history(self):
        self.assertEqual(signal("X", [1.0] * 10).side, "flat")
    def test_stop_and_take(self):
        self.assertEqual(exit_reason(1.1, 1.09, "buy", 1), "stop_loss")
        self.assertEqual(exit_reason(1.1, 1.115, "buy", 1), "take_profit")
        self.assertEqual(exit_reason(1.1, 1.115, "sell", 1), "stop_loss")
        self.assertIsNone(exit_reason(1.1, 1.101, "buy", 1))
        self.assertEqual(exit_reason(1.1, 1.101, "buy", 100), "max_hold")
    def test_qty_slice(self):
        self.assertEqual(qty_for("EUR-USD.MASSIVE_FX", 1.0), "16000")
        self.assertEqual(qty_for("USD-JPY.MASSIVE_FX", 155.0), "16000")
        # EUR-GBP cross: qty from EURUSD price, not the GBP price
        self.assertEqual(qty_for("EUR-GBP.MASSIVE_FX", 0.836, 16000, 1.06), "15094")
    def test_scale_factor(self):
        self.assertEqual(scale_factor(100000, 0), 1.0)
        self.assertEqual(scale_factor(97000, 0), 0.5)
        self.assertEqual(scale_factor(100000, 3), 0.5)
        self.assertEqual(scale_factor(94000, 0), 0.0)
    def test_rsi_bounds(self):
        self.assertTrue(0 <= rsi([1 + i * 0.01 for i in range(30)]) <= 100)
    def test_ema(self):
        self.assertAlmostEqual(ema([1.0] * 10, 5), 1.0)

if __name__ == "__main__":
    unittest.main()
