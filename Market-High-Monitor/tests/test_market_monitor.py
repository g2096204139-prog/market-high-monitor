from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from scripts import market_monitor


class FailingProvider:
    name = "failing_provider"

    def fetch(self, market, existing_rows):  # noqa: ANN001 - test double.
        raise market_monitor.ProviderError("planned failure")


class FakeProvider:
    name = "fake_provider"

    def __init__(self, rows):
        self.rows = rows

    def fetch(self, market, existing_rows):  # noqa: ANN001 - test double.
        return market_monitor.ProviderResult(
            provider=self.name,
            source_url="https://example.test/fake",
            source_symbol="FAKE",
            rows=self.rows,
            raw_payload="{}",
            raw_suffix=".json",
        )


def row(day: str, high: str, close: str, source: str = "fixture") -> market_monitor.MarketHistoryRow:
    return market_monitor.MarketHistoryRow(
        day=market_monitor.date.fromisoformat(day),
        open=None,
        high=Decimal(high),
        low=None,
        close=Decimal(close),
        source=source,
        source_symbol="FIX",
        updated_at="2026-06-24T12:00:00+08:00",
    )


def market() -> market_monitor.MarketConfig:
    return market_monitor.MarketConfig(
        id="fixture",
        name_zh="測試市場",
        name_en="Fixture Market",
        region="測試",
        yahoo_symbol="FIX",
        stooq_symbol="FIX",
        timezone_name="Asia/Taipei",
        stale_after_days=10,
    )


class MarketMonitorTests(unittest.TestCase):
    def test_high_water_uses_historical_intraday_high(self) -> None:
        current_time = datetime(2026, 6, 24, 4, 0, tzinfo=timezone.utc)
        snapshot = market_monitor.high_water_snapshot(
            market(),
            [row("2026-06-20", "110", "100"), row("2026-06-24", "105", "99")],
            current_time=current_time,
        )

        self.assertEqual(snapshot["historical_high"], "110")
        self.assertEqual(snapshot["historical_high_date"], "2026-06-20")
        self.assertEqual(snapshot["latest_date"], "2026-06-24")
        self.assertEqual(snapshot["distance_percent"], "-10.00%")
        self.assertTrue(snapshot["is_market_today"])

    def test_missing_cache_is_unconfirmed_not_zero(self) -> None:
        snapshot = market_monitor.high_water_snapshot(market(), [])

        self.assertEqual(snapshot["status"], "unconfirmed")
        self.assertEqual(snapshot["distance_percent"], "")
        self.assertEqual(snapshot["latest_close"], "")

    def test_stale_latest_date_is_flagged(self) -> None:
        current_time = datetime(2026, 6, 24, 4, 0, tzinfo=timezone.utc)
        snapshot = market_monitor.high_water_snapshot(
            market(),
            [row("2026-05-01", "100", "95")],
            current_time=current_time,
        )

        self.assertEqual(snapshot["status"], "stale")

    def test_update_writes_cache_raw_and_manifest_with_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "config").mkdir()
            (root / "config" / "markets.csv").write_text(
                "id,name_zh,name_en,region,yahoo_symbol,stooq_symbol,timezone,stale_after_days\n"
                "fixture,測試市場,Fixture,測試,FIX,FIX,Asia/Taipei,10\n",
                encoding="utf-8",
            )
            rows = [row("2026-06-21", "100", "98", "fake_provider"), row("2026-06-24", "120", "114", "fake_provider")]

            manifest = market_monitor.update_all_markets(
                market_monitor.load_market_configs(root / "config" / "markets.csv"),
                providers=[FailingProvider(), FakeProvider(rows)],
                root=root,
                manifest_timestamp="2026-06-24T12:00:00+08:00",
            )

            self.assertEqual(manifest["cache_change_count"], 1)
            result = manifest["results"][0]
            self.assertEqual(result["status"], "updated")
            self.assertEqual(result["provider"], "fake_provider")
            self.assertEqual(result["downloaded_rows"], 2)
            self.assertEqual(result["errors"][0]["provider"], "failing_provider")
            self.assertTrue(Path(str(result["cache_path"])).exists())
            self.assertTrue(Path(str(result["raw_path"])).exists())
            self.assertTrue(Path(str(manifest["manifest_path"])).exists())

            cached = market_monitor.read_market_cache("fixture", root)
            self.assertEqual(len(cached), 2)
            self.assertEqual(cached[-1].close, Decimal("114"))

    def test_source_error_preserves_existing_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            market_monitor.write_market_cache("fixture", [row("2026-06-24", "100", "90")], root)

            result = market_monitor.update_market(market(), providers=[FailingProvider()], root=root)

            self.assertEqual(result["status"], "source_error")
            self.assertEqual(result["cache_rows"], 1)
            self.assertEqual(result["latest_date"], "2026-06-24")


if __name__ == "__main__":
    unittest.main()
