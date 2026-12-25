-- SafeStep 2.1 PostgreSQL schema (Neon / Supabase compatible)
-- Non-destructive CREATE IF NOT EXISTS statements mirroring backend/db.py.
-- Apply once to your cloud PostgreSQL database when setting DATABASE_URL.

CREATE TABLE IF NOT EXISTS practice_resources (
    id BIGSERIAL PRIMARY KEY,
    location TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS emergency_broadcasts (
    id BIGSERIAL PRIMARY KEY,
    location TEXT NOT NULL,
    severity TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_broadcasts_active
    ON emergency_broadcasts (status, location, expires_at);

CREATE TABLE IF NOT EXISTS sensor_snapshots (
    id BIGSERIAL PRIMARY KEY,
    location TEXT NOT NULL,
    source TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 0,
    scenario TEXT,
    raw_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_location
    ON sensor_snapshots (location, fetched_at DESC);

CREATE TABLE IF NOT EXISTS plans (
    id BIGSERIAL PRIMARY KEY,
    location TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    primary_hazard TEXT NOT NULL,
    is_demo_indicator INTEGER NOT NULL DEFAULT 0,
    reasons_json TEXT NOT NULL,
    action_ids_json TEXT NOT NULL,
    role_action_ids_json TEXT,
    messages_json TEXT NOT NULL,
    status TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 0,
    scenario TEXT,
    data_source TEXT NOT NULL,
    used_gemini INTEGER NOT NULL DEFAULT 0,
    planner_reason TEXT,
    fallback_reason TEXT,
    template_messages_json TEXT,
    pipeline_steps_json TEXT,
    reviewer_note TEXT,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    published_at TEXT,
    metrics_json TEXT,
    observed_at TEXT,
    expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_plans_location_created
    ON plans (location, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_plans_status
    ON plans (status, created_at DESC);

CREATE TABLE IF NOT EXISTS help_requests (
    id BIGSERIAL PRIMARY KEY,
    location TEXT NOT NULL,
    reporter_name TEXT NOT NULL DEFAULT '',
    contact TEXT,
    need_type TEXT NOT NULL,
    landmark TEXT NOT NULL DEFAULT '',
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    gps_accuracy_m DOUBLE PRECISION,
    reported_at TEXT,
    client_request_id TEXT,
    assigned_volunteer_id TEXT,
    assigned_volunteer_name TEXT,
    assigned_at TEXT,
    assignment_expires_at TEXT,
    volunteer_response TEXT,
    volunteer_responded_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_help_location_status
    ON help_requests (location, status, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id BIGINT,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_created
    ON audit_log (created_at DESC);

CREATE TABLE IF NOT EXISTS monsoon_cache (
    location TEXT PRIMARY KEY,
    monsoon_year INTEGER NOT NULL,
    current_mm DOUBLE PRECISION NOT NULL,
    avg_10yr_mm DOUBLE PRECISION NOT NULL,
    deficit_pct DOUBLE PRECISION NOT NULL,
    years_used INTEGER NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watch_events (
    id BIGSERIAL PRIMARY KEY,
    trigger TEXT NOT NULL,
    location TEXT NOT NULL,
    location_name TEXT NOT NULL,
    previous_risk TEXT,
    new_risk TEXT NOT NULL,
    primary_hazard TEXT NOT NULL,
    plan_id BIGINT,
    what_it_saw TEXT NOT NULL,
    what_it_decided TEXT NOT NULL,
    why TEXT NOT NULL,
    needs_human TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_watch_created
    ON watch_events (created_at DESC);

CREATE TABLE IF NOT EXISTS volunteers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    location TEXT NOT NULL,
    skills_json TEXT NOT NULL,
    consent INTEGER NOT NULL DEFAULT 0,
    verified INTEGER NOT NULL DEFAULT 0,
    revoked INTEGER NOT NULL DEFAULT 0,
    access_token TEXT UNIQUE,
    created_at TEXT NOT NULL,
    verified_at TEXT,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_volunteers_location
    ON volunteers (location, verified, revoked);

CREATE TABLE IF NOT EXISTS community_reports (
    id BIGSERIAL PRIMARY KEY,
    location TEXT NOT NULL,
    report_type TEXT NOT NULL,
    device_id TEXT NOT NULL,
    client_report_id TEXT UNIQUE,
    is_simulated INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'unverified',
    created_at TEXT NOT NULL,
    reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reports_location_status
    ON community_reports (location, status, created_at DESC);

CREATE TABLE IF NOT EXISTS safe_checkins (
    id BIGSERIAL PRIMARY KEY,
    plan_id BIGINT NOT NULL,
    location TEXT NOT NULL,
    device_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (plan_id, device_id)
);
CREATE INDEX IF NOT EXISTS idx_checkins_location
    ON safe_checkins (location, plan_id);
