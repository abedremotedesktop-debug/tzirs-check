#!/usr/bin/env python3
"""
TZIRS Vessel Due Diligence Tool v3.2 (free)  (policy TZIRS-POL-RD-01 Rev.01)

Runs on your own PC: double-click "Start TZIRS DD Tool.bat" (opens http://127.0.0.1:8765).
You type an IMO number. Free and automatic, on every check:
  - the latest UN, EU, OFAC and UK sanctions lists are downloaded (time and the list's own date shown);
  - the IMO, the names those lists give for it and every name you add are screened on all of them;
  - PSC: US Coast Guard PSIX (exams, detentions, deficiencies), Black Sea MoU monthly detention lists
    (36 months), Indian Ocean MoU watch list and under-performing ships list;
  - news: GDELT world news search, last 3 months (DPRK, Russia/Iran, sanctions/detention topics);
  - ship particulars: USCG PSIX and Wikidata where they hold the ship;
  - IMO check digit, TZIRS PSC risk table (automatic and entered detentions) and age rules.
Sources that need a login or whose terms do not allow automated use (Equasis, GISIS, Paris/Med MoU THETIS,
Tokyo MoU, Black Sea BSIS, Abuja MoU, AIS sites, Google) open with one click; the report says why.
The result is an information report, grouped like the TZIRS policy, saved as PDF.

Packages (installed by the Start file, optional): rapidfuzz (better name matching), pypdf (reads PDF lists).
"""
import csv
import datetime as dt
import difflib
import html
import io
import json
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    from rapidfuzz import fuzz as _rf_fuzz  # optional, faster and better
except Exception:  # pragma: no cover
    _rf_fuzz = None

VERSION = "3.2"
HOST, PORT = "127.0.0.1", int(os.environ.get("TZIRS_DD_PORT", "8765"))
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("TZIRS_DD_DATA", os.path.join(APP_DIR, "data"))
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
MAX_AGE_HOURS = 1           # "Check vessel" always downloads fresh lists; "Update report" reuses them for up to 1 hour
MATCH_THRESHOLD = 85        # name similarity (0-100) reported as a potential match
STRONG_THRESHOLD = 95
UA = "TZIRS-DD-Tool/3.2 (vessel due diligence; python-urllib)"

# --------------------------------------------------------------------------- sources
SOURCES = [
    {
        "key": "UN", "name": "UN Security Council Consolidated List", "checklist": "C1",
        "files": {"main": "https://scsanctions.un.org/resources/xml/en/consolidated.xml"},
        "search": "https://scsanctions.un.org/search/",
    },
    {
        "key": "EU", "name": "EU Financial Sanctions Files (consolidated list)", "checklist": "C2",
        "files": {"main": "https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw"},
        "search": "https://data.europa.eu/apps/eusanctionstracker/",
    },
    {
        "key": "EU_VESSELS", "name": "EU designated vessels (Reg. 833/2014 Annex XLII and DPRK), as tabled by the Danish Maritime Authority", "checklist": "C2",
        "files": {"main": "https://www.dma.dk/growth-and-framework-conditions/maritime-sanctions/general-information/eu-vessel-designations"},
        "search": "https://www.sanctionsmap.eu/",
    },
    {
        "key": "OFAC_SDN", "name": "OFAC SDN List", "checklist": "C3",
        "files": {
            "main": "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV",
            "alt": "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ALT.CSV",
        },
        "search": "https://sanctionssearch.ofac.treas.gov/",
    },
    {
        "key": "OFAC_CONS", "name": "OFAC Consolidated (non-SDN) List", "checklist": "C3",
        "files": {
            "main": "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/CONS_PRIM.CSV",
            "alt": "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/CONS_ALT.CSV",
        },
        "search": "https://sanctionssearch.ofac.treas.gov/",
    },
    {
        "key": "UK", "name": "UK Sanctions List (FCDO, replaces OFSI list since 28 Jan 2026)", "checklist": "C4",
        "files": {"main": "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv"},
        "search": "https://search-uk-sanctions-list.service.gov.uk/",
    },
]

LINKS = {
    "gisis": ("IMO GISIS (Ship particulars)", "https://gisis.imo.org/Public/SHIPS/Default.aspx"),
    "equasis": ("Equasis", "https://www.equasis.org/EquasisWeb/public/HomePage"),
    "paris": ("Paris MoU / THETIS inspections", "https://portal.emsa.europa.eu/web/thetis/inspections"),
    "tokyo": ("Tokyo MoU / APCIS", "https://apcis.tmou.org/public/"),
    "uscg": ("USCG PSIX", "https://cgmix.uscg.mil/PSIX/PSIXSearch.aspx"),
    "medmou": ("Med MoU / THETIS-Med inspections", "https://portal.emsa.europa.eu/web/thetis-med/inspections"),
    "bsis": ("Black Sea MoU / BSIS", "https://bsis.bsmou.org/public/"),
    "parisdet": ("Paris MoU current detentions", "https://parismou.org/detentions/"),
    "gdelt": ("GDELT Project (news data)", "https://www.gdeltproject.org/"),
    "ofac_adv": ("OFAC recent actions & advisories", "https://ofac.treasury.gov/recent-actions"),
}


def vessel_links(imo):
    return {
        "marinetraffic": ("MarineTraffic", f"https://www.marinetraffic.com/en/ais/details/ships/imo:{imo}"),
        "vesselfinder": ("VesselFinder", f"https://www.vesselfinder.com/vessels/details/{imo}"),
        "balticshipping": ("BalticShipping (owner, manager, former names)", f"https://www.balticshipping.com/vessel/imo/{imo}"),
    }


# --------------------------------------------------------------------------- helpers
def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def imo_valid(imo):
    s = re.sub(r"\D", "", str(imo or ""))
    if len(s) != 7:
        return False
    total = sum(int(s[i]) * (7 - i) for i in range(6))
    return total % 10 == int(s[6])


IMO_RE = re.compile(r"IMO[^0-9]{0,20}?(\d{7})\b", re.I)


def find_vessel_imos(text):
    """7-digit IMO numbers in free text, skipping IMO *company* numbers (owners/managers)."""
    out = []
    for m in IMO_RE.finditer(text or ""):
        before = text[max(0, m.start() - 30):m.start()].lower()
        if "company" in before or "company" in m.group(0).lower():
            continue
        out.append(m.group(1))
    return out

LEGAL_WORDS = {
    "LTD", "LIMITED", "LLC", "L L C", "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY",
    "SA", "S A", "AS", "A S", "AG", "GMBH", "BV", "NV", "PLC", "PTE", "PVT", "FZE", "FZCO", "FZC", "FZ",
    "LLP", "LP", "SRL", "SPA", "OOO", "ZAO", "OAO", "PAO", "AO", "JSC", "PJSC", "CJSC", "SDN", "BHD",
    "SAS", "SARL", "KFT", "DOO", "AB", "OY", "KG", "TIC", "STI", "SAN", "VE", "AS", "LTDA",
    "THE", "OF", "AND", "&",
}
# frequent words that should not by themselves make two names "related"
WEAK_WORDS = {
    "SHIPPING", "SHIP", "MARITIME", "MARINE", "NAVIGATION", "TRADING", "TRADE", "INTERNATIONAL", "GLOBAL",
    "GROUP", "HOLDING", "HOLDINGS", "MANAGEMENT", "SERVICES", "SERVICE", "OCEAN", "SEA", "STAR", "LINE",
    "LINES", "TANKER", "TANKERS", "CARRIERS", "ENTERPRISE", "ENTERPRISES", "INVESTMENT", "INVESTMENTS",
    "LOGISTICS", "ENERGY", "OIL", "PETROLEUM", "GAS", "GENERAL", "INDUSTRIAL", "DEVELOPMENT", "COMMERCIAL",
    "GEMI", "HIZMETLERI", "DENIZCILIK", "TICARET", "NAKLIYAT", "AL", "EL", "BIN", "ABU", "ABD", "MOHAMMAD",
    "MOHAMMED", "MUHAMMAD", "ALI", "AHMAD", "AHMED", "HASSAN", "HUSSEIN",
}


def norm_name(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9؀-ۿЀ-ӿ ]+", " ", s)
    toks = [t for t in s.split() if t not in LEGAL_WORDS]
    return " ".join(toks)


def tokens(s):
    return [t for t in s.split() if len(t) >= 3]


def similarity(a, b):
    """a, b are normalised names. Returns 0-100."""
    if not a or not b:
        return 0
    if a == b:
        return 100
    if _rf_fuzz is not None:
        return max(_rf_fuzz.token_sort_ratio(a, b), 0.97 * _rf_fuzz.token_set_ratio(a, b) if min(len(a), len(b)) >= 8 else 0)
    sa, sb = " ".join(sorted(a.split())), " ".join(sorted(b.split()))
    r1 = difflib.SequenceMatcher(None, sa, sb).ratio() * 100
    r2 = difflib.SequenceMatcher(None, a, b).ratio() * 100
    return max(r1, r2)


# --------------------------------------------------------------------------- download
def http_get(url, timeout=180):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cache_path(key, part):
    return os.path.join(DATA_DIR, "lists", f"{key}.{part}.raw")


def meta_path():
    return os.path.join(DATA_DIR, "lists", "meta.json")


def load_meta():
    try:
        with open(meta_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_meta(m):
    os.makedirs(os.path.dirname(meta_path()), exist_ok=True)
    with open(meta_path(), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)


def download_source(src, force=False):
    meta = load_meta()
    m = meta.get(src["key"], {})
    fresh = False
    if m.get("ok") and m.get("downloaded"):
        age_h = (now_utc() - dt.datetime.fromisoformat(m["downloaded"])).total_seconds() / 3600
        fresh = age_h < MAX_AGE_HOURS and all(os.path.exists(cache_path(src["key"], p)) for p in src["files"])
    if fresh and not force:
        return m
    os.makedirs(os.path.join(DATA_DIR, "lists"), exist_ok=True)
    try:
        sizes, lastmod = {}, None
        for part, url in src["files"].items():
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = resp.read()
                lastmod = lastmod or resp.headers.get("Last-Modified")
            if len(data) < 500:
                raise RuntimeError(f"{part}: file too small ({len(data)} bytes)")
            tmp = cache_path(src["key"], part) + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, cache_path(src["key"], part))
            sizes[part] = len(data)
        m = {"ok": True, "downloaded": now_utc().isoformat(timespec="seconds"), "sizes": sizes, "error": None,
             "published": list_published(src, lastmod)}
    except Exception as e:
        had_old = all(os.path.exists(cache_path(src["key"], p)) for p in src["files"])
        m = dict(m)
        m.update({"ok": had_old and bool(m.get("downloaded")), "error": f"{type(e).__name__}: {e}",
                  "last_attempt": now_utc().isoformat(timespec="seconds")})
    meta = load_meta()
    meta[src["key"]] = m
    save_meta(meta)
    _PARSED.pop(src["key"], None)
    return m


def list_published(src, lastmod=None):
    """The list's own publication/update date, read from the file (or the server's Last-Modified date)."""
    try:
        with open(cache_path(src["key"], "main"), "rb") as f:
            head = f.read(200000).decode("utf-8", "replace")
    except Exception:
        head = ""
    pats = [r'dateGenerated="([^"]+)"', r'<swiss-sanctions-list[^>]*\bdate="([^"]+)"', r'generationDate="([^"]+)"', r"Report Date:?\s*([0-9]{1,2}[/.-][0-9]{1,2}[/.-][0-9]{2,4})",
            r"(?:Last updated|Updated|Opdateret)[^0-9]{0,30}(\d{1,2}[./ ]\s*(?:\d{1,2}|[A-Za-z]+)[./ ]\s*\d{4})"]
    for p in pats:
        m = re.search(p, head, re.I)
        if m:
            return m.group(1).strip()[:25]
    if lastmod:
        return "file dated " + lastmod
    return ""


_DL_LOCK = threading.Lock()


def update_all(force=False):
    with _DL_LOCK:
        out = {}
        for src in SOURCES:
            out[src["key"]] = download_source(src, force=force)
        return out


# --------------------------------------------------------------------------- parsers
# record = {id, names:[...], type: vessel|entity|individual|unknown, imos:[...], program, info}

def _read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


