#!/usr/bin/env python3
"""Fetch city cost, internet, safety, and nomad scores from Nomads.com MCP for all countries/*.json."""

import concurrent.futures
import datetime
import glob
import json
import os
import subprocess
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COUNTRIES_DIR = os.path.join(ROOT, "countries")
MCP_URL = "https://nomads.com/mcp"

COUNTRY_ALIASES = {
    "USA": "United States",
    "UK": "United Kingdom",
    "Czechia": "Czech Republic",
}

DETAIL_KEYS = (
    "slug",
    "name",
    "url",
    "overall_score",
    "cost_for_nomad_usd_per_month",
    "cost_for_expat_usd_per_month",
    "cost_for_local_usd_per_month",
    "cost_for_family_usd_per_month",
    "rent_1br_center_usd_per_month",
    "coworking_usd_per_month",
    "internet_mbps",
    "safety_score_0_to_5",
    "cleanliness_score_0_to_5",
    "fun_score_0_to_5",
    "nightlife_score_0_to_5",
    "walkability_score_0_to_5",
    "healthcare_score_0_to_5",
    "english_speaking_score_0_to_5",
    "lgbt_friendly_score_0_to_5",
    "female_friendly_score_0_to_5",
    "has_remote_work_visa",
    "ac_households_percent",
    "ac_availability_score_1_to_5",
    "tax_revenue_percent_of_gdp",
    "population",
)

COMPACT_KEYS = (
    "name",
    "slug",
    "url",
    "overall_score",
    "cost_for_nomad_usd_per_month",
    "cost_for_expat_usd_per_month",
    "rent_1br_center_usd_per_month",
    "internet_mbps",
    "safety_score_0_to_5",
)


def norm_str(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower().strip()


def query_nomads(country_query: str) -> dict:
    payload = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "search_cities",
            "arguments": {"country": country_query, "limit": 50},
        },
    })
    res = subprocess.run(
        [
            "curl", "-sS", "-L", "--max-time", "20", "-X", "POST", MCP_URL,
            "-H", "Content-Type: application/json",
            "-H", "Accept: application/json, text/event-stream",
            "-d", payload,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    outer = json.loads(res.stdout)
    text = outer["result"]["content"][0]["text"]
    return json.loads(text)


def pick_fields(city: dict, keys: tuple[str, ...]) -> dict:
    return {k: city.get(k) for k in keys if k in city}


def process_country(path: str, today: str) -> tuple[str, int, str | None]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)

    name = data["name"]
    query_name = COUNTRY_ALIASES.get(name, name)
    res = query_nomads(query_name)
    cities = res.get("cities") or []

    # Fallback to original name if alias returned nothing
    if not cities and query_name != name:
        res = query_nomads(name)
        cities = res.get("cities") or []

    ref_city = norm_str((data.get("weather") or {}).get("reference_city", ""))
    ref_match = None
    if ref_city:
        for c in cities:
            cname = norm_str(c.get("name", ""))
            if cname == ref_city or ref_city in cname or cname in ref_city:
                ref_match = pick_fields(c, DETAIL_KEYS)
                break

    nomads_block = {
        "source": MCP_URL,
        "fetched_at": today,
        "total_cities": res.get("total_matching", len(cities)),
        "reference_city_match": ref_match,
        "top_cities": [pick_fields(c, COMPACT_KEYS) for c in cities[:3]],
    }
    data["nomads_com"] = nomads_block

    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    return data["code"], nomads_block["total_cities"], (ref_match or {}).get("name")


def main() -> None:
    today = datetime.date.today().isoformat()
    files = sorted(glob.glob(os.path.join(COUNTRIES_DIR, "*.json")))
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda p: process_country(p, today), files))

    for code, total, matched in results:
        print(f"  {code}: {total} cities in Nomads.com | ref_city_match={matched or '—'}")
    print(f"Updated nomads_com in {len(results)} country JSON files.")


if __name__ == "__main__":
    main()
