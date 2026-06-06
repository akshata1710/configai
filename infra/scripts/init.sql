-- Enable pgvector for RAG embeddings
CREATE EXTENSION IF NOT EXISTS vector;

-- ── Config Service Tables ──────────────────────────────

CREATE TABLE IF NOT EXISTS services (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(100) UNIQUE NOT NULL,
    description TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS configs (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    service_id  UUID REFERENCES services(id) ON DELETE CASCADE,
    environment VARCHAR(20) NOT NULL CHECK (environment IN ('dev', 'staging', 'prod')),
    key         VARCHAR(200) NOT NULL,
    value       TEXT NOT NULL,
    version     INTEGER NOT NULL DEFAULT 1,
    is_active   BOOLEAN DEFAULT TRUE,
    author      VARCHAR(100),
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (service_id, environment, key, version)
);

CREATE TABLE IF NOT EXISTS feature_flags (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    service_id   UUID REFERENCES services(id) ON DELETE CASCADE,
    flag_key     VARCHAR(200) NOT NULL,
    enabled      BOOLEAN DEFAULT FALSE,
    rollout_pct  INTEGER DEFAULT 0 CHECK (rollout_pct BETWEEN 0 AND 100),
    environment  VARCHAR(20) NOT NULL,
    updated_at   TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (service_id, flag_key, environment)
);

CREATE TABLE IF NOT EXISTS config_audit (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    config_id   UUID REFERENCES configs(id),
    action      VARCHAR(20) NOT NULL,
    old_value   TEXT,
    new_value   TEXT,
    author      VARCHAR(100),
    changed_at  TIMESTAMPTZ DEFAULT NOW()
);

-- ── Metrics Service Tables ─────────────────────────────

CREATE TABLE IF NOT EXISTS metrics (
    time        TIMESTAMPTZ NOT NULL,
    service     VARCHAR(100) NOT NULL,
    metric_name VARCHAR(200) NOT NULL,
    value       DOUBLE PRECISION NOT NULL,
    labels      JSONB DEFAULT '{}'
);

-- TimescaleDB hypertable (if extension available, else regular table)
-- SELECT create_hypertable('metrics', 'time', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_metrics_service_time
    ON metrics (service, time DESC);

CREATE TABLE IF NOT EXISTS alert_rules (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    service       VARCHAR(100) NOT NULL,
    metric_name   VARCHAR(200) NOT NULL,
    condition     VARCHAR(10) NOT NULL CHECK (condition IN ('gt', 'lt', 'eq')),
    threshold     DOUBLE PRECISION NOT NULL,
    severity      VARCHAR(10) DEFAULT 'warning' CHECK (severity IN ('info', 'warning', 'critical')),
    webhook_url   TEXT,
    enabled       BOOLEAN DEFAULT TRUE,
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS alerts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id     UUID REFERENCES alert_rules(id),
    service     VARCHAR(100) NOT NULL,
    metric_name VARCHAR(200) NOT NULL,
    value       DOUBLE PRECISION NOT NULL,
    severity    VARCHAR(10),
    resolved    BOOLEAN DEFAULT FALSE,
    fired_at    TIMESTAMPTZ DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);

-- ── RAG Service Tables ─────────────────────────────────

CREATE TABLE IF NOT EXISTS incidents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title       VARCHAR(500) NOT NULL,
    description TEXT NOT NULL,
    service     VARCHAR(100),
    severity    VARCHAR(10),
    root_cause  TEXT,
    resolution  TEXT,
    occurred_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- pgvector column: 1536 dims for text-embedding-3-small, 768 for smaller models
CREATE TABLE IF NOT EXISTS incident_embeddings (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    incident_id  UUID REFERENCES incidents(id) ON DELETE CASCADE,
    content      TEXT NOT NULL,
    embedding    vector(1536),
    created_at   TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_incident_embeddings_vector
    ON incident_embeddings
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- ── Seed data ──────────────────────────────────────────

INSERT INTO services (name, description) VALUES
    ('payments-api',   'Payment processing microservice'),
    ('auth-service',   'JWT authentication service'),
    ('order-service',  'Order management service'),
    ('notifications',  'Email and push notification service')
ON CONFLICT (name) DO NOTHING;

INSERT INTO incidents (title, description, service, severity, root_cause, resolution, occurred_at) VALUES
    (
        'payments-api p99 latency spike to 4s',
        'P99 latency on /v1/payments/process jumped from 120ms to 4000ms lasting 23 minutes. 800 requests timed out.',
        'payments-api', 'critical',
        'PostgreSQL connection pool exhausted due to a missing index on transactions table causing full table scans under load.',
        'Added composite index on (user_id, created_at). Pool size increased from 10 to 25. Latency returned to 95ms.',
        NOW() - INTERVAL '15 days'
    ),
    (
        'auth-service 502 errors during deploy',
        '8% error rate on /auth/token for 4 minutes during rolling deploy. 1200 users saw login failures.',
        'auth-service', 'critical',
        'Rolling deploy did not wait for readiness probe. New pods received traffic before JWT signing key was loaded from env.',
        'Added initialDelaySeconds: 15 to readiness probe. Deploy pipeline now waits for rollout completion.',
        NOW() - INTERVAL '30 days'
    ),
    (
        'order-service high memory — OOMKilled',
        'order-service pod OOMKilled 3 times in 2 hours. Memory grew from 256MB to 1.8GB.',
        'order-service', 'warning',
        'Unbounded in-memory cache for product catalog. Cache grew with each unique product ID query, no eviction policy.',
        'Replaced in-memory HashMap with Redis cache, TTL 300s, max 10k keys. Memory stabilised at 310MB.',
        NOW() - INTERVAL '7 days'
    )
ON CONFLICT DO NOTHING;
