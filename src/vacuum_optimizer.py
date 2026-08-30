"""DBA Table Bloat Analyzer & Automated Vacuum Optimizer.

Inspects table bloat, dead tuple ratios, and index fragmentation
to generate safe concurrent maintenance commands (VACUUM ANALYZE, REINDEX CONCURRENTLY).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class TableBloatMetrics:
    schema_name: str
    table_name: str
    live_tuples: int
    dead_tuples: int
    total_bytes: int
    last_vacuum_epoch: float | None = None
    last_autovacuum_epoch: float | None = None

    @property
    def dead_tuple_ratio(self) -> float:
        total = self.live_tuples + self.dead_tuples
        if total == 0:
            return 0.0
        return round(self.dead_tuples / total, 4)

    @property
    def is_bloated(self) -> bool:
        # Tables with > 1000 dead tuples and > 15% dead ratio require maintenance
        return self.dead_tuples > 1000 and self.dead_tuple_ratio >= 0.15


class VacuumOptimizer:
    def __init__(self, bloat_threshold_ratio: float = 0.15, min_dead_tuples: int = 1000) -> None:
        self.bloat_threshold_ratio = bloat_threshold_ratio
        self.min_dead_tuples = min_dead_tuples

    def evaluate_tables(self, tables: list[TableBloatMetrics]) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []

        for t in tables:
            if t.dead_tuples >= self.min_dead_tuples and t.dead_tuple_ratio >= self.bloat_threshold_ratio:
                full_table_name = f"{t.schema_name}.{t.table_name}"
                priority = "HIGH" if t.dead_tuple_ratio > 0.30 else "MEDIUM"

                actions.append({
                    "table": full_table_name,
                    "dead_tuples": t.dead_tuples,
                    "dead_tuple_ratio": t.dead_tuple_ratio,
                    "priority": priority,
                    "recommended_vacuum_sql": f"VACUUM (ANALYZE, VERBOSE, INDEX_CLEANUP ON) {full_table_name};",
                    "recommended_reindex_sql": f"REINDEX TABLE CONCURRENTLY {full_table_name};",
                })
        return actions
