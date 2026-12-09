import json, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

day_index = 1 if "--tomorrow" in sys.argv else 0
target = (datetime.now(ZoneInfo("Europe/Athens")).date() + timedelta(days=day_index)).isoformat()
days = json.loads(Path("forecast.json").read_text())["days"]
d = next((day for day in days if day["date"] == target), None)
if d is None:
    raise SystemExit(f"No forecast for {target}; refusing to generate a stale card")
im=Image.new("RGB",(1080,1080),"#102c4a")
g=ImageDraw.Draw(im)
for y in range(1080):
    t=y/1080
    g.line((0,y,1080,y),fill=(int(13+9*t),int(35+39*t),int(65+45*t)))
def label(x,y,s,size=34,color="#ffffff",bold=False,anchor="la"):
    f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans"+("-Bold" if bold else "")+".ttf",size)
    g.text((x,y),str(s),font=f,fill=color,anchor=anchor)
label(60,48,"IerapetraWeather",48,bold=True)
label(60,112,"ΑΥΡΙΑΝΗ ΠΡΟΓΝΩΣΗ" if day_index else "Ο ΚΑΙΡΟΣ ΣΗΜΕΡΑ",30,"#91ddff",True)
label(60,174,d["name"]+"  "+datetime.fromisoformat(d["date"]).strftime("%d/%m/%Y"),38)
g.rounded_rectangle((60,250,1020,535),radius=30,fill="#21496c")
label(100,280,"ΘΕΡΜΟΚΡΑΣΙΑ",30,"#b9dfff",True)
label(100,342,str(d["tmin"])+"°  /  "+str(d["tmax"])+"°C",76,bold=True)
label(100,451,"Ελάχιστη / Μέγιστη",28,"#b9dfff")
# Simple vector weather symbol, independent of emoji font support.
g.ellipse((825,300,925,400),fill="#ffd166")
if d["cloud"]>=25 or d["rain"]>=0.05:
    for b in [(765,365,865,445),(820,340,930,445),(885,375,965,445)]:
        g.ellipse(b,fill="#e1eff8")
    g.rounded_rectangle((765,395,965,450),radius=25,fill="#e1eff8")
if d["rain"]>=0.05:
    for x in (800,850,900):
        g.line((x,463,x-12,490),fill="#70d7ff",width=8)
dirs={"Β":"Βόρειοι","ΒΑ":"Βορειοανατολικοί","Α":"Ανατολικοί","ΝΑ":"Νοτιοανατολικοί","Ν":"Νότιοι","ΝΔ":"Νοτιοδυτικοί","Δ":"Δυτικοί","ΒΔ":"Βορειοδυτικοί"}
for x,y,title,value,sub in [
    (60,560,"ΑΝΕΜΟΙ",str(d["bft"])+" μποφόρ",dirs.get(d["dir_text"],d["dir_text"])),
    (555,560,"ΡΙΠΕΣ",str(d["gust_bft"])+" μποφόρ",str(d["gust"])+" km/h"),
    (60,750,"ΒΡΟΧΟΠΤΩΣΗ",str(d["rain"])+" mm","Ημερήσιο σύνολο"),
    (555,750,"ΝΕΦΟΚΑΛΥΨΗ",str(d["cloud"])+"%","Ημερήσια πρόγνωση")]:
    g.rounded_rectangle((x,y,x+465,y+170),radius=24,fill="#21496c")
    label(x+24,y+18,title,25,"#b9dfff",True)
    label(x+24,y+58,value,43,bold=True)
    label(x+24,y+119,sub,24,"#b9dfff")
label(540,950,"Συνδυαστική πρόγνωση 6 μοντέλων",28,"#b9dfff",anchor="ma")
label(540,1000,"ierapetraweather.com",32,bold=True,anchor="ma")
im.save("tomorrow-weather.jpg" if day_index else "daily-weather.jpg",quality=92,optimize=True)
