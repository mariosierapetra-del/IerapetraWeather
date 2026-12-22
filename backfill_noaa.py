import json
from datetime import datetime, timedelta
from pathlib import Path
from herbie import Herbie
from collect_atmosphere import REGION

def main():
    days = sorted(json.loads(Path("observations.json").read_text()))
    root = Path("noaa_backfill")
    root.mkdir(exist_ok=True)
    pattern = r":(?:(?:TMP|RH|UGRD|VGRD|VVEL|HGT):(?:925|850|700|500) mb|(?:PRMSL|PWAT|CAPE|CIN):|TMP:surface)"
    count = 0
    for day in days:
        valid = datetime.fromisoformat(day)
        for hour in (0,6,12,18):
            target = valid + timedelta(hours=hour)
            path = root / (target.strftime('%Y%m%dT%H')+'Z.json')
            if path.exists():
                count += 1
                continue
            init = target - timedelta(hours=24)
            h = Herbie(init, model="gfs", product="pgrb2.0p25", fxx=24, priority=["aws"])
            try:
                datasets = h.xarray(pattern, remove_grib=True)
                if not isinstance(datasets,list):
                    datasets = [datasets]
                rows = {}
                for name,(lat,lon) in REGION.items():
                    rows[name] = []
                    for ds in datasets:
                        p = ds.sel(latitude=lat, longitude=lon, method="nearest")
                        rows[name].append(p.to_dict(data=True))
                path = root / (target.strftime("%Y%m%dT%H")+"Z.json")
                path.write_text(json.dumps({"init_utc":init.isoformat(),"valid_utc":target.isoformat(),"lead_hours":24,"points":rows},default=str))
                count += 1
            except Exception as e:
                print(target,repr(e),flush=True)
    if not count:
        raise RuntimeError("No NOAA forecasts extracted")
    print("Successful snapshots:",count)
if __name__ == "__main__":
    main()
