#!/usr/bin/env python3
"""Prepare a guarded import of ANP observations without community authorship.

Accepts ANP's per-station semicolon CSV files or the weekly XLSX workbook.
"""

import argparse
import csv
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

from prepare_anp_first_wave import sql


FUELS = {"GASOLINA": "gasolina", "GASOLINA COMUM": "gasolina",
         "GASOLINA ADITIVADA": "gasolina_aditivada", "ETANOL": "etanol",
         "DIESEL S10": "diesel_s10", "DIESEL S500": "diesel_s500", "GNV": "gnv"}
SOURCE = "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/arquivos-precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas"


def source_rows(path: Path):
    if path.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook
        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet = workbook.active
        try:
            rows = sheet.values
            header = next(row for row in rows if row[0] == "CNPJ" and row[11] == "PRODUTO")
            if header[13:15] != ("PREÇO DE REVENDA", "DATA DA COLETA"):
                raise RuntimeError(f"Unrecognized ANP weekly workbook: {path}")
            for row in rows:
                if row[0] is None:
                    continue
                cnpj = str(row[0]).zfill(14)
                observed = row[14]
                if isinstance(observed, datetime):
                    observed = observed.date()
                yield cnpj, str(row[11] or ""), observed, row[13]
        finally:
            workbook.close()
    else:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";")
            required = {"CNPJ da Revenda", "Produto", "Data da Coleta", "Valor de Venda"}
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise RuntimeError(f"Unrecognized ANP price columns: {path}")
            for row in reader:
                yield row["CNPJ da Revenda"], row["Produto"], row["Data da Coleta"], row["Valor de Venda"]


def load(paths: list[Path]) -> tuple[list[tuple[str, str, date, Decimal, str]], dict]:
    observations = {}
    counts = {"read": 0, "unsupported_product": 0, "invalid": 0}
    for path in paths:
        for raw_cnpj, product, collection_date, sale_price in source_rows(path):
            counts["read"] += 1
            fuel = FUELS.get(product.strip().upper())
            if not fuel:
                counts["unsupported_product"] += 1
                continue
            cnpj = re.sub(r"\D", "", str(raw_cnpj))
            try:
                observed = collection_date if isinstance(collection_date, date) else datetime.strptime(str(collection_date).strip(), "%d/%m/%Y").date()
                price = Decimal(str(sale_price).strip().replace(",", "."))
            except (ValueError, InvalidOperation):
                counts["invalid"] += 1
                continue
            if len(cnpj) != 14 or not Decimal("0.5") <= price <= Decimal("30") or observed > date.today():
                counts["invalid"] += 1
                continue
            key = (cnpj, fuel, observed)
            if key in observations and observations[key][3] != price:
                raise RuntimeError(f"Conflicting observations for {cnpj}/{fuel}/{observed}")
            observations[key] = (cnpj, fuel, observed, price, path.name)
    if counts["invalid"] or not observations:
        raise RuntimeError(f"Invalid or empty ANP price input: {counts}")
    return sorted(observations.values()), counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--allow-stale-preview", action="store_true")
    parser.add_argument("--max-age-days", type=int, default=35)
    parser.add_argument("--commit", action="store_true")
    args = parser.parse_args()
    rows, counts = load(args.inputs)
    if not 1 <= args.max_age_days <= 365:
        raise RuntimeError("Maximum observation age must be between 1 and 365 days")
    oldest_allowed = date.today() - timedelta(days=args.max_age_days)
    rows = [row for row in rows if row[2] >= oldest_allowed]
    if not rows:
        raise RuntimeError("No ANP observations within the allowed age window")
    latest = max(row[2] for row in rows)
    if latest < date.today() - timedelta(days=14) and not args.allow_stale_preview:
        raise RuntimeError(f"ANP price snapshot too old: latest collection {latest}")
    if args.commit and args.allow_stale_preview:
        raise RuntimeError("Cannot commit stale preview")
    parts = ["\\set ON_ERROR_STOP on", "begin;", "set local lock_timeout='10s';",
             "create temp table anp_price_stage(cnpj text,fuel_code text,observed_on date,price numeric(6,3),source_file text) on commit drop;",
             "insert into anp_price_stage values"]
    parts.append(",\n".join("(" + ",".join((sql(cnpj), sql(fuel), sql(observed.isoformat()) + "::date", str(price), sql(filename))) + ")" for cnpj, fuel, observed, price, filename in rows) + ";")
    parts += [f"do $$ begin if (select count(*) from anp_price_stage)<>{len(rows)} or (select count(distinct (cnpj,fuel_code,observed_on)) from anp_price_stage)<>{len(rows)} then raise exception 'ANP price snapshot mismatch'; end if; end $$;",
              "select json_build_object('source_rows',(select count(*) from anp_price_stage),'matched',(select count(*) from anp_price_stage p join public.station_import_sources s on s.provider='ANP' and s.cnpj=p.cnpj join public.fuel_types f on f.code=p.fuel_code),'unmatched',(select count(*) from anp_price_stage p where not exists(select 1 from public.station_import_sources s where s.provider='ANP' and s.cnpj=p.cnpj)),'covered_stations',(select count(distinct s.station_id) from anp_price_stage p join public.station_import_sources s on s.provider='ANP' and s.cnpj=p.cnpj),'newly_priced_stations',(select count(distinct s.station_id) from anp_price_stage p join public.station_import_sources s on s.provider='ANP' and s.cnpj=p.cnpj where not exists(select 1 from public.anp_price_observations a where a.station_id=s.station_id)))::text;"]
    if args.commit:
        parts += ["insert into public.anp_price_observations(station_id,fuel_type_id,observed_on,price,source_url,source_file) select s.station_id,f.id,p.observed_on,p.price," + sql(SOURCE) + ",p.source_file from (select distinct on (cnpj,fuel_code) * from anp_price_stage order by cnpj,fuel_code,observed_on desc) p join public.station_import_sources s on s.provider='ANP' and s.cnpj=p.cnpj join public.fuel_types f on f.code=p.fuel_code on conflict(station_id,fuel_type_id) do update set price=excluded.price,observed_on=excluded.observed_on,source_url=excluded.source_url,source_file=excluded.source_file,imported_at=now() where excluded.observed_on>=public.anp_price_observations.observed_on;",
                  "select json_build_object('latest_observation',(select max(observed_on) from public.anp_price_observations),'observations',(select count(*) from public.anp_price_observations))::text;"]
    parts.append("commit;" if args.commit else "rollback;")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"Read {counts['read']} rows; {len(rows)} supported observations within {args.max_age_days} days; {counts['unsupported_product']} unsupported products; latest {latest}; output {args.output}; commit={args.commit}")


if __name__ == "__main__":
    main()
