#!/usr/bin/env python3
"""Download a dated, reproducible ANP fuel-station snapshot without credentials."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.request import Request, urlopen


API = "https://revendedoresapi.anp.gov.br/v1/combustivel"
FIELDS = ["anp_simp", "cnpj", "anp_authorization", "legal_name", "brand",
          "address", "neighborhood", "city", "state", "postal_code",
          "latitude", "longitude", "coordinate_accuracy_m",
          "coordinate_obtained_at", "fuel_products", "retrieved_at_utc"]


def fetch(page: int) -> dict:
    request = Request(f"{API}?numeropagina={page}", headers={"Accept": "application/json"})
    with urlopen(request, timeout=90) as response:
        payload = json.load(response)
    if not payload.get("succeeded") or not isinstance(payload.get("data"), list):
        raise RuntimeError(f"ANP page {page} failed")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--registry", type=Path, help="Official ANP CSV, used for CNPJ coverage check")
    args = parser.parse_args()
    first = fetch(1)
    meta = first["searchPageFilter"]
    pages = int(meta["totalPagina"])
    expected = int(meta["totalRegistro"])
    if pages < 1 or pages > 30 or expected < 30000 or expected > 100000:
        raise RuntimeError(f"Unexpected ANP inventory: {meta}")
    fetched_at = datetime.now(timezone.utc).isoformat()
    records = []
    for page in range(1, pages + 1):
        result = first if page == 1 else fetch(page)
        page_meta = result["searchPageFilter"]
        if int(page_meta["numeroPagina"]) != page or int(page_meta["totalRegistro"]) != expected:
            raise RuntimeError(f"ANP inventory changed while fetching page {page}")
        records.extend(result["data"])
        print(f"Fetched {page}/{pages}: {len(records)} records", flush=True)
    by_cnpj = {str(row.get("cnpj", "")): row for row in records}
    if len(records) != expected or len(by_cnpj) != expected or any(len(cnpj) != 14 or not cnpj.isdigit() for cnpj in by_cnpj):
        raise RuntimeError("Incomplete or duplicate ANP API snapshot")
    if args.registry:
        with args.registry.open(encoding="utf-8-sig", newline="") as stream:
            registry = {row["CNPJ"] for row in csv.DictReader(stream, delimiter=";")}
        if registry != set(by_cnpj):
            raise RuntimeError(f"ANP API/CSV CNPJ mismatch: API-only={len(set(by_cnpj)-registry)}, CSV-only={len(registry-set(by_cnpj))}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter=";")
        writer.writeheader()
        for cnpj, row in sorted(by_cnpj.items()):
            writer.writerow({
                "anp_simp": row.get("codigoSIMP") or "",
                "cnpj": cnpj,
                "anp_authorization": row.get("autorizacao") or "",
                "legal_name": row.get("razaoSocial") or "",
                "brand": row.get("distribuidora") or "",
                "address": row.get("endereco") or "",
                "neighborhood": row.get("bairro") or "",
                "city": row.get("municipio") or "",
                "state": row.get("uf") or "",
                "postal_code": row.get("cep") or "",
                "latitude": row.get("latitude") or "",
                "longitude": row.get("longitude") or "",
                "coordinate_accuracy_m": row.get("estimativaAcuracia") or "",
                "coordinate_obtained_at": row.get("dataObtencao") or "",
                "fuel_products": " | ".join(str(p.get("produto", "")) for p in row.get("produtos", [])),
                "retrieved_at_utc": fetched_at,
            })
    print(f"Saved {len(records)} unique ANP stations to {args.output}")


if __name__ == "__main__":
    main()
