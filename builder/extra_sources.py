"""More sanctions lists for the web index (v4.1): Canada, Australia, Switzerland, New Zealand, Japan,
UN 1718 Committee designated vessels, and Ukraine's GUR War & Sanctions ship database.

Each source is an official, freely published file (or public web page, for GUR) that the publisher offers
for download. They are read once a day; nothing is changed. Registered with tzirs_dd (SOURCES / PARSERS)
by build_index.py, so they get the same download, keep-yesterday's-copy-on-failure and parse steps.
"""
import csv
import datetime as dt
import html
import io
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

import tzirs_dd as T

JP_PAGE = "https://www.mof.go.jp/policy/international_policy/gaitame_kawase/gaitame/economic_sanctions/list.html"
MIN_RECORDS = {"CA": 1000, "AU": 500, "CH": 500, "NZ": 500, "JP": 500, "UN_1718": 30, "UA_GUR": 100}
GUR_URL = "https://war-sanctions.gur.gov.ua/en/transport/ships?page={p}"

EXTRA_SOURCES = [
    {
        "key": "CA", "name": "Canada consolidated autonomous sanctions list (SEMA)", "checklist": "C5",
        "files": {"main": "https://www.international.gc.ca/world-monde/assets/office_docs/international_relations-relations_internationales/sanctions/sema-lmes.xml"},
        "search": "https://www.international.gc.ca/world-monde/international_relations-relations_internationales/sanctions/consolidated-consolide.aspx?lang=eng",
    },
    {
        "key": "AU", "name": "Australia consolidated sanctions list (DFAT)", "checklist": "C5",
        "files": {"main": "https://www.dfat.gov.au/sites/default/files/Australian_Sanctions_Consolidated_List.xlsx"},
        "search": "https://www.dfat.gov.au/international-relations/security/sanctions/consolidated-list",
    },
    {
        "key": "CH", "name": "Switzerland SECO sanctions list", "checklist": "C5",
        "files": {"main": "https://www.sesam.search.admin.ch/sesam-search-web/pages/downloadXmlGesamtliste.xhtml?lang=en&action=downloadXmlGesamtlisteAction"},
        "search": "https://www.sesam.search.admin.ch/sesam-search-web/pages/search.xhtml?lang=en",
    },
    {
        "key": "NZ", "name": "New Zealand Russia sanctions register (MFAT)", "checklist": "C5",
        "files": {"main": "https://www.mfat.govt.nz/assets/Countries-and-Regions/Europe/Ukraine/Russia-Sanctions-Register.xlsx"},
        "search": "https://www.mfat.govt.nz/en/countries-and-regions/europe/ukraine/russian-invasion-of-ukraine/sanctions/",
    },
    {
        "key": "JP", "name": "Japan MOF asset freeze list and ships banned from Japanese ports", "checklist": "C5",
        "files": {"main": "", "alt": ""},  # resolved each day from the MOF list page (file names carry the date)
        "search": JP_PAGE,
    },
    {
        "key": "UN_1718", "name": "UN 1718 Committee (DPRK) designated vessels", "checklist": "C6",
        "files": {"main": "https://docs.google.com/spreadsheets/d/e/2PACX-1vTRPL95PD7IXkZZ0XOiwlPvTawFD6k-LAHCmOYLdkqYn01QBsBan8QlDhF56gKKAiMicg7RPZnRe2Xb/pub?output=csv"},
        "search": "https://main.un.org/securitycouncil/en/sanctions/1718/materials/1718-Designated-Vessels-List",
    },
    {
        "key": "UA_GUR", "name": "Ukraine GUR War & Sanctions ship database (shadow fleet and sanctioned ships)", "checklist": "C7",
        "files": {"main": GUR_URL.format(p=1)},  # all pages are read by fetch_gur
        "search": "https://war-sanctions.gur.gov.ua/en/transport/ships",
    },
]

LIST_SHORT = {"CA": "Canada", "AU": "Australia", "CH": "Switzerland", "NZ": "New Zealand", "JP": "Japan",
              "UN_1718": "UN 1718 DPRK ships", "UA_GUR": "Ukraine (GUR)"}


