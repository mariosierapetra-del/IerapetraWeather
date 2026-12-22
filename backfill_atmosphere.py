"""Backfill fixed-lead forecasts; never substitute reanalysis for forecasts."""
import json
from pathlib import Path
from datetime import date, timedelta
from urllib.parse import urlencode
from forecast import get, LAT, LON
from collect_atmosphere import FIELDS, EXTRA_FIELDS, REGION

def main():
    obs = json.loads(Path("observations.json").read_text())
    days = sorted(d for d in obs if date.fromisoformat(d) < date.today())
    if not days:
        raise ValueError("No completed observation days")
    out = Path("atmosphere_backfill")
    out.mkdir(exist_ok=True)
    # Previous Runs API: fixed 24-hour lead, not a single previous-evening run.
    # Request individually to preserve partial availability.
    for name, (lat, lon) in REGION.items():
        collect_region(out, days, name, lat, lon)
    if not list(out.glob('*.json')):
        raise RuntimeError('No historical predictors retrieved')

def collect_region(out, days, name, lat, lon):
    for field in FIELDS + EXTRA_FIELDS:
        key = field + "_previous_day1"
        params = dict(latitude=lat, longitude=lon, hourly=key,
                      models="gfs_seamless", timezone="Europe/Athens",
                      start_date=days[0], end_date=days[-1])
        if field == "sea_surface_temperature":
            params["cell_selection"] = "sea"
        try:
            data = get("https://previous-runs-api.open-meteo.com/v1/forecast?" + urlencode(params))
            h = data["hourly"]
            values = h[key]
            if len(values) != len(h["time"]) or not any(v is not None for v in values):
                raise ValueError("Missing historical predictor")
            (out / (name + "_" + field + ".json")).write_text(json.dumps({
                "model":"gfs_seamless", "lead_hours":24, "region":name,
                "requested_coordinates":[lat,lon],
                "timezone":"Europe/Athens", "field":field,
                "time":h["time"], "values":values,
                "units":data.get("hourly_units")}, separators=(",",":"))+"\n")
        except Exception as exc:
            print(name, field, "unavailable:", exc)
if __name__ == "__main__":
    main()
