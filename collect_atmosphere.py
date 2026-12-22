"""Archive atmospheric predictors without changing the published forecast."""
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from forecast import get, LAT, LON

FIELDS = (
    "pressure_msl", "cape", "temperature_850hPa",
    "relative_humidity_850hPa", "relative_humidity_700hPa",
    "geopotential_height_500hPa", "wind_speed_850hPa",
    "wind_direction_850hPa", "wind_speed_700hPa",
    "wind_direction_700hPa",
)
EXTRA_FIELDS = ("vertical_velocity_700hPa", "vertical_velocity_500hPa",
    "relative_humidity_925hPa", "relative_humidity_500hPa",
    "total_column_integrated_water_vapour", "convective_inhibition",
    "sea_surface_temperature")
REGION = {"north": (35.65,25.74), "south": (34.55,25.74),
          "west": (35.01,24.85), "east": (35.01,26.45),
          "local": (LAT,LON)}
def collect_extra(captured):
    root = Path("atmosphere_extra") / captured.strftime("%Y-%m-%dT%H%M%SZ")
    root.mkdir(parents=True, exist_ok=True)
    for name,(lat,lon) in REGION.items():
        fields = EXTRA_FIELDS + (FIELDS if name != "local" else ())
        for field in fields:
            try:
                params = dict(latitude=lat, longitude=lon, hourly=field,
                    models="gfs_seamless", timezone="GMT", forecast_days=5)
                if field == "sea_surface_temperature":
                    params["cell_selection"] = "sea"
                data = get("https://api.open-meteo.com/v1/forecast?" + urlencode(params))
                h = data["hourly"]
                if not any(v is not None for v in h[field]):
                    raise ValueError("No values")
                (root / (name+"_"+field+".json")).write_text(json.dumps({
                    "captured_at":captured.isoformat(), "model":"gfs_seamless",
                    "requested_coordinates":[lat,lon], "data":data}, separators=(",",":")))
            except Exception as exc:
                print(name,field,"unavailable:",exc,flush=True)

def main():
    captured = datetime.now(timezone.utc)
    params = dict(latitude=LAT, longitude=LON, hourly=",".join(FIELDS),
                  models="gfs_seamless", timezone="GMT", forecast_days=5)
    payload = get("https://api.open-meteo.com/v1/forecast?" + urlencode(params))
    hourly = payload["hourly"]
    times = hourly["time"]
    if not times or any(len(hourly.get(f, [])) != len(times) for f in FIELDS):
        raise ValueError("Incomplete atmospheric forecast")
    pressure = hourly["pressure_msl"]
    hourly["pressure_change_3h"] = [
        pressure[i]-pressure[i-3] if i>=3 and pressure[i] is not None
        and pressure[i-3] is not None else None for i in range(len(times))]
    path = Path("atmosphere_history") / captured.strftime("%Y-%m-%dT%H%M%SZ.json")
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(captured_at=captured.isoformat(),
        model="gfs_seamless", latitude=payload.get("latitude"),
        longitude=payload.get("longitude"), units=payload.get("hourly_units"),
        hourly=hourly), separators=(",",":"))+"\n")
    tmp.replace(path)
    print(path)
    collect_extra(captured)
if __name__ == "__main__":
    main()
