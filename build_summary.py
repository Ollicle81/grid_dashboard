#!/usr/bin/env python3
"""Build data/summary.json for the Grid Dashboard.

Pulls half-hourly GB generation mix and carbon intensity from the
Carbon Intensity API (https://carbonintensity.org.uk/) and reduces it to
one row per complete UTC day:

    {"date": "2026-12-06", "low": 54.2, "fossil": 31.8, "intensity": 128.4}

low       = mean share of wind + solar + nuclear + hydro + biomass (%)
fossil    = mean share of gas + coal (%)
intensity = mean carbon intensity (gCO2/kWh, actual where available)

Runs incrementally: keeps the existing file and only fetches recent days.
Standard library only, so it runs on a bare GitHub Actions runner.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

API = "https://api.carbonintensity.org.uk"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "summary.json")
LOW = ("wind", "solar", "nuclear", "hydro", "biomass")
FOSSIL = ("gas", "coal")
KEEP_DAYS = 400          # history kept in the file
BACKFILL_DAYS = 366      # how far back the first run goes
REFETCH_DAYS = 3         # re-pull the last few days so late "actual" values land
CHUNK_DAYS = 14          # API range limit per request
MIN_SLOTS = 40           # half-hours needed (of 48) to count a day as complete


def get(path, tries=4):
    url = API + path
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "grid-dashboard"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r).get("data") or []
        except Exception as e:  # noqa: BLE001 - retry anything, then give up
            if i == tries - 1:
                print(f"FAILED {url}: {e}", file=sys.stderr)
                return []
            time.sleep(3 * (i + 1))


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%MZ")


def slot_day(row):
    # "from" looks like 2026-12-06T23:30Z; the slot belongs to that UTC day.
    return row.get("from", "")[:10]


def fetch_range(start, end):
    """Return {day: {"gen": [mix...], "int": [g...]}} for start <= day < end."""
    days = {}
    cur = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    stop = datetime(end.year, end.month, end.day, tzinfo=timezone.utc)
    seen_gen, seen_int = set(), set()
    while cur < stop:
        nxt = min(cur + timedelta(days=CHUNK_DAYS), stop)
        # The API treats "from" as exclusive-ish; nudge back a minute to catch the first slot.
        a, b = iso(cur - timedelta(minutes=1)), iso(nxt)
        for row in get(f"/generation/{a}/{b}"):
            k = row.get("from")
            if not k or k in seen_gen:
                continue
            seen_gen.add(k)
            mix = {f.get("fuel"): float(f.get("perc") or 0) for f in row.get("generationmix") or []}
            if mix:
                days.setdefault(slot_day(row), {"gen": [], "int": []})["gen"].append(mix)
        for row in get(f"/intensity/{a}/{b}"):
            k = row.get("from")
            if not k or k in seen_int:
                continue
            seen_int.add(k)
            it = row.get("intensity") or {}
            v = it.get("actual") if it.get("actual") is not None else it.get("forecast")
            if v is not None:
                days.setdefault(slot_day(row), {"gen": [], "int": []})["int"].append(float(v))
        cur = nxt
        time.sleep(0.5)
    lo, hi = start.isoformat(), end.isoformat()
    return {d: v for d, v in days.items() if lo <= d < hi}


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def reduce_day(day, v):
    gen, ints = v["gen"], v["int"]
    if len(gen) < MIN_SLOTS:
        return None
    low = mean([sum(m.get(f, 0) for f in LOW) for m in gen])
    fossil = mean([sum(m.get(f, 0) for f in FOSSIL) for m in gen])
    inten = mean(ints) if len(ints) >= MIN_SLOTS // 2 else None
    return {
        "date": day,
        "low": round(low, 2),
        "fossil": round(fossil, 2),
        "intensity": None if inten is None else round(inten, 1),
    }


def main():
    today = datetime.now(timezone.utc).date()
    existing = {}
    if os.path.exists(OUT):
        try:
            with open(OUT) as f:
                existing = {r["date"]: r for r in json.load(f).get("daily", [])}
        except Exception as e:  # noqa: BLE001
            print(f"Ignoring unreadable {OUT}: {e}", file=sys.stderr)

    if existing:
        last = date.fromisoformat(max(existing))
        start = min(last + timedelta(days=1), today - timedelta(days=REFETCH_DAYS))
    else:
        start = today - timedelta(days=BACKFILL_DAYS)
    start = max(start, today - timedelta(days=BACKFILL_DAYS))

    print(f"Fetching {start} to {today - timedelta(days=1)}")
    fetched = fetch_range(start, today)
    added = 0
    for day, v in fetched.items():
        row = reduce_day(day, v)
        if row:
            existing[day] = row
            added += 1

    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    daily = [existing[d] for d in sorted(existing) if cutoff <= d < today.isoformat()]
    if not daily:
        print("No data collected; leaving file untouched.", file=sys.stderr)
        return 1

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "Carbon Intensity API (NESO), CC BY 4.0",
            "daily": daily,
        }, f, separators=(",", ":"))
        f.write("\n")
    print(f"Wrote {len(daily)} days ({added} refreshed), {daily[0]['date']} to {daily[-1]['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
