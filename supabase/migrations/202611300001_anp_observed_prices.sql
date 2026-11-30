-- Official weekly observations are separate from community submissions. They
-- cannot grant points, create confirmations, or trigger community price alerts.
begin;

create table public.anp_price_observations (
  station_id uuid not null references public.stations(id) on delete cascade,
  fuel_type_id uuid not null references public.fuel_types(id),
  observed_on date not null,
  price numeric(6,3) not null check (price between 0.5 and 30),
  source_url text not null,
  source_file text not null,
  imported_at timestamptz not null default now(),
  primary key (station_id, fuel_type_id)
);
alter table public.anp_price_observations enable row level security;
revoke all on public.anp_price_observations from public, anon, authenticated;

create function public.anp_prices_for_stations(target_station_ids uuid[])
returns table (station_id uuid, fuel_code text, price numeric,
               observed_on date, source_url text)
language sql stable security definer set search_path = '' as $$
  with visible_stations as (
    select s.id from public.stations s
    where s.id = any(coalesce(target_station_ids, '{}'::uuid[]))
      and (s.status = 'verified' or s.created_by = (select auth.uid())
           or (select private.is_moderator()))
    limit 500
  )
  select p.station_id, f.code, p.price, p.observed_on, p.source_url
  from public.anp_price_observations p
  join visible_stations v on v.id = p.station_id
  join public.fuel_types f on f.id = p.fuel_type_id;
$$;
revoke execute on function public.anp_prices_for_stations(uuid[]) from public;
grant execute on function public.anp_prices_for_stations(uuid[]) to anon, authenticated;

commit;
