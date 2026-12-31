"""Shared run context: configuration, HTTP client and source status log."""

from __future__ import annotations

import logging
import threading

from .config import Config
from .httpclient import HttpClient
from .progress import Progress

log = logging.getLogger("structurefinder")


class Context:
    def __init__(self, config: Config, http: HttpClient | None = None):
        self.config = config
        self.http = http or HttpClient(
            user_agent=config.api_user_agent,
            cache_dir=config.cache_dir,
            ttl_seconds=config.cache_ttl_hours * 3600,
            timeout=config.timeout,
            source_proxy=config.source_proxy or "",
            source_ca=config.source_ca or "",
            web_proxy=config.web_proxy or "",
            fresh_after=config.fresh_after,
        )
        self._lock = threading.Lock()
        self.source_status: dict[str, str] = {}
        self.warnings: list[str] = []
        self.progress = Progress()
        self.progress.sources, self.progress.warnings = self.source_status, self.warnings

    def mark(self, source: str, status: str) -> None:
        """Record a source's status; errors and skips are never overwritten by 'ok'."""
        with self._lock:
            current = self.source_status.get(source)
            if current and current != "ok" and status == "ok":
                return
            if current and current.startswith("error") and status.startswith("error"):
                return
            self.source_status[source] = status

    def error(self, source: str, message: str) -> None:
        log.warning("%s: %s", source, message)
        self.mark(source, f"error: {message}")

    def warn(self, message: str) -> None:
        log.warning(message)
        with self._lock:
            if message not in self.warnings:
                self.warnings.append(message)