_MON = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def iso_day(s, dayfirst=True):
    """A listing date as YYYY-MM-DD: '2022-03-04', '04/03/2022' (day first unless told), '30-Mar-18',
    '4 March 2022', '2002.3.1', a datetime. Empty when no clear date."""
    if hasattr(s, "strftime"):
        return s.strftime("%Y-%m-%d")
    s = str(s or "").strip()
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
    else:
        m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", s)
        if m:
            a, b, y = (int(x) for x in m.groups())
            d, mo = (a, b) if dayfirst else (b, a)
        else:
            m = re.search(r"(\d{1,2})[- ]([A-Za-z]{3})[a-z]*\.?[- ,]+(\d{4}|\d{2})\b", s)
            if not m or m.group(2).lower() not in _MON:
                return ""
            d, mo, y = int(m.group(1)), _MON[m.group(2).lower()], int(m.group(3))
            if y < 100:
                y += 2000 if y < 70 else 1900
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def _finish(rec, blob):
    imos = set(rec.get("imos") or [])
    imos.update(find_vessel_imos(blob))
    rec["imos"] = sorted(i for i in imos if imo_valid(i))
    rec["names"] = [n for n in dict.fromkeys(x.strip() for x in rec["names"] if x and x.strip())]
    if rec["imos"] and rec.get("type") in (None, "", "unknown", "entity"):
        # some lists record ships as "entities"; a ship IMO number in the record marks it as a ship
        rec["type"] = "vessel"
    rec["info"] = (rec.get("info") or "")[:600]
    rec["listed"] = rec.get("listed") or ""
    return rec


def parse_un(src):
    path = cache_path(src["key"], "main")
    recs = []
    for _, el in ET.iterparse(path, events=("end",)):
        tag = _local(el.tag)
        if tag not in ("INDIVIDUAL", "ENTITY"):
            continue
        get = lambda t: " ".join((c.text or "").strip() for c in el.iter() if _local(c.tag) == t and c.text)
        names = []
        full = " ".join(x for x in (get("FIRST_NAME"), get("SECOND_NAME"), get("THIRD_NAME"), get("FOURTH_NAME")) if x)
        names.append(full)
        for c in el.iter():
            if _local(c.tag) == "ALIAS_NAME" and c.text:
                names.append(c.text)
            if _local(c.tag) == "NAME_ORIGINAL_SCRIPT" and c.text:
                names.append(c.text)
        blob = " ".join((c.text or "") for c in el.iter())
        rec = {
            "id": get("REFERENCE_NUMBER") or get("DATAID"),
            "names": names,
            "type": "individual" if tag == "INDIVIDUAL" else "entity",
            "program": get("UN_LIST_TYPE"),
            "info": get("COMMENTS1"),
            "listed": iso_day(get("LISTED_ON").split(" ")[0] if get("LISTED_ON") else ""),
        }
        recs.append(_finish(rec, blob))
        el.clear()
    return recs


def parse_eu(src):
    path = cache_path(src["key"], "main")
    recs = []
    for _, el in ET.iterparse(path, events=("end",)):
        if _local(el.tag) != "sanctionEntity":
            continue
        names, idnums, remarks, stype, regs = [], [], [], "", []
        pubs = [iso_day(c.get("publicationDate")) for c in el if _local(c.tag) == "regulation" and c.get("publicationDate")]
        for c in el.iter():
            t = _local(c.tag)
            if t == "nameAlias":
                wn = c.get("wholeName") or " ".join(x for x in (c.get("firstName"), c.get("middleName"), c.get("lastName")) if x)
                names.append(wn)
            elif t == "subjectType":
                stype = (c.get("code") or c.get("classificationCode") or "").lower()
            elif t == "identification":
                idnums.append(f"{c.get('identificationTypeDescription') or c.get('identificationTypeCode') or ''} {c.get('number') or ''}")
            elif t == "remark" and c.text:
                remarks.append(c.text)
            elif t == "regulation":
                regs.append(c.get("programme") or "")
        blob = " ".join(names + idnums + remarks + [el.get("designationDetails") or ""])
        typ = "individual" if stype in ("person", "p") else "entity" if stype in ("enterprise", "e") else "unknown"
        if re.search(r"\b(vessel|ship)\b", " ".join(idnums + remarks), re.I) and typ != "individual":
            typ = "vessel"
        rec = {"id": el.get("euReferenceNumber") or el.get("logicalId"), "names": names, "type": typ,
               "program": ", ".join(sorted(set(r for r in regs if r))), "info": " | ".join(remarks),
               "listed": iso_day(el.get("designationDate")) or min((p for p in pubs if p), default="")}
        recs.append(_finish(rec, blob))
        el.clear()
    return recs


def _ofac_rows(path):
    txt = _read_text(path)
    return list(csv.reader(io.StringIO(txt)))


def parse_ofac(src):
    main = _ofac_rows(cache_path(src["key"], "main"))
    alts = {}
    if "alt" in src["files"] and os.path.exists(cache_path(src["key"], "alt")):
        for row in _ofac_rows(cache_path(src["key"], "alt")):
            if len(row) >= 4:
                alts.setdefault(row[0].strip(), []).append(row[3].strip())
    nz = lambda v: "" if v is None or v.strip() == "-0-" else v.strip()
    recs = []
    for row in main:
        if len(row) < 12 or not row[0].strip().isdigit():
            continue
        ent, name, typ, prog, title, call, vtype, ton, grt, vflag, vowner, remarks = [nz(x) for x in row[:12]]
        t = typ.lower()
        typ2 = "vessel" if t == "vessel" else "individual" if t == "individual" else "aircraft" if t == "aircraft" else "entity"
        info = remarks
        if typ2 == "vessel":
            info = f"Type {vtype}; flag {vflag}; owner {vowner}; call sign {call}. {remarks}"
        rec = {"id": ent, "names": [name] + alts.get(ent, []), "type": typ2, "program": prog, "info": info}
        recs.append(_finish(rec, " ".join([name, remarks, vowner])))
    return recs


def parse_uk(src):
    txt = _read_text(cache_path(src["key"], "main"))
    rows = list(csv.reader(io.StringIO(txt)))
    hi = next((i for i, r in enumerate(rows[:20]) if any("unique id" in (c or "").lower() for c in r)), None)
    if hi is None:
        raise RuntimeError("UK list: header row not found (format may have changed)")
    hdr = [(h or "").strip().lower() for h in rows[hi]]

    def col(*cands, contains=False):
        for c in cands:
            for i, h in enumerate(hdr):
                if (c in h) if contains else (h == c):
                    return i
        return None

    i_id = col("unique id")
    i_names = [col(f"name {n}") for n in range(1, 7)]
    i_type = col("individual, entity, ship") or col("designation type") or col("individual, entity, ship", contains=True)
    i_imo = col("imo number") or col("imo", contains=True)
    i_reg = col("regime name") or col("regime", contains=True)
    i_info = col("other information")
    i_nonlatin = col("name non-latin script")
    i_owner = col("current owner/operator(s)")
    i_date = col("date designated")
    groups = {}
    for r in rows[hi + 1:]:
        if not r or i_id is None or i_id >= len(r) or not r[i_id].strip():
            continue
        g = groups.setdefault(r[i_id].strip(), {"names": [], "type": "", "imos": [], "program": set(), "info": "", "blob": [], "listed": ""})
        g_get = lambda i: r[i].strip() if i is not None and i < len(r) and r[i] else ""
        nm = " ".join(x for x in [g_get(i) for i in i_names[:5]] + [g_get(i_names[5])] if x)
        if nm:
            g["names"].append(nm)
        if g_get(i_nonlatin):
            g["names"].append(g_get(i_nonlatin))
        if g_get(i_type):
            g["type"] = g_get(i_type).lower()
        if g_get(i_imo):
            g["imos"] += re.findall(r"\d{7}", g_get(i_imo))
        if g_get(i_reg):
            g["program"].add(g_get(i_reg))
        if g_get(i_info) and not g["info"]:
            g["info"] = g_get(i_info)
        if g_get(i_owner):
            g["blob"].append("owner " + g_get(i_owner))
        d = iso_day(g_get(i_date))
        if d and (not g["listed"] or d < g["listed"]):
            g["listed"] = d
    recs = []
    for uid, g in groups.items():
        t = g["type"]
        typ = "vessel" if "ship" in t else "individual" if "individual" in t else "entity" if "entity" in t else "unknown"
        rec = {"id": uid, "names": g["names"], "type": typ, "imos": g["imos"], "program": ", ".join(sorted(g["program"])),
               "info": g["info"] + (" " + " ".join(g["blob"]) if g["blob"] else ""), "listed": g["listed"]}
        recs.append(_finish(rec, " ".join(g["names"]) + " " + g["info"]))
    return recs


