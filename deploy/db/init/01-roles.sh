#!/bin/sh
# Runs once, when the data directory is created (docker-entrypoint-initdb.d).
# It does NOT run again for an existing volume; change roles by hand then.
#
#   postgres        superuser: admin and backups, never used by the app
#   nutrilog_owner  owns database and tables, used by migrations only
#   nutrilog_app    the running app: SELECT/INSERT/UPDATE/DELETE, no DDL
set -eu

psql -v ON_ERROR_STOP=1 --username postgres --dbname postgres \
    -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" <<'SQL'
CREATE ROLE nutrilog_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_pw';
CREATE ROLE nutrilog_app   LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_pw';
CREATE DATABASE nutrilog OWNER nutrilog_owner;
REVOKE ALL ON DATABASE nutrilog FROM PUBLIC;
GRANT CONNECT ON DATABASE nutrilog TO nutrilog_app;
SQL

psql -v ON_ERROR_STOP=1 --username postgres --dbname nutrilog <<'SQL'
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO nutrilog_owner;
GRANT USAGE ON SCHEMA public TO nutrilog_app;
-- Tables and sequences that the owner creates later (migrations) become usable
-- by the app automatically.
ALTER DEFAULT PRIVILEGES FOR ROLE nutrilog_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nutrilog_app;
ALTER DEFAULT PRIVILEGES FOR ROLE nutrilog_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO nutrilog_app;
SQL
