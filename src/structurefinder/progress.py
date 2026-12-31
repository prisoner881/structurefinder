"""What a run is doing right now, for a dashboard or another program.

With STRUCTUREFINDER_PROGRESS_DIR set, the run keeps ``structurefinder-<pid>.json`` in
that directory up to date: stage, step, counts, newest finds, sources and warnings.  The
file is replaced in one step, at most once a second and at every change of stage.  It
never holds the contact address, keys or the command line, and a failure to write it
never disturbs the run.  Each stage is also logged (``-v``).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from pathlib import Path

from . import __version__

log = logging.getLogger("structurefinder")
STEPS = 7


class Progress:
    def __init__(self, directory: str | None = None):
        directory = directory if directory is not None else os.environ.get("STRUCTUREFINDER_PROGRESS_DIR")
        self.path = Path(directory) / f"structurefinder-{os.getpid()}.json" if directory else None
        self._lock = threading.Lock()
        self._written = 0.0
        self._counts: dict[str, int] = {}
        self._recent: deque = deque(maxlen=40)
        self._data: dict = {"tool": "structurefinder", "version": __version__, "pid": os.getpid(),
                            "started": round(time.time(), 1)}
        self.sources: dict[str, str] = {}    # shared with the run's context
        self.warnings: list[str] = []

    def stage(self, step: int, text: str, total: int | None = None) -> None:
        log.info("step %d of %d: %s%s", step, STEPS, text, f" ({total})" if total else "")
        with self._lock:
            self._data.update(stage=text, step=step, steps=STEPS, done=0, total=total)
            self._write(True)

    def advance(self, n: int = 1) -> None:
        with self._lock:
            self._data["done"] = self._data.get("done", 0) + n
            self._write()

    def set(self, **facts) -> None:
        with self._lock:
            self._data.update(facts)
            self._write()

    def count(self, label: str, value: int) -> None:
        with self._lock:
            self._counts[label] = value
            self._write()

    def found(self, what: str, kind: str, why: str = "") -> None:
        with self._lock:
            self._recent.append([round(time.time(), 1), what, kind, why[:200]])
            self._write()

    def end(self, exit_code: int = 0) -> None:
        with self._lock:
            self._data.update(ended=round(time.time(), 1), exit=exit_code)
            self._write(True)

    def _write(self, now: bool = False) -> None:
        if not self.path or (not now and time.monotonic() - self._written < 1):
            return
        self._written = time.monotonic()
        d = {k: v for k, v in self._data.items() if v is not None}
        d.update(updated=round(time.time(), 1), counts=[list(x) for x in self._counts.items()],
                 recent=list(self._recent), sources=[[k, v] for k, v in sorted(self.sources.copy().items())],
                 warnings=self.warnings[-20:])
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps(d), encoding="utf-8")
            os.replace(new, self.path)
        except (OSError, TypeError, ValueError) as exc:
            log.debug("progress file not written: %s", exc)
