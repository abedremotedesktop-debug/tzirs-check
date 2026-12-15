import os, re, time, urllib.request
UA = "TZIRS-DD-Web/4.1 (vessel due diligence index; daily build)"
os.makedirs("samples", exist_ok=True)
URL = "https://www.sesam.search.admin.ch/sesam-search-web/pages/downloadXmlGesamtliste.xhtml?lang=en&action=downloadXmlGesamtlisteAction"
for a in range(4):
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=300) as r:
            b = r.read()
        print("OK", len(b)); break
    except Exception as e:
        print("ERR", a, e); time.sleep(10)
t = b.decode("utf-8", "replace")
open("samples/ch_head.xml", "w").write(t[:400000])
out = []
for m in list(re.finditer(r"(?i)imo|vessel|object-type", t))[:4000:200]:
    out.append(t[max(0, m.start()-3000): m.start()+3000])
open("samples/ch_ex.xml", "w").write("\n\n=====\n\n".join(out))
open("samples/ch_tail.xml", "w").write(t[-60000:])
