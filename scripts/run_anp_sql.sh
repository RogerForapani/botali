#!/usr/bin/env bash
set -euo pipefail
sql_file="${1:?Informe SQL}"
[[ -r "$sql_file" ]] || { echo 'SQL ausente' >&2; exit 1; }
IFS= read -r -s PGPASSWORD
PGPASSWORD="${PGPASSWORD%$'\r'}"
export PGPASSWORD
trap 'unset PGPASSWORD' EXIT
certificate="${HOME}/.postgresql/supabase-prod-ca.crt"
connection="host=db.phsvoeljsaksglqrpstm.supabase.co port=5432 dbname=postgres user=postgres sslmode=verify-full sslrootcert=${certificate} connect_timeout=20"
psql -X -q -A -t -v ON_ERROR_STOP=1 --dbname="$connection" -f "$sql_file"
