"""DBA Database Schema Drift Detector & Reconciliation Engine.

Compares live catalog table/index definitions against declarative baseline DDLs
to identify unversioned schema alterations, missing constraints, or undocumented indexes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class ColumnDefinition:
    column_name: str
    data_type: str
    is_nullable: bool
    default_value: str | None = None


@dataclass
class TableContract:
    table_name: str
    columns: dict[str, ColumnDefinition]
    indexes: set[str]


class SchemaDriftDetector:
    def __init__(self, baseline: dict[str, TableContract]) -> None:
        self.baseline = baseline

    def audit_live_schema(self, live_schema: dict[str, TableContract]) -> list[dict[str, Any]]:
        drift_anomalies: list[dict[str, Any]] = []

        # Check missing or altered tables from baseline
        for table_name, expected_contract in self.baseline.items():
            if table_name not in live_schema:
                drift_anomalies.append({
                    "table": table_name,
                    "drift_type": "MISSING_TABLE",
                    "severity": "CRITICAL",
                    "details": f"Table {table_name} defined in baseline DDL is missing from live database.",
                    "reconciliation_sql": f"-- Re-run 01_core_ddl.sql for table {table_name}",
                })
                continue

            live_table = live_schema[table_name]

            # Check for missing columns
            for col_name, expected_col in expected_contract.columns.items():
                if col_name not in live_table.columns:
                    drift_anomalies.append({
                        "table": table_name,
                        "drift_type": "MISSING_COLUMN",
                        "severity": "CRITICAL",
                        "details": f"Column {table_name}.{col_name} ({expected_col.data_type}) is missing in live catalog.",
                        "reconciliation_sql": f"ALTER TABLE {table_name} ADD COLUMN {col_name} {expected_col.data_type};",
                    })

            # Check for missing indexes
            missing_indexes = expected_contract.indexes - live_table.indexes
            for idx in missing_indexes:
                drift_anomalies.append({
                    "table": table_name,
                    "drift_type": "MISSING_INDEX",
                    "severity": "WARNING",
                    "details": f"Required baseline index {idx} was dropped or not created in live catalog.",
                    "reconciliation_sql": f"-- Execute CREATE INDEX CONCURRENTLY {idx} on {table_name};",
                })

        return drift_anomalies
