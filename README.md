# Ankeny wind

Tracks the wind direction in Ankeny, Iowa, on a dashboard, and opens a GitHub
issue the day before a forecast north or east wind day. Watch the repo so the
issue reaches you by email.

- **Data:** the [Open-Meteo](https://open-meteo.com/) hourly forecast (free, no
  key), for a point in central Ankeny.
- **Rule:** a day counts when at least half of its daytime hours (7 AM to 9 PM)
  have the wind coming from the north or east (337.5° round to 112.5°: N, NNE,
  NE, ENE, E). Change it in `config.json`.
- **Schedule:** `.github/workflows/wind.yml` runs at 6 AM, noon, 6 PM and
  midnight Central. Each run refreshes `data/` and the dashboard. The first run
  that sees tomorrow qualify opens one issue labelled `wind-alert` for that date.
- **History:** `data/history.csv` keeps every hour that has passed, as
  Open-Meteo's best estimate.

Run locally: `python wind.py`, then serve a folder holding `site/index.html`
and `data/`. Tests: `python -m pytest -q tests`.
