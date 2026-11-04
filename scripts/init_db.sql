-- Initialize non-superuser application role for SmartAP
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartap_app') THEN
        CREATE ROLE smartap_app WITH LOGIN PASSWORD 'smartap_app_pass';
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO smartap_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartap_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartap_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO smartap_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO smartap_app;
