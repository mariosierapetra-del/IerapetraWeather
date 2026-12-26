"""Freeze tomorrow's published blend and experimental predictions together."""
from datetime import timedelta, date
import os
import json, math
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from statistics import mean
def terrain_features(profile,u,v):
    speed=math.hypot(u,v)
    if speed<0.1: return [0.0]*5
    bearing=math.degrees(math.atan2(-u,-v))%360
    a=int(bearing//5)*5; w=(bearing-a)/5
    s=profile["sectors"]
    keys=("barrier_m","mean_relief_m","horizon_deg","near_slope","positive_fraction")
    return [speed*((1-w)*s[str(a)][k]+w*s[str((a+5)%360)][k]) for k in keys]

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


TZ=ZoneInfo("Europe/Athens")
FIELDS=("tmax","tmin","rain","gust")
def atmosphere(today):
    from herbie import Herbie
    points=[]
    init=datetime.fromisoformat(today)
    for lead in (24,30,36,42):
        h=Herbie(init,model="gfs",product="pgrb2.0p25",fxx=lead,priority=["aws"])
        datasets=h.xarray(r":(?:TMP:850 mb|RH:700 mb|UGRD:850 mb|VGRD:850 mb|PWAT:entire atmosphere)",remove_grib=True)
        point={}
        for ds in datasets if isinstance(datasets,list) else [datasets]:
            p=ds.sel(latitude=35.01,longitude=25.74,method="nearest")
            for name,level in [("t",850),("u",850),("v",850),("r",700),("pwat",0)]:
                if name not in p: continue
                a=p[name]
                if "isobaricInhPa" in a.dims:
                    if level not in a.isobaricInhPa.values: continue
                    a=a.sel(isobaricInhPa=level)
                elif level and float(a.coords["isobaricInhPa"])!=level: continue
                kind="isobaricInhPa" if level else "atmosphereSingleLayer"
                point[f"local_{kind}_{level}.0_{name}"]=float(a.item())
        if len(point)!=5: raise ValueError(f"Incomplete GFS {lead}: {point}")
        points.append(point)
    return {key+"_"+stat:fn(p[key] for p in points) for key in points[0]
            for stat,fn in (("mean",mean),("min",min))}

def predict(day,models,features,stamp):
    terrain=load("terrain_profile.json")
    if len(terrain["sectors"])!=72: raise ValueError("Incomplete terrain profile")
    rows=load("ml_dataset.json")
    preds=load("predictions.json")
    clim=load("climatology.json")["monthly_rain_mm"]
    spec={"tmax":["local_isobaricInhPa_850.0_t_mean"],"tmin":["local_isobaricInhPa_850.0_t_min"],"rain":["local_atmosphereSingleLayer_0.0_pwat_mean","local_isobaricInhPa_700.0_r_mean"],"wind_mean":[],"gust":[]}
    uk="local_isobaricInhPa_850.0_u_mean"
    vk="local_isobaricInhPa_850.0_v_mean"
    rows=[r for r in rows if r["date"]<stamp[:10]]
    rows.append(dict(date=day,features=features,targets={}))
    preds[day]=dict(captured_at=stamp,models=models)
    out={"V2":{},"V3":{}}
    for target,keys in spec.items():
        if target not in FIELDS: continue
        samples=[]
        for r in sorted(rows,key=lambda r:r["date"]):
            p=preds.get(r["date"],{})
            if not p.get("captured_at"): continue
            stamp=datetime.fromisoformat(p["captured_at"])
            if stamp.tzinfo is None or stamp.astimezone(ZoneInfo("Europe/Athens")).date().isoformat()>=r["date"]: continue
            vals={k:m.get(target) for k,m in p.get("models",{}).items()}
            f=r["features"]; y=r["targets"].get(target)
            if len(vals)!=6 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in vals.values()): continue
            if r["date"]!=day and (not isinstance(y,(int,float)) or not math.isfinite(y)): continue
            if not all(k in f for k in keys+[uk,vk]): continue
            u,v=f[uk],f[vk]; g=regime(u,v); b=mean(vals.values())
            month=int(r["date"][5:7])
            # Directional flow proxies, not measured terrain or resolved orographic uplift.
            x=[f[k] for k in keys]+[u,v,math.hypot(u,v),max(0,-v),max(0,v),b,max(vals.values())-min(vals.values())]+[float(g==k) for k in ("weak","north","south","west","east")]
            x2=x[:len(keys)] + ([] if keys else [u,v]) + [b,max(vals.values())-min(vals.values())]
            x.extend(terrain_features(terrain,u,v))
            if target=="rain": x.append(clim[month-1])
            samples.append(dict(x2=x2,date=r["date"],x=x,b=b,y=y,g=g,vals=vals))
        if len(samples)<9 or samples[-1]["date"]!=day: raise ValueError(target)
        train,s=samples[:-1],samples[-1]
        model=ridge([t["x2"] for t in train],[t["y"]-t["b"] for t in train])
        hybrid=s["b"]+float(model.predict([s["x2"]])[0])
        out["V2"][target]=max(0,hybrid) if target in ("rain","gust") else hybrid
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
        out["V3"][target]=pred
    return out

