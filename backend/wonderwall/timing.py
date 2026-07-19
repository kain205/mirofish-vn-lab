"""Secret-safe structured timing events for simulation diagnostics.

Set ``MIROSHARK_TIMING_ENABLED=true`` to append JSON lines to
``<simulation_dir>/timing.jsonl``.  Events intentionally contain only stage
metadata, durations, response/exception types, and configured timeout/retry
limits; prompts, tool arguments, headers, and credentials are never included.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any


_write_lock = threading.Lock()
_logger = logging.getLogger("wonderwall.timing")


def enabled() -> bool:
    return os.environ.get("MIROSHARK_TIMING_ENABLED", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def started() -> float:
    return time.perf_counter()


def emit(stage: str, *, start: float | None = None, **fields: Any) -> None:
    """Emit one redacted timing event when diagnostics are enabled."""
    if not enabled():
        return

    payload: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "stage": stage,
        "simulation_id": os.environ.get("MIROSHARK_SIMULATION_ID") or None,
        "round": _round_number(),
    }
    if start is not None:
        payload["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 1)
    for key, value in fields.items():
        if value is not None:
            payload[key] = _safe_scalar(value)

    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    _logger.info("TIMING %s", line)

    simulation_dir = os.environ.get("MIROSHARK_SIM_DIR")
    if not simulation_dir:
        return
    try:
        os.makedirs(simulation_dir, exist_ok=True)
        with _write_lock, open(
            os.path.join(simulation_dir, "timing.jsonl"),
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(line + "\n")
    except OSError:
        _logger.debug("Unable to write timing.jsonl", exc_info=True)


def _round_number() -> int | None:
    value = os.environ.get("MIROSHARK_ROUND_NUM", "")
    try:
        return int(value) if value else None
    except ValueError:
        return None


def _safe_scalar(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, type):
        return value.__name__
    return type(value).__name__
