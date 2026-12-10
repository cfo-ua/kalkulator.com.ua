"""Update assets/data/nbu-history.json with official NBU exchange rates.

Rates are requested for each specific date (not just "the current" rate),
so a delayed or skipped scheduled run no longer leaves gaps: every run
re-checks the last N days plus tomorrow (NBU publishes tomorrow's rate
in the afternoon). Running it repeatedly is safe — records are
deduplicated by (date, currency).

Usage:
    python tools/update_nbu_json.py            # last 14 days + tomorrow
    python tools/update_nbu_json.py --days 600 # backfill a longer period
"""
import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta

import requests

CODES = ["USD", "EUR", "PLN", "CNY", "TRY", "CHF", "GBP", "CAD", "JPY"]
OUTFILE = "assets/data/nbu-history.json"
API = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchangenew"


def parse_date(d):
    return datetime.strptime(d, "%d.%m.%Y").date()


def fetch_day(session, day):
    """Return NBU rates for `day` ([] if not published yet)."""
    for attempt in range(3):
        try:
            resp = session.get(
                API, params={"json": "", "date": day.strftime("%Y%m%d")}, timeout=30
            )
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            if attempt == 2:
                print(f"  {day}: failed ({exc})", file=sys.stderr)
                return None
            time.sleep(3 * (attempt + 1))


def to_record(row):
    return {
        "Дата": row["exchangedate"],  # DD.MM.YYYY
        "Час": "00.00",
        "Код цифровий": row["r030"],
        "Код літерний": row["cc"],
        "Кількість одиниць": row.get("unit", 1),
        "Назва валюти": row["txt"],
        "Офіційний курс гривні, грн": row["rate"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14, help="how many past days to re-check")
    args = ap.parse_args()

    history = []
    if os.path.exists(OUTFILE):
        with open(OUTFILE, "r", encoding="utf-8") as f:
            history = json.load(f)  # fail loudly rather than overwrite a broken file
    combined = {(r["Дата"], r["Код літерний"]): r for r in history}
    before = len(combined)

    today = date.today()
    days = [today - timedelta(days=i) for i in range(args.days, -2, -1)]  # ... today, tomorrow

    session = requests.Session()
    ok = 0
    for day in days:
        rows = fetch_day(session, day)
        if rows is None:
            continue
        ok += 1
        rows = [r for r in rows if r.get("cc") in CODES]
        # Guard against the API answering with a different date than requested
        rows = [r for r in rows if parse_date(r["exchangedate"]) == day]
        for r in rows:
            rec = to_record(r)
            combined[(rec["Дата"], rec["Код літерний"])] = rec

    if ok == 0:
        sys.exit("NBU API unavailable: no dates fetched")

    result = sorted(combined.values(), key=lambda r: (parse_date(r["Дата"]), r["Код літерний"]))
    with open(OUTFILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    last = max(parse_date(r["Дата"]) for r in result if r["Код літерний"] == "USD")
    print(f"Fetched {ok}/{len(days)} dates, +{len(combined) - before} records, latest USD date: {last}")


if __name__ == "__main__":
    main()
