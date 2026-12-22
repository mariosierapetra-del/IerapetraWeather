import json, math
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from statistics import mean
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge

rows=json.loads(Path("ml_dataset.json").read_text())
preds=json.loads(Path("predictions.json").read_text())
spec={"tmax":["local_isobaricInhPa_850.0_t_mean"],"tmin":["local_isobaricInhPa_850.0_t_min"],"rain":["local_atmosphereSingleLayer_0.0_pwat_mean","local_isobaricInhPa_700.0_r_mean"],"wind_mean":["local_isobaricInhPa_850.0_u_mean","local_isobaricInhPa_850.0_v_mean"],"gust":["local_isobaricInhPa_850.0_u_mean","local_isobaricInhPa_850.0_v_mean"]}
out={}
for target,keys in spec.items():
    samples=[]
    for r in sorted(rows,key=lambda r:r["date"]):
        p=preds.get(r["date"],{})
        if not p.get("captured_at"): continue
        stamp=datetime.fromisoformat(p["captured_at"])
        if stamp.tzinfo is None or stamp.astimezone(ZoneInfo("Europe/Athens")).date().isoformat()>=r["date"]: continue
        vals=[m.get(target) for m in p.get("models",{}).values()]
        if len(vals)!=6 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in vals): continue
        if r["targets"].get(target) is None or not all(k in r["features"] for k in keys): continue
        b=mean(vals)
        samples.append(([r["features"][k] for k in keys]+[b,max(vals)-min(vals)],b,r["targets"][target]))
    err=[]; base=[]
    for i in range(8,len(samples)):
        train=samples[:i]; x,b,y=samples[i]
        model=make_pipeline(StandardScaler(),Ridge(alpha=20))
        model.fit([s[0] for s in train],[s[2]-s[1] for s in train])
        pred=b+float(model.predict([x])[0])
        if target in ("rain","wind_mean","gust"): pred=max(0,pred)
        err.append(abs(pred-y)); base.append(abs(b-y))
    out[target]={"samples":len(samples),"test_days":len(err),"hybrid_mae":mean(err) if err else None,"equal_ensemble_mae":mean(base) if base else None}
Path("ml_hybrid_results.json").write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
