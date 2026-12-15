"""Build the data files the TZIRS vessel check web page reads.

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

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("TZIRS_DD_DATA") or os.path.join(os.path.dirname(HERE), "work")
os.environ["TZIRS_DD_DATA"] = WORK
sys.path.insert(0, HERE)
import tzirs_dd as T  # noqa: E402  (parsers and downloaders shared with the PC version)

T.UA = "TZIRS-DD-Web/4.0 (vessel due diligence index; daily build)"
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
        T.update_all(force=True)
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
                                      r["imos"], short(r["info"], 600)])
                        info["ships"] += 1
                    else:
                        parties.append([src["key"], r["id"], TYPES.get(r["type"], "u"), r["program"][:80], names,
                                        short(r["info"], 160)])
            except Exception as e:  # keep going: one broken list must not stop the others
                info["error"] = f"Could not read the list: {type(e).__name__}: {e}"
        if not info["ok"] and not info["error"]:
            info["error"] = "Not downloaded"
        lists.append(info)
    return lists, ships, parties


# ---------------------------------------------------------------- Black Sea MoU
def bsmou_rows(txt, ym):
    """All detention rows in one monthly list: IMO, date, the row's text."""
    out = []
    for m in IMO7.finditer(txt):
        imo = m.group(1)
        if not T.imo_valid(imo):
            continue
        win = txt[m.end(): m.end() + 250]
        dm = DATE_RX.search(win)
        if not dm:
            continue
        date = T._date(dm.group(0))
        pre = txt[max(0, m.start() - 160): m.start()]
        prev = list(DATE_RX.finditer(pre))
        pre = pre[prev[-1].end():] if prev else pre[-60:]
        row = re.sub(r"\s+", " ", pre + txt[m.start(): m.end() + dm.end()]).strip()
        out.append((imo, {"d": date or f"{ym[:4]}-{ym[4:]}", "m": f"{ym[:4]}-{ym[4:]}", "r": short(row, 180)}))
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
            if not any(x["d"] == row["d"] for x in lst):
                lst.append(row)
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
    built = now_iso()
    write(os.path.join(out_dir, "ships.json"), {"built": built, "rows": ships})
    write(os.path.join(out_dir, "parties.json"), {"built": built, "rows": parties})
    write(os.path.join(out_dir, "psc.json"), {"built": built, "bsmou": bs, "iomou": io})
    write(os.path.join(out_dir, "meta.json"), {"built": built, "version": "4.0", "lists": lists, "psc": [bs_info, io_info]})
    ok = sum(1 for x in lists if x["ok"])
    print(f"Built {built}: {ok}/{len(lists)} sanctions lists, {len(ships)} ship records, {len(parties)} other records; "
          f"Black Sea MoU {len(bs_info['months'])} months, {bs_info.get('detentions', 0)} detentions; "
          f"IOMOU {io_info.get('ships', 0)} ships")
    for x in lists + [bs_info, io_info]:
        if x.get("error"):
            print(f"  WARNING {x['key']}: {x['error']}")
    return ok


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "site", "data")
    n = main(out, download="--no-download" not in sys.argv)
    sys.exit(0 if n > 0 else 1)
