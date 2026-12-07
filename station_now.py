import json, re, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
from pathlib import Path

URL = "https://penteli.meteo.gr/stations/ierapetra/"
class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())

def parse(html):
    p = Page()
    p.feed(html)
    s = " ".join(p.parts)
    def match(pattern):
        m = re.search(pattern, s)
        if not m:
            raise ValueError("Missing station field: " + pattern)
        return m
    def number(pattern):
        return float(match(pattern).group(1))
    n = r"(-?\d+(?:\.\d+)?)"
    stamp = match(r"Latest Values / Τελευταίες Τιμές\s+(\d{2}/\d{2}/\d{4} \d{2}:\d{2})").group(1)
    dt = datetime.strptime(stamp, "%d/%m/%Y %H:%M").replace(tzinfo=ZoneInfo("Europe/Athens"))
    wind = match(r"Wind\s+Άνεμος\s+" + n + r"\s+Km/h at ([NSEW]{1,3})")
    extremes = match(r"High Temperature\s+Low Temperature\s+" + n + r"\s+°C at \d{2}:\d{2}\s+" + n)
    return dict(time=dt.isoformat(), temp=number(r"Temperature\s+Θερμοκρασία\s+"+n),
        humidity=number(r"Humidity\s+Υγρασία\s+"+n), wind=float(wind.group(1)), direction=wind.group(2),
        gust=number(r"High Wind Gust\s+"+n), rain=number(r"Today's Rain\s+Σημερινός Υετός\s+"+n),
        pressure=number(r"Barometer\s+Βαρόμετρο\s+"+n), tmax=float(extremes.group(1)), tmin=float(extremes.group(2)))

if __name__ == "__main__":
    req = urllib.request.Request(URL, headers={"User-Agent":"IerapetraWeather/1.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        data = parse(response.read(2000000).decode(response.headers.get_content_charset() or "utf-8"))
    path = Path("station_now.json")
    if path.exists() and datetime.fromisoformat(json.loads(path.read_text())["time"]) > datetime.fromisoformat(data["time"]):
        raise ValueError("Older station observation")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(data)
