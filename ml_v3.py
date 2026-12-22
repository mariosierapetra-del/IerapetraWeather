"""Experimental V3: chronological next-day backtest; no production writes."""
import json, math
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from statistics import mean
from terrain_dem import features as terrain_features
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, LogisticRegression

def load(name):
    return json.loads(Path(name).read_text())

def regime(u,v):
    if math.hypot(u,v)<3: return "weak"
    if abs(v)>=abs(u): return "north" if v<0 else "south"
    return "west" if u>0 else "east"

def ridge(x,y):
    return make_pipeline(StandardScaler(),Ridge(alpha=20)).fit(x,y)

def main():
    terrain=load("terrain_profile.json")
    if len(terrain["sectors"])!=72: raise ValueError("Incomplete terrain profile")
    rows=load("ml_dataset.json")
    preds=load("predictions.json")
    clim=load("climatology.json")["monthly_rain_mm"]
    spec={"tmax":["local_isobaricInhPa_850.0_t_mean"],"tmin":["local_isobaricInhPa_850.0_t_min"],"rain":["local_atmosphereSingleLayer_0.0_pwat_mean","local_isobaricInhPa_700.0_r_mean"],"wind_mean":[],"gust":[]}
    uk="local_isobaricInhPa_850.0_u_mean"
    vk="local_isobaricInhPa_850.0_v_mean"
    out={}
    for target,keys in spec.items():
        samples=[]
        for r in sorted(rows,key=lambda r:r["date"]):
            p=preds.get(r["date"],{})
            if not p.get("captured_at"): continue
            stamp=datetime.fromisoformat(p["captured_at"])
            if stamp.tzinfo is None or stamp.astimezone(ZoneInfo("Europe/Athens")).date().isoformat()>=r["date"]: continue
            vals={k:m.get(target) for k,m in p.get("models",{}).items()}
            f=r["features"]; y=r["targets"].get(target)
            if len(vals)!=6 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in vals.values()): continue
            if not isinstance(y,(int,float)) or not math.isfinite(y) or not all(k in f for k in keys+[uk,vk]): continue
            u,v=f[uk],f[vk]; g=regime(u,v); b=mean(vals.values())
            month=int(r["date"][5:7])
            # Directional flow proxies, not measured terrain or resolved orographic uplift.
            x=[f[k] for k in keys]+[u,v,math.hypot(u,v),max(0,-v),max(0,v),b,max(vals.values())-min(vals.values())]+[float(g==k) for k in ("weak","north","south","west","east")]
            x.extend(terrain_features(terrain,u,v))
            if target=="rain": x.append(clim[month-1])
            samples.append(dict(date=r["date"],x=x,b=b,y=y,g=g,vals=vals))
        results=[]
        for i in range(8,len(samples)):
            train=samples[:i]; s=samples[i]
            # Shrink regime-specific errors toward overall errors with 10 pseudo-observations.
            weights={}
            for k in s["vals"]:
                allerr=[abs(t["vals"][k]-t["y"]) for t in train if k in t["vals"]]
                if not allerr: continue
                local=[abs(t["vals"][k]-t["y"]) for t in train if t["g"]==s["g"] and k in t["vals"]]
                e=(sum(local)+10*mean(allerr))/(len(local)+10)
                weights[k]=1/(e+0.5)
            b=sum(s["vals"][k]*w for k,w in weights.items())/sum(weights.values()) if weights else s["b"]
            correction=ridge([t["x"] for t in train],[t["y"]-t["b"] for t in train])
            pred=b+float(correction.predict([s["x"]])[0])
            prob=None
            if target=="rain":
                wet=[int(t["y"]>=0.1) for t in train]
                if min(wet)!=max(wet) and min(sum(wet),len(wet)-sum(wet))>=3:
                    classifier=make_pipeline(StandardScaler(),LogisticRegression(C=0.1)).fit([t["x"] for t in train],wet)
                    prob=float(classifier.predict_proba([s["x"]])[0,1])
                    positive=[t for t in train if t["y"]>=0.1]
                    amount=ridge([t["x"] for t in positive],[t["y"] for t in positive])
                    pred=prob*max(0,float(amount.predict([s["x"]])[0]))
            if target in ("rain","wind_mean","gust"): pred=max(0,pred)
            results.append(dict(date=s["date"],regime=s["g"],actual=s["y"],prediction=pred,equal_ensemble=s["b"],rain_probability=prob))
        out[target]={"samples":len(samples),"test_days":len(results),"v3_mae":mean(abs(t["prediction"]-t["actual"]) for t in results) if results else None,"equal_ensemble_mae":mean(abs(t["equal_ensemble"]-t["actual"]) for t in results) if results else None,"days":results}
        if target=="rain":
            p=[t for t in results if t["rain_probability"] is not None]
            out[target]["brier_score"]=mean((t["rain_probability"]-int(t["actual"]>=0.1))**2 for t in p) if p else None
    Path("ml_v3_results.json").write_text(json.dumps(out,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
