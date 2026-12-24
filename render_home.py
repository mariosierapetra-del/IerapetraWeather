"""Refresh the no-JavaScript forecast in the homepage before publication."""
import json
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

MONTHS = "Ιανουαρίου Φεβρουαρίου Μαρτίου Απριλίου Μαΐου Ιουνίου Ιουλίου Αυγούστου Σεπτεμβρίου Οκτωβρίου Νοεμβρίου Δεκεμβρίου".split()


def render(page, forecast):
    days = forecast["days"]
    start = date.fromisoformat(days[0]["date"])
    if len(days) != 5:
        raise ValueError("Expected five forecast days")
    issued = datetime.fromisoformat(forecast["updated"]).astimezone(ZoneInfo("Europe/Athens"))
    cards = []
    for i, row in enumerate(days):
        day = date.fromisoformat(row["date"])
        if day != start + timedelta(days=i):
            raise ValueError("Nonconsecutive forecast dates")
        label = f'{row["name"]}, {day.day} {MONTHS[day.month-1]}'
        rain = format(row["rain"], ".1f").replace(".", ",")
        cards.append(
            f'<article class="day"><h2><time datetime="{day}">{escape(label)}</time></h2>'
            f'<p>{escape(row["text"])}</p><div class="row">Βροχόπτωση {rain} mm</div>'
            f'<small class="src">Έκδοση {issued:%d/%m/%Y, %H:%M} ώρα Ελλάδας</small></article>'
        )
    a, b = "<!-- forecast:start -->", "<!-- forecast:end -->"
    if page.count(a) != 1 or page.count(b) != 1 or page.index(a) >= page.index(b):
        raise ValueError("Missing forecast markers")
    return page.split(a)[0] + a + "\n" + "\n".join(cards) + "\n" + b + page.split(b)[1]


if __name__ == "__main__":
    path = Path("index.html")
    page = render(path.read_text(encoding="utf-8"), json.loads(Path("forecast.json").read_text()))
    path.write_text(page, encoding="utf-8")
