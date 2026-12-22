"""Independent verification. Never changes production or the original pilots."""
import json, math, subprocess
from collections import defaultdict, Counter
from datetime import datetime, date, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from statistics import mean
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, LogisticRegression

TZ = ZoneInfo("Europe/Athens")
DAY = timedelta(days=1)
BOUNDS = dict(tmin=(-30,60), tmax=(-30,60), rain=(0,1000), gust=(0,350), wind=(0,250))
WET = 0.1


def load(path):
    return json.loads(Path(path).read_text())


def valid(x, low, high):
    return type(x) in (int,float) and math.isfinite(x) and low <= x <= high


def clean(row):
    values = {k:v for k,v in row.items() if k in BOUNDS and valid(v,*BOUNDS[k])}
    if values.get("tmin",-100) > values.get("tmax",100):
        del values["tmin"], values["tmax"]
    return values


def local(stamp):
    t = datetime.fromisoformat(stamp)
    if not t.tzinfo:
        raise ValueError("Missing timezone")
    return t.astimezone(TZ)


def git(*args):
    return subprocess.check_output(["git",*args],text=True)


def versions(path, limit):
    log = git("log","--first-parent",f"-{limit}","--format=%ct %H","--",path)
    for line in log.splitlines():
        ts, sha = line.split()
        yield datetime.fromtimestamp(int(ts), TZ), json.loads(git("show",sha+":"+path))


def station_audit():
    days = defaultdict(dict)
    flags = Counter()
    for commit, row in versions("station_now.json",1800):
        try:
            t = local(row["time"])
        except (ValueError, KeyError, TypeError):
            flags["bad_time"] += 1
            continue
        if not 0 <= (commit-t).total_seconds() <= 5400:
            flags["stale_or_future"] += 1
            continue
        if t in days[t.date()]:
            flags["duplicate"] += 1
        days[t.date()][t] = row
    report = {}
    for d, samples in sorted(days.items()):
        if d >= datetime.now(TZ).date():
            continue
        issues = Counter()
        prev = None
        for t, r in sorted(samples.items()):
            v = clean(r)
            if len(v)<5 or not valid(r.get("humidity"),0,100) or not valid(r.get("temp"),v.get("tmin",-30),v.get("tmax",60)):
                issues["missing_or_inconsistent"] += 1
            if prev:
                if t-prev > timedelta(minutes=90):
                    issues["gap"] += 1
                if v.get("rain",1001) < old.get("rain",0):
                    issues["rain_reset"] += 1
            prev, old = t, v
        if min(samples).hour or max(samples).hour != 23:
            issues["partial_day"] += 1
        report[str(d)] = dict(samples=len(samples), issues=issues,
                              last=clean(samples[max(samples)]) if not issues else {})
    return dict(flags=flags, days=report)


def published(day):
    # Verify availability of all four GFS files required by the existing pilots.
    stamps = []
    for h in ("00","06","12","18"):
        name = (day-DAY).strftime("%Y%m%d")
        url = f"https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{name}/{h}/atmos/gfs.t{h}z.pgrb2.0p25.f024"
        try:
            with urlopen(Request(url,method="HEAD"),timeout=6) as response:
                stamps.append(parsedate_to_datetime(response.headers["Last-Modified"]))
        except (OSError,ValueError,TypeError):
            return None
    return max(stamps)


