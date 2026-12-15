"""Builds the site data from test files (no internet) and checks the result.
Run:  python tests/test_build.py      (then: node tests/test_core.js)
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="tzdd_work_")
os.environ["TZIRS_DD_DATA"] = WORK
sys.path.insert(0, os.path.join(ROOT, "builder"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import build_index as B  # noqa: E402
import fixtures as F  # noqa: E402

T = B.T
imos = F.make_lists(WORK)
V1, V2, V3, V4 = imos["V1"], imos["V2"], imos["V3"], imos["V4"]
today = dt.date(2026, 12, 15)
d_recent = today - dt.timedelta(days=50)
d_old = today - dt.timedelta(days=500)
months = list(T._months_back(37, today))
calls = []


def fake_http(url, data=None, headers=None, timeout=60):
    calls.append(url)
    if "detention-lists/" in url:
        ym = url.rsplit("/", 1)[1][:6]
        if ym == months[0]:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        rows = ["# Ship Name IMO No Ship Type Flag Date Of Detention", "1 SOME OTHER SHIP 9074729 Bulk carrier Panama 03.%s.%s" % (ym[4:], ym[:4])]
        for d in (d_recent, d_old):
            if d.strftime("%Y%m") == ym:
                rows.append(f"2 BLUE WAVE {V4} General cargo Togo {d.strftime('%d.%m.%Y')}")
        return F.mkpdf(rows), 200
    if "watchlist" in url:
        return (f"<html><body><table><tr><td>1</td><td>NORTH STAR</td><td>{V4}</td><td>Detained twice</td></tr>"
                "</table>" + "x" * 400 + "</body></html>").encode(), 200
    if "underperform" in url:
        return F.mkpdf(["Under-performing ships", "1 OLD TIMER 9074729 Comoros"]), 200
    raise AssertionError("unexpected download " + url)


T._http = fake_http
out = tempfile.mkdtemp(prefix="tzdd_site_")
# lists come from the test files; PSC goes through the fake downloads
B.build_sanctions = (lambda f: (lambda download=True: f(False)))(B.build_sanctions)
n = B.main(out, download=True, today=today)
assert n == 6, n

meta = json.load(open(os.path.join(out, "meta.json")))
ships = json.load(open(os.path.join(out, "ships.json")))["rows"]
parties = json.load(open(os.path.join(out, "parties.json")))["rows"]
psc = json.load(open(os.path.join(out, "psc.json")))
assert all(l["ok"] for l in meta["lists"]), meta["lists"]
ship_imos = {i for r in ships for i in r[5]}
assert {V1, V2, V3} <= ship_imos, ship_imos
assert imos["CO"] not in ship_imos  # IMO company numbers are not ships
assert any("KAPITAN SHIPPING LTD" in r[4] for r in parties)
bs = meta["psc"][0]
assert bs["ok"] and len(bs["months"]) == 36 and bs["missing"] == [months[0]], (bs["months"][:3], bs["missing"])
assert [d["d"] for d in psc["bsmou"][V4]] == [d_old.isoformat(), d_recent.isoformat()], psc["bsmou"][V4]
assert "BLUE WAVE" in psc["bsmou"][V4][0]["r"]
assert psc["iomou"][V4][0]["l"] == "Watch list / alert" and "9074729" in psc["iomou"]
assert meta["psc"][1]["ok"]

# second build: old months come from the cache, only the 2 newest are fetched again
calls.clear()
B.main(out, download=True, today=today)
assert len([u for u in calls if "detention-lists" in u]) <= 2, calls

# every site down: the build still works from the cached copies
def down(url, **k):
    raise OSError("network down")
T._http = lambda url, data=None, headers=None, timeout=60: down(url)
B.main(out, download=True, today=today)
psc2 = json.load(open(os.path.join(out, "psc.json")))
assert psc2["bsmou"][V4] and psc2["iomou"][V4]

# copy the result next to the page so the Node test and a local preview can use it
dest = os.path.join(ROOT, "tests", "site_data")
shutil.rmtree(dest, ignore_errors=True)
shutil.copytree(out, dest)
json.dump(imos, open(os.path.join(dest, "imos.json"), "w"))
print("OK build", meta["built"], {l["key"]: l["records"] for l in meta["lists"]}, "BSMOU ships", bs["ships"])
r = subprocess.run(["node", os.path.join(ROOT, "tests", "test_core.js")], capture_output=True, text=True)
print(r.stdout.strip() or r.stderr.strip())
sys.exit(r.returncode)
