"""Fetch the hourly wind forecast for Ankeny, keep a history, and decide alerts.

Open-Meteo is free and needs no key. Each run:
  * writes data/forecast.json: the latest hourly forecast plus a verdict per day,
  * upserts the hours that have already passed into data/history.csv, so the
    dashboard can show what the wind actually did (Open-Meteo's best estimate),
  * prints tomorrow's verdict and, under GitHub Actions, sets the outputs the
    workflow uses to open the day-before alert issue.

A day "counts" when at least `min_share` of its daytime hours have the wind
coming FROM inside `alert_arc` (meteorological direction: 0 = from the north,
90 = from the east).
"""

from __future__ import annotations

import csv
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HISTORY = DATA / "history.csv"
FORECAST = DATA / "forecast.json"
HISTORY_COLUMNS = ["time", "direction_deg", "speed_mph", "gust_mph"]
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def load_config(path: Path = ROOT / "config.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def in_arc(deg: float, start: float, end: float) -> bool:
    """True if `deg` lies on the clockwise arc from `start` to `end`."""
    deg, start, end = deg % 360, start % 360, end % 360
    if start <= end:
        return start <= deg <= end
    return deg >= start or deg <= end


def compass(deg: float) -> str:
    return COMPASS[int(((deg % 360) + 11.25) // 22.5) % 16]


def fetch(cfg: dict, past_days: int = 2) -> dict:
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={cfg['latitude']}&longitude={cfg['longitude']}"
        "&hourly=wind_direction_10m,wind_speed_10m,wind_gusts_10m"
        "&wind_speed_unit=mph"
        f"&timezone={cfg['timezone']}"
        f"&past_days={past_days}&forecast_days={cfg['forecast_days']}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "ankeny-wind/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def hours_from(payload: dict) -> list[dict]:
    h = payload["hourly"]
    out = []
    for t, d, s, g in zip(h["time"], h["wind_direction_10m"],
                          h["wind_speed_10m"], h["wind_gusts_10m"]):
        if d is None:
            continue
        out.append({"time": t, "direction_deg": round(d), "speed_mph": s, "gust_mph": g})
    return out


def day_verdicts(hours: list[dict], cfg: dict) -> dict[str, dict]:
    arc, day = cfg["alert_arc"], cfg["daytime"]
    by_day: dict[str, list[dict]] = {}
    for h in hours:
        hour = int(h["time"][11:13])
        if day["first_hour"] <= hour <= day["last_hour"]:
            by_day.setdefault(h["time"][:10], []).append(h)
    verdicts = {}
    for d, hs in sorted(by_day.items()):
        hits = [h for h in hs if in_arc(h["direction_deg"], arc["from_deg"], arc["to_deg"])]
        share = len(hits) / len(hs)
        verdicts[d] = {
            "date": d,
            "daytime_hours": len(hs),
            "matching_hours": len(hits),
            "share": round(share, 3),
            "alert": share >= cfg["min_share"],
            "main_direction": compass(_mean_direction(hs)),
            "max_gust_mph": max((h["gust_mph"] or 0) for h in hs),
            "first_match": hits[0]["time"][11:16] if hits else None,
            "last_match": hits[-1]["time"][11:16] if hits else None,
        }
    return verdicts


def _mean_direction(hours: list[dict]) -> float:
    """Circular mean, so 350 and 10 average to 0, not 180."""
    import math
    x = sum(math.cos(math.radians(h["direction_deg"])) for h in hours)
    y = sum(math.sin(math.radians(h["direction_deg"])) for h in hours)
    return math.degrees(math.atan2(y, x)) % 360


def upsert_history(past: list[dict], path: Path = HISTORY) -> int:
    rows: dict[str, dict] = {}
    if path.exists():
        with path.open(encoding="utf-8", newline="") as f:
            rows = {r["time"]: r for r in csv.DictReader(f)}
    for h in past:
        rows[h["time"]] = {k: h[k] for k in HISTORY_COLUMNS}
    path.parent.mkdir(exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows[t] for t in sorted(rows))
    return len(rows)


def alert_text(v: dict, cfg: dict) -> tuple[str, str]:
    d = date.fromisoformat(v["date"])
    day = f"{d:%a %b} {d.day}"
    title = f"Wind out of the {cfg['alert_arc']['label']} tomorrow, {day}"
    body = (
        f"The forecast for {cfg['place']} has the wind coming from the "
        f"{cfg['alert_arc']['label']} for {v['matching_hours']} of "
        f"{v['daytime_hours']} daytime hours on {day} "
        f"({cfg['daytime']['first_hour']}:00-{cfg['daytime']['last_hour'] + 1}:00).\n\n"
        f"- Matching hours: {v['first_match']} to {v['last_match']}\n"
        f"- Main daytime direction: {v['main_direction']}\n"
        f"- Strongest gust: {v['max_gust_mph']:.0f} mph\n\n"
        "Forecast from Open-Meteo; it can still change overnight.\n\n"
        f"<!-- wind-alert:{v['date']} -->"
    )
    return title, body


def main() -> int:
    cfg = load_config()
    tz = ZoneInfo(cfg["timezone"])
    now = datetime.now(tz)
    payload = fetch(cfg)
    hours = hours_from(payload)
    stamp = now.strftime("%Y-%m-%dT%H:00")
    past = [h for h in hours if h["time"] < stamp]
    upcoming = [h for h in hours if h["time"] >= now.strftime("%Y-%m-%d")]
    n = upsert_history(past)

    verdicts = day_verdicts(upcoming, cfg)
    FORECAST.write_text(json.dumps({
        "updated": now.isoformat(timespec="minutes"),
        "place": cfg["place"],
        "alert_arc": cfg["alert_arc"],
        "daytime": cfg["daytime"],
        "min_share": cfg["min_share"],
        "hours": upcoming,
        "days": list(verdicts.values()),
    }, indent=1), encoding="utf-8")

    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    v = verdicts.get(tomorrow)
    print(f"history rows: {n}; forecast hours: {len(upcoming)}")
    for d in verdicts.values():
        print(f"  {d['date']}  {d['matching_hours']:2}/{d['daytime_hours']} "
              f"main {d['main_direction']:3}  {'ALERT' if d['alert'] else ''}")

    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"alert={'true' if v and v['alert'] else 'false'}\n")
            f.write(f"date={tomorrow}\n")
            if v and v["alert"]:
                title, body = alert_text(v, cfg)
                f.write(f"title={title}\n")
                f.write("body<<EOF_BODY\n" + body + "\nEOF_BODY\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
