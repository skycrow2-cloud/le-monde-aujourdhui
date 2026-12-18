"""Courbes de la bourse : historique quotidien depuis FRED (Réserve fédérale de Saint-Louis).
Usage : python3 -I tools/bourse.py charts.json [jours]   (défaut : 95 jours)
Écrit {"updated", "source", "series":[{id,label,unit,dec,points:[["AAAA-MM-JJ", valeur], ...]}]}."""
import csv, io, json, subprocess, sys, time, datetime as dt

SERIES = [  # id FRED, libellé, unité, décimales
    ("SP500", "S&P 500", "", 0),
    ("NASDAQCOM", "Nasdaq", "", 0),
    ("DJIA", "Dow Jones", "", 0),
    ("NIKKEI225", "Nikkei 225", "", 0),
    ("DCOILBRENTEU", "Pétrole Brent", "$", 2),
    ("DEXUSEU", "Euro / dollar", "$", 4),
    ("CBBTCUSD", "Bitcoin", "$", 0),
    ("VIXCLS", "VIX (peur)", "", 2),
]

def get(sid, start):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
    for k in range(3):
        try:
            txt = subprocess.run(["curl", "-sf", "-m", "40", url], capture_output=True, check=True).stdout.decode("utf-8")
            rows = list(csv.reader(io.StringIO(txt)))
            return [[d, float(v)] for d, v in rows[1:] if v not in ("", ".")]
        except Exception as e:
            err = e; time.sleep(3 * (k + 1))
    print("échec", sid, err, file=sys.stderr); return None

def main():
    out, days = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 95
    start = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    series = []
    for sid, label, unit, dec in SERIES:
        pts = get(sid, start)
        if pts and len(pts) >= 5:
            series.append({"id": sid, "label": label, "unit": unit, "dec": dec, "points": pts})
            print(f"{label}: {len(pts)} points, dernier {pts[-1][0]} = {pts[-1][1]}")
    if not series:
        sys.exit("aucune série")
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).isoformat(timespec="minutes")
    json.dump({"updated": now, "source": "https://fred.stlouisfed.org/", "series": series},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

main()
