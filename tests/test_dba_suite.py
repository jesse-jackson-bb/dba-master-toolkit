from __future__ import annotations

import pytest

from src.backup_engine import BackupEngine
from src.capacity_forecaster import CapacityPlanner, TablespaceMetrics
from src.failover_sentinel import FailoverSentinel, StandbyCandidate
from src.lock_detector import LockDetector, LockWaitingSession
from src.pool_router import DatabaseNode, ReplicaRouter
from src.schema_drift_detector import ColumnDefinition, SchemaDriftDetector, TableContract
from src.slow_query_analyzer import QueryTelemetry, SlowQueryAnalyzer
from src.vacuum_optimizer import TableBloatMetrics, VacuumOptimizer


def test_replica_router_write_routing() -> None:
    primary = DatabaseNode("primary", "10.0.0.1", 5432, is_primary=True, replication_lag_ms=0.0, is_healthy=True)
    replica = DatabaseNode("ro_1", "10.0.0.2", 5432, is_primary=False, replication_lag_ms=10.0, is_healthy=True)
    router = ReplicaRouter(primary=primary, replicas=[replica])

    # Writes must always route to primary
    assert router.route_query("INSERT INTO users (email) VALUES ('test@corp.com');") == primary
    assert router.route_query("UPDATE tenants SET is_active = true WHERE id = 1;") == primary
    assert router.route_query("DELETE FROM audit_events WHERE created_at < NOW();") == primary


def test_replica_router_read_routing_and_lag_fallback() -> None:
    primary = DatabaseNode("primary", "10.0.0.1", 5432, is_primary=True, replication_lag_ms=0.0, is_healthy=True)
    lagging_replica = DatabaseNode("ro_lag", "10.0.0.3", 5432, is_primary=False, replication_lag_ms=5000.0, is_healthy=True)
    
    # When replica exceeds allowed lag, route reads to primary safely
    router = ReplicaRouter(primary=primary, replicas=[lagging_replica], max_allowed_lag_ms=1000.0)
    assert router.route_query("SELECT count(*) FROM users;") == primary


def test_backup_engine_checksum_and_pruning() -> None:
    engine = BackupEngine(retention_days=7)
    sample_data = b"PostgreSQL_WAL_Snapshot_Payload_Mock_Data_2026"
    checksum = engine.compute_payload_checksum(sample_data)
    assert len(checksum) == 64

    manifest = engine.generate_snapshot_manifest("prod_db", 1024000, checksum, "0/1500000", "0/1600000")
    assert manifest.database_name == "prod_db"

    # Test retention pruning
    current_time = 1000000000.0
    old_manifest = engine.generate_snapshot_manifest("old_db", 100, "abc", "0/1", "0/2")
    old_manifest.created_at_epoch = current_time - (10 * 86400)  # 10 days old

    retained, expired = engine.prune_expired_snapshots([manifest, old_manifest], current_time=current_time)
    assert len(retained) == 1
    assert len(expired) == 1
    assert expired[0].snapshot_id == old_manifest.snapshot_id


def test_slow_query_analyzer_and_index_advisor() -> None:
    analyzer = SlowQueryAnalyzer(slow_threshold_ms=250.0, min_calls=5)
    metrics = [
        QueryTelemetry(
            query_id="q_slow_1",
            query_text="SELECT * FROM audit_events WHERE tenant_id = 't1' AND action_type = 'LOGIN';",
            calls=20,
            total_exec_time_ms=8000.0,
            mean_exec_time_ms=400.0,
            rows_scanned=50000,
            shared_blks_hit=100,
            shared_blks_read=900,
        ),
        QueryTelemetry(
            query_id="q_fast_2",
            query_text="SELECT id FROM users WHERE id = 'u1';",
            calls=100,
            total_exec_time_ms=200.0,
            mean_exec_time_ms=2.0,
            rows_scanned=100,
            shared_blks_hit=1000,
            shared_blks_read=0,
        ),
    ]

    anomalies = analyzer.identify_slow_queries(metrics)
    assert len(anomalies) == 1
    assert anomalies[0]["query_id"] == "q_slow_1"
    assert anomalies[0]["severity"] == "WARNING"
    assert "idx_audit_events_tenant_id_action_type" in anomalies[0]["recommendation"]


def test_vacuum_optimizer_bloat_detection() -> None:
    optimizer = VacuumOptimizer(bloat_threshold_ratio=0.15, min_dead_tuples=1000)
    tables = [
        TableBloatMetrics(
            schema_name="public",
            table_name="audit_events_2026_q1",
            live_tuples=10000,
            dead_tuples=5000,  # 33.3% dead ratio -> High priority
            total_bytes=52428800,
        ),
        TableBloatMetrics(
            schema_name="public",
            table_name="tenants",
            live_tuples=1000,
            dead_tuples=10,  # < 1% dead ratio -> Healthy
            total_bytes=65536,
        ),
    ]

    actions = optimizer.evaluate_tables(tables)
    assert len(actions) == 1
    assert actions[0]["table"] == "public.audit_events_2026_q1"
    assert actions[0]["priority"] == "HIGH"
    assert "VACUUM (ANALYZE, VERBOSE, INDEX_CLEANUP ON)" in actions[0]["recommended_vacuum_sql"]
    assert "REINDEX TABLE CONCURRENTLY" in actions[0]["recommended_reindex_sql"]