def parse_dma(src):
    txt = _read_text(cache_path(src["key"], "main"))
    recs, i_date = [], None
    for i, tr in enumerate(re.findall(r"<tr[^>]*>(.*?)</tr>", txt, re.S | re.I)):
        cells = [html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
        cells = [re.sub(r"\s+", " ", c) for c in cells]
        if re.search(r"<th", tr, re.I):
            i_date = next((k for k, c in enumerate(cells) if "date" in c.lower()), None)
            continue
        imo = next((re.search(r"\b\d{7}\b", c).group(0) for c in cells if re.fullmatch(r"\D{0,6}\d{7}\D{0,3}", c or "")), None)
        if not imo:
            continue
        name = next((c for c in cells if re.search(r"[A-Za-z]{2}", c or "") and not re.search(r"\d{7}", c)), "")
        rec = {"id": f"DMA-{i}", "names": [name], "type": "vessel", "imos": [imo], "program": "EU",
               "info": " | ".join(cells), "listed": next((iso_day(c) for c in cells if re.fullmatch(r"\d{1,2}[./]\d{1,2}[./]\d{4}|\d{4}-\d{2}-\d{2}", c)), "")
               if i_date is not None else ""}
        recs.append(_finish(rec, ""))
    if not recs:
        raise RuntimeError("EU vessel table: no rows with IMO numbers found (page layout may have changed)")
    return recs


PARSERS = {"UN": parse_un, "EU": parse_eu, "EU_VESSELS": parse_dma, "OFAC_SDN": parse_ofac,
           "OFAC_CONS": parse_ofac, "UK": parse_uk}
_PARSED = {}
_LOCK = threading.Lock()


def get_index(src):
    """Parsed records + lookup structures for one source (cached in memory)."""
    with _LOCK:
        if src["key"] in _PARSED:
            return _PARSED[src["key"]]
        recs = PARSERS[src["key"]](src)
        by_imo, tok_idx, names = {}, {}, []
        for ri, r in enumerate(recs):
            for imo in r["imos"]:
                by_imo.setdefault(imo, []).append(ri)
            for n in r["names"]:
                nn = norm_name(n)
                if not nn:
                    continue
                ni = len(names)
                names.append((nn, ri, n))
                for t in set(tokens(nn)):
                    tok_idx.setdefault(t, []).append(ni)
        idx = {"recs": recs, "by_imo": by_imo, "tok": tok_idx, "names": names}
        _PARSED[src["key"]] = idx
        return idx


# --------------------------------------------------------------------------- screening
def name_hits(idx, query, kinds=None, threshold=MATCH_THRESHOLD, limit=5):
    q = norm_name(query)
    if not q:
        return []
    qt = set(tokens(q))
    strong_t = [t for t in qt if t not in WEAK_WORDS]
    cand = set()
    for t in (strong_t or qt):
        cand.update(idx["tok"].get(t, []))
    best = {}
    for ni in cand:
        nn, ri, orig = idx["names"][ni]
        rec = idx["recs"][ri]
        if kinds and rec["type"] not in kinds:
            continue
        sc = similarity(q, nn)
        # all words of one name appear in the other (e.g. "Ivan Petrov" vs "Petrov, Ivan Sergeyevich")
        a_t, b_t = set(q.split()), set(nn.split())
        small = a_t if len(a_t) <= len(b_t) else b_t
        if len(small) >= 2 and small <= (a_t | b_t) and small <= a_t and small <= b_t and (small - WEAK_WORDS):
            sc = max(sc, 90)
        if sc >= threshold and sc > best.get(ri, (0,))[0]:
            best[ri] = (sc, orig)
    out = []
    for ri, (sc, orig) in sorted(best.items(), key=lambda kv: -kv[1][0])[:limit]:
        r = idx["recs"][ri]
        out.append({"score": round(sc), "matched_name": orig, "list_id": r["id"], "type": r["type"],
                    "program": r["program"], "imos": r["imos"], "info": r["info"],
                    "strength": "strong" if sc >= STRONG_THRESHOLD else "possible"})
    return out


def screen(case):
    imo = re.sub(r"\D", "", case.get("imo", ""))
    vessel_names = [case.get("vessel_name", "")] + [x for x in re.split(r"[\n;]+", case.get("former_names", "")) if x.strip()]
    parties = []
    for role, key in (("Registered owner", "owner"), ("Technical manager", "manager"), ("Commercial operator", "operator")):
        if case.get(key, "").strip():
            parties.append((role, case[key].strip()))
    for u in re.split(r"[\n;]+", case.get("ubos", "")):
        if u.strip():
            parties.append(("UBO", u.strip()))
    for o in re.split(r"[\n;]+", case.get("other_parties", "")):
        if o.strip():
            parties.append(("Other party", o.strip()))

    meta = load_meta()
    # vessel names the lists themselves give for this IMO are screened on every list
    list_names = []
    if imo:
        for src in SOURCES:
            if not meta.get(src["key"], {}).get("ok"):
                continue
            try:
                idx = get_index(src)
            except Exception:
                continue
            for ri in idx["by_imo"].get(imo, []):
                for n in idx["recs"][ri]["names"]:
                    if n.strip() and norm_name(n) not in {norm_name(x) for x in vessel_names + list_names}:
                        list_names.append(n.strip())
    vessel_names = vessel_names + list_names
    case["_list_names"] = list_names
    results = []
    for src in SOURCES:
        m = meta.get(src["key"], {})
        r = {"key": src["key"], "name": src["name"], "checklist": src["checklist"], "search": src["search"],
             "downloaded": m.get("downloaded"), "error": m.get("error"), "ok": False, "hits": [], "records": 0,
             "published": m.get("published") or "", "stale": m.get("error") if m.get("ok") and m.get("error") else None}
        if not m.get("ok"):
            r["error"] = r["error"] or "List not downloaded yet"
            results.append(r)
            continue
        try:
            idx = get_index(src)
        except Exception as e:
            r["error"] = f"Could not read the list file: {type(e).__name__}: {e}"
            results.append(r)
            continue
        r["ok"], r["records"] = True, len(idx["recs"])
        imo_ids = set()
        if imo:
            for ri in idx["by_imo"].get(imo, []):
                imo_ids.add(idx["recs"][ri]["id"])
                rec = idx["recs"][ri]
                r["hits"].append({"subject": f"Vessel IMO {imo}", "role": "Vessel", "score": 100, "matched_name": (rec["names"] or ["?"])[0],
                                  "list_id": rec["id"], "type": rec["type"], "program": rec["program"], "imos": rec["imos"],
                                  "info": rec["info"], "strength": "IMO match"})
        for vn in vessel_names:
            if vn.strip():
                for h in name_hits(idx, vn, kinds={"vessel", "unknown"}, threshold=max(MATCH_THRESHOLD, 90)):
                    if h["list_id"] in imo_ids:
                        continue  # already reported as an IMO match
                    if imo and h["imos"] and imo not in h["imos"]:
                        h["strength"] = "name only (listed IMO differs)"
                    h.update({"subject": vn.strip(), "role": "Vessel name"})
                    r["hits"].append(h)
        for role, nm in parties:
            for h in name_hits(idx, nm, kinds={"entity", "individual", "unknown"} if role != "UBO" else {"individual", "unknown", "entity"}):
                h.update({"subject": nm, "role": role})
                r["hits"].append(h)
        results.append(r)
    return results, parties


def psc_assess(case, today=None, auto=None):
    today = today or dt.date.today()
    dets = []
    for d in case.get("detentions", []):
        try:
            date = dt.date.fromisoformat(d.get("date", ""))
        except ValueError:
            continue
        dets.append({**d, "_date": date, "source": d.get("source") or "Entered by agent"})
    for d in auto or []:
        try:
            date = dt.date.fromisoformat((d.get("date") or "")[:10] if len(d.get("date") or "") >= 10 else (d.get("date") or "") + "-15")
        except ValueError:
            continue
        if any(abs((x["_date"] - date).days) <= 3 for x in dets):
            continue  # same detention already entered or found by another source
        dets.append({**d, "_date": date})
    def within(months):
        cutoff = today - dt.timedelta(days=int(months * 30.44))
        return [d for d in dets if cutoff <= d["_date"] <= today]
    d36, d12, d6 = within(36), within(12), within(6)
    serious = [d for d in d36 if d.get("serious")]
    unknown = [d for d in d36 if d.get("serious") is None]
    n36, n12, n6 = len(d36), len(d12), len(d6)
    if serious:
        level, action = "RED - Critical", "Escalate immediately regardless of total count. Do not proceed without TZIRS Compliance clearance."
    elif n36 >= 3:
        level, action = "RED - Unacceptable", "Escalate to TZIRS Compliance. Registration subject to senior approval. Rejection likely."
    elif n12 >= 1:
        level, action = "AMBER - High", "Seek written commitment from owner on corrective actions before proceeding. Consider conditional registration."
    elif n36 >= 1:
        level, action = "AMBER - Elevated", "Proceed with caution. Request explanation from owner/manager. Flag for enhanced monitoring."
    else:
        level, action = "GREEN - Low Risk", "Proceed with registration. Standard monitoring."
    notes = []
    if n36 == 3:
        notes.append("The policy table puts 3 detentions in both AMBER (1-3) and RED (3+); this tool applies RED.")
    if n6:
        notes.append(f"{n6} detention(s) in the last 6 months: flag and discuss with TZIRS before submission, whatever the total.")
    if unknown:
        notes.append(f"{len(unknown)} detention(s) come from lists that do not give the grounds: check whether they were ISM/SOLAS/MARPOL related (Equasis or the MoU database).")
    return {"n36": n36, "n12": n12, "n6": n6, "serious": len(serious), "unknown": len(unknown), "level": level, "action": action, "notes": notes,
            "detentions": [{k: v for k, v in d.items() if k != "_date"} for d in sorted(dets, key=lambda x: x["_date"], reverse=True)]}


def age_assess(case, today=None):
    today = today or dt.date.today()
    try:
        y = int(str(case.get("build_year", "")).strip()[:4])
    except ValueError:
        return {"age": None, "level": "UNKNOWN", "note": "Build year not entered."}
    age = today.year - y
    tanker = "tanker" in (case.get("ship_type", "") or "").lower()
    if age > 30:
        return {"age": age, "level": "RED", "note": f"{age} years old (built {y}): over 30, must be discussed with TZIRS before submission."}
    if age > 25:
        return {"age": age, "level": "AMBER", "note": f"{age} years old (built {y}): over 25, additional assessment required" + (" (oil tanker: pay particular attention)." if tanker else ".")}
    return {"age": age, "level": "GREEN", "note": f"{age} years old (built {y})."}



# --------------------------------------------------------------------------- automatic online checks (free, no login)
# Only sources that are free, need no login and allow this kind of use are queried automatically:
#   USCG PSIX web service (US Coast Guard, public FOIA data, published as a web service)
#   Black Sea MoU monthly detention lists (bsmou.org: "public information and may be distributed or copied")
#   Indian Ocean MoU watch list and under-performing ships list (published for public view)
#   GDELT news search (free and open for any use, with credit to the GDELT Project)
#   Wikidata ship data (CC0 open data)
# Everything else stays a one-click link; the report says why (see LINK_ONLY).
ONLINE_MAX_AGE_HOURS = 6
PSIX_URL = "https://cgmix.uscg.mil/xml/PSIXData.asmx"
BSMOU_URL = "https://bsmou.org/downloads/detention-lists/{ym}.pdf"
IOMOU_WATCH_URL = "https://iomou.org/HOMEPAGE/watchlist.php?l1=6&l2=36"
IOMOU_UNDER_URL = "https://iomou.org/HOMEPAGE/underperformPDF.php"
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
WIKIDATA_URL = "https://query.wikidata.org/sparql"
SERIOUS_RE = re.compile(r"\b(ISM|SOLAS|MARPOL|safety management)\b", re.I)

LINK_ONLY = [
    ("Equasis", "Needs your own free login; automated use of the site is not allowed.", "https://www.equasis.org/EquasisWeb/public/HomePage"),
    ("IMO GISIS", "Needs your own free login.", "https://gisis.imo.org/Public/SHIPS/Default.aspx"),
    ("Paris MoU / THETIS", "Paris MoU terms do not allow storing or passing on the data without written permission.", "https://portal.emsa.europa.eu/web/thetis/inspections"),
    ("Paris MoU current detentions and bannings", "Same Paris MoU terms.", "https://parismou.org/detentions/"),
    ("Mediterranean MoU / THETIS-Med", "Search page in the EMSA portal, no data service for tools.", "https://portal.emsa.europa.eu/web/thetis-med/inspections"),
    ("Tokyo MoU / APCIS", "Tokyo MoU terms: data not to be used for commercial purposes without permission.", "https://apcis.tmou.org/isss/public_apcis.php?Action=getSearchForm"),
    ("Black Sea MoU full inspection database (BSIS)", "Captcha, and terms: not for commercial use. Its monthly detention lists are checked automatically.", "https://bsis.bsmou.org/public/"),
    ("Abuja MoU", "Terms: not for commercial use without permission.", "https://abujamou.org/inspection-database"),
    ("Riyadh, Caribbean and Vina del Mar MoUs", "No public data service; search by hand if the ship traded there.", "https://www.imo.org/en/ourwork/iiis/pages/port%20state%20control.aspx"),
    ("AIS history (MarineTraffic, VesselFinder)", "Site terms forbid automated collection; free AIS history services are paid or non-commercial only.", "https://www.marinetraffic.com/"),
    ("Google searches", "Google does not allow automated searches; the prefilled links open them for you.", "https://www.google.com/"),
]


def _http(url, data=None, headers=None, timeout=60):
    h = {"User-Agent": UA, "Accept": "*/*"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.status


def _records(xml_text):
    """Rows of a .NET DataSet XML (or any XML): every element whose children are all leaves."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out = []
    for el in root.iter():
        kids = list(el)
        if kids and all(len(list(k)) == 0 for k in kids):
            out.append({_local(k.tag): (k.text or "").strip() for k in kids})
    return out


def psix_call(op, params, timeout=60):
    body = "".join(f"<{k}>{html.escape(str(v or ''))}</{k}>" for k, v in params.items())
    env = ('<?xml version="1.0" encoding="utf-8"?><soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
           'xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
           f'<{op} xmlns="https://cgmix.uscg.mil">{body}</{op}></soap:Body></soap:Envelope>')
    raw, _ = _http(PSIX_URL, env.encode("utf-8"), {"Content-Type": "text/xml; charset=utf-8",
                                                   "SOAPAction": f'"https://cgmix.uscg.mil/{op}"'}, timeout)
    root = ET.fromstring(raw)
    for el in root.iter():
        if _local(el.tag) == op + "Result":
            inner = (el.text or "").strip()
            if not inner and len(list(el)):
                inner = ET.tostring(list(el)[0], encoding="unicode")
            return _records(inner) if inner.startswith("<") else []
    return []


def _pick(rec, *names):
    low = {k.lower(): v for k, v in rec.items()}
    for n in names:
        v = low.get(n.lower())
        if v:
            return v
    return ""


def _date(s):
    """Date from '2024-05-03T10:00:00', '05/03/2024 10:00', '03.05.2024' or '20240503T...'."""
    s = (s or "").strip()
    for rx, order in ((r"(\d{4})-(\d{2})-(\d{2})", "ymd"), (r"(\d{1,2})/(\d{1,2})/(\d{4})", "mdy"),
                      (r"(\d{1,2})\.(\d{1,2})\.(\d{4})", "dmy"), (r"^(\d{4})(\d{2})(\d{2})", "ymd")):
        m = re.search(rx, s)
        if m:
            a, b, c = (int(x) for x in m.groups())
            y, mo, d = {"ymd": (a, b, c), "mdy": (c, a, b), "dmy": (c, b, a)}[order]
            try:
                return dt.date(y, mo, d).isoformat()
            except ValueError:
                return ""
    return ""


def check_psix(imo, today=None):
    """USCG Port State Information Exchange: particulars, exams, detentions (operation controls), deficiencies."""
    today = today or dt.date.today()
    r = {"key": "USCG", "name": "USCG PSIX (US Coast Guard)", "coverage": "US port State control, last 36 months",
         "ok": False, "found": False, "identity": {}, "exams": [], "detentions": [], "error": None,
         "link": "https://cgmix.uscg.mil/PSIX/PSIXSearch.aspx"}
    empty = {k: "" for k in ("VesselID", "VesselName", "CallSign", "VIN", "HIN", "Flag", "Service", "BuildYear")}
    rows = psix_call("getVesselSummaryXMLString", {**empty, "VIN": imo})
    if not rows:
        rows = psix_call("getVesselSummaryXMLString", {**empty, "VesselID": imo})
    rows = [x for x in rows if _pick(x, "VesselID")]
    exact = [x for x in rows if imo in " ".join(x.values())]
    rows = exact or rows[:1]
    r["ok"] = True
    if not rows:
        return r
    v = rows[0]
    r["found"] = True
    vid = _pick(v, "VesselID")
    r["identity"] = {"vessel_name": _pick(v, "VesselName"), "flag": _pick(v, "CountryLookupName"),
                     "build_year": _pick(v, "ConstructionCompletedYear")[:4], "ship_type": _pick(v, "ServiceType"),
                     "call_sign": _pick(v, "VesselCallSign", "CallSign"), "status": _pick(v, "StatusLookupName")}
    start = today - dt.timedelta(days=int(36 * 30.44))
    cases, err = None, None
    for lo, hi in ((start.strftime("%m/%d/%Y"), today.strftime("%m/%d/%Y")), (start.isoformat(), today.isoformat()), ("", "")):
        try:
            cases = psix_call("getVesselCasesXMLString", {"VesselID": vid, "MinSearchDate": lo, "MaxSearchDate": hi})
            break
        except Exception as e:  # try the next date format
            err = e
    if cases is None:
        raise err
    for cs in cases[:40]:
        d = _date(_pick(cs, "StartDtTm"))
        if d and d < start.isoformat():
            continue
        aid = _pick(cs, "ActivityID", "ActivityNumber")
        ex = {"date": d, "port": _pick(cs, "USCGZonePort"), "type": _pick(cs, "TypeLookupName"),
              "psc": _pick(cs, "PortStateControlRelatedExamination"), "activity": aid, "controls": [], "deficiencies": 0, "serious": False}
        if aid:
            try:
                ctr = psix_call("getOperationControlsXMLString", {"ActivityID": aid})
                ex["controls"] = [" ".join(filter(None, (_pick(c, "TypeLookupName"), _pick(c, "CategoryLookupName"), _pick(c, "ReasonLookupName")))) for c in ctr]
                defs = psix_call("getVesselDeficienciesXMLString", {"ActivityNumber": aid})
                ex["deficiencies"] = len(defs)
                ex["serious"] = any(SERIOUS_RE.search(" ".join(x.values())) for x in defs)
                det = [c for c in ctr if re.search(r"detain|detention", " ".join(c.values()), re.I)]
                for c in det:
                    r["detentions"].append({"date": _date(_pick(c, "ImposedDtTm")) or d, "authority": f"USCG, {ex['port']}".strip(", "),
                                            "serious": ex["serious"], "notes": f"{ex['deficiencies']} deficienc{'y' if ex['deficiencies'] == 1 else 'ies'}"
                                            + ("; ISM/SOLAS/MARPOL deficiency recorded" if ex["serious"] else ""), "source": "USCG PSIX"})
            except Exception as e:  # keep the exam even if the detail call fails
                ex["error"] = f"{type(e).__name__}: {e}"
        r["exams"].append(ex)
    return r


# ---- PDF text (pypdf if installed, else a simple built-in reader)
try:
    from pypdf import PdfReader as _PdfReader  # optional
except Exception:  # pragma: no cover
    _PdfReader = None


def pdf_text(data):
    if _PdfReader is not None:
        try:
            return "\n".join((p.extract_text() or "") for p in _PdfReader(io.BytesIO(data)).pages)
        except Exception:
            pass
    import zlib
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        s = m.group(1)
        try:
            s = zlib.decompress(s)
        except Exception:
            pass
        for t in re.finditer(rb"\[(.*?)\]\s*TJ|\((.*?)\)\s*Tj|(T\*|ET|Td|TD)", s, re.S):
            if t.group(1) is not None:
                out.append(b"".join(re.findall(rb"\(((?:\\.|[^\\)])*)\)", t.group(1))).decode("latin-1"))
            elif t.group(2) is not None:
                out.append(t.group(2).decode("latin-1"))
            else:
                out.append("\n")
    txt = " ".join(out)
    return re.sub(r"\\([()\\])", r"\1", txt)


def _months_back(n, today):
    y, m = today.year, today.month
    for _ in range(n):
        yield f"{y:04d}{m:02d}"
        m -= 1
        if m == 0:
            y, m = y - 1, 12


def check_bsmou(imo, today=None, force=False):
    """Black Sea MoU monthly detention lists (PDF), last 37 months. Old months are kept on disk."""
    today = today or dt.date.today()
    folder = os.path.join(DATA_DIR, "psc", "bsmou")
    os.makedirs(folder, exist_ok=True)
    r = {"key": "BSMOU", "name": "Black Sea MoU monthly detention lists", "coverage": "", "ok": False, "found": False,
         "detentions": [], "error": None, "months": 0, "missing": [], "link": "https://bsmou.org/database/inspections/"}
    cutoff = today - dt.timedelta(days=int(36 * 30.44))
    read, errors = [], []
    for i, ym in enumerate(_months_back(37, today)):
        path = os.path.join(folder, ym + ".pdf")
        miss = path + ".missing"
        recent = i < 2
        if os.path.exists(path) and not (recent and force):
            data = open(path, "rb").read()
        elif os.path.exists(miss) and (time.time() - os.path.getmtime(miss) < (6 * 3600 if recent else 7 * 86400)):
            r["missing"].append(ym)
            continue
        else:
            try:
                data, _ = _http(BSMOU_URL.format(ym=ym), timeout=60)
                if not data.startswith(b"%PDF"):
                    raise ValueError("not a PDF")
                open(path, "wb").write(data)
                if os.path.exists(miss):
                    os.remove(miss)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    open(miss, "w").write(str(e.code))
                    r["missing"].append(ym)
                    continue
                errors.append(f"{ym}: {e}")
                if os.path.exists(path):
                    data = open(path, "rb").read()
                else:
                    continue
            except Exception as e:
                errors.append(f"{ym}: {type(e).__name__}: {e}")
                continue
        read.append(ym)
        txt = pdf_text(data)
        for m in re.finditer(re.escape(imo), txt):
            win = txt[m.end():m.end() + 250]
            dm = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", win)
            d = _date(dm.group(0)) if dm else ""
            if d and d < cutoff.isoformat():
                continue
            pre = txt[max(0, m.start() - 160):m.start()]
            prev = list(re.finditer(r"\d{2}\.\d{2}\.\d{4}", pre))
            pre = pre[prev[-1].end():] if prev else pre[-60:]
            row = re.sub(r"\s+", " ", pre + txt[m.start():m.end() + (dm.end() if dm else 80)]).strip()
            r["detentions"].append({"date": d or f"{ym[:4]}-{ym[4:]}", "authority": "Black Sea MoU", "serious": None,
                                    "notes": f"Monthly list {ym[:4]}-{ym[4:]}: {row[-160:]}. Grounds not published in the list (check BSIS or Equasis).",
                                    "source": "Black Sea MoU detention list"})
    r["months"] = len(read)
    r["ok"] = bool(read) and len(errors) <= 3
    if read:
        r["coverage"] = f"Detentions in Black Sea MoU ports, monthly lists {min(read)[:4]}-{min(read)[4:]} to {max(read)[:4]}-{max(read)[4:]}"
    if errors:
        r["error"] = f"{len(errors)} month(s) could not be downloaded: " + "; ".join(errors[:3])
    seen = set()
    r["detentions"] = [d for d in r["detentions"] if not (d["date"] in seen or seen.add(d["date"]))]
    r["found"] = bool(r["detentions"])
    return r


def check_iomou(imo):
    """Indian Ocean MoU: ships on watch list / alert and under-performing ships list."""
    r = {"key": "IOMOU", "name": "Indian Ocean MoU watch list and under-performing ships list", "coverage": "Ships the IOMOU publishes as on alert or under-performing",
         "ok": False, "found": False, "entries": [], "error": None, "link": "https://iomou.org/"}
    errs, got = [], 0
    for label, url, is_pdf in (("Watch list / alert", IOMOU_WATCH_URL, False), ("Under-performing ships list", IOMOU_UNDER_URL, True)):
        try:
            data, _ = _http(url, timeout=60)
            txt = pdf_text(data) if (is_pdf or data.startswith(b"%PDF")) else re.sub(r"<[^>]+>", " ", data.decode("utf-8", "replace"))
            txt = html.unescape(re.sub(r"\s+", " ", txt))
            got += 1
            for m in re.finditer(re.escape(imo), txt):
                r["entries"].append({"list": label, "text": txt[max(0, m.start() - 40):m.end() + 200].strip()})
        except Exception as e:
            errs.append(f"{label}: {type(e).__name__}: {e}")
    r["ok"] = got > 0
    r["found"] = bool(r["entries"])
    r["error"] = "; ".join(errs) or None
    return r


NEWS_TOPICS = [
    ("C6", "DPRK / North Korea", re.compile(r"north korea|dprk|pyongyang|nampo", re.I)),
    ("C7", "Russia / Iran", re.compile(r"russia|iran|irisl|shadow fleet|price cap", re.I)),
    ("E1", "Sanctions, detention, arrest, dark fleet", re.compile(r"sanction|detain|detention|arrest|seiz|dark fleet|spoof|ship-to-ship|smuggl|blacklist", re.I)),
]


def check_news(imo, name):
    """GDELT news search, last 3 months (the period GDELT's free search covers)."""
    r = {"key": "GDELT", "name": "GDELT news search (gdeltproject.org)", "coverage": "World news, last 3 months", "ok": False,
         "found": False, "articles": [], "queries": [], "error": None, "link": "https://www.gdeltproject.org/"}
    qs = [f'"{imo}"']
    nm = re.sub(r"[^A-Za-z0-9 \-]", " ", name or "").strip()
    if len(nm) >= 4:
        qs.append(f'"{nm}" (vessel OR tanker OR ship OR IMO)')
    seen, errs = set(), []
    for i, q in enumerate(qs):
        if i:
            time.sleep(5.5)  # GDELT asks for one request every 5 seconds
        url = GDELT_URL + "?" + urllib.parse.urlencode({"query": q, "mode": "artlist", "format": "json", "maxrecords": 75,
                                                         "timespan": "3months", "sort": "datedesc"})
        try:
            raw, _ = _http(url, timeout=60)
            txt = raw.decode("utf-8", "replace").strip()
            if not txt.startswith("{"):
                raise ValueError(txt[:150] or "empty answer")
            r["queries"].append(q)
            for a_ in json.loads(txt).get("articles", []) or []:
                u = a_.get("url", "")
                if u in seen:
                    continue
                seen.add(u)
                title = a_.get("title", "")
                topics = [ref for ref, _, rx in NEWS_TOPICS if rx.search(title)]
                r["articles"].append({"title": title, "url": u, "date": _date(a_.get("seendate", "")), "domain": a_.get("domain", ""),
                                      "language": a_.get("language", ""), "topics": topics, "query": q})
        except Exception as e:
            errs.append(f"{q}: {type(e).__name__}: {e}")
    r["ok"] = bool(r["queries"])
    r["found"] = bool(r["articles"])
    r["error"] = "; ".join(errs) or None
    return r


def check_wikidata(imo):
    q = ('SELECT ?ship ?shipLabel ?flagLabel ?typeLabel ?inception ?operatorLabel ?ownerLabel WHERE { '
         f'?ship wdt:P458 "{imo}" . OPTIONAL {{ ?ship wdt:P8047 ?flag }} OPTIONAL {{ ?ship wdt:P31 ?type }} '
         'OPTIONAL { ?ship wdt:P571 ?inception } OPTIONAL { ?ship wdt:P137 ?operator } OPTIONAL { ?ship wdt:P127 ?owner } '
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } LIMIT 20')
    r = {"key": "WIKIDATA", "name": "Wikidata (open data)", "coverage": "Ship facts recorded in Wikidata (mostly well-known ships)",
         "ok": False, "found": False, "identity": {}, "error": None, "link": "https://www.wikidata.org/"}
    raw, _ = _http(WIKIDATA_URL + "?" + urllib.parse.urlencode({"query": q, "format": "json"}),
                   headers={"Accept": "application/sparql-results+json"}, timeout=40)
    rows = json.loads(raw.decode("utf-8")).get("results", {}).get("bindings", [])
    r["ok"] = True
    if rows:
        val = lambda k: sorted({x[k]["value"] for x in rows if k in x})
        r["found"] = True
        r["identity"] = {"vessel_name": (val("shipLabel") or [""])[0], "flag": ", ".join(val("flagLabel")),
                         "ship_type": ", ".join(val("typeLabel")), "build_year": (val("inception") or [""])[0][:4],
                         "operator": ", ".join(val("operatorLabel")), "owner": ", ".join(val("ownerLabel")),
                         "url": (val("ship") or [""])[0]}
    return r


ONLINE_CHECKS = [("USCG", check_psix), ("BSMOU", check_bsmou), ("IOMOU", check_iomou), ("WIKIDATA", check_wikidata)]


def online_path(imo):
    return os.path.join(DATA_DIR, "online", f"{imo}.json")


def run_online(imo, name, force=False):
    """Run every automatic source (or reuse today's results for this IMO). Each source fails on its own."""
    try:
        with open(online_path(imo), encoding="utf-8") as f:
            cached = json.load(f)
    except Exception:
        cached = {}
    age_h = 1e9
    if cached.get("checked"):
        age_h = (now_utc() - dt.datetime.fromisoformat(cached["checked"])).total_seconds() / 3600
    out = cached if (cached and not force and age_h < ONLINE_MAX_AGE_HOURS) else {"checked": now_utc().isoformat(timespec="seconds"), "sources": {}}
    if out is not cached:
        for key, fn in ONLINE_CHECKS:
            t0 = now_utc().isoformat(timespec="seconds")
            try:
                res = fn(imo, force=True) if key == "BSMOU" else fn(imo)
            except Exception as e:
                res = {"key": key, "ok": False, "found": False, "error": f"{type(e).__name__}: {e}"}
            res["checked"] = t0
            out["sources"][key] = res
    news = out["sources"].get("GDELT")
    if force or not news or news.get("name_for") != (name or "") or not news.get("ok"):
        t0 = now_utc().isoformat(timespec="seconds")
        try:
            news = check_news(imo, name)
        except Exception as e:
            news = {"key": "GDELT", "ok": False, "found": False, "error": f"{type(e).__name__}: {e}"}
        news["checked"], news["name_for"] = t0, name or ""
        out["sources"]["GDELT"] = news
    os.makedirs(os.path.dirname(online_path(imo)), exist_ok=True)
    with open(online_path(imo), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    return out


ONLINE_NAMES = {"USCG": "USCG PSIX (US Coast Guard)", "BSMOU": "Black Sea MoU monthly detention lists",
                "IOMOU": "Indian Ocean MoU watch list and under-performing ships list", "WIKIDATA": "Wikidata (open data)",
                "GDELT": "GDELT news search (gdeltproject.org)"}


def auto_detentions(online):
    out = []
    for key in ("USCG", "BSMOU"):
        s = (online or {}).get("sources", {}).get(key) or {}
        out += [dict(d) for d in s.get("detentions", [])]
    return out


# --------------------------------------------------------------------------- web searches
def search_queries(imo, name):
    q = {"C6": [f'"IMO {imo}" "DPRK"', f'"IMO {imo}" "Nampo"'],
         "C7": [f'"IMO {imo}" "Russia"', f'"IMO {imo}" "Iran"', f'"IMO {imo}" "IRISL"'],
         "E1": []}
    if name:
        q["E1"] = [f'"{name}" "sanctions"', f'"{name}" "dark fleet"', f'"{name}" "detained"', f'"{name}" "arrest"']
    return q


def google_link(q):
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(q)


def run_searches(imo, name):
    """Prefilled search links (Google). Searching is done by you in the browser."""
    return {ref: [{"query": q, "link": google_link(q)} for q in qlist] for ref, qlist in search_queries(imo, name).items()}


# --------------------------------------------------------------------------- what the agent checks by hand
# (ref, label, where to look). Refs are the line numbers of the TZIRS Section 6 form.
MANUAL_LINES = [
    ("A3", "Name history reviewed: no unexplained name changes", "Equasis / GISIS"),
    ("A4", "Flag history verified: last two flags and dates", "Equasis / GISIS"),
    ("A5", "No sign of flag-hopping or false/unknown prior flag", "Equasis / GISIS"),
    ("B1", "Registered owner verified (corporate extract or equivalent)", "Corporate extract"),
    ("B2", "Technical manager verified", "DOC / Equasis"),
    ("B4", "Ownership chain traced: no unexplained opacity or layering", "Corporate documents"),
    ("B5", "Ultimate beneficial owner(s) identified", "Corporate documents"),
    ("C6", 'DPRK search: "IMO <no>" with "DPRK" / "Nampo"', "Google search"),
    ("C7", 'Russia/Iran search: "IMO <no>" with "Russia" / "Iran" / "IRISL"', "Google search"),
    ("E1", 'Media search: "<vessel name>" with "sanctions" / "detained" / "arrest"', "Google search"),
    ("D1", "Equasis PSC inspections, last 36 months", "Equasis"),
    ("D2", "Paris MoU and Mediterranean MoU detention history", "THETIS / THETIS-Med"),
    ("D3", "Tokyo MoU detention history (and other MoUs where the ship traded)", "Tokyo MoU / APCIS"),
    ("E2", "AIS history: no unexplained gaps, spoofing or identity changes", "MarineTraffic / VesselFinder"),
    ("E3", "No ship-to-ship transfers with sanctioned or high-risk ships", "MarineTraffic / VesselFinder"),
    ("E4", "No dark fleet signs: opaque ownership, frequent re-flagging, AIS anomalies", "Equasis / MarineTraffic"),
]
MANUAL_ITEMS = [r for r, _, _ in MANUAL_LINES]
NOT_CHECKED = "NOT CHECKED YET"
STATUS_TEXT = {"✓": "Clear: nothing found", "✗": "CONCERN", "N/A": "Not applicable"}


def _ts(s):
    s = (s or "")[:16].replace("T", " ")
    return (s + " UTC") if s else ""


AUTO_FIELDS = (("vessel_name", "Vessel name"), ("flag", "Flag"), ("build_year", "Year built"), ("ship_type", "Ship type"))


def apply_identity(case, online):
    """Fill empty ship particulars from the automatic sources (USCG PSIX first, then Wikidata)."""
    auto = dict(case.get("auto_src") or {})
    for key in ("USCG", "WIKIDATA"):
        s = (online or {}).get("sources", {}).get(key) or {}
        ident = s.get("identity") or {}
        for f, _ in AUTO_FIELDS:
            v = (ident.get(f) or "").strip()
            if v and not (case.get(f) or "").strip():
                case[f] = v
                auto[f] = {"value": v, "source": ONLINE_NAMES.get(key, key), "when": s.get("checked", "")}
    case["auto_src"] = auto


def run_case(case, online=None, fetch=False, force=False):
    """Screen the lists, run the automatic online checks and assemble every finding for the report."""
    case = dict(case)
    case["imo"] = re.sub(r"\D", "", case.get("imo", ""))
    for k in ("research", "research_mode", "_list_names", "refresh"):
        case.pop(k, None)
    case.setdefault("checked_at", {})
    sanc, parties = screen(case)
    list_names = case.pop("_list_names", [])
    name_from_list = False
    if not case.get("vessel_name", "").strip() and list_names:
        case["vessel_name"] = list_names[0]
        name_from_list = True
    if fetch:
        online = run_online(case["imo"], case.get("vessel_name", "").strip(), force=force)
    before = case.get("vessel_name", "")
    apply_identity(case, online)
    if case.get("vessel_name", "") != before:
        sanc, parties = screen(case)
        list_names = case.pop("_list_names", list_names) or list_names
        if fetch:
            online = run_online(case["imo"], case["vessel_name"], force=False)
    psc = psc_assess(case, auto=auto_detentions(online))
    age = age_assess(case)
    searches = run_searches(case["imo"], case.get("vessel_name", "").strip())
    res = {"case": case, "generated": now_utc().isoformat(timespec="seconds"), "tool_version": VERSION,
           "imo_valid": imo_valid(case["imo"]), "sanctions": sanc, "list_names": list_names, "name_from_list": name_from_list,
           "parties": parties, "psc": psc, "age": age, "searches": searches, "online": online or {},
           "links": {**LINKS, **vessel_links(case["imo"])}}
    res["flags"], res["not_checked"] = summarize(res)
    return res


def _manual(case, ref):
    return (case.get("manual") or {}).get(ref) or {}


def summarize(res):
    """Red/amber points and the items not yet checked."""
    c, red, amber, todo = res["case"], [], [], []
    if not res["imo_valid"]:
        red.append("IMO number fails the check digit")
    imo_hits = [(s["name"], h) for s in res["sanctions"] for h in s["hits"] if h["strength"] == "IMO match"]
    name_hits_ = [(s["name"], h) for s in res["sanctions"] for h in s["hits"] if h["strength"] != "IMO match"]
    for lst, h in imo_hits:
        red.append(f"Vessel IMO is listed: {lst} (ref {h['list_id']}, {h['program']})")
    for lst, h in name_hits_[:8]:
        red.append(f"Possible match to check: {h['role']} '{h['subject']}' ~ '{h['matched_name']}' on {lst} ({h['strength']}, {h['score']}%)")
    failed = [s["name"] for s in res["sanctions"] if not s["ok"]]
    if failed:
        todo.append("Sanctions lists not screened (download failed): " + ", ".join(failed))
    g = (c.get("gisis_status") or "").lower()
    if g in ("recycled", "broken-up"):
        red.append(f"GISIS status is {g}: such a ship cannot be registered")
    elif not g:
        todo.append("GISIS status")
    for f, lab in (("vessel_name", "Vessel name"), ("build_year", "Build year"), ("flag", "Current flag"), ("owner", "Registered owner"), ("manager", "Technical manager")):
        if not (c.get(f) or "").strip():
            todo.append(lab)
    for ref, lab, _ in MANUAL_LINES:
        m = _manual(c, ref)
        if m.get("status") == "✗":
            amber.append(f"{ref} {lab}: concern" + (f" ({m['notes']})" if m.get("notes") else ""))
        elif not m.get("status"):
            if ref in ("C6", "C7", "E1") and ((res.get("online") or {}).get("sources", {}).get("GDELT") or {}).get("ok"):
                continue  # covered by the automatic news search (last 3 months)
            todo.append(f"{ref} {lab.split(':')[0]}")
    srcs = (res.get("online") or {}).get("sources", {})
    if not srcs:
        todo.append("Automatic PSC and news checks (press Check vessel)")
    for key, s in srcs.items():
        if not s.get("ok"):
            todo.append(f"Automatic source not reached: {ONLINE_NAMES.get(key, key)}")
    io_ = srcs.get("IOMOU") or {}
    for en in io_.get("entries", []):
        amber.append(f"Listed on the Indian Ocean MoU {en['list'].lower()}")
    news = srcs.get("GDELT") or {}
    risky = [x for x in news.get("articles", []) if x.get("topics")]
    if risky:
        amber.append(f"{len(risky)} news article(s) in the last 3 months about sanctions, detention, Russia/Iran or DPRK: read them (section 5)")
    p = res["psc"]
    if p.get("unknown"):
        amber.append(f"{p['unknown']} detention(s) found without published grounds: check for ISM/SOLAS/MARPOL")
    if p["level"].startswith("RED"):
        red.append(f"PSC risk {p['level']}")
    elif p["level"].startswith("AMBER"):
        amber.append(f"PSC risk {p['level']}")
    if p["n6"]:
        red.append("Detention in the last 6 months: discuss with TZIRS before submission")
    a = res["age"]
    if a["level"] == "RED":
        red.append("Ship over 30 years: discuss with TZIRS before submission")
    elif a["level"] == "AMBER":
        amber.append("Ship over 25 years: additional assessment required")
    return {"red": red, "amber": amber}, todo


# --------------------------------------------------------------------------- report (HTML, printed to PDF)
def e(s):
    return html.escape(str(s if s is not None else ""))


def _link(u, t=None):
    return f'<a href="{e(u)}" target="_blank" rel="noopener">{e(t or u)}</a>'


def render_report(res):
    c = res["case"]
    ca = c.get("checked_at") or {}
    gen = _ts(res["generated"])
    ship_src = c.get("ship_src") or "VesselFinder / MarineTraffic / BalticShipping"
    own_src = c.get("own_src") or "Equasis"
    out = []
    a = out.append
    open_ = [False]

    def close():
        if open_[0]:
            a("</table>")
            open_[0] = False

    def sec(title):
        close()
        open_[0] = True
        a(f'<h2>{e(title)}</h2><table><tr><th class="ref">Ref</th><th class="it">Item</th><th>Finding</th><th class="so">Source</th><th class="wh">Checked</th></tr>')

    def row(ref, item, finding, source="", when="", cls=""):
        if finding in (None, ""):
            finding, cls, source, when = NOT_CHECKED, "pend", source, ""
        a(f'<tr><td class="ref">{e(ref)}</td><td>{e(item)}</td><td class="{cls}">{finding if cls == "raw" else e(finding)}</td>'
          f'<td>{e(source)}</td><td>{e(when)}</td></tr>')

    def field(ref, item, key, source, optional_after=None):
        """optional_after: a manual line; once it is checked, an empty field reads 'None entered'."""
        v = (c.get(key) or "").strip()
        if not v and optional_after and _manual(c, optional_after).get("status"):
            return row(ref, item, "None entered", "", "", "na")
        au = (c.get("auto_src") or {}).get(key) or {}
        if v and au.get("value") == v:
            return row(ref, item, v, au.get("source", "") + " (automatic)", _ts(au.get("when")))
        row(ref, item, v, source if v else "", _ts(ca.get(key)) if v else "")

    def manual(ref, item):
        m = _manual(c, ref)
        st = m.get("status")
        if not st:
            return row(ref, item, "")
        txt = STATUS_TEXT.get(st, st) + (f". {m['notes']}" if m.get("notes") else "")
        row(ref, item, txt, m.get("source") or "", _ts(ca.get("m_" + ref)), "bad" if st == "✗" else "ok" if st == "✓" else "")

    a('<div class="report">')
    a(f'<h1>Vessel due diligence information: {e(c.get("vessel_name") or "vessel")} (IMO {e(c.get("imo"))})</h1>')
    a(f'<p class="sub">For the TZIRS Agent Due Diligence &amp; PSC Checklist (TZIRS-POL-RD-01 Rev.01, Section 6). '
      f'Report made {e(gen)} by TZIRS DD Tool {e(res["tool_version"])}. Refs match the lines of the TZIRS form.</p>')

    fl = res["flags"]
    cls = "bad" if fl["red"] else "warn" if fl["amber"] else "pend" if res["not_checked"] else "ok"
    a(f'<div class="verdict {cls}">')
    if fl["red"]:
        a("<b>RED: escalate to TZIRS Compliance before proceeding</b><ul>" + "".join(f"<li>{e(x)}</li>" for x in fl["red"]) + "</ul>")
    if fl["amber"]:
        a("<b>AMBER: document an explanation</b><ul>" + "".join(f"<li>{e(x)}</li>" for x in fl["amber"]) + "</ul>")
    if not fl["red"] and not fl["amber"]:
        a("<b>No red or amber points in what has been checked.</b>")
    if res["not_checked"]:
        a('<div class="pend"><b>Not checked yet:</b> ' + e("; ".join(res["not_checked"])) + "</div>")
    a("</div>")

    # 1 identity
    sec("1. Vessel identity and IMO status")
    row("A1", "IMO number", f"{c.get('imo')}: check digit {'valid' if res['imo_valid'] else 'INVALID'}. Compare it with the ship's documents.",
        "Calculated by the tool", gen, "ok" if res["imo_valid"] else "bad")
    g = (c.get("gisis_status") or "").lower()
    row("A2", "Status in IMO GISIS (active / recycled / broken-up)", {"active": "Active", "recycled": "RECYCLED", "broken-up": "BROKEN-UP"}.get(g, ""),
        "IMO GISIS", _ts(ca.get("gisis_status")), "bad" if g in ("recycled", "broken-up") else "ok" if g else "")
    if res.get("name_from_list"):
        row("", "Vessel name", c.get("vessel_name"), "Name given by the sanctions list for this IMO", gen)
    else:
        field("", "Vessel name", "vessel_name", ship_src)
    field("", "Ship type", "ship_type", ship_src)
    field("", "Year built", "build_year", ship_src)
    srcs = (res.get("online") or {}).get("sources", {})
    us, wd = srcs.get("USCG") or {}, srcs.get("WIKIDATA") or {}
    if us.get("found"):
        i = us.get("identity", {})
        row("", "USCG record", "; ".join(f"{k}: {v}" for k, v in (("Name", i.get("vessel_name")), ("Flag", i.get("flag")), ("Type", i.get("ship_type")),
            ("Built", i.get("build_year")), ("Call sign", i.get("call_sign")), ("Status", i.get("status"))) if v), "USCG PSIX (automatic)", _ts(us.get("checked")))
    if wd.get("found"):
        i = wd.get("identity", {})
        row("", "Wikidata record", "; ".join(f"{k}: {v}" for k, v in (("Name", i.get("vessel_name")), ("Flag", i.get("flag")), ("Type", i.get("ship_type")),
            ("Built", i.get("build_year")), ("Owner", i.get("owner")), ("Operator", i.get("operator"))) if v), "Wikidata (automatic, open data)", _ts(wd.get("checked")))

    # 2 name and flag history
    sec("2. Name and flag history")
    field("A3", "Former names", "former_names", own_src, "A3")
    manual("A3", "Name changes explained")
    field("A4", "Current flag", "flag", ship_src)
    field("A4", "Previous flag 1 (dates)", "flag1", own_src, "A4")
    field("A4", "Previous flag 2 (dates)", "flag2", own_src, "A4")
    manual("A4", "Flag history verified")
    manual("A5", "No flag-hopping or false/unknown prior flag")

    # 3 ownership
    sec("3. Ownership and management")
    field("B1", "Registered owner", "owner", own_src)
    manual("B1", "Registered owner verified (corporate extract)")
    field("B2", "Technical / ISM manager", "manager", own_src)
    manual("B2", "Technical manager verified")
    v = (c.get("operator") or "").strip()
    row("B3", "Commercial operator / charterer", v or "None entered (fill in if applicable)", own_src if v else "", _ts(ca.get("operator")) if v else "", "" if v else "na")
    field("B5", "Ultimate beneficial owner(s)", "ubos", "Entered by agent", "B5")
    manual("B5", "UBO identified (natural persons)")
    manual("B4", "Ownership chain: no unexplained opacity or layering")
    if (c.get("other_parties") or "").strip():
        field("", "Other parties", "other_parties", "Entered by agent")

    # 4 sanctions
    close()
    a('<h2>4. Sanctions screening (automatic, official lists)</h2>')
    a('<table><tr><th class="ref">Ref</th><th>List</th><th>Downloaded</th><th>List\'s own date</th><th>Result</th></tr>')
    for s in res["sanctions"]:
        if not s["ok"]:
            a(f'<tr><td class="ref">{e(s["checklist"])}</td><td>{e(s["name"])}</td><td colspan="2" class="bad">NOT SCREENED: {e(s.get("error"))}</td>'
              f'<td>Search by hand: {_link(s["search"])}</td></tr>')
            continue
        dl = _ts(s.get("downloaded"))
        if s.get("stale"):
            dl += f' <span class="bad">(old copy: today\'s download failed: {e(s["stale"])})</span>'
        else:
            dl = e(dl)
        hits = "".join(f'<div class="hit"><b>{e(h["role"])} {e(h["subject"])}</b> ~ {e(h["matched_name"])} [{e(h["strength"])}, {h["score"]}%] '
                       f'ref {e(h["list_id"])} ({e(h["program"])}){(" IMO " + e(", ".join(h["imos"]))) if h["imos"] else ""}<br><small>{e(h["info"][:250])}</small></div>'
                       for h in s["hits"])
        a(f'<tr><td class="ref">{e(s["checklist"])}</td><td>{e(s["name"])}<br><small>{s["records"]} records</small></td><td>{dl}</td><td>{e(s.get("published") or "not stated in the file")}</td>'
          f'<td class="{"bad" if s["hits"] else "ok"}">{hits or "No match"}</td></tr>')
    a("</table>")
    screened = [f"vessel IMO {c.get('imo')}"] + [f"vessel name {n}" for n in [c.get("vessel_name", "")] + re.split(r"[\n;]+", c.get("former_names", "")) + res["list_names"] if n and n.strip()]
    screened += [f"{r.lower()} {n}" for r, n in res["parties"]]
    a(f'<p class="small">Screened on every list: {e("; ".join(dict.fromkeys(screened)))}. '
      + ("Names the lists give for this IMO were screened too. " if res["list_names"] else "")
      + ("No owner, manager or other party entered yet, so only the vessel was screened. " if not res["parties"] else "")
      + f'IMO matched exactly; names matched at {MATCH_THRESHOLD}% similarity or more. A name match is a lead to check, not a confirmed designation; '
      'any match goes to TZIRS Compliance (policy Step 3). Also review OFAC maritime advisories: ' + _link(LINKS["ofac_adv"][1]) + "</p>")

    # 5 searches
    sec("5. DPRK, Russia/Iran and media searches")
    news = srcs.get("GDELT") or {}
    arts = news.get("articles", [])
    for ref, label, _ in NEWS_TOPICS:
        hits_ = [x for x in arts if ref in x.get("topics", [])]
        if not news:
            row(ref, f"Automatic news search: {label}", "")
        elif not news.get("ok"):
            row(ref, f"Automatic news search: {label}", f"Not reached: {news.get('error')}", "GDELT", _ts(news.get("checked")), "pend")
        else:
            row(ref, f"Automatic news search: {label}", f"{len(hits_)} article(s) in the last 3 months" + (": see the list below" if hits_ else ": none found"),
                "GDELT news search (automatic)", _ts(news.get("checked")), "warn" if hits_ else "ok")
    for ref in ("C6", "C7", "E1"):
        if _manual(c, ref).get("status") or not news.get("ok"):
            manual(ref, dict((r, l) for r, l, _ in MANUAL_LINES)[ref])
    close()
    if news.get("ok"):
        top = [x for x in arts if x.get("topics")] + [x for x in arts if not x.get("topics")]
        if top:
            a('<table><tr><th>Date</th><th>Article</th><th>Topic</th><th>Site</th></tr>')
            for x in top[:12]:
                a(f'<tr><td>{e(x.get("date"))}</td><td>{_link(x["url"], x.get("title") or x["url"])}</td>'
                  f'<td class="{"warn" if x.get("topics") else ""}">{e(", ".join(x.get("topics", [])) or "mention only")}</td><td>{e(x.get("domain"))}</td></tr>')
            a("</table>")
            if len(top) > 12:
                a(f'<p class="small">{len(top) - 12} more article(s) not shown.</p>')
        a(f'<p class="small">Searched: {e(" and ".join(news.get("queries", [])))}. News data: the GDELT Project, gdeltproject.org. '
          'GDELT covers the last 3 months only; for older news use the prefilled Google searches below.</p>')
    a("<p class='small'>Searches: " + " · ".join(_link(x["link"], x["query"]) for ref in ("C6", "C7", "E1") for x in res["searches"].get(ref, [])) + "</p>")

    # 6 AIS
    sec("6. AIS history and dark fleet signs")
    for ref in ("E2", "E3", "E4"):
        manual(ref, dict((r, l) for r, l, _ in MANUAL_LINES)[ref])

    # 7 age
    ag = res["age"]
    sec("7. Vessel age")
    row("E5", "Age and TZIRS rule (over 25: extra review; over 30: discuss with TZIRS)",
        "" if ag["level"] == "UNKNOWN" else f"{ag['level']}: {ag['note']}", ship_src, _ts(ca.get("build_year")),
        {"RED": "bad", "AMBER": "warn", "GREEN": "ok"}.get(ag["level"], ""))

    # 8 PSC
    p = res["psc"]
    sec("8. Port State Control: detentions")
    us, bs, io_ = srcs.get("USCG") or {}, srcs.get("BSMOU") or {}, srcs.get("IOMOU") or {}
    if not us:
        row("D4", "USCG PSIX: US port State control (automatic)", "")
    elif not us.get("ok"):
        row("D4", "USCG PSIX: US port State control (automatic)", f"Not reached: {us.get('error')}. Search by hand: {LINKS['uscg'][1]}", "USCG PSIX", _ts(us.get("checked")), "pend")
    elif not us.get("found"):
        row("D4", "USCG PSIX: US port State control (automatic)", "No record of this IMO in the US Coast Guard system (ship has not been examined in the US)",
            "USCG PSIX (automatic)", _ts(us.get("checked")), "ok")
    else:
        exs = us.get("exams", [])
        row("D4", "USCG PSIX: US port State control (automatic)",
            f"{len(exs)} US Coast Guard exam(s) in 36 months, {len(us.get('detentions', []))} with a detention"
            + ("" if not exs else ". Exams: " + "; ".join(f"{x['date']} {x['port']} {x['type']}".strip() + (f" ({x['deficiencies']} deficienc{'y' if x['deficiencies'] == 1 else 'ies'})" if x.get("deficiencies") else "") for x in exs[:8])),
            "USCG PSIX (automatic)", _ts(us.get("checked")), "bad" if us.get("detentions") else "ok")
    if not bs:
        row("", "Black Sea MoU detention lists, 36 months (automatic)", "")
    elif not bs.get("ok"):
        row("", "Black Sea MoU detention lists, 36 months (automatic)", f"Not reached: {bs.get('error')}", "bsmou.org", _ts(bs.get("checked")), "pend")
    else:
        row("", "Black Sea MoU detention lists, 36 months (automatic)",
            (f"{len(bs['detentions'])} detention(s) found: " + ", ".join(d["date"] for d in bs["detentions"])) if bs.get("found") else "Not on any monthly list",
            f"Black Sea MoU, {bs.get('months')} monthly lists (automatic)", _ts(bs.get("checked")), "bad" if bs.get("found") else "ok")
    if io_:
        row("", "Indian Ocean MoU watch list and under-performing ships (automatic)",
            ("Listed: " + " | ".join(f"{x['list']}: {x['text'][:160]}" for x in io_["entries"])) if io_.get("found")
            else (f"Not reached: {io_.get('error')}" if not io_.get("ok") else "Not listed"),
            "IOMOU published lists (automatic)", _ts(io_.get("checked")), "warn" if io_.get("found") else "ok" if io_.get("ok") else "pend")
    for ref in ("D1", "D2", "D3"):
        manual(ref, dict((r, l) for r, l, _ in MANUAL_LINES)[ref])
    psc_checked = bool(_manual(c, "D1").get("status")) or all(_manual(c, r).get("status") for r in ("D2", "D3"))
    pend = "" if psc_checked else " (provisional: automatic sources cover the US, Black Sea and Indian Ocean only; check Equasis (D1) for all MoUs)"
    row("D5", "Detentions in the last 36 / 12 / 6 months", f"{p['n36']} / {p['n12']} / {p['n6']}{pend}", "Automatic sources and agent's entries below", gen, "" if psc_checked else "pend")
    row("D7", "Detentions with ISM / SOLAS / MARPOL deficiencies", f"{p['serious']}" + (" (any one makes the risk RED Critical)" if p["serious"] else "")
        + (f"; grounds unknown for {p['unknown']}" if p.get("unknown") else ""),
        "Automatic sources and agent's entries below", gen, "bad" if p["serious"] else "warn" if p.get("unknown") else "")
    lvl_cls = "bad" if p["level"].startswith("RED") else "warn" if p["level"].startswith("AMBER") else "ok"
    row("D6", "TZIRS PSC risk level", f"{p['level']}{pend}. {p['action']} " + " ".join(p["notes"]), "TZIRS PSC threshold table", gen, lvl_cls if psc_checked else "pend")
    close()
    if p["detentions"]:
        a('<table><tr><th>Date</th><th>Port / authority</th><th>ISM/SOLAS/MARPOL</th><th>Source</th><th>Notes</th></tr>')
        for d in p["detentions"]:
            ser = "Yes" if d.get("serious") else "Not stated" if d.get("serious") is None else "No"
            a(f'<tr><td>{e(d.get("date"))}</td><td>{e(d.get("authority"))}</td><td>{ser}</td><td>{e(d.get("source"))}</td><td>{e(d.get("notes"))}</td></tr>')
        a("</table>")
    elif psc_checked:
        a('<p class="small">No detentions entered for the last 36 months.</p>')
    a('<p class="small">TZIRS table: 0 detentions GREEN; 1 to 3 in 36 months AMBER Elevated; 1 or 2 in 12 months AMBER High; '
      '3 or more RED; any ISM/SOLAS/MARPOL detention RED Critical; any detention in the last 6 months is discussed with TZIRS.</p>')

    close()
    a('<h2>Not checked automatically, and why</h2><table><tr><th>Source</th><th>Why it is a link</th><th>Open</th></tr>')
    for lab, why, u in LINK_ONLY:
        a(f"<tr><td>{e(lab)}</td><td>{e(why)}</td><td>{_link(u, 'open')}</td></tr>")
    a("</table>")
    a('<h2>Sources</h2><p class="small">' + " · ".join(_link(u, lab) for lab, u in res["links"].values()) + "</p>")
    a("</div>")
    return "\n".join(out)


REPORT_CSS = """
.report{font-family:Arial,Helvetica,sans-serif;font-size:12px;color:#111}
.report h1{font-size:17px;margin:0 0 4px}.report h2{font-size:14px;margin:16px 0 4px;color:#1f3a5f}
.report .sub,.report .small{color:#555;font-size:11px}
.report table{border-collapse:collapse;width:100%;margin:4px 0}
.report td,.report th{border:1px solid #aaa;padding:4px 6px;vertical-align:top;text-align:left}
.report th{background:#eef2f7}.report .ref{width:32px;font-weight:bold}.report th.it{width:28%}.report th.so{width:17%}.report th.wh{width:95px}
.report .ok{color:#137333}.report .bad{color:#b3261e;font-weight:bold}.report .warn{color:#a05a00;font-weight:bold}.report .na{color:#666}
.report .pend{color:#a05a00}
.report .verdict{border:2px solid #999;padding:8px 10px;margin:10px 0}.report .verdict ul{margin:4px 0 6px;padding-left:20px}
.report .verdict.ok{border-color:#137333}.report .verdict.bad{border-color:#b3261e}.report .verdict.warn{border-color:#d08a00}.report .verdict.pend{border-color:#a05a00}
.report .hit{border-left:3px solid #b3261e;padding-left:6px;margin:3px 0;font-weight:normal;color:#111}
@media print{.report table{page-break-inside:auto}.report tr{page-break-inside:avoid}.report h2{page-break-after:avoid}}
"""


def report_document(res):
    c = res["case"]
    title = f"TZIRS_DD_{re.sub(r'[^A-Za-z0-9]+', '_', c.get('vessel_name') or 'vessel')}_IMO{c.get('imo')}_{res['generated'][:10]}"
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + e(title) + "</title><style>"
            + REPORT_CSS + "body{margin:18px}@page{size:A4;margin:12mm}</style></head><body>" + render_report(res) + "</body></html>")


# --------------------------------------------------------------------------- web UI
UI_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>TZIRS Vessel Check</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{font-family:Arial,Helvetica,sans-serif;margin:0;background:#f4f6f9;color:#111;font-size:14px}
header{background:#1f3a5f;color:#fff;padding:12px 20px}header h1{font-size:18px;margin:0}
main{max-width:1150px;margin:0 auto;padding:16px 16px 70px}
.card{background:#fff;border:1px solid #d5dbe3;border-radius:6px;padding:12px 16px;margin:0 0 12px}
.card h3{margin:0 0 6px;font-size:15px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px 14px}
label{display:block;font-size:12px;color:#444}input,select,textarea{width:100%;box-sizing:border-box;padding:6px;border:1px solid #bbb;border-radius:4px;font:inherit}
textarea{min-height:46px}button{background:#1f3a5f;color:#fff;border:0;border-radius:4px;padding:8px 14px;font:inherit;cursor:pointer;margin:2px}
button.sec{background:#5b6b80}button.small{padding:3px 9px;font-size:12px}button:disabled{opacity:.5}
a.btn{display:inline-block;background:#e8eef6;border:1px solid #b9c8dc;border-radius:4px;padding:4px 10px;margin:2px 4px 2px 0;color:#1f3a5f;text-decoration:none;font-size:13px}
a.btn:hover{background:#d6e2f1}.muted{color:#666;font-size:12px}
.ln{display:grid;grid-template-columns:34px 1fr 120px 34%;gap:6px;align-items:center;padding:4px 0;border-top:1px solid #eee}
.ln b{font-size:13px}.ln select{padding:4px}.ln input{padding:4px}
#dets td{padding:2px}#out{background:#fff;border:1px solid #d5dbe3;border-radius:6px;padding:14px;margin-top:12px}
#q_imo{font-size:22px;width:190px;letter-spacing:2px}#go{font-size:16px;padding:10px 22px}
#runmsg{font-size:13px;margin-top:8px;min-height:18px}#summary{font-size:15px;margin-top:8px}
details.box{background:#fff;border:1px solid #d5dbe3;border-radius:6px;margin:12px 0;padding:8px 14px}
details.box>summary{cursor:pointer;font-weight:bold;padding:4px 0}
.bar{position:fixed;bottom:0;left:0;right:0;background:#fff;border-top:1px solid #ccc;padding:8px 16px;text-align:right}
%CSS%
</style></head><body>
<header><h1>TZIRS Vessel Due Diligence &amp; PSC Check <span class="muted" style="color:#cdd">TZIRS-POL-RD-01 Rev.01 · free version 3.2</span></h1></header>
<main>
<div class="card">
 <h3>Step 1 · IMO number</h3>
 <div><input id="q_imo" maxlength="10" inputmode="numeric" placeholder="1234567" onkeydown="if(event.key==='Enter')checkVessel()">
 <button id="go" onclick="checkVessel()">Check vessel</button></div>
 <div id="runmsg" class="muted">Free and automatic: downloads the latest UN, EU, OFAC and UK sanctions lists and screens the IMO; checks US Coast Guard, Black Sea MoU and Indian Ocean MoU detention records; searches world news (last 3 months); reads ship details where open data has them. Step 2 then opens the sources that need your login.</div>
 <div id="summary"></div>
</div>

<div id="step2" style="display:none">
<div class="card"><h3>Step 2 · Look the ship up (one click each, free) and pick what you see</h3>
<div class="muted">Sites marked "free account" need you to sign in with your own account. Use <button class="small sec" onclick="copyImo()">Copy IMO</button> to paste the number into their search box. Anything you leave empty shows in the report as NOT CHECKED YET.</div></div>

<div class="card"><h3>1 · Ship details (no login)</h3><div id="lk_ship"></div>
<div class="grid" style="margin-top:8px">
<div><label>Vessel name</label><input id="vessel_name"></div>
<div><label>Ship type</label><input id="ship_type" placeholder="e.g. Crude oil tanker"></div>
<div><label>Year built</label><input id="build_year" maxlength="4"></div>
<div><label>Current flag</label><input id="flag"></div>
<div><label>Where you read these</label><select id="ship_src"><option>VesselFinder</option><option>MarineTraffic</option><option>BalticShipping</option><option>Equasis</option><option>IMO GISIS</option><option>Ship's documents</option></select></div>
</div></div>

<div class="card"><h3>2 · IMO GISIS (free account)</h3><div id="lk_gisis"></div>
<div class="grid" style="margin-top:6px"><div><label>GISIS status</label><select id="gisis_status"><option value="">– not checked</option><option value="active">Active</option><option value="recycled">Recycled</option><option value="broken-up">Broken-up</option></select></div></div></div>

<div class="card"><h3>3 · Equasis (free account): history, owners, managers, PSC inspections</h3><div id="lk_equasis"></div>
<div class="grid" style="margin-top:8px">
<div><label>Former names (one per line)</label><textarea id="former_names"></textarea></div>
<div><label>Previous flag 1 (with dates)</label><input id="flag1"></div>
<div><label>Previous flag 2 (with dates)</label><input id="flag2"></div>
<div><label>Registered owner</label><input id="owner"></div>
<div><label>Technical / ISM manager</label><input id="manager"></div>
<div><label>Commercial operator / charterer</label><input id="operator"></div>
<div><label>Where you read these</label><select id="own_src"><option>Equasis</option><option>IMO GISIS</option><option>BalticShipping</option><option>Ship's documents</option><option>Corporate documents</option></select></div>
</div><div class="muted" style="margin-top:4px">Every name here is screened on the sanctions lists when you press Update report.</div>
<div data-refs="A3,A4,A5,B1,B2,D1"></div>
<p style="margin:8px 0 4px"><b>Detentions in the last 36 months</b> <span class="muted">(from Equasis or the MoU sites below; none = leave empty)</span></p>
<table id="dets"><tr class="muted"><td>Date</td><td>Port / authority</td><td>ISM/SOLAS/MARPOL</td><td>Notes</td><td></td></tr></table>
<button class="sec small" onclick="addDet()">+ Add detention</button></div>

<div class="card"><h3>4 · PSC regional databases</h3><div id="auto_psc" style="margin-bottom:6px"></div><div id="lk_psc"></div><div data-refs="D2,D3"></div></div>

<div class="card"><h3>5 · News and web searches</h3><div id="auto_news" style="margin-bottom:6px"></div><div id="lk_web"></div><div class="muted">The news search above is automatic (last 3 months). Mark these only if you also check older news.</div><div data-refs="C6,C7,E1"></div></div>

<div class="card"><h3>6 · AIS history and dark fleet signs</h3><div id="lk_ais"></div><div data-refs="E2,E3,E4"></div></div>

<div class="card"><h3>7 · Beneficial ownership</h3>
<div class="grid"><div><label>UBO(s), natural persons (one per line)</label><textarea id="ubos"></textarea></div>
<div><label>Other parties (one per line)</label><textarea id="other_parties"></textarea></div></div>
<div data-refs="B4,B5"></div></div>
<button onclick="update()" id="rebtn" style="font-size:15px;padding:10px 20px">Update report</button> <span class="muted">Screens the names you added and rebuilds the report.</span>
</div>

<div id="out" style="display:none"></div>


<details class="box"><summary>Sanctions lists status</summary>
<p class="muted">Free official downloads. "Check vessel" always downloads them fresh; "Update report" reuses them for up to an hour.</p><div id="status" class="muted">Loading…</div>
<button class="sec" onclick="updLists(true)">Download lists now</button></details>
</main>
<div class="bar"><span class="muted" id="barmsg"></span>
<button onclick="printPdf()" id="b_pdf" disabled>Save as PDF</button>
<button class="sec" onclick="saveCase()" id="b_save" disabled>Save case</button>
<label style="display:inline"><input type="file" id="loadf" accept=".json" style="display:none" onchange="loadCase(this)"><span class="muted" style="cursor:pointer;text-decoration:underline" onclick="document.getElementById('loadf').click()">Open case</span></label>
</div>
<script>
const MANUAL = %MANUAL%;
const FIELDS = ["vessel_name","former_names","ship_type","build_year","flag","gisis_status","flag1","flag2","owner","manager","operator","ubos","other_parties","ship_src","own_src"];
const STAMP = ["vessel_name","former_names","ship_type","build_year","flag","gisis_status","flag1","flag2","owner","manager","operator","ubos","other_parties"];
let checkedAt = {};
const KEEP = [];
let last = null, timer = null;
const $ = id => document.getElementById(id);
function esc(s){return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
function imoNow(){return $("q_imo").value.replace(/\D/g,"")}
function buildLines(){
  const M={}; for(const [ref,text,src] of MANUAL) M[ref]=[text,src];
  document.querySelectorAll("[data-refs]").forEach(box=>{
    for(const ref of box.dataset.refs.split(",")){const [text,src]=M[ref];
      box.insertAdjacentHTML("beforeend",`<div class="ln"><b>${ref}</b><span>${esc(text)}</span><select id="m_${ref}"><option value="">– not checked</option><option value="✓">✓ Clear / nothing found</option><option value="✗">✗ Concern</option><option value="N/A">N/A</option></select>
      <input id="n_${ref}" placeholder="What you saw (optional)"><input type="hidden" id="s_${ref}" value="${esc(src)}"></div>`);}
  });
}
function addDet(d={}){
  $("dets").insertAdjacentHTML("beforeend",`<tr class="det"><td><input type="date" value="${esc(d.date)}"></td><td><input value="${esc(d.authority)}" placeholder="e.g. Rotterdam / Paris MoU"></td>
  <td><input type="checkbox" style="width:auto" ${d.serious?"checked":""}></td><td><input value="${esc(d.notes)}"></td><td><button class="sec small" onclick="this.closest('tr').remove()">✕</button></td></tr>`);
}
function btn(t,u){return `<a class="btn" href="${esc(u)}" target="_blank" rel="noopener">${esc(t)} ↗</a>`}
function g(q){return "https://www.google.com/search?q="+encodeURIComponent(q)}
function renderLinks(){
  const imo=imoNow(), L=(last&&last.links)||{};
  const l=k=>L[k]?btn(L[k][0],L[k][1]):"";
  $("lk_ship").innerHTML=l("vesselfinder")+l("marinetraffic")+l("balticshipping")+btn("Google: IMO "+imo,g(`"IMO ${imo}"`));
  $("lk_gisis").innerHTML=l("gisis")+'<span class="muted">Ship and Company Particulars: search by IMO.</span>';
  $("lk_equasis").innerHTML=l("equasis")+'<span class="muted">Search ship by IMO: Ship info, Management detail, Inspections (PSC).</span>';
  $("lk_psc").innerHTML=l("paris")+l("medmou")+l("tokyo")+l("bsis")+l("parisdet")+'<span class="muted">Search by IMO; record any detention not already found above (box 3).</span>';
  const O=((last&&last.online)||{}).sources||{};
  const st=(k,f)=>{const s=O[k]; if(!s) return "not run yet"; if(!s.ok) return "⚠️ not reached ("+esc(s.error||"")+")"; return f(s)};
  $("auto_psc").innerHTML='<b>Automatic:</b><br>USCG (US ports): '+st("USCG",s=>s.found?`${(s.exams||[]).length} exam(s), ${(s.detentions||[]).length} detention(s)`:"no US record")
    +'<br>Black Sea MoU lists: '+st("BSMOU",s=>s.found?`❌ ${s.detentions.length} detention(s): `+s.detentions.map(d=>esc(d.date)).join(", "):`not listed (${s.months} months read)`)
    +'<br>Indian Ocean MoU lists: '+st("IOMOU",s=>s.found?"⚠️ listed":"not listed")
    +'<br><span class="muted">Paris, Mediterranean and Tokyo MoU data cannot be fetched automatically (their terms), so check them below or in Equasis.</span>';
  const N=O.GDELT; $("auto_news").innerHTML='<b>Automatic news search (GDELT, last 3 months):</b> '+st("GDELT",s=>{const r=(s.articles||[]).filter(x=>(x.topics||[]).length);return `${(s.articles||[]).length} article(s), ${r.length} about sanctions, detention, Russia/Iran or DPRK`+(r.length?": "+r.slice(0,5).map(x=>`<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title||x.url)}</a>`).join(" · "):"")});
  const S=(last&&last.searches)||{};
  $("lk_web").innerHTML=["C6","C7","E1"].map(r=>`<div><b>${r}</b> `+(S[r]||[]).map(x=>btn(x.query,x.link)).join("")+(r==="E1"&&!(S.E1||[]).length?'<span class="muted">Enter the vessel name in box 1 and press Update report.</span>':"")+"</div>").join("");
  $("lk_ais").innerHTML=l("marinetraffic")+l("vesselfinder")+btn("Google: dark fleet",g(`"IMO ${imo}" "dark fleet" OR "shadow fleet" OR "ship-to-ship"`))+l("ofac_adv");
}
function gather(){
  const c={imo:imoNow()}; for(const f of FIELDS) c[f]=$(f).value;
  c.detentions=[...document.querySelectorAll("tr.det")].map(r=>{const i=r.querySelectorAll("input");return {date:i[0].value,authority:i[1].value,serious:i[2].checked,notes:i[3].value}}).filter(d=>d.date);
  c.manual={}; for(const [ref] of MANUAL){const st=$("m_"+ref).value; if(st) c.manual[ref]={status:st,source:$("s_"+ref).value,notes:$("n_"+ref).value}}
  c.checked_at=checkedAt;
  if(last&&last.case&&last.case.imo===c.imo) c.auto_src=last.case.auto_src||{};
  return c;
}
function fill(c){
  for(const f of FIELDS) $(f).value = c[f]!==undefined && c[f]!==null ? c[f] : (f.endsWith("_src") ? $(f).options[0].value : "");
  document.querySelectorAll("tr.det").forEach(r=>r.remove()); (c.detentions||[]).forEach(addDet);
  for(const [ref] of MANUAL){const m=(c.manual||{})[ref]||{}; $("m_"+ref).value=m.status||""; $("n_"+ref).value=m.notes||""}
  checkedAt=Object.assign({},c.checked_at||{});
}
function keepApp(){}
function stampers(){
  const now=()=>new Date().toISOString().slice(0,19);
  for(const f of STAMP) $(f).addEventListener("input",()=>{checkedAt[f]=now()});
  for(const [ref] of MANUAL){const k="m_"+ref; $(k).addEventListener("change",()=>{checkedAt[k]=now()}); $("n_"+ref).addEventListener("input",()=>{checkedAt[k]=now()});}
}
async function status(){
  const r=await (await fetch("/api/status")).json();
  $("status").innerHTML=r.sources.map(s=>`<div>${s.ok?"✅":"⚠️"} ${esc(s.name)}: ${s.downloaded?("downloaded "+esc(s.downloaded.replace("T"," ").slice(0,16))+" UTC"+(s.published?", list dated "+esc(s.published):"")):"not downloaded"}${s.error?` <span style="color:#b3261e">(${esc(s.error)})</span>`:""}</div>`).join("")
;
}
async function updLists(force){$("status").textContent="Downloading official lists… this can take a minute."; await fetch("/api/update",{method:"POST",body:JSON.stringify({force})}); status();}
function busy(on,msg){
  $("go").disabled=on; $("rebtn").disabled=on; clearInterval(timer);
  if(on){const t0=Date.now(); const tick=()=>{$("runmsg").textContent=msg+" "+Math.round((Date.now()-t0)/1000)+" s"}; tick(); timer=setInterval(tick,1000)}
}
function summary(r){
  const lists=r.sanctions.filter(s=>s.ok).length, bad=r.sanctions.filter(s=>!s.ok).length, hits=r.sanctions.reduce((n,s)=>n+s.hits.length,0);
  const imoHit=r.sanctions.some(s=>s.hits.some(h=>h.strength==="IMO match"));
  let t = !r.imo_valid ? "❌ IMO check digit is invalid: check the number." :
     imoHit ? "❌ This IMO is on a sanctions list. Do not proceed; escalate to TZIRS." :
     hits ? `⚠️ ${hits} possible name match(es) on the sanctions lists: see Annex 1 below.` :
     `✅ No sanctions match on ${lists} official list${lists==1?"":"s"}.`;
  if(bad) t+=` <span class="muted">(${bad} list(s) could not be downloaded: see Sanctions lists status.)</span>`;
  const stale=r.sanctions.filter(s=>s.ok&&s.stale).length;
  if(stale) t+=`<br><span style="color:#a05a00">${stale} list(s) could not be refreshed just now, so the last downloaded copy was used (dates in the report).</span>`;
  else if(lists) t+=`<br><span class="muted">Lists downloaded ${esc((r.sanctions.find(s=>s.ok)||{}).downloaded||"").replace("T"," ").slice(0,16)} UTC.</span>`;
  if(r.list_names&&r.list_names.length) t+=`<br><span class="muted">Names the lists give for this IMO: ${esc(r.list_names.join("; "))}</span>`;
  const P=r.psc; t+=`<br>${P.level.startsWith("RED")?"❌":P.level.startsWith("AMBER")?"⚠️":"✅"} PSC: ${P.n36} detention(s) found in 36 months (${esc(P.level)}), from the automatic sources and your entries.`;
  const fl=r.flags, nc=r.not_checked.length;
  $("summary").innerHTML=t+`<br><span class="muted">${fl.red.length} red, ${fl.amber.length} amber point(s) · ${nc?nc+" item(s) not checked yet":"everything checked"}</span>`;
}
async function send(c,msg){
  busy(true,msg);
  try{const r=await fetch("/api/run",{method:"POST",body:JSON.stringify(c)}); const j=await r.json();
    if(j.error) throw new Error(j.error);
    last=j.result; fill(last.case); renderLinks(); summary(last);
    $("step2").style.display="block"; $("out").style.display="block"; $("out").innerHTML=j.html;
    for(const b of ["b_pdf","b_save"]) $(b).disabled=false;
    busy(false); $("runmsg").textContent="Done.";
  }catch(e){busy(false); $("runmsg").textContent="Error: "+e.message}
  status();
}
function checkVessel(){
  const imo=imoNow(); if(!/^\d{7}$/.test(imo)){alert("Enter the 7-digit IMO number.");return}
  const c={imo,detentions:[],manual:{},checked_at:{},refresh:true};
  send(c,"Downloading the sanctions lists, checking US Coast Guard, Black Sea and Indian Ocean MoU records and world news for IMO "+imo+" (one to three minutes the first time)…");
}
function update(){
  const c=gather(); keepApp(); if(!/^\d{7}$/.test(c.imo)){alert("Enter the 7-digit IMO number.");return}
  send(c,"Screening the names and updating the report…"); window.scrollTo({top:0,behavior:"smooth"});
}
function copyImo(){navigator.clipboard.writeText(imoNow()).then(()=>{$("barmsg").textContent="IMO "+imoNow()+" copied."})}
function fname(ext){return `TZIRS_DD_${(last?.case?.vessel_name||"vessel").replace(/[^A-Za-z0-9]+/g,"_")}_IMO${last?.case?.imo||""}.${ext}`}
async function printPdf(){
  const r=await fetch("/api/report",{method:"POST",body:JSON.stringify(last)}); const h=await r.text();
  const w=window.open("","_blank"); w.document.write(h); w.document.close(); setTimeout(()=>w.print(),400);
}
function saveCase(){if(!last) return; const c=gather(); const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([JSON.stringify(c,null,2)],{type:"application/json"})); a.download=fname("json"); a.click();}
function loadCase(inp){const f=inp.files[0]; if(!f) return; f.text().then(t=>{const c=JSON.parse(t); fill(c); $("q_imo").value=c.imo||""; update()}); inp.value=""}
buildLines(); stampers();
status(); $("q_imo").focus();
</script></body></html>"""


def ui_page():
    manual = [[r, lab, src] for r, lab, src in MANUAL_LINES]
    return UI_HTML.replace("%CSS%", REPORT_CSS).replace("%MANUAL%", json.dumps(manual, ensure_ascii=False))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("  " + (fmt % args) + "\n")

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

    def _local_only(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._local_only():
            return self._send(403, "Forbidden", "text/plain")
        if self.path in ("/", "/index.html"):
            return self._send(200, ui_page(), "text/html; charset=utf-8")
        if self.path == "/api/status":
            meta = load_meta()
            return self._send(200, {"sources": [{"key": s["key"], "name": s["name"], **{k: meta.get(s["key"], {}).get(k) for k in ("ok", "downloaded", "error", "published")}} for s in SOURCES],
                                    "rapidfuzz": _rf_fuzz is not None})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local_only():
            return self._send(403, "Forbidden", "text/plain")
        try:
            body = self._json()
            if self.path == "/api/update":
                return self._send(200, update_all(force=bool(body.get("force"))))
            if self.path == "/api/run":
                refresh = bool(body.get("refresh"))
                update_all(force=refresh)
                res = run_case(body, fetch=True, force=refresh)
                return self._send(200, {"result": res, "html": render_report(res)})
            if self.path == "/api/report":
                return self._send(200, report_document(body), "text/html; charset=utf-8")
        except Exception as ex:
            import traceback
            traceback.print_exc()
            return self._send(500, {"error": f"{type(ex).__name__}: {ex}"})
        self._send(404, {"error": "not found"})


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] == "update":
        for k, m in update_all(force=True).items():
            print(f"{k:12} {'OK ' if m.get('ok') else 'ERR'} {m.get('downloaded') or ''} {m.get('error') or ''}")
        return
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"TZIRS DD Tool running at {url}  (Ctrl+C to stop)")
    threading.Thread(target=update_all, daemon=True).start()
    if os.environ.get("TZIRS_DD_NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
