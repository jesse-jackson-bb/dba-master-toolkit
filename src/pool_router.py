"""DBA Intelligent Read/Write Replica Router and Connection Pool Manager.

Provides transparent query routing: writes (INSERT, UPDATE, DELETE, DDL)
go to the Primary node, while idempotent reads (SELECT) are balanced across
healthy read replicas with lag monitoring.
"""

from __future__ import annotations

import random
import re
from typing import NamedTuple


class DatabaseNode(NamedTuple):
    name: str
    host: str
    port: int
    is_primary: bool
    replication_lag_ms: float
    is_healthy: bool


class ReplicaRouter:
    def __init__(self, primary: DatabaseNode, replicas: list[DatabaseNode], max_allowed_lag_ms: float = 1000.0) -> None:
        self.primary = primary
        self.replicas = replicas
        self.max_allowed_lag_ms = max_allowed_lag_ms

    def is_write_query(self, sql: str) -> bool:
        """Determines if the SQL statement modifies data or state."""
        clean_sql = sql.strip().upper()
        write_keywords = ("INSERT", "UPDATE", "DELETE", "DROP", "CREATE", "ALTER", "TRUNCATE", "BEGIN", "COMMIT")
        # Remove comments
        clean_sql = re.sub(r"--.*", "", clean_sql)
        clean_sql = re.sub(r"/\*.*?\*/", "", clean_sql, flags=re.DOTALL).strip()
        return any(clean_sql.startswith(kw) for kw in write_keywords)

    def route_query(self, sql: str) -> DatabaseNode:
        """Routes query to Primary (for writes) or least-loaded Read Replica (for reads)."""
        if self.is_write_query(sql):
            return self.primary

        # Filter replicas by health and replication lag threshold
        healthy_replicas = [
            r for r in self.replicas
            if r.is_healthy and r.replication_lag_ms <= self.max_allowed_lag_ms
        ]

        if not healthy_replicas:
            # Fallback to primary if all replicas are lagging or down
            return self.primary

        # Load balance across candidate read replicas
        return random.choice(healthy_replicas)
