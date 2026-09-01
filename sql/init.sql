-- =============================================================================
-- CLVForge – Database Initialisation
-- Run order: 01 (this file)
-- Creates extensions and sets up the database baseline.
-- =============================================================================

-- Enable useful extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_stat_statements";
CREATE EXTENSION IF NOT EXISTS "btree_gin";

-- Application role (least-privilege runtime user)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'clvforge_app') THEN
        CREATE ROLE clvforge_app WITH LOGIN PASSWORD 'clvforge_app_secret' NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

-- Grant connect on the database
GRANT CONNECT ON DATABASE clvforge TO clvforge_app;

-- Schema for all CLVForge objects
CREATE SCHEMA IF NOT EXISTS clv AUTHORIZATION clvforge_app;

-- Allow app role to use and create in the clv schema
GRANT USAGE  ON SCHEMA clv TO clvforge_app;
GRANT CREATE ON SCHEMA clv TO clvforge_app;

-- Default privileges: future tables & sequences auto-granted to app role
ALTER DEFAULT PRIVILEGES IN SCHEMA clv
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO clvforge_app;

ALTER DEFAULT PRIVILEGES IN SCHEMA clv
    GRANT USAGE, SELECT ON SEQUENCES TO clvforge_app;

-- Set default search path
ALTER DATABASE clvforge SET search_path TO clv, public;
