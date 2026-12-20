"""Session log storage for the GUI.

The store keeps the complete in-memory history for the current app session.
The view only renders the most recent ``visible_limit`` records, so a
long-running sync can never grow the on-screen log panel without bound.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

VISIBLE_LOG_LIMIT = 200


@dataclass(frozen=True)
class SyncLogRecord:
    timestamp: str
    message: str


class SyncLogStore:
    """Chronological log history with a bounded view window only."""

    def __init__(
        self,
        *,
        visible_limit: int = VISIBLE_LOG_LIMIT,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        if visible_limit < 1:
            raise ValueError("visible_limit must be positive")
        self.visible_limit = visible_limit
        self._clock = clock
        self._records: list[SyncLogRecord] = []

    def append(self, message: str) -> SyncLogRecord:
        record = SyncLogRecord(
            timestamp=self._clock().strftime("%H:%M:%S"),
            message=message,
        )
        self._records.append(record)
        return record

    @property
    def records(self) -> tuple[SyncLogRecord, ...]:
        """Complete history for this session (oldest first)."""

        return tuple(self._records)

    def visible_records(self) -> tuple[SyncLogRecord, ...]:
        """The newest records that the UI is allowed to render."""

        return tuple(self._records[-self.visible_limit :])

    def clear(self) -> None:
        self._records.clear()

    def __len__(self) -> int:
        return len(self._records)
