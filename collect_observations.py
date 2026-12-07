"""Probe public NOA station page without assuming its data format."""
import urllib.request
from html.parser import HTMLParser

URL = "https://penteli.meteo.gr/stations/ierapetra/"

class Page(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "iframe", "a", "meta"):
            print(tag, dict(attrs))
    def handle_data(self, data):
        if data.strip():
            print(data.strip()[:500])

if __name__ == "__main__":
    req = urllib.request.Request(URL, headers={"User-Agent": "IerapetraWeather/1.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        print(response.status, response.url, response.headers.get("Content-Type"))
        Page().feed(response.read(2000000).decode(response.headers.get_content_charset() or "utf-8", errors="replace"))

    for name in ("NOAAMO.TXT", "NOAAPRMO.TXT"):
        print("REPORT", name)
        req = urllib.request.Request(URL + name, headers={"User-Agent": "IerapetraWeather/1.0"})
        with urllib.request.urlopen(req, timeout=30) as response:
            print(response.read(100000).decode("utf-8", errors="replace"))