def test_lock_detector_contention_and_termination() -> None:
    detector = LockDetector(alert_threshold_seconds=3.0)
    sessions = [
        LockWaitingSession(
            blocked_pid=1234,
            blocking_pid=5678,
            blocked_query="UPDATE users SET role = 'admin' WHERE id = 'u1';",
            blocking_query="ALTER TABLE users ADD COLUMN phone_v2 VARCHAR(32);",
            lock_mode="AccessExclusiveLock",
            wait_duration_seconds=8.5,
            table_name="public.users",
        ),
        LockWaitingSession(
            blocked_pid=2222,
            blocking_pid=3333,
            blocked_query="SELECT * FROM tenants WHERE id = 't1';",
            blocking_query="SELECT * FROM tenants FOR UPDATE;",
            lock_mode="RowShareLock",
            wait_duration_seconds=0.5,  # Non-blocking transient lock
            table_name="public.tenants",
        ),
    ]

    alerts = detector.evaluate_lock_contention(sessions)
    assert len(alerts) == 1
    assert alerts[0]["blocked_pid"] == 1234
    assert alerts[0]["blocking_pid"] == 5678
    assert alerts[0]["severity"] == "CRITICAL"
    assert "SELECT pg_terminate_backend(5678);" in alerts[0]["recommended_action"]


def test_capacity_planner_forecasting() -> None:
    planner = CapacityPlanner(warning_days_threshold=30.0, critical_days_threshold=7.0)
    tablespaces = [
        TablespaceMetrics(
            tablespace_name="pg_default_nvme",
            total_capacity_gb=1000.0,
            used_capacity_gb=950.0,  # 50 GB free, growing at 10 GB/day -> 5 days to exhaustion (CRITICAL)
            growth_rate_gb_per_day=10.0,
        ),
        TablespaceMetrics(
            tablespace_name="audit_archive_hdd",
            total_capacity_gb=5000.0,
            used_capacity_gb=2000.0,  # 3000 GB free, growing at 5 GB/day -> 600 days (HEALTHY)
            growth_rate_gb_per_day=5.0,
        ),
    ]

    assessments = planner.evaluate_tablespaces(tablespaces)
    assert len(assessments) == 1
    assert assessments[0]["tablespace"] == "pg_default_nvme"
    assert assessments[0]["severity"] == "CRITICAL"
    assert assessments[0]["days_to_exhaustion"] == 5.0
    assert "URGENT" in assessments[0]["recommended_action"]


def test_schema_drift_detector() -> None:
    baseline = {
        "tenants": TableContract(
            table_name="tenants",
            columns={
                "id": ColumnDefinition("id", "UUID", False),
                "tenant_code": ColumnDefinition("tenant_code", "VARCHAR(64)", False),
                "plan_tier": ColumnDefinition("plan_tier", "VARCHAR(32)", False),
            },
            indexes={"idx_tenants_active"},
        )
    }
    detector = SchemaDriftDetector(baseline=baseline)

    # Simulated live schema with a missing column (plan_tier) and missing index
    live_schema = {
        "tenants": TableContract(
            table_name="tenants",
            columns={
                "id": ColumnDefinition("id", "UUID", False),
                "tenant_code": ColumnDefinition("tenant_code", "VARCHAR(64)", False),
            },
            indexes=set(),  # missing idx_tenants_active
        )
    }

    drift_results = detector.audit_live_schema(live_schema)
    assert len(drift_results) == 2
    types = [d["drift_type"] for d in drift_results]
    assert "MISSING_COLUMN" in types
    assert "MISSING_INDEX" in types


def test_failover_sentinel_promotion_election() -> None:
    sentinel = FailoverSentinel(failure_threshold_count=3, max_failover_lag_bytes=1048576)

    # Test failure quorum threshold (3 consecutive missed heartbeats)
    assert sentinel.record_heartbeat(primary_is_alive=False) is False
    assert sentinel.record_heartbeat(primary_is_alive=False) is False
    assert sentinel.record_heartbeat(primary_is_alive=False) is True  # 3rd failure -> triggers failover

    # Test candidate promotion election
    candidates = [
        StandbyCandidate("ro_async_lagging", "10.0.1.10", 5432, replication_lag_bytes=5242880, is_sync_replica=False, is_responsive=True),  # Lag too high (5MB > 1MB)
        StandbyCandidate("ro_sync_candidate", "10.0.1.11", 5432, replication_lag_bytes=1024, is_sync_replica=True, is_responsive=True),      # Sync replica with minimal lag
        StandbyCandidate("ro_async_near_sync", "10.0.1.12", 5432, replication_lag_bytes=512, is_sync_replica=False, is_responsive=True),     # Async replica
    ]

    promoted = sentinel.elect_promotion_candidate(candidates)
    assert promoted.node_name == "ro_sync_candidate"
    assert promoted.is_sync_replica is True

    plan = sentinel.generate_failover_plan("10.0.1.5", promoted)
    assert "pg_promote" in plan["promotion_sql"]
    assert "iptables" in plan["fence_failed_primary_command"]
