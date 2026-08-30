"""DBA Lock Contention & Deadlock Conflict Resolver.

Inspects pg_locks and pg_stat_activity to detect blocking sessions,
long-running transactions holding exclusive locks, and recommends termination
or lock timeout safeguards.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class LockWaitingSession:
    blocked_pid: int
    blocking_pid: int
    blocked_query: str
    blocking_query: str
    lock_mode: str
    wait_duration_seconds: float
    table_name: str

    @property
    def is_critical(self) -> bool:
        # Contention lasting more than 5 seconds or on AccessExclusiveLock is critical
        return self.wait_duration_seconds >= 5.0 or self.lock_mode == "AccessExclusiveLock"


class LockDetector:
    def __init__(self, alert_threshold_seconds: float = 3.0) -> None:
        self.alert_threshold_seconds = alert_threshold_seconds

    def evaluate_lock_contention(self, sessions: list[LockWaitingSession]) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []

        for s in sessions:
            if s.wait_duration_seconds >= self.alert_threshold_seconds:
                severity = "CRITICAL" if s.is_critical else "WARNING"
                alerts.append({
                    "blocked_pid": s.blocked_pid,
                    "blocking_pid": s.blocking_pid,
                    "table": s.table_name,
                    "lock_mode": s.lock_mode,
                    "wait_duration_seconds": s.wait_duration_seconds,
                    "severity": severity,
                    "recommended_action": f"SELECT pg_terminate_backend({s.blocking_pid});",
                    "safe_tuning_recommendation": "SET lock_timeout = '2s'; SET idle_in_transaction_session_timeout = '30s';",
                })
        return alerts