def gfs_ready(now):
    # Allow the local day's 00Z cycle time to publish through forecast hour 42.
    cycle = datetime.combine(now.astimezone(TZ).date(), datetime.min.time(), tzinfo=ZoneInfo("UTC"))
    return now.astimezone(ZoneInfo("UTC")) >= cycle + timedelta(hours=6)

def run():
    now=datetime.now(TZ)
    today=now.date()
    day=(today+timedelta(days=1)).isoformat()
    root=Path("live_comparison")
    root.mkdir(exist_ok=True)
    dest=root/(day+".json")
    if not dest.exists():
        if not gfs_ready(now):
            print(f"Skipping early run for {day}: waiting until 06 UTC for {today} GFS 00Z")
            return
        item=load("forecast_history.json")[day][-1]
        issued=datetime.fromisoformat(item["captured_at"])
        if issued.tzinfo is None or not 0 <= (now-issued).total_seconds() < 10800 or item["lead_days"]!=1:
            raise ValueError("Stale V1")
        if item["combined"]["date"]!=day: raise ValueError(day)
        f=atmosphere(today.isoformat())
        versions=predict(day,item["models"],f,issued.astimezone(TZ).isoformat())
        versions["V1"]={k:item["combined"][k] for k in FIELDS}
        end=datetime.now(TZ)
        if end.date()!=today: raise ValueError("Missed cutoff")
        record=dict(target=day,captured_at=end.isoformat(),source_at=issued.isoformat(),
                    gfs_init=today.isoformat()+"T00:00Z",features=f,versions=versions,
                    models=item["models"],commit=os.getenv("GITHUB_SHA"))
        with dest.open("x") as file: json.dump(record,file,indent=2,allow_nan=False)
    obs=load("observations.json")
    errors={}
    for path in sorted(root.glob("????-??-??.json")):
        r=load(path)
        d=path.stem
        if r["target"]!=d or datetime.fromisoformat(r["captured_at"]).astimezone(TZ).date()!=date.fromisoformat(d)-timedelta(days=1):
            raise ValueError(d)
        for version in ("V1","V2","V3"):
            for k in FIELDS:
                if not math.isfinite(r["versions"][version][k]): raise ValueError(k)
        if d>=str(today) or any(obs.get(d,{}).get(k) is None for k in FIELDS): continue
        errors[d]={v:{k:abs(values[k]-obs[d][k]) for k in FIELDS} for v,values in r["versions"].items()}
    mae={v:{k:mean(e[v][k] for e in errors.values()) for k in FIELDS} for v in ("V1","V2","V3")} if errors else {}
    report=dict(latest=day,common_days=len(errors),mae=mae,absolute_errors=errors)
    (root/"scores.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    print(day,len(errors),mae)

if __name__=="__main__": run()
