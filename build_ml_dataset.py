import json, math
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from collections import defaultdict
from statistics import mean

def main():
    obs=json.loads(Path("observations.json").read_text())
    days=defaultdict(list)
    for path in sorted(Path("noaa_backfill").glob("*.json")):
        row=json.loads(path.read_text())
        valid=datetime.fromisoformat(row["valid_utc"]).replace(tzinfo=timezone.utc)
        init=datetime.fromisoformat(row["init_utc"]).replace(tzinfo=timezone.utc)
        local=valid.astimezone(ZoneInfo("Europe/Athens"))
        day=local.date().isoformat()
        cutoff=local.replace(hour=0,minute=0,second=0,microsecond=0)
        if init>=cutoff or day not in obs:
            continue
        features={}
        for region, datasets in row["points"].items():
            for ds in datasets:
                coords=ds["coords"]
                level=next((k for k in ("isobaricInhPa","surface","meanSea","atmosphereSingleLayer","pressureFromGroundLayer") if k in coords),"unknown")
                for name,var in ds["data_vars"].items():
                    values=var["data"]
                    if not isinstance(values,list):
                        values=[values]
                    levels=coords.get(level,{}).get("data",level)
                    if not isinstance(levels,list):
                        levels=[levels]
                    if len(values)!=len(levels):
                        continue
                    for lev,val in zip(levels,values):
                        if isinstance(val,(int,float)) and math.isfinite(val):
                            features[f"{region}_{level}_{lev}_{name}"]=val
        days[day].append(features)
    result=[]
    for day, snapshots in sorted(days.items()):
        if len(snapshots)!=4:
            continue
        keys=set.intersection(*(set(s) for s in snapshots))
        features={}
        for k in sorted(keys):
            vals=[s[k] for s in snapshots]
            for stat,fn in (("mean",mean),("min",min),("max",max)):
                features[k+"_"+stat]=fn(vals)
        targets={k:obs[day].get(k) for k in ("tmax","tmin","rain","wind_mean","gust")}
        result.append(dict(date=day,features=features,targets=targets))
    Path("ml_dataset.json").write_text(json.dumps(result,allow_nan=False))
    print("Daily samples:",len(result),"features:",len(result[0]["features"]) if result else 0)
    if not result:
        raise RuntimeError("No complete daily samples")
if __name__=="__main__":
    main()
