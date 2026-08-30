-- ==============================================================================
-- DBA Master Toolkit: Enterprise Relational Schema with Partitioning & Indexes
-- Engine: PostgreSQL 15+
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_stat_statements";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Multi-Tenant Master Entity
CREATE TABLE IF NOT EXISTS tenants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_code VARCHAR(64) UNIQUE NOT NULL,
    organization_name VARCHAR(255) NOT NULL,
    plan_tier VARCHAR(32) NOT NULL DEFAULT 'enterprise' CHECK (plan_tier IN ('starter', 'growth', 'enterprise')),
    max_connections_limit INT NOT NULL DEFAULT 50,
    storage_quota_mb INT NOT NULL DEFAULT 102400,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_tenants_active ON tenants(is_active) WHERE is_active = TRUE;

-- 2. Tenant Users
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email VARCHAR(255) NOT NULL,
    phone_masked VARCHAR(32),
    role VARCHAR(32) NOT NULL DEFAULT 'developer' CHECK (role IN ('admin', 'dba', 'developer', 'viewer')),
    is_suspended BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_tenant_user_email UNIQUE (tenant_id, email)
);

CREATE INDEX idx_users_tenant_role ON users(tenant_id, role);

-- 3. Database Instances Telemetry Registry
CREATE TABLE IF NOT EXISTS database_nodes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cluster_name VARCHAR(64) NOT NULL,
    node_role VARCHAR(16) NOT NULL CHECK (node_role IN ('primary', 'replica_sync', 'replica_async')),
    host_address INET NOT NULL,
    port INT NOT NULL DEFAULT 5432,
    replication_lag_bytes BIGINT DEFAULT 0,
    is_healthy BOOLEAN NOT NULL DEFAULT TRUE,
    last_heartbeat TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_nodes_cluster_role ON database_nodes(cluster_name, node_role) WHERE is_healthy = TRUE;

-- 4. High-Volume Audit Trail: Declarative Range Partitioning by Timestamp
CREATE TABLE IF NOT EXISTS audit_events (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    actor_user_id UUID,
    action_type VARCHAR(64) NOT NULL,
    target_resource VARCHAR(128) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address INET,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

-- Partitions for 2026 Quarters
CREATE TABLE audit_events_2026_q1 PARTITION OF audit_events
    FOR VALUES FROM ('2026-01-01 00:00:00+00') TO ('2026-04-01 00:00:00+00');

CREATE TABLE audit_events_2026_q2 PARTITION OF audit_events
    FOR VALUES FROM ('2026-04-01 00:00:00+00') TO ('2026-07-01 00:00:00+00');

CREATE TABLE audit_events_2026_q3 PARTITION OF audit_events
    FOR VALUES FROM ('2026-07-01 00:00:00+00') TO ('2026-10-01 00:00:00+00');

CREATE TABLE audit_events_2026_q4 PARTITION OF audit_events
    FOR VALUES FROM ('2026-10-01 00:00:00+00') TO ('2027-01-01 00:00:00+00');

-- 5. Compound & GIN Indexes for Partitioned Collection
CREATE INDEX idx_audit_tenant_action ON audit_events(tenant_id, action_type, created_at DESC);
CREATE INDEX idx_audit_metadata_gin ON audit_events USING GIN (metadata);