def flow(direction, speed):
    if speed < 11:
        return "weak"
    return ("N","E","S","W")[int((direction+45)//90)%4]


def episodes(obs):
    # A full observed dry day separates wet spells. Gaps leave onset unknown.
    return [str(d) for d,r in sorted(obs.items()) if r.get("rain",0)>=WET
            and obs.get(d-DAY,{}).get("rain",math.inf)<WET]


def score(rows, key):
    errors = [abs(r[key]-r["actual"]) for r in rows]
    result = dict(n=len(rows), mae=mean(errors))
    if rows[0]["target"]=="rain":
        counts = Counter()
        wet_errors, probs = [], []
        for r, err in zip(rows,errors):
            wet = r["actual"]>=WET
            p = r.get("prob") if key=="V3" else None
            yes = p>=0.5 if p is not None else r[key]>=WET
            counts[("hit" if wet else "false_alarm") if yes else ("miss" if wet else "correct_dry")] += 1
            if wet:
                wet_errors.append(err)
            if p is not None:
                probs.append((p-int(wet))**2)
        result.update(occurrence=counts, wet_days=len(wet_errors),
                      wet_mm_mae=mean(wet_errors) if wet_errors else None,
                      brier=mean(probs) if probs else None, probability_days=len(probs))
    return result


def summarize(rows, keys):
    groups = defaultdict(list)
    for r in rows:
        for regime in ("all",r["flow"]):
            groups[f'D+{r["lead"]}/{regime}/{r["target"]}'].append(r)
    return {g:{k:score(rs,k) for k in keys} for g,rs in sorted(groups.items())}


def ridge(x,y):
    return make_pipeline(StandardScaler(),Ridge(alpha=20)).fit(x,y)


def predict(train,s,target):
    # Mirror V2/V3 residual fits, with only known labels.
    residual = [t["y"]-t["b"] for t in train]
    v2 = s["b"]+float(ridge([t["x2"] for t in train],residual).predict([s["x2"]])[0])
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
    return (max(0,v2) if target in ("gust","rain") else v2),pred,prob


def regime(u,v):
    if math.hypot(u,v)<3: return "weak"
    if abs(v)>=abs(u): return "north" if v<0 else "south"
    return "west" if u>0 else "east"

def terrain_features(profile,u,v):
    speed=math.hypot(u,v)
    if speed<0.1: return [0.0]*5
    bearing=math.degrees(math.atan2(-u,-v))%360
    a=int(bearing//5)*5; w=(bearing-a)/5
    s=profile["sectors"]
    keys=("barrier_m","mean_relief_m","horizon_deg","near_slope","positive_fraction")
    return [speed*((1-w)*s[str(a)][k]+w*s[str((a+5)%360)][k]) for k in keys]

def sample(d,models,f,target,terrain,clim):
    keys = {"tmax":["local_isobaricInhPa_850.0_t_mean"],
            "tmin":["local_isobaricInhPa_850.0_t_min"],
            "rain":["local_atmosphereSingleLayer_0.0_pwat_mean","local_isobaricInhPa_700.0_r_mean"],
            "gust":[]}[target]
    uv = ["local_isobaricInhPa_850.0_"+k+"_mean" for k in ("u","v")]
    vals = {k:m.get(target) for k,m in models.items()}
    if len(vals)!=6 or not all(valid(x,*BOUNDS[target]) for x in vals.values()):
        return
    if not all(valid(f.get(k),-1e6,1e6) for k in keys+uv):
        return
    u,v = [f[k] for k in uv]
    g = regime(u,v)
    b = mean(vals.values())
    base = [b,max(vals.values())-min(vals.values())]
    inputs = [f[k] for k in keys]
    x2 = (inputs or [u,v])+base
    x = inputs+[u,v,math.hypot(u,v),max(0,-v),max(0,v)]+base
    x += [float(g==k) for k in ("weak","north","south","west","east")]
    x.extend(terrain_features(terrain,u,v))
    if target=="rain":
        x.append(clim[d.month-1])
    return dict(day=d,x=x,x2=x2,b=b,g=g,vals=vals)


def run():
    today = datetime.now(TZ).date()
    obs = {date.fromisoformat(k):clean(v) for k,v in load("observations.json").items()
           if k<str(today)}
    revisions = list(versions("observations.json",100))
    dataset = {r["date"]:r["features"] for r in load("ml_dataset.json")}
    terrain = load("terrain_profile.json")
    clim = load("climatology.json")["monthly_rain_mm"]
    selected, flags = {}, Counter()
    for day, snapshots in load("forecast_history.json").items():
        d = date.fromisoformat(day)
        if d not in obs:
            continue
        for snap in snapshots:
            try:
                stamp = local(snap["captured_at"])
            except (KeyError,ValueError,TypeError):
                flags["invalid_timestamp"] += 1
                continue
            lead = (d-stamp.date()).days
            row = snap.get("combined",{})
            if lead<1 or row.get("date")!=day or lead!=snap.get("lead_days"):
                flags["same_day_or_mismatch"] += 1
                continue
            if (d,lead) not in selected or stamp>selected[d,lead][0]:
                selected[d,lead] = stamp,snap
    history = defaultdict(list)
    baseline, paired = [], []
    for (d,lead),(stamp,snap) in sorted(selected.items()):
        row = snap["combined"]
        forecast = clean(row)
        group = flow(row["dir"],forecast["wind"]) if valid(row.get("dir"),0,360) and "wind" in forecast else "unknown"
        available = None
        if lead==1 and str(d) in dataset:
            available = published(d)
            if available is None or available>stamp:
                flags["unverified_or_late_GFS_days"] += 1
        elif lead==1:
            flags["missing_dataset_days"] += 1
        known = next((data for ts,data in revisions if ts<=stamp),{})
        for target in ("rain","tmax","tmin","gust"):
            if target not in obs[d] or target not in forecast:
                flags["missing_or_invalid_"+target] += 1
                continue
            result = dict(day=str(d),issued=stamp.isoformat(),lead=lead,flow=group,
                          target=target,actual=obs[d][target],V1=forecast[target])
            baseline.append(result)
            if available is None or available>stamp:
                continue
            s = sample(d,snap["models"],dataset[str(d)],target,terrain,clim)
            if not s:
                flags["incomplete_"+target] += 1
                continue
            train = []
            for t in history[target]:
                y = clean(known.get(str(t["day"]),{})).get(target)
                if t["day"]<stamp.date() and y is not None:
                    train.append(dict(t,y=y))
            history[target].append(s)
            if len(train)<8:
                flags["warmup_"+target] += 1
                continue
            v2,v3,p = predict(train,s,target)
            paired.append(dict(result,V2=v2,V3=v3,prob=p,train_n=len(train),
                               last_training_day=str(train[-1]["day"]),gfs_available=available.isoformat()))
    starts = episodes(obs)
    paired_days = {r["day"] for r in paired if r["target"]=="rain"}
    station = station_audit()
    station_rows = []
    for r in baseline:
        measured = station["days"].get(r["day"],{}).get("last",{})
        if r["target"] in measured:
            station_rows.append(dict(r,actual=measured[r["target"]]))
    station["V1_last_reading_proxy"] = summarize(station_rows,["V1"])
    report = dict(reference="observations.json; live station audited separately",
                  method="Last pre-day snapshot per Athens calendar lead. D+1 V2/V3 reconstruction only. Wet >=0.1 mm, probability >=0.5 when available. Dry day before each confirmed onset.",
                  confirmed_onsets=starts,paired_onsets=sorted(paired_days.intersection(starts)),
                  excluded=flags,station=station,V1=summarize(baseline,["V1"]),
                  matched=summarize(paired,["V1","V2","V3"]),paired_rows=paired,archive=baseline)
    Path("verification.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    lines = ["# Ierapetra verification", report["method"], "",
             f"Confirmed rain onsets {len(starts)} · matched onsets {len(report['paired_onsets'])}",
             "", "## Matched MAE", "|Lead / flow / variable|Days|V1|V2|V3|", "|---|---:|---:|---:|---:|"]
    for k,m in report["matched"].items():
        lines.append(f"|{k}|{m['V1']['n']}|"+"|".join(f"{v['mae']:.2f}" for v in m.values())+"|")
    if not paired:
        lines.append("\nNo verified matched samples yet.")
    lines.extend(["", "Exclusions", str(dict(flags))])
    Path("summary.md").write_text("\n".join(lines))
    print("V1 rows",len(baseline),"paired rows",len(paired),"confirmed onsets",len(starts),flags)


if __name__=="__main__":
    run()
