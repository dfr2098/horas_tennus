#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv probe_password PROBE_PASSWORD
CREATE ROLE attendance_probe LOGIN PASSWORD :'probe_password';
ALTER ROLE attendance_probe SET default_transaction_read_only = on;
SQL
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_password APP_PASSWORD
ALTER ROLE attendance_app LOGIN PASSWORD :'app_password';
SQL
