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
imos.update(F.make_extra(WORK))
for k in B.X.MIN_RECORDS:
    B.X.MIN_RECORDS[k] = 1
V1, V2, V3, V4 = imos["V1"], imos["V2"], imos["V3"], imos["V4"]
V5 = F.chk("971111")  # USCG detentions (this year's page and last year's report) and banned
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
        rows = ["IMO No. Ship Name Ship Flag Year of build Date of detention Date Of Release Nature of deficiencies",
                "9074729 SOME OTHER SHIP Panama 1995-02-01 Bulk carrier 03.%s.%s 05.%s.%s 15150 - ISM" % (ym[4:], ym[:4], ym[4:], ym[:4])]
        for d in (d_recent, d_old):
            if d.strftime("%Y%m") == ym:
                rows.append(f"{V4} BLUE WAVE Togo 1990-01-01 General cargo Poti; Georgia {d.strftime('%d.%m.%Y')} 7106 - Fire safety")
        return F.mkpdf(rows), 200
    if "watchlist" in url:
        return (f"<html><body><table><tr><td>1</td><td>NORTH STAR</td><td>{V4}</td><td>Detained twice</td></tr>"
                "</table>" + "x" * 400 + "</body></html>").encode(), 200
    if url == B.USCG_DET_PAGE:
        return (f'<html><table><tr><td class="sheader" colspan="5"><a name="0526"><strong>May 2026</strong></a></td></tr>'
                f'<tr><td><strong>{V5}</strong></td><td><strong>IRON GULL&nbsp;*</strong></td><td><strong>Validated</strong></td><td><strong>Panama</strong></td>'
                f'<td><a href="/Portals/9/DCO Documents/5p/x/detentions/202605/IRON GULL- 5-28-2026.pdf">PDF</a></td></tr></table>'
                f'<a href="/Portals/9/DCO Documents/5p/x/detentions/2025Detentions/2025 DETENTIONS-rptWebListOfDetentions.pdf">2025</a>'
                f'<a href="/Portals/9/DCO%20Documents/5p/x/detentions/2019SOLASComplete.pdf">2019</a>' + "x" * 2000 + '</html>').encode(), 200
    if "2025%20DETENTIONS" in url:
        return F.mkpdf(["Ship Name: IRON GULL", f"IMO Number: {V5}", "Date of Action: 3/4/2025", "Port: Houston, Texas", "Flag: Panama",
                        "Action Taken: Detention", "15105 - Resources and personnel", "Ship Name: OTHER ONE", "IMO Number: 9074729",
                        "Date of Action: 7/1/2025", "Flag: Malta", "Action Taken: Detention"] + ["x"] * 150), 200
    if url == B.USCG_BAN_PAGE:
        return (f"<html><table><tr><td>IMO Number</td><td>Vessel Name</td><td>Flag</td></tr><tr><td>{V5}</td><td>IRON GULL</td><td>Panama</td>"
                "<td>Gull Owner LLC</td><td>9/9/2026</td></tr></table>" + "x" * 2000 + "</html>").encode(), 200
    if "underperform" in url:
        return F.mkpdf(["Under-performing ships", "1 OLD TIMER 9074729 Comoros"]), 200
    raise AssertionError("unexpected download " + url)


T._http = fake_http
out = tempfile.mkdtemp(prefix="tzdd_site_")
# lists come from the test files; PSC goes through the fake downloads
B.build_sanctions = (lambda f: (lambda download=True: f(False)))(B.build_sanctions)
n = B.main(out, download=True, today=today)
assert n == 13, n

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
assert "BLUE WAVE" in psc["bsmou"][V4][0]["r"] and "Fire safety" in psc["bsmou"][V4][0]["r"] and "rel" not in psc["bsmou"][V4][0]
assert psc["bsmou"]["9074729"][0]["rel"] == psc["bsmou"]["9074729"][0]["d"][:8] + "05", psc["bsmou"]["9074729"][0]
assert any(r[0] == "UN_1718" and r[7] for r in ships) and any(r[0] == "CA" and r[7] for r in ships)
assert any(r[0] == "EU_VESSELS" and r[7] == "2025-05-20" for r in ships)
assert psc["iomou"][V4][0]["l"] == "Watch list / alert" and "9074729" in psc["iomou"]
assert meta["psc"][1]["ok"]
lists = {l["key"]: l for l in meta["lists"]}
for k, imo in (("CA", "CA1"), ("AU", "AU1"), ("CH", "CH1"), ("NZ", "NZ1"), ("JP", "JP1"), ("UN_1718", "UN1"), ("UA_GUR", "GU1")):
    assert any(r[0] == k and imos[imo] in r[5] for r in ships), (k, [r for r in ships if r[0] == k])
assert imos["CHX"] not in ship_imos  # de-listed in the Swiss file
assert any(r[0] == "AU" and r[4] == ["GREY HERON", "ASTER"] for r in ships)
assert any(r[0] == "UN_1718" and r[4] == ["KUM SAN", "Golden Way"] for r in ships)
assert any(r[0] == "UA_GUR" and "war-sanctions.gur.gov.ua/en/transport/ships/11" in r[6] and "Gabon" in r[6] for r in ships)
for k, name in (("CA", "Arctic Bridge Shipping LLC"), ("AU", "Northern Lights Trading FZE"), ("NZ", "Volga Tanker Management"),
                ("JP", "Baltic Star Shipping Co."), ("CH", "Kestrel Maritime Ltd")):
    assert any(r[0] == k and name in r[4] for r in parties), (k, [r for r in parties if r[0] == k])
us = meta["psc"][2]
assert us["key"] == "USCG" and us["ok"] is False and us["banned"] == 1, us   # ok needs > 50 detentions; the test has 3
assert sorted(d["d"] for d in psc["uscg"][V5]) == ["2025-03-04", "2026-05-28"], psc["uscg"][V5]
assert any("ISM" in d["r"] for d in psc["uscg"][V5]) and psc["uscgban"][V5][0]["l"].startswith("Banned")
assert not any("2019" in u for u in calls), calls  # reports older than 3 years are not read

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
assert psc2["bsmou"][V4] and psc2["iomou"][V4] and psc2["uscg"][V5] and psc2["uscgban"][V5]

# copy the result next to the page so the Node test and a local preview can use it
dest = os.path.join(ROOT, "tests", "site_data")
shutil.rmtree(dest, ignore_errors=True)
shutil.copytree(out, dest)
json.dump(imos, open(os.path.join(dest, "imos.json"), "w"))
print("OK build", meta["built"], {l["key"]: l["records"] for l in meta["lists"]}, "BSMOU ships", bs["ships"])
r = subprocess.run(["node", os.path.join(ROOT, "tests", "test_core.js")], capture_output=True, text=True)
print(r.stdout.strip() or r.stderr.strip())
sys.exit(r.returncode)
