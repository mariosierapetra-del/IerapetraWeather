import json, calendar, re, urllib.request, math
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from forecast import get, KEYS, LAT, LON, at

START = date(2026,12,7)
NOW = datetime.now(ZoneInfo("Europe/Athens"))
TODAY = NOW.date()
URL = "https://penteli.meteo.gr/stations/ierapetra/"
FIELDS = {"tmax":"temperature_2m_max","tmin":"temperature_2m_min","rain":"precipitation_sum","wind":"wind_speed_10m_max","gust":"wind_gusts_10m_max"}

def read(path):
    return json.loads(path.read_text()) if path.exists() else {}

def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")

def predictions():
    path = Path("predictions.json")
    data = read(path)
    target = str(TODAY + timedelta(days=1))
    if TODAY >= START and target not in data:
        url = f"https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}&daily={','.join(FIELDS.values())},wind_speed_10m_mean&models={','.join(KEYS)}&timezone=Europe%2FAthens&forecast_days=2"
        d = get(url)["daily"]
        i = d["time"].index(target)
        models = {m:{k:at(d,f,m,i) for k,f in FIELDS.items()} | {"wind_mean":at(d,"wind_speed_10m_mean",m,i)} for m in KEYS}
        if not all(all(isinstance(v,(int,float)) and math.isfinite(v) for v in row.values()) for row in models.values()):
            raise ValueError("Incomplete model snapshot")
        data[target] = {"captured_at":NOW.isoformat(),"models":models}
    save(path,data)

def observations():
    path = Path("observations.json")
    data = read(path)
    for name in ("NOAAMO.TXT","NOAAPRMO.TXT"):
        req = urllib.request.Request(URL+name,headers={"User-Agent":"IerapetraWeather/1.0"})
        with urllib.request.urlopen(req,timeout=30) as response:
            report = response.read(100000).decode("utf-8",errors="replace")
        match = re.search(r"SUMMARY for ([A-Z]{3})\.?\s+(\d{4})",report)
        if not match or "RAIN  (mm), WIND SPEED (km/hr)" not in report:
            raise ValueError("Unexpected report format")
        month = list(calendar.month_abbr).index(match[1].title())
        year = int(match[2])
        for line in report.splitlines():
            p = line.split()
            if len(p)!=13 or not re.fullmatch(r"\d{2}",p[0]) or ":" not in p[3]:
                continue
            day = date(year,month,int(p[0]))
            if not START <= day < TODAY:
                continue
            def num(i):
                try:
                    v = float(p[i])
                    return v if math.isfinite(v) else None
                except ValueError:
                    return None
            row = {"tmax":num(2),"tmin":num(4),"rain":num(8),"wind_mean":num(9),"gust":num(10),"wind":None}
            if all(row[k] is not None for k in ("tmax","tmin","rain","wind_mean","gust")):
                data[str(day)] = row
    save(path,data)

if __name__ == "__main__":
    errors = []
    for task in (predictions, observations):
        try:
            task()
        except Exception as e:
            errors.append(str(e))
    if errors:
        raise RuntimeError("; ".join(errors))
