import re, sys, urllib.request, urllib.parse
UA = "TZIRS-DD-Web/4.1 (vessel due diligence index; daily build)"
URLS = sys.argv[1:] or [l.strip() for l in open("probe/urls.txt") if l.strip() and not l.startswith("#")]
for u in URLS:
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read(); ct = r.headers.get("Content-Type"); st = r.status; fu = r.geturl()
        print(f"=== {st} {len(b)}B {ct} {u}\n    final={fu}")
        head = b[:600].decode("utf-8", "replace").replace("\n", " ")
        print("    head:", re.sub(r"\s+", " ", head)[:600])
        if ct and ("html" in ct):
            t = b.decode("utf-8", "replace")
            links = sorted(set(re.findall(r'href=["\']([^"\']+\.(?:xlsx|xls|csv|xml|pdf|json)[^"\']*)["\']', t, re.I)))
            for l in links[:60]: print("    link:", urllib.parse.urljoin(fu, l))
            api = sorted(set(re.findall(r'["\']([^"\']*api[^"\']{0,80})["\']', t, re.I)))[:20]
            for a in api: print("    api?:", a)
            imos = re.findall(r"\b\d{7}\b", t)
            print("    7-digit numbers:", len(imos), imos[:10])
    except Exception as e:
        print(f"=== ERR {u}: {type(e).__name__}: {e}")
