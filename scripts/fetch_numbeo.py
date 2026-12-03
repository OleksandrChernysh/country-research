#!/usr/bin/env python3
"""Fetch Numbeo cost-of-living metrics (EUR) for each country's reference_city using Python stdlib."""

import concurrent.futures
import datetime
import glob
import html as htmllib
import json
import os
import re
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COUNTRIES_DIR = os.path.join(ROOT, "countries")

COUNTRY_SLUG_OVERRIDES = {
    "USA": "United-States",
    "UK": "United-Kingdom",
    "Czechia": "Czech-Republic",
    "Bosnia and Herzegovina": "Bosnia-And-Herzegovina",
    "North Macedonia": "Macedonia",
}

CITY_SLUG_OVERRIDES = {
    "San Francisco": "San-Francisco",
    "San Francisco / Austin": "Austin",
    "Chisinau": "Chisinau",
    "Brasov": "Brasov",
    "Malaga": "Malaga",
    "Zurich": "Zurich",
    "Denpasar (Bali)": "Denpasar",
}


def parse_eur(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"€\s*([\d,]+(?:\.\d+)?)", text)
    if not m:
        return None
    return round(float(m.group(1).replace(",", "")), 2)


def fetch_numbeo_page(slug: str) -> tuple[str, str] | None:
    url = f"https://www.numbeo.com/cost-of-living/in/{urllib.parse.quote(slug)}?displayCurrency=EUR"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", "ignore")
    except Exception:
        return None
    if "<title>Cannot find city id</title>" in raw or "Cannot find city" in raw[:3000]:
        return None
    return url, raw


def parse_numbeo_html(url: str, raw: str, today: str) -> dict:
    clean = lambda s: htmllib.unescape(re.sub(r"<[^>]+>", "", s)).strip()

    m_single = re.search(
        r"estimated monthly costs for a single person are\s*<span[^>]*>(.*?)</span>",
        raw,
        re.S | re.I,
    )
    single_eur = parse_eur(clean(m_single.group(1))) if m_single else None

    rows = re.findall(
        r'<tr[^>]*>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*class="priceValue[^>]*>(.*?)</td>',
        raw,
        re.S,
    )
    metrics: dict[str, float | None] = {
        "single_person_excl_rent_eur": single_eur,
        "rent_1br_center_eur": None,
        "rent_1br_outside_eur": None,
        "utilities_basic_eur": None,
        "internet_60mbps_eur": None,
        "inexpensive_meal_eur": None,
    }
    for k_raw, v_raw in rows:
        k = clean(k_raw).lower()
        val = parse_eur(clean(v_raw))
        if val is None:
            continue
        if "1 bedroom apartment in city centre" in k:
            metrics["rent_1br_center_eur"] = val
        elif "1 bedroom apartment outside of city centre" in k or "1 bedroom apartment outside of centre" in k:
            metrics["rent_1br_outside_eur"] = val
        elif k.startswith("basic (electricity, heating"):
            metrics["utilities_basic_eur"] = val
        elif k.startswith("internet (60 mbps"):
            metrics["internet_60mbps_eur"] = val
        elif k.startswith("meal, inexpensive restaurant") or k.startswith("meal at an inexpensive restaurant"):
            metrics["inexpensive_meal_eur"] = val

    return {
        "source": url,
        "fetched_at": today,
        **metrics,
    }


def process_country(path: str, today: str) -> tuple[str, str, dict | None]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)

    city = (data.get("weather") or {}).get("reference_city") or ""
    city_slug = CITY_SLUG_OVERRIDES.get(city, city.replace(" ", "-"))
    country_name = data.get("name", "")
    country_slug = COUNTRY_SLUG_OVERRIDES.get(country_name, country_name.replace(" ", "-"))

    candidates = [
        f"{city_slug}-{country_slug}",
        city_slug,
    ]
    found = None
    for cand in candidates:
        if not cand or cand.startswith("-"):
            continue
        res = fetch_numbeo_page(cand)
        if res:
            found = parse_numbeo_html(res[0], res[1], today)
            break

    if found:
        data["numbeo"] = found
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")

    return data["code"], city, found


def main() -> None:
    today = datetime.date.today().isoformat()
    files = sorted(glob.glob(os.path.join(COUNTRIES_DIR, "*.json")))
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda p: process_country(p, today), files))

    ok = 0
    for code, city, info in results:
        if info:
            ok += 1
            print(
                f"  {code} ({city}): 1BR_center=€{info['rent_1br_center_eur']} | "
                f"1BR_out=€{info['rent_1br_outside_eur']} | single_excl=€{info['single_person_excl_rent_eur']}"
            )
        else:
            print(f"  {code} ({city}): NOT FOUND")
    print(f"Updated numbeo in {ok}/{len(results)} country JSON files.")


if __name__ == "__main__":
    main()
