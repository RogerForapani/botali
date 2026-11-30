#!/usr/bin/env python3
"""Build state-sized, reversible ANP imports from a verified national snapshot.

The generated SQL never changes an existing station or creates a community
price. Records without a reliable map point remain in the private ANP catalog.
"""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from prepare_anp_first_wave import name, sql
from prepare_anp_mg_full_import import BRANDS, fuel_codes


SOURCE = "https://revendedoresapi.anp.gov.br/v1/combustivel"
STATES = set("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split())


def point(row: dict[str, str]) -> tuple[float, float] | None:
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
    except ValueError:
        return None
    return (lat, lon) if -34 < lat < 6 and -74 < lon < -34 else None


def imported_name(row: dict[str, str]) -> str:
    return name(row["legal_name"])


def stage_value(row: dict[str, str], shared: bool) -> str:
    coords = point(row)
    codes = fuel_codes(row["fuel_products"])
    brand = BRANDS.get(row["brand"], row["brand"].title()) or "Independente"
    date = None
    if row["coordinate_obtained_at"]:
        date = datetime.strptime(row["coordinate_obtained_at"], "%d/%m/%Y").date().isoformat()
    reason = ("sem_coordenadas" if coords is None else
              "coordenada_compartilhada" if shared else
              "sem_combustivel_rodoviario" if not codes else None)
    fields = [
        sql(str(uuid5(NAMESPACE_URL, "botali:anp:" + row["cnpj"]))) + "::uuid",
        sql(row["anp_simp"]), sql(row["cnpj"]), sql(row["anp_authorization"]),
        sql(imported_name(row)), sql(brand), sql(row["address"].title()),
        sql(row["neighborhood"].title()), sql(row["city"].title()),
        sql(row["state"]), sql(row["postal_code"]),
        str(coords[0]) if coords else "null", str(coords[1]) if coords else "null",
        row["coordinate_accuracy_m"] or "null",
        sql(date) + "::date" if date else "null",
        "array[" + ",".join(sql(code) for code in codes) + "]::text[]",
        sql(json.dumps(row, ensure_ascii=False, sort_keys=True)) + "::jsonb",
        sql(row["retrieved_at_utc"]) + "::timestamptz",
        sql(reason) if reason else "null",
    ]
    return "(" + ",".join(fields) + ")"


def statements(state: str, rows: list[dict[str, str]], repeated: Counter,
               dry_run: bool) -> str:
    parts = ["\\set ON_ERROR_STOP on", "begin;", "set local lock_timeout='10s';",
             "create temp table anp_stage (id uuid, simp text, cnpj text, anp_authorization text, name text, brand text, address text, neighborhood text, city text, state text, postal_code text, latitude double precision, longitude double precision, accuracy numeric, obtained_on date, fuel_codes text[], source_record jsonb, retrieved_at_utc timestamptz, review_reason text) on commit drop;",
             "insert into anp_stage values",
             ",\n".join(stage_value(row, bool(point(row) and repeated[point(row)] > 1)) for row in rows) + ";",
             f"do $$ begin if (select count(*) from anp_stage)<>{len(rows)} or (select count(distinct cnpj) from anp_stage)<>{len(rows)} or exists(select 1 from anp_stage where state<>{sql(state)}) then raise exception 'ANP state snapshot mismatch'; end if; end $$;",
             "create temp table anp_eligible on commit drop as select w.* from anp_stage w where w.review_reason is null and not exists (select 1 from public.station_import_sources src where src.provider='ANP' and src.cnpj=w.cnpj) and not exists (select 1 from public.stations s where s.source_kind='community' and s.status<>'rejected' and extensions.st_dwithin(s.location,extensions.st_setsrid(extensions.st_makepoint(w.longitude,w.latitude),4326)::extensions.geography,50));",
             "select json_build_object('state'," + sql(state) + ",'snapshot',(select count(*) from anp_stage),'eligible_new',(select count(*) from anp_eligible),'already_imported',(select count(*) from anp_stage w join public.station_import_sources src on src.provider='ANP' and src.cnpj=w.cnpj),'needs_review',(select count(*) from anp_stage where review_reason is not null),'near_community',(select count(*) from anp_stage w where w.review_reason is null and exists(select 1 from public.stations s where s.source_kind='community' and s.status<>'rejected' and extensions.st_dwithin(s.location,extensions.st_setsrid(extensions.st_makepoint(w.longitude,w.latitude),4326)::extensions.geography,50))))::text;",
             ]
    if not dry_run:
        parts += [
            "insert into public.station_brands(name,operator_name) select distinct brand,'Cadastro ANP' from anp_eligible on conflict(name) do nothing;",
            "insert into public.stations(id,name,brand_id,latitude,longitude,address,neighborhood,city,state,postal_code,status,created_by,source_kind) select w.id,w.name,b.id,w.latitude,w.longitude,w.address,w.neighborhood,w.city,w.state,nullif(w.postal_code,''),'verified',null,'anp' from anp_eligible w join public.station_brands b on b.name=w.brand;",
            "insert into public.station_import_sources(station_id,provider,external_id,cnpj,anp_authorization,source_url,coordinate_accuracy_m,coordinate_obtained_on,coordinate_reviewed) select id,'ANP',simp,cnpj,anp_authorization," + sql(SOURCE) + ",accuracy,obtained_on,false from anp_eligible;",
            "insert into public.station_fuels(station_id,fuel_type_id) select w.id,f.id from anp_eligible w cross join lateral unnest(w.fuel_codes) code(name) join public.fuel_types f on f.code=code.name;",
            "insert into public.anp_station_catalog(cnpj,simp,source_record,retrieved_at_utc,review_reason) select cnpj,simp,source_record,retrieved_at_utc,review_reason from anp_stage on conflict(cnpj) do update set simp=excluded.simp,source_record=excluded.source_record,retrieved_at_utc=excluded.retrieved_at_utc,review_reason=excluded.review_reason;",
            "update public.anp_station_catalog c set station_id=src.station_id,review_reason=null from public.station_import_sources src join anp_stage w on w.cnpj=src.cnpj where src.provider='ANP' and c.cnpj=w.cnpj;",
            "update public.anp_station_catalog c set review_reason='revisar_possivel_duplicidade' from anp_stage w where c.cnpj=w.cnpj and c.station_id is null and w.review_reason is null;",
            "do $$ begin if (select count(*) from public.anp_station_catalog c join anp_stage w on w.cnpj=c.cnpj)<>(select count(*) from anp_stage) or exists(select 1 from public.price_submissions p join anp_eligible w on w.id=p.station_id) then raise exception 'ANP import verification failed'; end if; end $$;",
        ]
    parts.append("rollback;" if dry_run else "commit;")
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    with args.snapshot.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=";"))
    if not 30000 <= len(rows) <= 100000 or len({r["cnpj"] for r in rows}) != len(rows) or {r["state"] for r in rows} != STATES:
        raise RuntimeError("ANP national snapshot is incomplete")
    repeated = Counter(p for row in rows if (p := point(row)))
    by_state: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        by_state[row["state"]].append(row)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for state, state_rows in sorted(by_state.items()):
        path = args.output_dir / f"anp_{state.lower()}_{'preview' if args.dry_run else 'import'}.sql"
        path.write_text(statements(state, state_rows, repeated, args.dry_run), encoding="utf-8")
        print(f"{state}: {len(state_rows)} source rows, {sum(point(row) is not None for row in state_rows)} with coordinates -> {path}")


if __name__ == "__main__":
    main()
