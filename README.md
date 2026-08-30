# DBA Master Toolkit 🛡️📊

Enterprise Database Administration, Performance Tuning, Replication Management & Disaster Recovery Suite.

Designed for high-throughput relational databases (PostgreSQL / MySQL) and distributed storage engines.

---

## 🚀 Features

- **Schema Architecture & Partitioning:** Range-partitioned telemetry tables, composite & partial indexing, GIN query optimization.
- **Connection Pooling & Read/Write Routing:** PgBouncer configuration and intelligent replica load balancing.
- **Automated Backup & PITR:** Point-In-Time Recovery orchestration, WAL segment archiving, and AES-256 encrypted snapshots.
- **Slow Query & Index Advisor:** Telemetry parser for `pg_stat_statements` with automated bottleneck & sequential scan detection.
- **DBA Disaster Recovery Runbook:** Comprehensive SLA benchmarks (RPO $\le 5$ min, RTO $\le 15$ min), failover checklists, and health check monitoring.

---

## 📁 Repository Structure

```
├── schema/                 # Production DDL, migrations, and partition managers
├── config/                 # Engine tuning parameters (postgresql.conf, pgbouncer.ini)
├── src/                    # Python DBA utilities & connection pool managers
├── scripts/                # Backup, PITR restore, and health check automation
├── docs/                   # DBA operational runbooks & disaster recovery SLAs
└── tests/                  # Automated verification test suite
```

---

## 🛠️ Quickstart

```bash
# Run database health check & replication audit
python scripts/db_healthcheck.py --host localhost --port 5432

# Execute slow query diagnostic
python src/slow_query_analyzer.py --sample-file fixtures/slow_queries.log
```
