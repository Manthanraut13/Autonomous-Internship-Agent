-- CI / local PostgreSQL shim for Supabase `authenticated` role and `auth.uid()`.
-- NEVER run against production Supabase (where `auth` and `authenticated` already exist).

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        CREATE ROLE authenticated NOLOGIN;
    END IF;
END
$$;

CREATE SCHEMA IF NOT EXISTS auth;

CREATE OR REPLACE FUNCTION auth.uid()
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
    SELECT NULLIF(
        (NULLIF(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'),
        ''
    )::uuid;
$$;

GRANT USAGE ON SCHEMA public TO authenticated;
GRANT USAGE ON SCHEMA auth TO authenticated;
GRANT EXECUTE ON FUNCTION auth.uid() TO authenticated;
