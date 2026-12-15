#!/usr/bin/env python3
"""Tests for Solana Long Tail Radar (stdlib unittest, no network in unit tests
except the optional live smoke test, which is skipped when offline).

Run:
    python3 -m unittest discover -s tests -v
    python3 -m unittest discover -s tests -v -k live   # includes live API smoke test
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import server  # noqa: E402


class TestHelpers(unittest.TestCase):
    def test_fmt_usd(self):
        self.assertEqual(server.fmt_usd(1_500_000_000), "$1.50B")
        self.assertEqual(server.fmt_usd(2_500_000), "$2.50M")
        self.assertEqual(server.fmt_usd(1500), "$1.5K")
        self.assertEqual(server.fmt_usd(0), "$0")
        self.assertEqual(server.fmt_usd(None), "$0")

    def test_pct(self):
        self.assertEqual(server.pct(2.5), "+2.50%")
        self.assertEqual(server.pct(-1.234), "-1.23%")

    def test_b58_validates_solana_addresses(self):
        self.assertTrue(server.is_solana_address(
            "DYw8jCTfwHNRJhhmFcbXvVDTqWMEVFBX6ZKUmG5CNSKK"))
        self.assertTrue(server.is_solana_address(
            "So11111111111111111111111111111111111111112"))
        self.assertFalse(server.is_solana_address("not an address"))
        self.assertFalse(server.is_solana_address(""))

    def test_age_label(self):
        self.assertEqual(server.age_label(None), "—")
        self.assertEqual(server.age_label("not-a-date"), "—")


class TestNormalizePool(unittest.TestCase):
    SAMPLE = {
        "id": "solana_abc",
        "type": "pool",
        "attributes": {
            "address": "abc",
            "name": "PONKE / SOL",
            "base_token_price_usd": "0.5",
            "pool_created_at": "2026-12-10T10:00:00Z",
            "fdv_usd": "1000000",
            "market_cap_usd": "900000",
            "reserve_in_usd": "250000",
            "price_change_percentage": {"m5": "1.0", "h1": "2.0", "h24": "-5.5"},
            "transactions": {"h24": {"buys": 100, "sells": 80}},
            "volume_usd": {"h24": "123456"},
        },
        "relationships": {
            "base_token": {"data": {"id": "solana_tok"}},
            "dex": {"data": {"id": "solana_raydium"}},
        },
    }
    INCLUDED = [
        {"type": "token", "id": "solana_tok",
         "attributes": {"symbol": "PONKE", "address": "tokaddr"}},
        {"type": "dex", "id": "solana_raydium",
         "attributes": {"name": "Raydium"}},
    ]

    def test_normalize(self):
        p = server.normalize_pool(self.SAMPLE, self.INCLUDED)
        self.assertEqual(p["base_symbol"], "PONKE")
        self.assertEqual(p["dex"], "Raydium")
        self.assertEqual(p["price_usd"], 0.5)
        self.assertEqual(p["price_change_24h"], -5.5)
        self.assertEqual(p["txns_24h"], 180)
        self.assertEqual(p["volume_24h_usd"], 123456)


class TestSurvivalStats(unittest.TestCase):
    def _pool(self, age_h, reserve):
        import datetime
        created = (datetime.datetime.now(datetime.timezone.utc)
                   - datetime.timedelta(hours=age_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"pool_created_at": created, "reserve_usd": reserve, "dex": "Raydium"}

    def test_buckets_and_thresholds(self):
        pools = [self._pool(0.5, 50_000), self._pool(0.5, 500),
                 self._pool(3, 20_000), self._pool(10, 100),
                 self._pool(30, 5_000)]
        stats = server.survival_stats(pools)
        self.assertEqual(stats["sampled_pools"], 5)
        self.assertEqual(stats["overall"]["alive_10k"], 40.0)  # 2 of 5
        self.assertEqual(stats["overall"]["alive_1k"], 60.0)   # 3 of 5
        self.assertEqual(stats["by_age"]["<1h"]["n"], 2)
        self.assertEqual(stats["by_age"]["24h+"]["n"], 1)
        self.assertEqual(stats["top_dexes"][0][0], "Raydium")


class TestRecapWithMockedData(unittest.TestCase):
    def test_recap_uses_only_fetched_numbers(self):
        fake_overview = {
            "generated_at": "2026-12-10T00:00:00Z",
            "sol": {"price_usd": 60.0, "change_24h_pct": 1.2},
            "global": {"total_market_cap_usd": 2_000_000_000_000,
                       "total_volume_24h_usd": 50_000_000_000},
            "trending_pools": [
                {"name": "AAA / SOL", "base_symbol": "AAA", "dex": "Raydium",
                 "price_change_24h": 12.5, "volume_24h_usd": 1_000_000,
                 "txns_24h": 500},
                {"name": "BBB / SOL", "base_symbol": "BBB", "dex": "Orca",
                 "price_change_24h": -8.0, "volume_24h_usd": 500_000,
                 "txns_24h": 200},
            ],
            "new_pools": [],
            "survival": {"sampled_pools": 60,
                         "overall": {"alive_10k": 25.0, "alive_1k": 40.0,
                                     "median_reserve_usd": 8000},
                         "method": "test"},
            "categories": [
                {"name": "AI", "market_cap_change_24h_pct": 3.0},
                {"name": "Meme", "market_cap_change_24h_pct": -2.0},
            ],
            "trending_coins": [],
            "rwa": {"category": {"id": "real-world-assets", "name": "Real World Assets"},
                    "coins": [{"name": "Tokenized Apple", "symbol": "AAPLx",
                               "change_24h_pct": 0.5, "price_usd": 100.0}]},
        }
        with mock.patch.object(server, "get_overview", return_value=fake_overview):
            recap = server.build_recap()
        self.assertIn("SOL is $60.00 (+1.20% 24h)", recap["text"])
        self.assertIn("AAA +12.50%", recap["text"])
        self.assertIn("BBB -8.00%", recap["text"])
        self.assertIn("25.0% still hold over $10k", recap["text"])
        self.assertIn("AI leads", recap["text"])
        self.assertTrue(all(len(post) <= 280 for post in recap["thread"]),
                        "every thread post must fit in 280 chars")
        self.assertIn("Not financial advice", recap["text"])


class LiveSmokeTest(unittest.TestCase):
    """Hits the real CoinGecko / GeckoTerminal APIs. Skipped unless -k live."""

    def test_live_overview_smoke(self):
        ov = server.get_overview()
        self.assertGreater(ov["sol"]["price_usd"], 0)
        self.assertGreater(len(ov["trending_pools"]), 0)
        self.assertGreater(len(ov["new_pools"]), 0)
        self.assertGreaterEqual(ov["survival"]["sampled_pools"], 1)


def load_tests(loader, standard_tests, pattern):
    # Only run the live smoke test when explicitly selected (-k live).
    suite = unittest.TestSuite()
    for test_class in (TestHelpers, TestNormalizePool, TestSurvivalStats,
                       TestRecapWithMockedData):
        suite.addTests(loader.loadTestsFromTestCase(test_class))
    if "-k" in sys.argv and "live" in sys.argv:
        suite.addTests(loader.loadTestsFromTestCase(LiveSmokeTest))
    return suite


if __name__ == "__main__":
    unittest.main()