def _get(url, timeout=300):
    req = urllib.request.Request(url, headers={"User-Agent": T.UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def resolve_jp():
    """The MOF page links to CSV files whose names carry the date; pick the newest of each."""
    page = _get(JP_PAGE, 120).decode("utf-8", "replace")
    def newest(rx):
        found = sorted(set(re.findall(rx, page)), key=lambda f: re.sub(r"\D", "", f))
        if not found:
            raise RuntimeError("MOF list page: file link not found (page layout may have changed)")
        return urllib.request.urljoin(JP_PAGE, found[-1])
    return {"main": newest(r'href="(\./shisantouketsu\d{8}\.csv)"'),
            "alt": newest(r'href="(\./ekimukisei_IMOnumber_\d{8}\.csv)"')}


def fetch_gur(src, max_pages=250, delay=1.5):
    """GUR shows 12 ships per page. Read every page once a day, slowly, and keep them in one file."""
    parts, seen, total = [], set(), None
    for p in range(1, max_pages + 1):
        txt = _get(GUR_URL.format(p=p), 90).decode("utf-8", "replace")
        if total is None:
            m = re.search(r"Total:\s*([\d\s,]+)", txt)
            total = int(re.sub(r"\D", "", m.group(1))) if m else None
        ids = re.findall(r'href="https://war-sanctions\.gur\.gov\.ua/en/transport/ships/(\d+)"', txt)
        new = [i for i in ids if i not in seen]
        if not new:
            break
        seen.update(new)
        parts.append(txt)
        if total and len(seen) >= total:
            break
        time.sleep(delay)
    if len(seen) < MIN_RECORDS["UA_GUR"]:
        raise RuntimeError(f"only {len(seen)} ships read")
    data = ("\n<!-- page -->\n".join(parts)).encode("utf-8")
    path = T.cache_path(src["key"], "main")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)
    return len(seen), total


def download(src, tries=3):
    """Download one extra source with retries (large files sometimes break off half way)."""
    if src["key"] == "UA_GUR":
        meta = T.load_meta()
        m = dict(meta.get(src["key"], {}))
        try:
            n, total = fetch_gur(src)
            m = {"ok": True, "downloaded": T.now_utc().isoformat(timespec="seconds"), "error": None,
                 "published": f"{n} of {total or n} ships read", "sizes": {"main": os.path.getsize(T.cache_path(src['key'], 'main'))}}
        except Exception as e:
            m.update({"ok": bool(m.get("downloaded")) and os.path.exists(T.cache_path(src["key"], "main")),
                      "error": f"{type(e).__name__}: {e}", "last_attempt": T.now_utc().isoformat(timespec="seconds")})
        meta = T.load_meta()
        meta[src["key"]] = m
        T.save_meta(meta)
        T._PARSED.pop(src["key"], None)
        return m
    if src["key"] == "JP":
        try:
            src["files"] = resolve_jp()
        except Exception as e:
            meta = T.load_meta()
            m = dict(meta.get("JP", {}))
            m.update({"ok": bool(m.get("downloaded")) and all(os.path.exists(T.cache_path("JP", p)) for p in ("main", "alt")),
                      "error": f"{type(e).__name__}: {e}"})
            meta["JP"] = m
            T.save_meta(meta)
            return m
    m = {}
    for a in range(tries):
        m = T.download_source(src, force=True)
        if not m.get("error"):
            break
        time.sleep(15 * (a + 1))
    if src["key"] == "JP" and not m.get("error"):
        dates = re.findall(r"(\d{8})\.csv", " ".join(src["files"].values()))
        if dates:
            d = max(dates)
            m["published"] = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            meta = T.load_meta()
            meta["JP"] = m
            T.save_meta(meta)
    return m


# ---------------------------------------------------------------- parsers
def _enough(key, recs):
    """A list much shorter than usual means the file or its layout changed: report it instead of a silent gap."""
    if len(recs) < MIN_RECORDS[key]:
        raise RuntimeError(f"only {len(recs)} records read (usually far more); the file layout may have changed")


def _txt(x):
    return re.sub(r"\s+", " ", html.unescape(str(x or ""))).strip()


def _cell(x):
    if x is None:
        return ""
    if isinstance(x, (dt.datetime, dt.date)):
        return x.strftime("%Y-%m-%d")
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return _txt(x)


def _imo(x):
    s = re.sub(r"\D", "", _cell(x))
    return [s] if len(s) == 7 and T.imo_valid(s) else []


def parse_ca(src):
    root = ET.parse(T.cache_path(src["key"], "main")).getroot()
    recs = []
    for i, el in enumerate(root):
        f = {_txt(c.tag).split("-")[0]: _txt(c.text) for c in el}
        ship = f.get("EntityOrShip", "")
        person = " ".join(x for x in (f.get("GivenName"), f.get("LastName")) if x)
        names = [ship or person] + [a for a in re.split(r"\s*[;|]\s*", f.get("Aliases", "")) if a]
        imos = _imo(f.get("ShipIMONumber"))
        typ = "vessel" if imos or f.get("ShipIMONumber") else ("individual" if person else "entity")
        info = " | ".join(f"{k}: {v}" for k, v in f.items() if v and k not in ("LastName", "GivenName", "EntityOrShip"))
        rec = {"id": f"CA-{f.get('Schedule', '')}-{f.get('Item', i)}", "names": names, "type": typ, "imos": imos,
               "program": "Canada SEMA " + f.get("Country", ""), "info": info, "listed": T.iso_day(f.get("DateOfListing"))}
        recs.append(T._finish(rec, ""))
    _enough("CA", recs)
    return recs


def _xlsx_rows(path, sheet=None):
    import openpyxl  # installed by the workflow
    wb = openpyxl.load_workbook(io.BytesIO(open(path, "rb").read()), read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def _header_rows(rows, must):
    for i, r in enumerate(rows):
        cells = [_cell(c) for c in r]
        if must in cells:
            return cells, rows[i + 1:]
    raise RuntimeError(f"header '{must}' not found")


def parse_au(src):
    head, body = _header_rows(_xlsx_rows(T.cache_path(src["key"], "main")), "Reference")
    col = {h: i for i, h in enumerate(head)}
    groups = {}
    for r in body:
        g = lambda h: _cell(r[col[h]]) if h in col and col[h] < len(r) else ""
        ref = g("Reference")
        if not ref:
            continue
        root = re.match(r"\d+", ref).group(0) if re.match(r"\d+", ref) else ref
        rec = groups.setdefault(root, {"id": "AU-" + root, "names": [], "type": "unknown", "imos": [],
                                       "program": "Australia " + g("Committees"), "info": [], "listed": ""})
        rec["names"].append(g("Name of Individual or Entity"))
        t = g("Type").lower()
        if t in ("individual", "entity", "vessel"):
            rec["type"] = t
        rec["imos"] += _imo(g("IMO Number"))
        if g("Control Date") and (not rec["listed"] or T.iso_day(g("Control Date")) < rec["listed"]):
            rec["listed"] = T.iso_day(g("Control Date"))
        if g("Name Type") == "Primary Name":
            rec["info"] = [x for x in (g("Additional Information"), g("Listing Information"), "Listed " + g("Control Date") if g("Control Date") else "",
                                       g("Instrument of Designation"), g("Maritime Restriction") and "Maritime restriction: " + g("Maritime Restriction")) if x]
    recs = []
    for rec in groups.values():
        rec["info"] = " | ".join(rec["info"]) if isinstance(rec["info"], list) else rec["info"]
        recs.append(T._finish(rec, ""))
    _enough("AU", recs)
    return recs


def parse_nz(src):
    path = T.cache_path(src["key"], "main")
    recs = []
    head, body = _header_rows(_xlsx_rows(path, "Ships"), "IMO Number")
    col = {h: i for i, h in enumerate(head)}
    for r in body:
        g = lambda h: _cell(r[col[h]]) if h in col and col[h] < len(r) else ""
        if not g("Unique Identifier"):
            continue
        if g("Record Deleted Flag").lower() in ("yes", "y", "true"):
            continue
        rec = {"id": "NZ-" + g("Unique Identifier"), "names": [g("Name of Ship as of Date of Sanction")] + re.split(r"\s*[;,/]\s*", g("Alias/Alternate Names")),
               "type": "vessel", "imos": _imo(g("IMO Number")), "program": "New Zealand Russia Sanctions", "listed": T.iso_day(g("Date of Sanction")),
               "info": " | ".join(x for x in (f"Sanctioned {g('Date of Sanction')}", g("Sanction Status"), g("Ship Ban") and "Ship ban: " + g("Ship Ban"),
                                               g("Service Prohibition") and "Service prohibition: " + g("Service Prohibition")) if x)}
        recs.append(T._finish(rec, ""))
    head, body = _header_rows(_xlsx_rows(path, "Russia Sanctions Register"), "Unique Identifier")
    col = {h: i for i, h in enumerate(head)}
    for r in body:
        g = lambda h: _cell(r[col[h]]) if h in col and col[h] < len(r) else ""
        uid, kind = g("Unique Identifier"), g("Type")
        if not uid or kind not in ("Individual", "Entity", "Bank"):
            continue
        if g("Record Deleted Flag").lower() in ("yes", "y", "true"):
            continue
        name = " ".join(x for x in (g("First name"), g("Middle name(s)"), g("Last name")) if x)
        rec = {"id": "NZ-" + uid, "names": [name] + re.split(r"\s*[;]\s*", g("Alias/Alternate Spellings")),
               "type": "individual" if kind == "Individual" else "entity", "imos": [], "program": "New Zealand Russia Sanctions", "listed": T.iso_day(g("Date of Sanction")),
               "info": " | ".join(x for x in (g("Title"), g("Address"), f"Sanctioned {g('Date of Sanction')}" if g("Date of Sanction") else "") if x)}
        recs.append(T._finish(rec, ""))
    _enough("NZ", recs)
    return recs


def _csv(path):
    return list(csv.DictReader(io.StringIO(T._read_text(path))))


def parse_jp(src):
    recs = []
    for i, r in enumerate(_csv(T.cache_path(src["key"], "alt"))):
        imos = _imo(r.get("IMO番号"))
        if imos:
            recs.append(T._finish({"id": "JP-SHIP-" + (r.get("番号") or str(i)), "names": [f"IMO {imos[0]} (the list gives no ship name)"],
                                   "type": "vessel", "imos": imos, "program": "Japan: ships banned from entering Japanese ports",
                                   "info": f"Notified {r.get('告示日付', '')}, notice no. {r.get('告示番号', '')}",
                                   "listed": T.iso_day(r.get("告示日付"))}, ""))
    for i, r in enumerate(_csv(T.cache_path(src["key"], "main"))):
        names = [r.get("氏名（英語）", "")] + re.split(r"\s*[;；/]\s*", r.get("別名・別称（英語）", "") + ";" + r.get("旧称（英語）", ""))
        names = [n for n in names if re.search(r"[A-Za-z]", n or "")] or [r.get("氏名（日本語）", "")]
        kind = r.get("個人・団体", "")
        other = r.get("その他の情報", "")
        rec = {"id": "JP-" + (r.get("番号") or str(i)), "names": names,
               "type": "individual" if kind == "個人" else "entity" if kind == "団体" else "unknown", "imos": [],
               "program": "Japan asset freeze" + (" (UN ref " + r["国連参照番号"] + ")" if r.get("国連参照番号") else ""),
               "info": " | ".join(x for x in (re.sub(r"[^\x00-\x7f]+", " ", other).strip(), r.get("リスト掲載日") and "Listed " + r["リスト掲載日"]) if x),
               "listed": T.iso_day(r.get("告示日付") or r.get("リスト掲載日"))}
        recs.append(T._finish(rec, other))
    _enough("JP", recs)
    return recs


def _numbered(s):
    s = _txt(s)
    if not s or s.lower() == "na":
        return []
    parts = [p.strip(" ,;") for p in re.split(r"(?:^|\s)\d+:\s*", s) if p.strip(" ,;")]
    return parts or [s]


def parse_un1718(src):
    recs = []
    for r in _csv(T.cache_path(src["key"], "main")):
        names = _numbered(r.get("vessel_name"))
        imos = _imo(r.get("imo_number"))
        if not names and not imos:
            continue
        info = " | ".join(x for x in (
            "Flags: " + ", ".join(_numbered(r.get("flag"))) if _numbered(r.get("flag")) else "",
            _txt(r.get("type")), _txt(r.get("other_information")) if _txt(r.get("other_information")).lower() != "na" else "",
            "Designated " + _txt(r.get("date_of_designation")) if r.get("date_of_designation") else "",
            "Owner: " + _txt(r.get("designated_owner")) if _txt(r.get("designated_owner")) else "") if x)
        recs.append(T._finish({"id": "UN1718-" + _txt(r.get("#")), "names": names or [f"IMO {imos[0]}"], "type": "vessel", "imos": imos,
                               "program": "UN 1718 (DPRK) designated vessel", "info": info,
                               "listed": T.iso_day(r.get("date_of_designation"))}, ""))
    _enough("UN_1718", recs)
    return recs


def _gur_field(card, label):
    m = re.search(r'<div class="col-4 text-white">\s*' + re.escape(label) + r'\s*</div>\s*<div class="col-8[^"]*">(.*?)</div>\s*</div>\s*</div>', card, re.S)
    if not m:
        return ""
    inner = re.sub(r"<img[^>]*>", " ", m.group(1))
    parts = [_txt(re.sub(r"<[^>]+>", " ", p)) for p in re.split(r"</div>|</span>", inner)]
    return " / ".join(p for p in parts if p)


def parse_gur(src):
    txt = T._read_text(T.cache_path(src["key"], "main"))
    recs, seen = [], set()
    for card in re.split(r'(?=<a class="d-block component-link item-cell)', txt)[1:]:
        m = re.search(r'href="(https://war-sanctions\.gur\.gov\.ua/en/transport/ships/(\d+))"', card)
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        card = card[: card.find("</a>") + 4]
        name, imo = _gur_field(card, "Ship name"), _gur_field(card, "IMO")
        desc = re.search(r'<div class="long-text-multiline[^"]*">(.*?)</div>', card, re.S)
        desc = _txt(re.sub(r"<[^>]+>", " ", desc.group(1))) if desc else ""
        info = " | ".join(x for x in ("Profile: " + m.group(1), "Flag: " + _gur_field(card, "Flag (current)"), _gur_field(card, "Ship type"),
                                      "Category: " + _gur_field(card, "Category"), desc) if x and not x.endswith(": "))
        recs.append(T._finish({"id": "GUR-" + m.group(2), "names": [name], "type": "vessel", "imos": _imo(imo),
                               "program": "Ukraine GUR War & Sanctions", "info": info}, ""))
    _enough("UA_GUR", recs)
    return recs


def _ch_names(el):
    out = []
    for nm in el.iter():
        if T._local(nm.tag) != "name":
            continue
        parts = [_txt(v.text) for v in nm.iter() if T._local(v.tag) == "value" and _txt(v.text)]
        if parts:
            out.append(" ".join(parts))
    return out


def parse_ch(src):
    """SECO XML: top-level <target> elements; <modification> children hold the listing history
    (with copies of the target inside), so a target whose latest change is "de-listed" is left out."""
    recs, programs, depth, root = [], {}, 0, None
    for ev, el in ET.iterparse(T.cache_path(src["key"], "main"), events=("start", "end")):
        tag = T._local(el.tag)
        if ev == "start":
            depth += 1
            if depth == 1:
                root = el
            continue
        depth -= 1
        if depth == 1 and tag == "sanctions-program":
            key = next((_txt(x.text) for x in el if T._local(x.tag) == "program-key" and x.get("lang") == "eng"), "")
            for x in el:
                if T._local(x.tag) == "sanctions-set" and x.get("lang") == "eng":
                    programs[x.get("ssid")] = (key + ": " + _txt(x.text)).strip(": ")
            root.remove(el)
            continue
        if depth != 1 or tag != "target":
            continue
        mods = [m for m in el if T._local(m.tag) == "modification"]
        mods.sort(key=lambda m: m.get("effective-date") or m.get("enactment-date") or "")
        listed = [m.get("effective-date") or m.get("publication-date") or "" for m in mods if m.get("modification-type") == "listed"]
        if mods and mods[-1].get("modification-type") == "de-listed":
            root.remove(el)
            continue
        kind, body = "unknown", None
        for c in el:
            t = T._local(c.tag)
            if t in ("individual", "entity", "object"):
                body = c
                kind = {"individual": "individual", "entity": "entity"}.get(t, "unknown")
                if t == "object" and "vessel" in (c.get("object-type") or "").lower():
                    kind = "vessel"
        if body is not None:
            blob = " ".join(_txt(x.text) for x in body.iter() if x.text and _txt(x.text) and T._local(x.tag) != "spelling-variant")
            imos = re.findall(r"IMO[^0-9]{0,12}(\d{7})", blob)
            for x in body.iter():
                if "imo" in " ".join(str(v) for v in x.attrib.values()).lower():
                    imos += _imo(x.text) + [n for x2 in x for n in _imo(x2.text)]
            ssid = next((_txt(x.text) for x in el if T._local(x.tag) == "sanctions-set-id"), "")
            rec = {"id": "CH-" + (el.get("ssid") or str(len(recs))), "names": _ch_names(body), "type": kind,
                   "imos": [i for i in imos if T.imo_valid(i)], "program": "Switzerland: " + programs.get(ssid, ssid),
                   "info": blob, "listed": T.iso_day(listed[-1]) if listed else ""}
            recs.append(T._finish(rec, ""))
        root.remove(el)
    _enough("CH", recs)
    return recs


EXTRA_PARSERS = {"CA": parse_ca, "AU": parse_au, "CH": parse_ch, "NZ": parse_nz, "JP": parse_jp,
                 "UN_1718": parse_un1718, "UA_GUR": parse_gur}


def register():
    keys = {s["key"] for s in T.SOURCES}
    for s in EXTRA_SOURCES:
        if s["key"] not in keys:
            T.SOURCES.append(s)
    T.PARSERS.update(EXTRA_PARSERS)
