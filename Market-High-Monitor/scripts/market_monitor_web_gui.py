"""Local web GUI for the market high-water monitor."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import socket
import sys
import threading
import traceback
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

if __package__ in {None, ""}:
    sys.path.append(str(Path(__file__).resolve().parents[1]))

from scripts import market_monitor


HOST = "127.0.0.1"
DEFAULT_PORT = 8791
PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = PROJECT_ROOT / "assets"
ASSETS_ROOT_ENV = "MARKET_MONITOR_ASSETS_ROOT"
_ANDROID_HANDLE: EmbeddedServerHandle | None = None


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def encode_json(data: Any, status: int = 200) -> tuple[int, bytes, str]:
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    return status, payload, "application/json; charset=utf-8"


def find_available_port(host: str, preferred_port: int) -> int:
    if preferred_port == 0:
        return 0
    for port in range(preferred_port, preferred_port + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"no available port from {preferred_port} to {preferred_port + 49}")


def resolve_assets_dir(assets_dir: Path | None = None) -> Path:
    if assets_dir is not None:
        return Path(assets_dir)
    override = os.environ.get(ASSETS_ROOT_ENV)
    return Path(override) if override else ASSETS_DIR


@dataclass
class UpdateState:
    status: str = "idle"
    reason: str = ""
    started_at: str = ""
    finished_at: str = ""
    manifest_path: str = ""
    error: str = ""
    traceback: str = ""
    cache_change_count: int = 0
    market_count: int = 0
    results: list[dict[str, object]] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reason": self.reason,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "manifest_path": self.manifest_path,
            "error": self.error,
            "traceback": self.traceback,
            "cache_change_count": self.cache_change_count,
            "market_count": self.market_count,
            "results": self.results,
        }


class MarketMonitorManager:
    def __init__(self, root: Path = PROJECT_ROOT, *, data_root: Path | None = None, auto_update: bool = True) -> None:
        self.root = Path(root)
        self.data_root = Path(data_root) if data_root is not None else self.root
        self.lock = threading.Lock()
        self.update_state = UpdateState()
        self.update_thread: threading.Thread | None = None
        self.markets = market_monitor.load_market_configs(self.root / "config" / "markets.csv")
        if auto_update:
            self.start_update("startup")

    def snapshots(self) -> dict[str, object]:
        snapshots = market_monitor.build_snapshots(self.markets, root=self.data_root)
        return {
            "generated_at": now_iso(),
            "markets": snapshots,
            "summary": market_monitor.summarize_snapshots(snapshots),
            "update": self.status(),
        }

    def status(self) -> dict[str, object]:
        with self.lock:
            return self.update_state.as_dict()

    def start_update(self, reason: str = "manual") -> dict[str, object]:
        with self.lock:
            if self.update_thread and self.update_thread.is_alive():
                return {"accepted": False, "message": "update already running", "update": self.update_state.as_dict()}
            self.update_state = UpdateState(status="running", reason=reason, started_at=now_iso())
            self.update_thread = threading.Thread(target=self._update_worker, name="market-monitor-update", daemon=True)
            self.update_thread.start()
            return {"accepted": True, "message": "update started", "update": self.update_state.as_dict()}

    def _update_worker(self) -> None:
        try:
            manifest = market_monitor.update_all_markets(self.markets, root=self.data_root)
            with self.lock:
                self.update_state.status = "completed"
                self.update_state.finished_at = now_iso()
                self.update_state.manifest_path = str(manifest.get("manifest_path") or "")
                self.update_state.cache_change_count = int(manifest.get("cache_change_count") or 0)
                self.update_state.market_count = int(manifest.get("market_count") or 0)
                self.update_state.results = list(manifest.get("results") or [])
        except Exception as exc:  # pragma: no cover - defensive server boundary.
            with self.lock:
                self.update_state.status = "failed"
                self.update_state.finished_at = now_iso()
                self.update_state.error = f"{type(exc).__name__}: {exc}"
                self.update_state.traceback = traceback.format_exc()


class MarketMonitorHttpServer(ThreadingHTTPServer):
    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        manager: MarketMonitorManager,
        assets_dir: Path,
    ):
        super().__init__(server_address, handler_class)
        self.manager = manager
        self.assets_dir = assets_dir


class MarketMonitorHandler(BaseHTTPRequestHandler):
    server: MarketMonitorHttpServer

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - inherited API name.
        sys.stderr.write("%s - - [%s] %s\n" % (self.client_address[0], self.log_date_time_string(), format % args))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            self.serve_asset("index.html")
            return
        if path.startswith("/assets/"):
            self.serve_asset(unquote(path.removeprefix("/assets/")))
            return
        if path == "/api/markets":
            self.send_json(self.server.manager.snapshots())
            return
        if path == "/api/status":
            self.send_json({"update": self.server.manager.status()})
            return
        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/update":
            self.send_json(self.server.manager.start_update("manual"))
            return
        self.send_error(404)

    def serve_asset(self, name: str) -> None:
        if not name or "/" in name or "\\" in name:
            self.send_error(404)
            return
        path = self.server.assets_dir / name
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix in {".html", ".css", ".js"}:
            content_type += "; charset=utf-8"
        payload = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, data: Any, status: int = 200) -> None:
        code, payload, content_type = encode_json(data, status)
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@dataclass
class EmbeddedServerHandle:
    server: MarketMonitorHttpServer
    thread: threading.Thread
    url: str
    host: str
    port: int

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def create_server(
    host: str,
    port: int,
    *,
    auto_update: bool,
    root: Path = PROJECT_ROOT,
    data_root: Path | None = None,
    assets_dir: Path | None = None,
) -> tuple[MarketMonitorHttpServer, str]:
    selected_port = find_available_port(host, port)
    manager = MarketMonitorManager(root, data_root=data_root, auto_update=auto_update)
    server = MarketMonitorHttpServer((host, selected_port), MarketMonitorHandler, manager, resolve_assets_dir(assets_dir))
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}/"
    return server, url


def start_embedded_server(
    host: str = HOST,
    port: int = DEFAULT_PORT,
    *,
    auto_update: bool = True,
    root: Path = PROJECT_ROOT,
    data_root: Path | None = None,
    assets_dir: Path | None = None,
) -> EmbeddedServerHandle:
    server, url = create_server(host, port, auto_update=auto_update, root=root, data_root=data_root, assets_dir=assets_dir)
    thread = threading.Thread(target=server.serve_forever, name="market-monitor-http", daemon=True)
    thread.start()
    return EmbeddedServerHandle(server=server, thread=thread, url=url, host=host, port=int(server.server_address[1]))


def start_android_server(data_root: str, host: str = HOST, port: int = DEFAULT_PORT, auto_update: bool = True) -> str:
    global _ANDROID_HANDLE
    if _ANDROID_HANDLE is not None and _ANDROID_HANDLE.thread.is_alive():
        return _ANDROID_HANDLE.url
    market_monitor.seed_data_root(Path(data_root), PROJECT_ROOT)
    _ANDROID_HANDLE = start_embedded_server(
        host=host,
        port=port,
        auto_update=auto_update,
        root=PROJECT_ROOT,
        data_root=Path(data_root),
        assets_dir=resolve_assets_dir(),
    )
    return _ANDROID_HANDLE.url


def stop_android_server() -> None:
    global _ANDROID_HANDLE
    if _ANDROID_HANDLE is not None:
        _ANDROID_HANDLE.stop()
        _ANDROID_HANDLE = None


def run_server(host: str, port: int, *, auto_update: bool, open_browser: bool) -> None:
    server, url = create_server(host, port, auto_update=auto_update)
    print(json.dumps({"url": url, "auto_update": auto_update}, ensure_ascii=False), flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch the Market High Monitor local web GUI.")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-open", action="store_true", help="Do not open the browser automatically.")
    parser.add_argument("--no-auto-update", action="store_true", help="Disable startup background data update.")
    parser.add_argument("--check", action="store_true", help="Validate config and cache readability without starting the server.")
    args = parser.parse_args()
    if args.check:
        print(json.dumps(market_monitor.run_cache_check(PROJECT_ROOT), ensure_ascii=False, indent=2))
        return 0
    run_server(args.host, args.port, auto_update=not args.no_auto_update, open_browser=not args.no_open)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
