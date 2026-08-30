"""DBA Storage Growth Forecaster & Tablespace Capacity Planner.

Calculates daily table and index volume growth velocity to forecast
tablespace disk saturation dates and recommend partition drops or volume expansions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass
class TablespaceMetrics:
    tablespace_name: str
    total_capacity_gb: float
    used_capacity_gb: float
    growth_rate_gb_per_day: float

    @property
    def free_capacity_gb(self) -> float:
        return max(0.0, self.total_capacity_gb - self.used_capacity_gb)

    @property
    def utilization_pct(self) -> float:
        if self.total_capacity_gb == 0:
            return 100.0
        return round((self.used_capacity_gb / self.total_capacity_gb) * 100, 2)

    @property
    def days_to_exhaustion(self) -> float:
        if self.growth_rate_gb_per_day <= 0:
            return float("inf")
        return round(self.free_capacity_gb / self.growth_rate_gb_per_day, 1)


class CapacityPlanner:
    def __init__(self, warning_days_threshold: float = 30.0, critical_days_threshold: float = 7.0) -> None:
        self.warning_days_threshold = warning_days_threshold
        self.critical_days_threshold = critical_days_threshold

    def evaluate_tablespaces(self, tablespaces: list[TablespaceMetrics]) -> list[dict[str, Any]]:
        assessments: list[dict[str, Any]] = []

        for ts in tablespaces:
            days_left = ts.days_to_exhaustion
            if days_left <= self.warning_days_threshold:
                severity = "CRITICAL" if days_left <= self.critical_days_threshold else "WARNING"
                recommended_action = (
                    "URGENT: Attach additional EBS/NVMe volume and trigger tablespace migration or purge historical partitions."
                    if severity == "CRITICAL"
                    else "Plan storage volume expansion within the next maintenance window."
                )

                assessments.append({
                    "tablespace": ts.tablespace_name,
                    "utilization_pct": ts.utilization_pct,
                    "free_gb": round(ts.free_capacity_gb, 2),
                    "growth_gb_per_day": ts.growth_rate_gb_per_day,
                    "days_to_exhaustion": days_left,
                    "severity": severity,
                    "recommended_action": recommended_action,
                })
        return assessments
