-- Отдельные записи контрольных заявок; таблица настоящих заявок только для демостенда.
CREATE TABLE IF NOT EXISTS canary_attempts (
    id text PRIMARY KEY,
    mode text NOT NULL CHECK (mode IN ('http','browser')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS canary_leads (
    id text PRIMARY KEY REFERENCES canary_attempts(id),
    mode text NOT NULL CHECK (mode IN ('http','browser')),
    smtp_code integer,
    status text NOT NULL DEFAULT 'recorded',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS demo_real_leads (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    phone text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
