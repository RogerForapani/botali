#!/usr/bin/env bash
set -euo pipefail
IFS= read -r -s PGPASSWORD
PGPASSWORD="${PGPASSWORD%$'\r'}"
export PGPASSWORD
trap 'unset PGPASSWORD' EXIT
certificate="${HOME}/.postgresql/supabase-prod-ca.crt"
connection="host=db.phsvoeljsaksglqrpstm.supabase.co port=5432 dbname=postgres user=postgres sslmode=verify-full sslrootcert=${certificate} connect_timeout=20"
psql -X -q -A -t -v ON_ERROR_STOP=1 --dbname="$connection" <<'SQL'
select json_build_object(
  'anp_source_table', to_regclass('public.station_import_sources'),
  'anp_catalog_table', to_regclass('public.anp_station_catalog'),
  'anp_price_table', to_regclass('public.anp_price_observations'),
  'stations', (select count(*) from public.stations),
  'source_kind_column', (select count(*) from information_schema.columns where table_schema='public' and table_name='stations' and column_name='source_kind'),
  'anp_stations', (select count(*) from public.stations where source_kind='anp'),
  'anp_sources', (select count(*) from public.station_import_sources),
  'anp_catalog', (select count(*) from public.anp_station_catalog),
  'anp_price_observations', (select count(*) from public.anp_price_observations),
  'anp_priced_stations', (select count(distinct station_id) from public.anp_price_observations),
  'latest_anp_collection', (select max(observed_on) from public.anp_price_observations),
  'database_bytes', pg_database_size(current_database()),
  'latest_migration', (select max(version) from supabase_migrations.schema_migrations)
)::text;
set role anon;
\timing on
select json_build_object('sao_paulo_10km_first_page', count(*))::text
from public.nearby_stations_v3(-23.55,-46.63,10000,200,0);
select json_build_object('anon_sample_rows', count(*),
  'latest_collection', max(observed_on))::text
from public.anp_prices_for_stations(array(
  select id from public.stations where source_kind='anp' and status='verified' order by id limit 200
));
SQL
