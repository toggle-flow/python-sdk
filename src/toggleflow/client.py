from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from .eval import evaluate


class ToggleFlowClient:
    def __init__(
        self,
        sdk_key: str,
        base_url: str,
        poll_interval: float = 30.0,
    ) -> None:
        self._sdk_key = sdk_key
        self._base_url = base_url.rstrip("/")
        self._poll_interval = poll_interval

        self._flags: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._etag: str | None = None

        self._sse_thread: threading.Thread | None = None
        self._poll_thread: threading.Thread | None = None
        self._stopped = threading.Event()

        self._listeners: dict[str, list[Callable]] = {}

    def init(self) -> None:
        """Fetch all flags and start the SSE stream. Call once before evaluating flags."""
        self._fetch_flags()
        self._sse_thread = threading.Thread(target=self._sse_loop, daemon=True)
        self._sse_thread.start()
        if self._poll_interval > 0:
            self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
            self._poll_thread.start()

    def close(self) -> None:
        """Stop background threads."""
        self._stopped.set()

    # --- Variation methods ---

    def is_enabled(self, flag_key: str, user: dict) -> bool:
        flag = self._get_flag(flag_key)
        if not flag or not flag.get("enabled"):
            return False
        idx = evaluate(flag, user)
        value = (flag.get("variations") or [])[idx]["value"] if idx >= 0 else None
        return bool(value)

    def get_variation(self, flag_key: str, user: dict, fallback: Any = None) -> Any:
        flag = self._get_flag(flag_key)
        if not flag:
            return fallback
        idx = evaluate(flag, user)
        variations = flag.get("variations") or []
        if 0 <= idx < len(variations):
            return variations[idx]["value"]
        return fallback

    def get_bool_variation(self, flag_key: str, user: dict, fallback: bool) -> bool:
        val = self.get_variation(flag_key, user)
        return bool(val) if val is not None else fallback

    def get_string_variation(self, flag_key: str, user: dict, fallback: str) -> str:
        val = self.get_variation(flag_key, user)
        return str(val) if isinstance(val, str) else fallback

    def get_number_variation(self, flag_key: str, user: dict, fallback: float) -> float:
        val = self.get_variation(flag_key, user)
        return float(val) if isinstance(val, (int, float)) else fallback

    def get_json_variation(self, flag_key: str, user: dict, fallback: Any) -> Any:
        val = self.get_variation(flag_key, user)
        return val if val is not None else fallback

    # --- Change listeners ---

    def on_change(self, flag_key: str, callback: Callable) -> Callable:
        """Register a callback for when a flag changes. Returns an unsubscribe function.
        Use '*' to listen for any flag change."""
        self._listeners.setdefault(flag_key, []).append(callback)

        def unsubscribe() -> None:
            try:
                self._listeners[flag_key].remove(callback)
            except (KeyError, ValueError):
                pass

        return unsubscribe

    # --- Internal ---

    def _get_flag(self, key: str) -> dict | None:
        with self._lock:
            return self._flags.get(key)

    def _fetch_flags(self) -> None:
        url = f"{self._base_url}/sdk/flags?sdk_key={self._sdk_key}"
        req = urllib.request.Request(url)
        if self._etag:
            req.add_header("If-None-Match", self._etag)

        try:
            with urllib.request.urlopen(req) as resp:
                etag = resp.headers.get("ETag")
                if etag:
                    self._etag = etag
                configs: list[dict] = json.loads(resp.read())
                self._apply_configs(configs)
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return
            raise

    def _apply_configs(self, configs: list[dict]) -> None:
        changed: list[str] = []
        with self._lock:
            for cfg in configs:
                existing = self._flags.get(cfg["key"])
                if existing != cfg:
                    self._flags[cfg["key"]] = cfg
                    changed.append(cfg["key"])

        for key in changed:
            for cb in self._listeners.get(key, []):
                cb()
        if changed:
            for cb in self._listeners.get("*", []):
                cb()

    def _poll_loop(self) -> None:
        while not self._stopped.wait(self._poll_interval):
            try:
                self._fetch_flags()
            except Exception:
                pass

    def _sse_loop(self) -> None:
        """Opens the SSE stream and re-fetches flags on every flag event.
        Reconnects automatically with exponential backoff on connection loss."""
        delay = 1.0
        url = f"{self._base_url}/sdk/stream?sdk_key={self._sdk_key}"

        while not self._stopped.is_set():
            try:
                req = urllib.request.Request(url, headers={"Accept": "text/event-stream"})
                with urllib.request.urlopen(req) as resp:
                    delay = 1.0
                    for raw in resp:
                        if self._stopped.is_set():
                            return
                        line = raw.decode("utf-8").strip()
                        if not line.startswith("data:"):
                            continue
                        try:
                            event = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        event_type = event.get("type", "")
                        if event_type and event_type != "connected":
                            try:
                                self._fetch_flags()
                            except Exception:
                                pass
            except Exception:
                if self._stopped.is_set():
                    return
                time.sleep(delay)
                delay = min(delay * 2, 30.0)
