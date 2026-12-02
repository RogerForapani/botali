select json_build_object(
  'anp_stations_on_map', (select count(*) from public.stations where source_kind='anp' and status='verified'),
  'anp_priced_stations', (select count(distinct station_id) from public.anp_price_observations),
  'anp_price_observations', (select count(*) from public.anp_price_observations),
  'earliest_collection', (select min(observed_on) from public.anp_price_observations),
  'latest_collection', (select max(observed_on) from public.anp_price_observations),
  'older_week_sample', (
    select json_build_object('station_id', station_id, 'fuel_type_id', fuel_type_id, 'price', price, 'observed_on', observed_on)
    from public.anp_price_observations
    where observed_on < (select max(observed_on) - 5 from public.anp_price_observations)
    order by observed_on desc, station_id
    limit 1
  )
)::text;
