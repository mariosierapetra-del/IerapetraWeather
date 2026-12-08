import json
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from forecast import KEYS

def read(name):
    p = Path(name)
    return json.loads(p.read_text()) if p.exists() else {}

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
    Path("evaluation.json").write_text(json.dumps(result,indent=2)+"\n")
    return result

if __name__ == "__main__":
    evaluate()
