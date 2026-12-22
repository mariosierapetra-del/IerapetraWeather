import json
from pathlib import Path
from statistics import mean
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge

rows=json.loads(Path("ml_dataset.json").read_text())
spec={"tmax":("local_isobaricInhPa_850.0_t_mean",),"tmin":("local_isobaricInhPa_850.0_t_min",),"rain":("local_atmosphereSingleLayer_0.0_pwat_mean","local_isobaricInhPa_700.0_r_mean"),"wind_mean":("local_isobaricInhPa_850.0_u_mean","local_isobaricInhPa_850.0_v_mean"),"gust":("local_isobaricInhPa_850.0_u_mean","local_isobaricInhPa_850.0_v_mean")}
out={}
for target,keys in spec.items():
    data=[r for r in rows if r["targets"].get(target) is not None and all(k in r["features"] for k in keys)]
    errors=[]; baseline=[]
    for i in range(8,len(data)):
        train=data[:i]; test=data[i]
        x=lambda r:[r["features"][k] for k in keys]
        y=[r["targets"][target] for r in train]
        model=make_pipeline(StandardScaler(),Ridge(alpha=10))
        model.fit([x(r) for r in train],y)
        pred=float(model.predict([x(test)])[0])
        if target in ("rain","wind_mean","gust"): pred=max(0,pred)
        actual=test["targets"][target]
        errors.append(abs(pred-actual)); baseline.append(abs(mean(y)-actual))
    out[target]={"test_days":len(errors),"mae":mean(errors) if errors else None,"baseline_mae":mean(baseline) if baseline else None}
Path("ml_pilot_results.json").write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
