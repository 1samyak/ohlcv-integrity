import unittest
from ohlcv_integrity import audit

class AuditTests(unittest.TestCase):
    def test_clean(self):
        result = audit({'bars': [{'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}, {'timestamp': '2026-01-02T09:01:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}], 'interval_seconds': 60})
        self.assertEqual(result["issues"], [])
    def test_high(self):
        result = audit({'bars': [{'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 9, 'low': 9, 'close': 11, 'volume': 100}]})
        self.assertEqual(result["issues"][0]["type"], 'ohlc_order')
    def test_negative_volume(self):
        result = audit({'bars': [{'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': -1}]})
        self.assertEqual(result["issues"][0]["type"], 'negative_volume')
    def test_gap(self):
        result = audit({'bars': [{'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}, {'timestamp': '2026-01-02T09:02:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}], 'interval_seconds': 60})
        self.assertEqual(result["issues"][0]["seconds"], 120.0)
    def test_duplicate(self):
        result = audit({'bars': [{'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}, {'timestamp': '2026-01-02T10:00:00+01:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}]})
        self.assertEqual(result["issues"][0]["type"], 'duplicate_timestamp')
    def test_unsorted(self):
        result = audit({'bars': [{'timestamp': '2026-01-02T09:01:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}, {'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}]})
        self.assertEqual(result["issues"][0]["type"], 'unsorted')
    def test_naive(self):
        with self.assertRaises((ValueError, KeyError, TypeError)):
            audit({'bars': [{'timestamp': '2026-01-02T09:00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 100}]})
    def test_nan(self):
        with self.assertRaises((ValueError, KeyError, TypeError)):
            audit({'bars': [{'timestamp': '2026-01-02T09:00:00+00:00', 'open': 10, 'high': 12, 'low': 9, 'close': 11, 'volume': 'NaN'}]})

if __name__ == "__main__":
    unittest.main()
