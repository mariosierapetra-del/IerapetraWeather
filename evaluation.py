import json
import math
from statistics import fmean
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from forecast import KEYS

def read(name):
    p = Path(name)
    return json.loads(p.read_text()) if p.exists() else {}

def score_v1(history, observations, today):
    """One archived issue per target and lead, with paired model comparisons."""
    zone = ZoneInfo("Europe/Athens")
    fields = ("tmax", "tmin", "rain", "gust", "wind")
    sources = ["V1", *KEYS]
    report = {
        "as_of": today.isoformat(),
        "selection": "Latest issue at or before 21:00 Europe/Athens on each issue date",
        "reference": "Ierapetra station, completed days only",
        "wind": "Daily maximum only, never substitute station mean",
        "rain_threshold_mm": 0.1,
        "leads": {}
    }

    def valid(value):
        return type(value) in (int, float) and math.isfinite(value)

    for lead in range(1, 5):
        daily = {}
        for day in sorted(observations):
            target = datetime.fromisoformat(day).date()
            if target >= today:
                continue
            issue = target - timedelta(days=lead)
            cutoff = datetime(issue.year, issue.month, issue.day, 21, tzinfo=zone)
            candidates = []
            for row in history.get(day, []):
                stamp = datetime.fromisoformat(row["captured_at"])
                if stamp.tzinfo is None:
                    continue
                stamp = stamp.astimezone(zone)
                if (row.get("lead_days") == lead and stamp.date() == issue
                        and stamp <= cutoff and row.get("combined", {}).get("date") == day):
                    candidates.append((stamp, row))
            if not candidates:
                continue
            stamp, row = max(candidates, key=lambda item: item[0])
            forecasts = {**row["models"], "V1": row["combined"]}
            obs = observations[day]
            errors = {}
            for field in fields:
                if not valid(obs.get(field)):
                    continue
                errors[field] = {
                    name: round(forecasts[name][field] - obs[field], 4)
                    for name in sources if valid(forecasts.get(name, {}).get(field))
                }
            daily[day] = {"issued": stamp.isoformat(), "signed_errors": errors}

        paired = {}
        standalone = {}
        for field in fields:
            rows = [entry["signed_errors"].get(field, {}) for entry in daily.values()]
            values = [abs(r["V1"]) for r in rows if "V1" in r]
            standalone[field] = {"n": len(values), "mae": round(fmean(values), 4) if values else None}
            common = [r for r in rows if len(r) == len(sources)]
            paired[field] = {"n": len(common), "mae": {
                name: round(fmean(abs(r[name]) for r in common), 4) if common else None
                for name in sources}}
        events = {"hit": [], "miss": [], "false_alarm": [], "correct_dry": []}
        for day, entry in daily.items():
            rain = entry["signed_errors"].get("rain", {})
            if "V1" in rain:
                actual = observations[day]["rain"]
                wet = round(actual + rain["V1"], 4) >= report["rain_threshold_mm"]
                outcome = ("hit" if wet else "miss") if actual >= report["rain_threshold_mm"] else (
                    "false_alarm" if wet else "correct_dry")
                events[outcome].append(day)
        report["leads"][str(lead)] = {"v1": standalone, "paired": paired,
                                     "rain_events": events, "daily": daily}
    return report


def evaluate():
    predictions = read("predictions.json")
    observations = read("observations.json")
    today = datetime.now(ZoneInfo("Europe/Athens")).date()
    days = [(today-timedelta(days=i)).isoformat() for i in range(1,61)]
    groups = {"temperature":("tmax","tmin"),"wind":("wind_mean",),"gust":("gust",),"rain":("rain",)}
    result = {}
    for group, fields in groups.items():
        errors = {m:[] for m in KEYS}
        for age, day in enumerate(days, start=1):
            recency = 0.50 if age <= 20 else 0.30 if age <= 40 else 0.20
            obs = observations.get(day,{})
            models = predictions.get(day,{}).get("models",{})
            if not all(isinstance(obs.get(f),(int,float)) and all(isinstance(models.get(m,{}).get(f),(int,float)) for m in KEYS) for f in fields):
                continue
            for m in KEYS:
                errors[m].append((sum(abs(models[m][f]-obs[f]) for f in fields)/len(fields), recency))
        n = len(errors[KEYS[0]])
        mae = {m:sum(error * weight for error, weight in v)/sum(weight for _, weight in v) if n else None for m,v in errors.items()}
        floor = {"temperature":0.5,"wind":2,"gust":2,"rain":0.5}[group]
        raw = {m:1/(mae[m]+floor) if n>=5 else 1 for m in KEYS}
        mean = sum(raw.values())/len(raw)
        result[group] = {"samples":n,"mae":mae,"weights":{m:raw[m]/mean for m in KEYS},"blend":min(n/20, 1.0) if n>=5 else 0}
    result["v1"] = score_v1(read("forecast_history.json"), observations, today)
    Path("evaluation.json").write_text(json.dumps(result,indent=2)+"\n")
    return result

if __name__ == "__main__":
    evaluate()
