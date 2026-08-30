# Enterprise Database Disaster Recovery (DR) & High Availability Runbook

This document defines the high-availability architecture, recovery objectives, failover runbooks, and Point-In-Time-Recovery (PITR) procedures for production database clusters.

---

## 1. Service Level Agreements (SLAs) & Recovery Targets

| Metric | Target SLA | Strategy & Mechanism |
| :--- | :--- | :--- |
| **RPO (Recovery Point Objective)** | $\le 5\text{ minutes}$ | Continuous Write-Ahead Logging (WAL) streaming and 16MB segment remote archiving. |
| **RTO (Recovery Time Objective)** | $\le 15\text{ minutes}$ | Automated Patroni/PgBouncer failover + standby replica promotion. |
| **Backup Frequency** | Daily Full + Continuous WAL | Nightly ZSTD physical snapshots + real-time WAL replication to cloud object storage. |
| **Snapshot Retention** | 14 Days Rolling | Automated lifecycle pruning of snapshots older than 14 days. |

---

## 2. Replication Topology & Connection Routing

```mermaid
graph TD
    App["Application Fleet"] --> Pooler["PgBouncer Pooler (:6432)"]
    Pooler -->|"Writes & Transactions"| Primary["Primary DB Node (:5432)"]
    Pooler -->|"Idempotent Reads"| RO1["Read Replica 1 (:5432)"]
    Pooler -->|"Idempotent Reads"| RO2["Read Replica 2 (:5432)"]
    Primary -->|"Streaming Replication"| RO1
    Primary -->|"Streaming Replication"| RO2
    Primary -->|"WAL Archive (16MB)"| S3["Remote WAL Storage (S3/GCS)"]
```

---

## 3. Incident Response & Primary Node Failover Protocol

When a Primary node failure or hardware degradation is detected:

### Step 1: Health Diagnostic & Heartbeat Confirmation
Run the health check tool to confirm node unreachable:
```bash
python scripts/db_healthcheck.py --host primary-db.internal --port 5432
```

### Step 2: Replica Lag & Candidate Verification
Identify the replica with the smallest replication byte lag:
```sql
SELECT application_name, client_addr, state, sync_state,
       pg_wal_lsn_diff(pg_current_wal_lsn(), write_lsn) AS write_lag_bytes
FROM pg_stat_replication;
```

### Step 3: Promote Standby Replica to Primary
On the chosen sync replica:
```bash
pg_ctl promote -D /var/lib/postgresql/data
```

### Step 4: Re-route Connection Pooler
Update `/etc/pgbouncer/pgbouncer.ini` to direct `master_db` to the newly promoted host:
```ini
[databases]
master_db = host=10.0.1.12 port=5432 dbname=production_db auth_user=pgbouncer
```
Reload PgBouncer without dropping active client connections:
```bash
killall -HUP pgbouncer
```

---

## 4. Point-In-Time Recovery (PITR) Execution Runbook

To recover the database state to an exact timestamp before an accidental drop or corruption:

1. Stop PostgreSQL service on target recovery instance:
   ```bash
   systemctl stop postgresql
   ```
2. Restore latest base backup snapshot before incident.
3. Configure `postgresql.conf` recovery parameters:
   ```ini
   restore_command = 'zstd -d -q -c /mnt/wal_archive/%f.zst > %p'
   recovery_target_time = '2026-08-30 13:00:00 UTC'
   recovery_target_action = 'promote'
   ```
4. Create empty trigger file `recovery.signal` in data directory.
5. Start PostgreSQL and monitor replay in `/var/log/postgresql/postgresql.log`.
