"""Build the data files the vessel check web page reads.

Run daily by GitHub Actions (.github/workflows/update.yml):
    python builder/build_index.py site/data

It downloads the official lists, keeps the raw files in ./work (restored from the
Actions cache, so a list that fails today keeps yesterday's copy), and writes:

    site/data/meta.json     list names, publication dates, download times, errors
    site/data/ships.json    every listed record that is a ship or names a ship IMO (full details)
    site/data/parties.json  every other listed company or person (short details), for name screening
    site/data/psc.json      Black Sea MoU detentions (last 37 monthly lists) and Indian Ocean MoU lists, by IMO

Sources and why they may be used this way are listed in README.md.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("TZIRS_DD_DATA") or os.path.join(os.path.dirname(HERE), "work")
os.environ["TZIRS_DD_DATA"] = WORK
sys.path.insert(0, HERE)
import tzirs_dd as T  # noqa: E402  (parsers and downloaders shared with the PC version)
import extra_sources as X  # noqa: E402  (Canada, Australia, Switzerland, New Zealand, Japan, UN 1718 ships, Ukraine GUR)

X.register()

T.UA = "Vessel-Check-Web/4.2 (vessel screening index; daily build)"
TYPES = {"vessel": "v", "entity": "e", "individual": "i", "aircraft": "a", "unknown": "u"}
DATE_RX = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")
IMO7 = re.compile(r"(?<!\d)(\d{7})(?!\d)")


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def short(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- sanctions lists
def build_sanctions(download=True):
    if download:
        extra = {x["key"] for x in X.EXTRA_SOURCES}
        for src in T.SOURCES:
            if src["key"] in extra:
                X.download(src)
            else:
                T.download_source(src, force=True)
    meta = T.load_meta()
    lists, ships, parties = [], [], []
    for src in T.SOURCES:
        m = meta.get(src["key"], {})
        info = {"key": src["key"], "name": src["name"], "ref": src["checklist"], "search": src["search"],
                "downloaded": m.get("downloaded"), "published": m.get("published") or "",
                "ok": False, "records": 0, "ships": 0, "error": m.get("error")}
        if m.get("ok"):
            try:
                idx = T.get_index(src)
                info["ok"] = True
                info["records"] = len(idx["recs"])
                for r in idx["recs"]:
                    names = [n for n in r["names"] if n][:12]
                    if not names:
                        continue
                    if r["type"] == "vessel" or r["imos"]:
                        ships.append([src["key"], r["id"], TYPES.get(r["type"], "u"), r["program"][:120], names,
                                      r["imos"], short(r["info"], 600), r.get("listed") or ""])
                        info["ships"] += 1
                        info["dated"] = info.get("dated", 0) + (1 if r.get("listed") else 0)
                    else:
                        parties.append([src["key"], r["id"], TYPES.get(r["type"], "u"), r["program"][:80], names,
                                        short(r["info"], 160), r.get("listed") or ""])
            except Exception as e:  # keep going: one broken list must not stop the others
                info["error"] = f"Could not read the list: {type(e).__name__}: {e}"
        if not info["ok"] and not info["error"]:
            info["error"] = "Not downloaded"
        lists.append(info)
    return lists, ships, parties


# ---------------------------------------------------------------- Black Sea MoU
def bsmou_rows(txt, ym):
    """All detention rows in one monthly list: IMO, detention date, release date (when given), the row's text.
    Columns: IMO, name, flag, year of build, GT, type, class, ROs/company, place, date of detention,
    date of release (blank while detained), nature of deficiencies."""
    out = []
    hits = [m for m in IMO7.finditer(txt) if T.imo_valid(m.group(1))]
    for k, m in enumerate(hits):
        imo = m.group(1)
        end = hits[k + 1].start() if k + 1 < len(hits) else len(txt)
        block = txt[m.start(): end]
        dm = DATE_RX.search(block, 0, 400)
        if not dm:
            continue
        date = T._date(dm.group(0))
        rel = re.match(r"\s*(\d{2}\.\d{2}\.\d{4})\b", block[dm.end():])
        head = re.sub(r"\s+", " ", block[len(imo): dm.start()]).strip()
        defs = re.sub(r"\s+", " ", block[dm.end() + (rel.end() if rel else 0):]).strip()
        row = {"d": date or f"{ym[:4]}-{ym[4:]}", "m": f"{ym[:4]}-{ym[4:]}", "r": short(head + (". Deficiencies: " + defs if defs else ""), 240)}
        if rel:
            row["rel"] = T._date(rel.group(1))
        out.append((imo, row))
    return out


def build_bsmou(today, download=True):
    info = {"key": "BSMOU", "name": "Black Sea MoU monthly detention lists", "ok": False, "months": [],
            "missing": [], "error": None, "downloaded": now_iso(), "link": "https://bsmou.org/database/inspections/"}
    if download:
        r = T.check_bsmou("0000000", today=today, force=True)  # downloads and caches the last 37 monthly PDFs
        info["error"] = r.get("error")
        info["missing"] = r.get("missing", [])
    folder = os.path.join(WORK, "psc", "bsmou")
    by_imo = {}
    months = sorted(T._months_back(37, today))
    for ym in months:
        path = os.path.join(folder, ym + ".pdf")
        if not os.path.exists(path):
            continue
        try:
            txt = T.pdf_text(open(path, "rb").read())
        except Exception as e:
            info["error"] = (info["error"] or "") + f" {ym}: {e}"
            continue
        info["months"].append(f"{ym[:4]}-{ym[4:]}")
        for imo, row in bsmou_rows(txt, ym):
            lst = by_imo.setdefault(imo, [])
            same = next((x for x in lst if x["d"] == row["d"]), None)
            if same is None:
                lst.append(row)
            elif row.get("rel") and not same.get("rel"):
                same["rel"] = row["rel"]
    info["ok"] = len(info["months"]) >= 30
    info["ships"] = len(by_imo)
    info["detentions"] = sum(len(v) for v in by_imo.values())
    if not info["ok"] and not info["error"]:
        info["error"] = f"Only {len(info['months'])} of 37 monthly lists could be read"
    return info, by_imo


# ---------------------------------------------------------------- Indian Ocean MoU
def build_iomou(download=True):
    info = {"key": "IOMOU", "name": "Indian Ocean MoU watch list and under-performing ships list", "ok": False,
            "error": None, "downloaded": now_iso(), "link": "https://iomou.org/"}
    by_imo, errs, got = {}, [], 0
    folder = os.path.join(WORK, "psc", "iomou")
    os.makedirs(folder, exist_ok=True)
    for label, url, fname in (("Watch list / alert", T.IOMOU_WATCH_URL, "watch.raw"),
                              ("Under-performing ships list", T.IOMOU_UNDER_URL, "under.raw")):
        path = os.path.join(folder, fname)
        try:
            if download:
                data, _ = T._http(url, timeout=90)
                if len(data) < 300:
                    raise ValueError("answer too small")
                open(path, "wb").write(data)
            data = open(path, "rb").read()
        except Exception as e:
            errs.append(f"{label}: {type(e).__name__}: {e}")
            if not os.path.exists(path):
                continue
            data = open(path, "rb").read()
        txt = T.pdf_text(data) if data.startswith(b"%PDF") else re.sub(r"<[^>]+>", " ", data.decode("utf-8", "replace"))
        txt = html.unescape(re.sub(r"\s+", " ", txt))
        got += 1
        for m in IMO7.finditer(txt):
            if T.imo_valid(m.group(1)):
                by_imo.setdefault(m.group(1), []).append({"l": label, "t": short(txt[max(0, m.start() - 60): m.end() + 160], 240)})
    info["ok"] = got == 2
    info["error"] = "; ".join(errs) or None
    info["ships"] = len(by_imo)
    return info, by_imo


# ---------------------------------------------------------------- US Coast Guard
USCG_BASE = "https://www.dco.uscg.mil"
USCG_DET_PAGE = (USCG_BASE + "/Our-Organization/Assistant-Commandant-for-Prevention-Policy-CG-5P/Inspections-Compliance-CG-5PC-/"
                 "Commercial-Vessel-Compliance/Foreign-Offshore-Compliance-Division/Port-State-Control/Detentions/")
USCG_BAN_PAGE = USCG_DET_PAGE.replace("/Detentions/", "/BannedVessels/")
MDY = re.compile(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b")


def _mdy(s):
    m = MDY.search(s or "")
    if not m:
        return ""
    try:
        return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
    except ValueError:
        return ""


def _cells(tr):
    return [html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c))).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]


def _fetch(url, path, download, timeout=120):
    if download:
        try:
            data, _ = T._http(url, timeout=timeout)
            if len(data) > 2000:
                open(path, "wb").write(data)
        except Exception as e:
            if not os.path.exists(path):
                raise
            print(f"  note: {url} not reached ({type(e).__name__}), using the copy from an earlier day")
    return open(path, "rb").read()


def uscg_page_rows(page, today):
    """Detentions of the current year listed on the USCG page: IMO, name, status, flag, report link."""
    out, month = [], ""
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I):
        hm = re.search(r"<strong>\s*([A-Z][a-z]+ \d{4})\s*</strong>", tr)
        if 'class="sheader"' in tr or (hm and not IMO7.search(re.sub(r"<[^>]+>", " ", tr))):
            if hm:
                try:
                    month = dt.datetime.strptime(hm.group(1), "%B %Y").strftime("%Y-%m")
                except ValueError:
                    pass
            continue
        c = _cells(tr)
        if len(c) < 4 or not re.fullmatch(r"\d{7}", c[0].replace(" ", "")):
            continue
        imo = c[0].replace(" ", "")
        if not T.imo_valid(imo):
            continue
        href = re.search(r'href="([^"]+\.pdf)"', tr, re.I)
        fname = href.group(1).rsplit("/", 1)[-1] if href else ""
        folder = re.search(r"/(20\d{4})/", href.group(1)) if href else None
        date = _mdy(fname) or (f"{folder.group(1)[:4]}-{folder.group(1)[4:]}" if folder else month)
        if not date:
            continue
        url = urllib.parse.urljoin(USCG_BASE + "/", href.group(1).lstrip("/")).replace(" ", "%20") if href else ""
        out.append((imo, {"d": date, "r": short(f"{c[1].replace('*', '').strip()}, flag {c[3]}, status {c[2]}", 160), "u": url}))
    return out


def uscg_pdf_rows(txt):
    """Yearly USCG detention reports: one block per detention starting with 'Ship Name:'."""
    out = []
    for blk in re.split(r"Ship Name:", txt)[1:]:
        imo = re.search(r"IMO Number:\s*(\d{7})", blk)
        date = re.search(r"Date of Action:\s*([\d/]+)", blk)
        if not imo or not date or not T.imo_valid(imo.group(1)):
            continue
        if re.search(r"Action Taken:\s*(?!Detention)\w", blk) and "Detention" not in blk[:800]:
            continue
        get = lambda k: (re.search(k + r":\s*([^\n]+)", blk) or [None, ""])[1].strip()
        name = blk.split("\n", 1)[0].strip()
        cats = []
        for m in re.finditer(r"\b(\d{5}) - ([A-Za-z][^\n]{2,60})", blk):
            cat = m.group(1) + " " + re.sub(r"\s+", " ", m.group(2)).strip()
            if cat not in cats:
                cats.append(cat)
        ism = any(c.startswith("15") for c in cats)
        note = f"{name}, {get('Port')}, flag {get('Flag')}. Deficiencies: " + "; ".join(cats[:6])
        if ism:
            note += ". ISM-related deficiency listed (code 15xxx)"
        out.append((imo.group(1), {"d": _mdy(date.group(1)), "r": short(note, 240), "ism": ism}))
    return out


def build_uscg(today, download=True):
    info = {"key": "USCG", "name": "US Coast Guard detentions (yearly reports and this year's list) and banned ships", "ok": False,
            "error": None, "downloaded": now_iso(), "link": USCG_DET_PAGE, "years": []}
    folder = os.path.join(WORK, "psc", "uscg")
    os.makedirs(folder, exist_ok=True)
    by_imo, banned, errs = {}, {}, []
    cutoff = (today - dt.timedelta(days=int(37 * 30.44))).isoformat()

    def add(imo, row):
        if not row["d"] or row["d"] < cutoff[: len(row["d"])]:
            return
        lst = by_imo.setdefault(imo, [])
        if not any(x["d"][:10] == row["d"][:10] for x in lst):
            lst.append(row)

    page = ""
    try:
        page = _fetch(USCG_DET_PAGE, os.path.join(folder, "detentions.html"), download).decode("utf-8", "replace")
        rows = uscg_page_rows(page, today)
        for imo, row in rows:
            add(imo, row)
        if rows:
            info["years"].append(f"{max(r['d'] for _, r in rows)[:7]} (latest on the USCG page)")
    except Exception as e:
        errs.append(f"detentions page: {type(e).__name__}: {e}")
    links = {}
    for href in re.findall(r'href="([^"]*detentions/[^"]*\.pdf)"', page, re.I):
        if re.search(r"/20\d{4}/", href):
            continue
        y = re.search(r"(20\d{2})", href.rsplit("/", 1)[-1]) or re.search(r"/(20\d{2})Detentions/", href)
        if y and int(y.group(1)) >= today.year - 3:
            links.setdefault(int(y.group(1)), urllib.parse.urljoin(USCG_BASE + "/", href.lstrip("/")).replace(" ", "%20"))
    for y, url in sorted(links.items()):
        path = os.path.join(folder, f"{y}.pdf")
        try:
            data = _fetch(url, path, download and (y >= today.year - 1 or not os.path.exists(path)), timeout=180)
            txt = T.pdf_text(data)
            n = 0
            for imo, row in uscg_pdf_rows(txt):
                add(imo, row)
                n += 1
            info["years"].append(f"{y} ({n} detentions)")
        except Exception as e:
            errs.append(f"{y} report: {type(e).__name__}: {e}")
    try:
        bp = _fetch(USCG_BAN_PAGE, os.path.join(folder, "banned.html"), download).decode("utf-8", "replace")
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", bp, re.S | re.I):
            c = _cells(tr)
            if len(c) >= 3 and re.fullmatch(r"\d{7}", c[0]) and T.imo_valid(c[0]):
                banned.setdefault(c[0], []).append({"l": "Banned from operating in US waters (USCG)",
                                                    "t": short(" | ".join(x for x in c[1:] if x), 240),
                                                    "d": T.iso_day(c[4], dayfirst=False) if len(c) > 4 else ""})
        info["banned"] = len(banned)
    except Exception as e:
        errs.append(f"banned ships page: {type(e).__name__}: {e}")
    info["ships"] = len(by_imo)
    info["detentions"] = sum(len(v) for v in by_imo.values())
    info["ok"] = info["detentions"] > 50 and not any("detentions page" in x for x in errs)
    info["error"] = "; ".join(errs) or None
    if not info["years"]:
        info["error"] = (info["error"] or "") + " No USCG detention report could be read."
    return info, by_imo, banned


# ---------------------------------------------------------------- main
def write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def main(out_dir, download=True, today=None):
    today = today or dt.date.today()
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    lists, ships, parties = build_sanctions(download)
    bs_info, bs = build_bsmou(today, download)
    io_info, io = build_iomou(download)
    us_info, us, usban = build_uscg(today, download)
    built = now_iso()
    write(os.path.join(out_dir, "ships.json"), {"built": built, "rows": ships})
    write(os.path.join(out_dir, "parties.json"), {"built": built, "rows": parties})
    write(os.path.join(out_dir, "psc.json"), {"built": built, "bsmou": bs, "iomou": io, "uscg": us, "uscgban": usban})
    write(os.path.join(out_dir, "meta.json"), {"built": built, "version": "4.2", "lists": lists, "psc": [bs_info, io_info, us_info]})
    ok = sum(1 for x in lists if x["ok"])
    print(f"Built {built}: {ok}/{len(lists)} sanctions lists, {len(ships)} ship records, {len(parties)} other records; "
          f"Black Sea MoU {len(bs_info['months'])} months, {bs_info.get('detentions', 0)} detentions; "
          f"IOMOU {io_info.get('ships', 0)} ships; USCG {us_info.get('detentions', 0)} detentions ({', '.join(us_info['years'])}), "
          f"{us_info.get('banned', 0)} banned ships")
    for x in lists:
        print(f"  {x['key']}: {'ok' if x['ok'] else 'NOT OK'}, {x['records']} records, {x['ships']} ships ({x.get('dated', 0)} with a listing date), list date {x['published']}")
    for x in lists + [bs_info, io_info, us_info]:
        if x.get("error"):
            print(f"  WARNING {x['key']}: {x['error']}")
    return ok


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "site", "data")
    n = main(out, download="--no-download" not in sys.argv)
    sys.exit(0 if n > 0 else 1)
