"""Experimental next-day calibration; does not modify production forecasts."""
import json, math
from pathlib import Path
from statistics import mean
FIELDS = {"tmax":0.5,"tmin":0.5,"rain":0.5,"wind_mean":2,"gust":2}
def valid(x):
    return isinstance(x,(int,float)) and math.isfinite(x)
def predict(models, history, field):
    values = {m:r[field] for m,r in models.items() if valid(r.get(field))}
    if not values:
        return None,None
    baseline = mean(values.values())
    weighted = []
    for m,v in values.items():
        errors = [p[m][field]-o[field] for p,o in history
                  if valid(o.get(field)) and valid(p.get(m,{}).get(field))]
        n = len(errors)
        shrink = n/(n+20)
        bias = mean(errors)*shrink if n else 0
        skill = 1/(mean(abs(e) for e in errors)+FIELDS[field]) if n else 1/FIELDS[field]
        weighted.append((v-bias,skill))
    candidate = sum(v*w for v,w in weighted)/sum(w for v,w in weighted)
    if field in ("rain","wind_mean","gust"):
        candidate = max(0,candidate)
    return baseline,candidate
def main():
    predictions=json.loads(Path("predictions.json").read_text())
    observations=json.loads(Path("observations.json").read_text())
    history=[]
    scores={f:[] for f in FIELDS}
    for day in sorted(predictions.keys() & observations.keys()):
        models=predictions[day]["models"]
        obs=observations[day]
        for field in FIELDS:
            if len(history)<5 or not valid(obs.get(field)):
                continue
            base,new=predict(models,history[-60:],field)
            if base is not None:
                scores[field].append((abs(base-obs[field]),abs(new-obs[field])))
        history.append((models,obs))
    report={f:{"samples":len(s),"equal_weight_mae":mean(x[0] for x in s) if s else None,
               "adaptive_mae":mean(x[1] for x in s) if s else None} for f,s in scores.items()}
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main()
