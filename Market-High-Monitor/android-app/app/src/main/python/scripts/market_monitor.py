"""Market high-water monitor data layer.

This module is intentionally stdlib-only. It reads local market-index caches,
optionally updates them from third-party HTTP providers, and computes how far
each market's latest available close is from its historical intraday high.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Iterable, Protocol

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.9+ on supported systems.
    ZoneInfo = None  # type: ignore[assignment]


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "markets.csv"
MARKET_INDEX_DIR = PROJECT_ROOT / "data" / "history" / "market_indices"
RAW_DIR = MARKET_INDEX_DIR / "raw"
DATA_ROOT_ENV = "MARKET_MONITOR_DATA_ROOT"

MARKET_CACHE_FIELDS = ["date", "open", "high", "low", "close", "source", "source_symbol", "updated_at"]
STALE_AFTER_DAYS = 10
USER_AGENT = "Mozilla/5.0 (Market-High-Monitor; +local)"
TIMEZONE_FALLBACK_OFFSETS = {
    "Asia/Taipei": 8 * 60,
    "America/New_York": -4 * 60,
    "Asia/Tokyo": 9 * 60,
    "Asia/Seoul": 9 * 60,
    "Asia/Hong_Kong": 8 * 60,
    "Asia/Shanghai": 8 * 60,
    "Europe/Berlin": 2 * 60,
    "Europe/London": 1 * 60,
    "Europe/Paris": 2 * 60,
    "Asia/Kolkata": 5 * 60 + 30,
    "Australia/Sydney": 10 * 60,
}


class ProviderError(RuntimeError):
    """Raised when a quote provider cannot return usable market rows."""


@dataclass(frozen=True)
class MarketConfig:
    id: str
    name_zh: str
    name_en: str
    region: str
    yahoo_symbol: str
    stooq_symbol: str
    timezone_name: str
    stale_after_days: int = STALE_AFTER_DAYS


@dataclass(frozen=True)
class MarketHistoryRow:
    day: date
    open: Decimal | None
    high: Decimal
    low: Decimal | None
    close: Decimal
    source: str
    source_symbol: str
    updated_at: str


@dataclass(frozen=True)
class ProviderResult:
    provider: str
    source_url: str
    source_symbol: str
    rows: list[MarketHistoryRow]
    raw_payload: str
    raw_suffix: str


class QuoteProvider(Protocol):
    name: str

    def fetch(self, market: MarketConfig, existing_rows: list[MarketHistoryRow]) -> ProviderResult:
        """Fetch rows for a market."""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def decimal_from_value(value: object) -> Decimal:
    text = str(value if value is not None else "").strip().replace(",", "")
    if not text or text.lower() in {"none", "null", "nan"}:
        raise ValueError("missing decimal")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal: {value}") from exc


def optional_decimal_from_value(value: object) -> Decimal | None:
    try:
        return decimal_from_value(value)
    except ValueError:
        return None


def decimal_to_text(value: Decimal | None) -> str:
    return "" if value is None else format(value, "f")


def format_number(value: Decimal | None) -> str:
    if value is None:
        return ""
    with localcontext() as context:
        context.prec = 28
        return f"{value.quantize(Decimal('0.01')):,}"


def format_percent(value: Decimal | None) -> str:
    if value is None:
        return ""
    with localcontext() as context:
        context.prec = 28
        pct = (value * Decimal("100")).quantize(Decimal("0.01"))
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct}%"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def resolve_data_root(root: Path = PROJECT_ROOT) -> Path:
    override = os.environ.get(DATA_ROOT_ENV)
    if override and Path(root).resolve() == PROJECT_ROOT.resolve():
        return Path(override)
    return Path(root)


def load_market_configs(config_path: Path = CONFIG_PATH) -> list[MarketConfig]:
    rows: list[MarketConfig] = []
    with config_path.open("r", encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            market_id = (row.get("id") or "").strip()
            if not market_id:
                continue
            stale_text = (row.get("stale_after_days") or "").strip()
            rows.append(
                MarketConfig(
                    id=market_id,
                    name_zh=(row.get("name_zh") or market_id).strip(),
                    name_en=(row.get("name_en") or market_id).strip(),
                    region=(row.get("region") or "").strip(),
                    yahoo_symbol=(row.get("yahoo_symbol") or "").strip(),
                    stooq_symbol=(row.get("stooq_symbol") or "").strip(),
                    timezone_name=(row.get("timezone") or "UTC").strip(),
                    stale_after_days=int(stale_text) if stale_text else STALE_AFTER_DAYS,
                )
            )
    return rows


def cache_path_for_market(market_id: str, root: Path = PROJECT_ROOT) -> Path:
    return resolve_data_root(root) / "data" / "history" / "market_indices" / f"{market_id}_daily.csv"


def row_to_dict(row: MarketHistoryRow) -> dict[str, str]:
    return {
        "date": row.day.isoformat(),
        "open": decimal_to_text(row.open),
        "high": decimal_to_text(row.high),
        "low": decimal_to_text(row.low),
        "close": decimal_to_text(row.close),
        "source": row.source,
        "source_symbol": row.source_symbol,
        "updated_at": row.updated_at,
    }


def row_from_dict(row: dict[str, str]) -> MarketHistoryRow:
    return MarketHistoryRow(
        day=date.fromisoformat(str(row.get("date") or "")),
        open=optional_decimal_from_value(row.get("open")),
        high=decimal_from_value(row.get("high")),
        low=optional_decimal_from_value(row.get("low")),
        close=decimal_from_value(row.get("close")),
        source=str(row.get("source") or ""),
        source_symbol=str(row.get("source_symbol") or ""),
        updated_at=str(row.get("updated_at") or ""),
    )


def read_market_cache(market_id: str, root: Path = PROJECT_ROOT) -> list[MarketHistoryRow]:
    path = cache_path_for_market(market_id, root)
    if not path.exists():
        return []
    rows: list[MarketHistoryRow] = []
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        for raw in csv.DictReader(file):
            try:
                row = row_from_dict(raw)
            except (KeyError, ValueError):
                continue
            if row.high > 0 and row.close > 0:
                rows.append(row)
    return sorted(rows, key=lambda item: item.day)


def write_market_cache(market_id: str, rows: Iterable[MarketHistoryRow], root: Path = PROJECT_ROOT) -> Path:
    path = cache_path_for_market(market_id, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    sorted_rows = sorted(rows, key=lambda item: item.day)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=MARKET_CACHE_FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in sorted_rows:
            writer.writerow(row_to_dict(row))
    return path


def seed_data_root(data_root: Path, source_root: Path = PROJECT_ROOT) -> list[Path]:
    source_dir = source_root / "data" / "history" / "market_indices"
    target_dir = Path(data_root) / "data" / "history" / "market_indices"
    copied: list[Path] = []
    if not source_dir.exists():
        return copied
    target_dir.mkdir(parents=True, exist_ok=True)
    for source_path in sorted(source_dir.glob("*_daily.csv")):
        target_path = target_dir / source_path.name
        if target_path.exists():
            continue
        shutil.copyfile(source_path, target_path)
        copied.append(target_path)
    return copied


def merge_rows(existing_rows: Iterable[MarketHistoryRow], new_rows: Iterable[MarketHistoryRow]) -> list[MarketHistoryRow]:
    by_date = {row.day: row for row in existing_rows}
    for row in new_rows:
        if row.high > 0 and row.close > 0:
            by_date[row.day] = row
    return sorted(by_date.values(), key=lambda item: item.day)


def market_today(market: MarketConfig, current_time: datetime | None = None) -> date:
    now = current_time or datetime.now(timezone.utc).astimezone()
    if ZoneInfo is None:
        return fallback_timezone_date(now, market.timezone_name)
    try:
        return now.astimezone(ZoneInfo(market.timezone_name)).date()
    except Exception:
        return fallback_timezone_date(now, market.timezone_name)


def fallback_timezone_date(value: datetime, timezone_name: str, offset_seconds: int | None = None) -> date:
    utc_value = value.astimezone(timezone.utc)
    if offset_seconds is not None:
        return (utc_value + timedelta(seconds=offset_seconds)).date()
    offset_minutes = TIMEZONE_FALLBACK_OFFSETS.get(timezone_name)
    if offset_minutes is None:
        return utc_value.date()
    return (utc_value + timedelta(minutes=offset_minutes)).date()


def date_from_market_timestamp(timestamp: object, market: MarketConfig, offset_seconds: int | None = None) -> date:
    row_datetime = datetime.fromtimestamp(int(timestamp), timezone.utc)
    if ZoneInfo is None:
        return fallback_timezone_date(row_datetime, market.timezone_name, offset_seconds)
    try:
        return row_datetime.astimezone(ZoneInfo(market.timezone_name)).date()
    except Exception:
        return fallback_timezone_date(row_datetime, market.timezone_name, offset_seconds)


def local_today(current_time: datetime | None = None) -> date:
    return (current_time or datetime.now(timezone.utc).astimezone()).date()


def high_water_snapshot(
    market: MarketConfig,
    rows: list[MarketHistoryRow],
    *,
    current_time: datetime | None = None,
    root: Path = PROJECT_ROOT,
) -> dict[str, object]:
    cache_path = cache_path_for_market(market.id, root)
    base = {
        "id": market.id,
        "name_zh": market.name_zh,
        "name_en": market.name_en,
        "region": market.region,
        "timezone": market.timezone_name,
        "cache_path": str(cache_path),
        "row_count": len(rows),
    }
    if not rows:
        return {
            **base,
            "status": "unconfirmed",
            "status_message": "沒有可用快取資料",
            "latest_date": "",
            "local_today": local_today(current_time).isoformat(),
            "market_today": market_today(market, current_time).isoformat(),
            "is_local_today": False,
            "is_market_today": False,
            "latest_close": "",
            "latest_close_display": "",
            "historical_high": "",
            "historical_high_display": "",
            "historical_high_date": "",
            "distance_ratio": "",
            "distance_percent": "",
            "source": "",
            "source_symbol": "",
            "last_cache_update": "",
        }
    sorted_rows = sorted(rows, key=lambda item: item.day)
    latest = sorted_rows[-1]
    high_row = max(sorted_rows, key=lambda item: item.high)
    status = "ok"
    status_message = "快取可用"
    local_day = local_today(current_time)
    market_day = market_today(market, current_time)
    if latest.day > market_day:
        status = "unconfirmed"
        status_message = "最新資料日期晚於市場今天，請確認來源"
    elif (market_day - latest.day).days > market.stale_after_days:
        status = "stale"
        status_message = f"最新資料距市場今天超過 {market.stale_after_days} 天"
    distance_ratio: Decimal | None = None
    if latest.close > 0 and high_row.high > 0:
        distance_ratio = latest.close / high_row.high - Decimal("1")
    else:
        status = "unconfirmed"
        status_message = "缺少有效 close 或 high"
    stat = cache_path.stat() if cache_path.exists() else None
    return {
        **base,
        "status": status,
        "status_message": status_message,
        "latest_date": latest.day.isoformat(),
        "local_today": local_day.isoformat(),
        "market_today": market_day.isoformat(),
        "is_local_today": latest.day == local_day,
        "is_market_today": latest.day == market_day,
        "latest_close": decimal_to_text(latest.close),
        "latest_close_display": format_number(latest.close),
        "historical_high": decimal_to_text(high_row.high),
        "historical_high_display": format_number(high_row.high),
        "historical_high_date": high_row.day.isoformat(),
        "distance_ratio": decimal_to_text(distance_ratio),
        "distance_percent": format_percent(distance_ratio),
        "source": latest.source,
        "source_symbol": latest.source_symbol,
        "last_cache_update": latest.updated_at,
        "cache_size": stat.st_size if stat else 0,
        "cache_last_write_time": datetime.fromtimestamp(stat.st_mtime, timezone.utc).astimezone().isoformat(
            timespec="seconds"
        )
        if stat
        else "",
    }


def build_snapshots(
    markets: list[MarketConfig] | None = None,
    *,
    current_time: datetime | None = None,
    root: Path = PROJECT_ROOT,
) -> list[dict[str, object]]:
    market_configs = markets if markets is not None else load_market_configs(root / "config" / "markets.csv")
    return [
        high_water_snapshot(market, read_market_cache(market.id, root), current_time=current_time, root=root)
        for market in market_configs
    ]


def http_get_text(url: str, *, timeout: int = 30) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json,text/csv,text/plain,*/*",
            "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8-sig")


class YahooFinanceProvider:
    name = "yahoo_finance_chart"

    def fetch(self, market: MarketConfig, existing_rows: list[MarketHistoryRow]) -> ProviderResult:
        if not market.yahoo_symbol:
            raise ProviderError("missing Yahoo symbol")
        range_value = "max"
        symbol = urllib.parse.quote(market.yahoo_symbol, safe="")
        query = urllib.parse.urlencode(
            {
                "range": range_value,
                "interval": "1d",
                "events": "history",
                "includeAdjustedClose": "false",
            }
        )
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?{query}"
        try:
            payload_text = http_get_text(url)
            payload = json.loads(payload_text)
        except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
            raise ProviderError(f"Yahoo fetch failed: {type(exc).__name__}: {exc}") from exc
        rows = self._parse_payload(market, payload)
        if not rows:
            raise ProviderError("Yahoo returned no usable rows")
        return ProviderResult(
            provider=self.name,
            source_url=url,
            source_symbol=market.yahoo_symbol,
            rows=rows,
            raw_payload=json.dumps(payload, ensure_ascii=False, indent=2),
            raw_suffix=".json",
        )

    def _parse_payload(self, market: MarketConfig, payload: dict[str, object]) -> list[MarketHistoryRow]:
        chart = payload.get("chart") if isinstance(payload, dict) else None
        if not isinstance(chart, dict):
            raise ProviderError("Yahoo payload missing chart")
        error = chart.get("error")
        if error:
            raise ProviderError(f"Yahoo payload error: {error}")
        results = chart.get("result")
        if not isinstance(results, list) or not results:
            raise ProviderError("Yahoo payload missing result")
        result = results[0]
        if not isinstance(result, dict):
            raise ProviderError("Yahoo result is invalid")
        timestamps = result.get("timestamp") or []
        indicators = result.get("indicators") or {}
        if not isinstance(timestamps, list) or not isinstance(indicators, dict):
            raise ProviderError("Yahoo payload missing timestamps or indicators")
        quotes = indicators.get("quote") or []
        if not isinstance(quotes, list) or not quotes or not isinstance(quotes[0], dict):
            raise ProviderError("Yahoo payload missing quotes")
        quote = quotes[0]
        meta = result.get("meta") if isinstance(result.get("meta"), dict) else {}
        offset_seconds = None
        if isinstance(meta, dict):
            try:
                offset_seconds = int(meta.get("gmtoffset")) if meta.get("gmtoffset") is not None else None
            except (TypeError, ValueError):
                offset_seconds = None
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        updated_at = now_iso()
        rows: list[MarketHistoryRow] = []
        for index, timestamp in enumerate(timestamps):
            try:
                high = decimal_from_value(highs[index])
                close = decimal_from_value(closes[index])
                day = date_from_market_timestamp(timestamp, market, offset_seconds)
            except (IndexError, TypeError, ValueError, OSError):
                continue
            if high <= 0 or close <= 0:
                continue
            rows.append(
                MarketHistoryRow(
                    day=day,
                    open=optional_decimal_from_value(opens[index] if index < len(opens) else None),
                    high=high,
                    low=optional_decimal_from_value(lows[index] if index < len(lows) else None),
                    close=close,
                    source=self.name,
                    source_symbol=market.yahoo_symbol,
                    updated_at=updated_at,
                )
            )
        return sorted(rows, key=lambda item: item.day)


class StooqCsvProvider:
    name = "stooq_csv"

    def fetch(self, market: MarketConfig, existing_rows: list[MarketHistoryRow]) -> ProviderResult:
        if not market.stooq_symbol:
            raise ProviderError("missing Stooq fallback symbol")
        symbol = urllib.parse.quote(market.stooq_symbol.lower(), safe="")
        url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
        try:
            payload_text = http_get_text(url)
        except (OSError, urllib.error.URLError) as exc:
            raise ProviderError(f"Stooq fetch failed: {type(exc).__name__}: {exc}") from exc
        rows = self._parse_csv(market, payload_text)
        if not rows:
            raise ProviderError("Stooq returned no usable rows")
        return ProviderResult(
            provider=self.name,
            source_url=url,
            source_symbol=market.stooq_symbol,
            rows=rows,
            raw_payload=payload_text,
            raw_suffix=".csv",
        )

    def _parse_csv(self, market: MarketConfig, payload_text: str) -> list[MarketHistoryRow]:
        updated_at = now_iso()
        rows: list[MarketHistoryRow] = []
        reader = csv.DictReader(payload_text.splitlines())
        for raw in reader:
            try:
                high = decimal_from_value(raw.get("High"))
                close = decimal_from_value(raw.get("Close"))
                day = date.fromisoformat(str(raw.get("Date") or ""))
            except ValueError:
                continue
            if high <= 0 or close <= 0:
                continue
            rows.append(
                MarketHistoryRow(
                    day=day,
                    open=optional_decimal_from_value(raw.get("Open")),
                    high=high,
                    low=optional_decimal_from_value(raw.get("Low")),
                    close=close,
                    source=self.name,
                    source_symbol=market.stooq_symbol,
                    updated_at=updated_at,
                )
            )
        return sorted(rows, key=lambda item: item.day)


def default_providers() -> list[QuoteProvider]:
    return [YahooFinanceProvider(), StooqCsvProvider()]


def write_raw_payload(
    market: MarketConfig,
    result: ProviderResult,
    *,
    timestamp: str,
    root: Path = PROJECT_ROOT,
) -> Path:
    safe_timestamp = timestamp.replace("-", "").replace(":", "").replace("+", "_")
    raw_dir = resolve_data_root(root) / "data" / "history" / "market_indices" / "raw" / result.provider
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{safe_timestamp}_{market.id}{result.raw_suffix}"
    path.write_text(result.raw_payload, encoding="utf-8", newline="\n")
    return path


def update_market(
    market: MarketConfig,
    *,
    providers: list[QuoteProvider] | None = None,
    root: Path = PROJECT_ROOT,
    timestamp: str | None = None,
) -> dict[str, object]:
    started = timestamp or now_iso()
    existing = read_market_cache(market.id, root)
    provider_errors: list[dict[str, str]] = []
    for provider in providers or default_providers():
        try:
            result = provider.fetch(market, existing)
        except Exception as exc:
            provider_errors.append({"provider": getattr(provider, "name", provider.__class__.__name__), "error": str(exc)})
            continue
        merged = sorted(result.rows, key=lambda item: item.day)
        cache_path = write_market_cache(market.id, merged, root)
        raw_path = write_raw_payload(market, result, timestamp=started, root=root)
        stat = cache_path.stat()
        return {
            "market_id": market.id,
            "market_name": market.name_zh,
            "status": "updated",
            "provider": result.provider,
            "source_url": result.source_url,
            "source_symbol": result.source_symbol,
            "downloaded_rows": len(result.rows),
            "cache_rows": len(merged),
            "latest_date": merged[-1].day.isoformat() if merged else "",
            "cache_path": str(cache_path),
            "cache_size": stat.st_size,
            "cache_sha256": sha256_file(cache_path),
            "raw_path": str(raw_path),
            "raw_size": raw_path.stat().st_size,
            "raw_sha256": sha256_file(raw_path),
            "errors": provider_errors,
        }
    return {
        "market_id": market.id,
        "market_name": market.name_zh,
        "status": "source_error",
        "provider": "",
        "source_url": "",
        "source_symbol": "",
        "downloaded_rows": 0,
        "cache_rows": len(existing),
        "latest_date": existing[-1].day.isoformat() if existing else "",
        "cache_path": str(cache_path_for_market(market.id, root)),
        "errors": provider_errors,
    }


def update_all_markets(
    markets: list[MarketConfig] | None = None,
    *,
    providers: list[QuoteProvider] | None = None,
    root: Path = PROJECT_ROOT,
    manifest_timestamp: str | None = None,
) -> dict[str, object]:
    timestamp = manifest_timestamp or now_iso()
    configs = markets if markets is not None else load_market_configs(root / "config" / "markets.csv")
    results = [update_market(market, providers=providers, root=root, timestamp=timestamp) for market in configs]
    cache_change_count = sum(1 for result in results if result.get("status") == "updated")
    manifest = {
        "generated_at": timestamp,
        "source_policy": "third-party providers; cache first, startup auto-update",
        "market_count": len(configs),
        "cache_change_count": cache_change_count,
        "results": results,
    }
    manifest_path = (
        resolve_data_root(root)
        / "data"
        / "history"
        / "market_indices"
        / f"update_manifest_{manifest_stamp(timestamp)}.json"
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def manifest_stamp(timestamp: str) -> str:
    return "".join(ch if ch.isdigit() else "_" for ch in timestamp).strip("_")


def summarize_snapshots(snapshots: list[dict[str, object]]) -> dict[str, int]:
    summary = {"ok": 0, "stale": 0, "unconfirmed": 0, "source_error": 0}
    for snapshot in snapshots:
        status = str(snapshot.get("status") or "unconfirmed")
        summary[status] = summary.get(status, 0) + 1
    return summary


def run_cache_check(root: Path = PROJECT_ROOT) -> dict[str, object]:
    markets = load_market_configs(root / "config" / "markets.csv")
    snapshots = build_snapshots(markets, root=root)
    return {
        "generated_at": now_iso(),
        "project_root": str(root),
        "market_count": len(markets),
        "summary": summarize_snapshots(snapshots),
        "snapshots": snapshots,
    }
