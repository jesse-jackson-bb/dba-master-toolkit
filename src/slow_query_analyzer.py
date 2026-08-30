"""DBA Slow Query Telemetry Analyzer & Index Advisor.

Analyzes pg_stat_statements metrics, execution times, and sequential scan ratios
to flag unindexed queries and propose concrete composite index DDL statements.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class QueryTelemetry:
    query_id: str
    query_text: str
    calls: int
    total_exec_time_ms: float
    mean_exec_time_ms: float
    rows_scanned: int
    shared_blks_hit: int
    shared_blks_read: int

    @property
    def cache_hit_ratio(self) -> float:
        total_blocks = self.shared_blks_hit + self.shared_blks_read
        if total_blocks == 0:
            return 1.0
        return round(self.shared_blks_hit / total_blocks, 4)


class SlowQueryAnalyzer:
    def __init__(self, slow_threshold_ms: float = 250.0, min_calls: int = 10) -> None:
        self.slow_threshold_ms = slow_threshold_ms
        self.min_calls = min_calls

    def identify_slow_queries(self, metrics: list[QueryTelemetry]) -> list[dict[str, Any]]:
        anomalies: list[dict[str, Any]] = []

        for q in metrics:
            if q.mean_exec_time_ms >= self.slow_threshold_ms and q.calls >= self.min_calls:
                recommendation = self.generate_index_recommendation(q.query_text)
                anomalies.append({
                    "query_id": q.query_id,
                    "mean_exec_time_ms": q.mean_exec_time_ms,
                    "calls": q.calls,
                    "cache_hit_ratio": q.cache_hit_ratio,
                    "severity": "CRITICAL" if q.mean_exec_time_ms > 1000.0 else "WARNING",
                    "recommendation": recommendation,
                })
        return anomalies

    def generate_index_recommendation(self, sql: str) -> str:
        """Heuristic rule to advise composite index for unindexed WHERE filters."""
        where_match = re.search(r"FROM\s+([a-zA-Z0-9_]+)\s+WHERE\s+(.+?)(?:GROUP|ORDER|LIMIT|$)", sql, re.IGNORECASE)
        if not where_match:
            return "Consider analyzing EXPLAIN (ANALYZE, BUFFERS) for complex joins."

        table_name = where_match.group(1).strip()
        where_clause = where_match.group(2).strip()

        # Extract column names from `col = val` or `col IN (...)`
        columns = re.findall(r"([a-zA-Z0-9_]+)\s*(?:=|<|>|IN|ILIKE|LIKE)", where_clause)
        if columns:
            cols_str = ", ".join(columns[:3])
            idx_name = f"idx_{table_name}_{'_'.join(columns[:2])}"
            return f"CREATE INDEX CONCURRENTLY {idx_name} ON {table_name}({cols_str});"

        return f"Consider creating composite index on table {table_name}."
