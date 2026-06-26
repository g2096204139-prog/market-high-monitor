from __future__ import annotations

import json
import tempfile
import unittest
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest import mock

from scripts import market_monitor
from scripts import market_monitor_web_gui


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

    def test_seed_data_root_copies_daily_csv_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as source_tmp, tempfile.TemporaryDirectory() as data_tmp:
            source_root = Path(source_tmp)
            data_root = Path(data_tmp)
            source_cache_dir = source_root / "data" / "history" / "market_indices"
            target_cache_dir = data_root / "data" / "history" / "market_indices"
            source_cache_dir.mkdir(parents=True)
            target_cache_dir.mkdir(parents=True)
            (source_cache_dir / "fixture_daily.csv").write_text("seed\n", encoding="utf-8")
            (target_cache_dir / "existing_daily.csv").write_text("keep\n", encoding="utf-8")
            (source_cache_dir / "existing_daily.csv").write_text("overwrite\n", encoding="utf-8")

            copied = market_monitor.seed_data_root(data_root, source_root)

            self.assertEqual([path.name for path in copied], ["fixture_daily.csv"])
            self.assertEqual((target_cache_dir / "fixture_daily.csv").read_text(encoding="utf-8"), "seed\n")
            self.assertEqual((target_cache_dir / "existing_daily.csv").read_text(encoding="utf-8"), "keep\n")

    def test_embedded_server_uses_separate_data_root(self) -> None:
        with tempfile.TemporaryDirectory() as project_tmp, tempfile.TemporaryDirectory() as data_tmp:
            project_root = Path(project_tmp)
            data_root = Path(data_tmp)
            (project_root / "config").mkdir()
            (project_root / "assets").mkdir()
            (project_root / "config" / "markets.csv").write_text(
                "id,name_zh,name_en,region,yahoo_symbol,stooq_symbol,timezone,stale_after_days\n"
                "fixture,測試市場,Fixture,測試,FIX,FIX,Asia/Taipei,10\n",
                encoding="utf-8",
            )
            (project_root / "assets" / "index.html").write_text("<!doctype html><title>Fixture</title>", encoding="utf-8")
            market_monitor.write_market_cache("fixture", [row("2026-06-24", "100", "90")], data_root)

            with mock.patch("scripts.market_monitor_web_gui.webbrowser.open") as open_browser:
                handle = market_monitor_web_gui.start_embedded_server(
                    host="127.0.0.1",
                    port=0,
                    auto_update=False,
                    root=project_root,
                    data_root=data_root,
                    assets_dir=project_root / "assets",
                )
                try:
                    with urllib.request.urlopen(handle.url + "api/markets", timeout=5) as response:
                        payload = response.read().decode("utf-8")
                finally:
                    handle.stop()

            self.assertIn("測試市場", payload)
            parsed = json.loads(payload)
            self.assertIn(str(data_root), parsed["markets"][0]["cache_path"])
            open_browser.assert_not_called()

    def test_android_server_reuses_running_handle(self) -> None:
        with tempfile.TemporaryDirectory() as data_tmp:
            with mock.patch("scripts.market_monitor_web_gui.start_embedded_server") as start_server:
                handle = mock.Mock()
                handle.url = "http://127.0.0.1:8791/"
                handle.thread.is_alive.return_value = True
                start_server.return_value = handle
                market_monitor_web_gui._ANDROID_HANDLE = None
                try:
                    with mock.patch("scripts.market_monitor_web_gui.market_monitor.seed_data_root") as seed_data:
                        seed_data.return_value = []
                        first = market_monitor_web_gui.start_android_server(data_tmp, auto_update=False)
                        second = market_monitor_web_gui.start_android_server(data_tmp, auto_update=False)
                finally:
                    market_monitor_web_gui._ANDROID_HANDLE = None

            self.assertEqual(first, "http://127.0.0.1:8791/")
            self.assertEqual(second, first)
            self.assertEqual(start_server.call_count, 1)
            self.assertEqual(seed_data.call_count, 1)


if __name__ == "__main__":
    unittest.main()
