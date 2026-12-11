-- S01 schema additions, applied by the backend at startup (idempotent).
-- S01 shared contract (M1): upgrade databases created before S01 so the new
-- humidity, occupancy and power metrics pass the telemetry_events checks.
-- Idempotent: runs on every backend start and changes nothing once applied.
DO $$
BEGIN
    IF to_regclass('public.telemetry_events') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.telemetry_events'::regclass
          AND conname = 'telemetry_events_metric_check'
          AND pg_get_constraintdef(oid) LIKE '%occupancy%'
    ) THEN
        ALTER TABLE telemetry_events DROP CONSTRAINT IF EXISTS telemetry_events_metric_check;
        ALTER TABLE telemetry_events DROP CONSTRAINT IF EXISTS telemetry_events_check;
        ALTER TABLE telemetry_events DROP CONSTRAINT IF EXISTS telemetry_events_value_check;
        ALTER TABLE telemetry_events ADD CONSTRAINT telemetry_events_metric_check
            CHECK (metric IN ('temperature', 'pm25', 'smoke', 'leak', 'humidity', 'occupancy', 'power'));
        ALTER TABLE telemetry_events ADD CONSTRAINT telemetry_events_value_check CHECK (
            (metric IN ('temperature', 'pm25', 'humidity', 'power')
             AND numeric_value IS NOT NULL AND boolean_value IS NULL)
            OR (metric IN ('smoke', 'leak', 'occupancy')
             AND numeric_value IS NULL AND boolean_value IS NOT NULL));
    END IF;
END $$;

-- US-03 / US-05 (M3): automation and schedule decisions with UTC timestamps.
CREATE TABLE IF NOT EXISTS automation_decisions (
    decision_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    decided_at   TIMESTAMPTZ NOT NULL,
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    rule_id      TEXT NOT NULL CHECK (rule_id ~ '^US-0[1-9]$'),
    device_id    TEXT NOT NULL,
    room         TEXT,
    value        BOOLEAN NOT NULL,
    outcome      TEXT NOT NULL CHECK (outcome IN ('sent', 'send_failed', 'unchanged', 'overridden')),
    reason       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_automation_decisions_time ON automation_decisions (decided_at DESC);
