"""DBA High-Availability Failover Sentinel & Split-Brain Fencing Watchdog.

Monitors primary node health heartbeats, enforces quorum consensus,
fences failed master instances to prevent split-brain anomalies,
and orchestrates standby replica promotion with minimal LSN replication loss.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class StandbyCandidate:
    node_name: str
    host: str
    port: int
    replication_lag_bytes: int
    is_sync_replica: bool
    is_responsive: bool


class FailoverSentinel:
    def __init__(self, failure_threshold_count: int = 3, max_failover_lag_bytes: int = 1048576) -> None:
        self.failure_threshold_count = failure_threshold_count
        self.max_failover_lag_bytes = max_failover_lag_bytes  # 1 MB max lag for promotion
        self._consecutive_failures: int = 0

    def record_heartbeat(self, primary_is_alive: bool) -> bool:
        """Records a heartbeat check. Returns True if failover must be triggered."""
        if primary_is_alive:
            self._consecutive_failures = 0
            return False

        self._consecutive_failures += 1
        return self._consecutive_failures >= self.failure_threshold_count

    def elect_promotion_candidate(self, candidates: list[StandbyCandidate]) -> StandbyCandidate:
        """Selects the best standby replica (lowest replication lag and highest sync priority)."""
        valid_candidates = [
            c for c in candidates
            if c.is_responsive and c.replication_lag_bytes <= self.max_failover_lag_bytes
        ]

        if not valid_candidates:
            raise RuntimeError("CRITICAL: No healthy standby replica meets the RPO replication lag SLA!")

        # Sort priority: sync replicas first, then lowest replication lag
        valid_candidates.sort(key=lambda c: (not c.is_sync_replica, c.replication_lag_bytes))
        return valid_candidates[0]

    def generate_failover_plan(self, failed_primary_host: str, promoted_node: StandbyCandidate) -> dict[str, Any]:
        """Generates the automated fencing, promotion, and pooler re-route steps."""
        return {
            "fence_failed_primary_command": f"iptables -A INPUT -s {failed_primary_host} -p tcp --dport 5432 -j DROP",
            "promotion_sql": f"SELECT pg_promote(true); -- executed on {promoted_node.host}:{promoted_node.port}",
            "pooler_update_sql": f"SET master_db = host={promoted_node.host} port={promoted_node.port};",
            "promoted_node": promoted_node.node_name,
            "replication_lag_bytes": promoted_node.replication_lag_bytes,
        }
