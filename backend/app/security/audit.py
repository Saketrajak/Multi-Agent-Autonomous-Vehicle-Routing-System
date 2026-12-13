"""Tamper-evident hash-chained audit logger for agent decisions & security events."""

import hashlib
import json
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class AuditEntry:
    seq: int
    timestamp: str
    actor: str
    action: str
    outcome: str
    details: dict[str, Any]
    prev_hash: str
    entry_hash: str


class AuditLogger:
    """Maintains an immutable hash-chained log of safety, planning, and auth events."""

    def __init__(self, maxlen: int = 500) -> None:
        self._entries: deque[AuditEntry] = deque(maxlen=maxlen)
        self._seq = 0
        self._last_hash = "0" * 64

    def log(self, actor: str, action: str, outcome: str, details: dict[str, Any] | None = None) -> AuditEntry:
        self._seq += 1
        ts = datetime.now(timezone.utc).isoformat()
        payload = {
            "seq": self._seq,
            "timestamp": ts,
            "actor": actor,
            "action": action,
            "outcome": outcome,
            "details": details or {},
            "prev_hash": self._last_hash,
        }
        canonical = json.dumps(payload, sort_keys=True, default=str)
        entry_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        entry = AuditEntry(**payload, entry_hash=entry_hash)
        self._entries.append(entry)
        self._last_hash = entry_hash
        return entry

    def verify_chain(self) -> tuple[bool, int]:
        """Verify cryptographic hash continuity across all retained entries."""
        entries = list(self._entries)
        for i, entry in enumerate(entries):
            payload = {
                "seq": entry.seq,
                "timestamp": entry.timestamp,
                "actor": entry.actor,
                "action": entry.action,
                "outcome": entry.outcome,
                "details": entry.details,
                "prev_hash": entry.prev_hash,
            }
            expected = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()
            if expected != entry.entry_hash:
                return False, i
            if i > 0 and entry.prev_hash != entries[i - 1].entry_hash:
                return False, i
        return True, len(entries)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        items = list(self._entries)[-limit:]
        return [asdict(e) for e in reversed(items)]


_audit_logger = AuditLogger()


def get_audit_logger() -> AuditLogger:
    """Return global AuditLogger singleton."""
    return _audit_logger
