import os, time, urllib.request
UA = "Vessel-Check-Web/4.2 (vessel screening index; daily build)"
os.makedirs("samples", exist_ok=True)
J = [("bsmou_202611.pdf", "https://bsmou.org/downloads/detention-lists/202611.pdf", None),
     ("bsmou_202410.pdf", "https://bsmou.org/downloads/detention-lists/202410.pdf", None),
     ("un_head.xml", "https://scsanctions.un.org/resources/xml/en/consolidated.xml", 300000),
     ("eu_head.xml", "https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw", 500000),
     ("uk_head.csv", "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.csv", 300000),
     ("ch_head.xml", "https://www.sesam.search.admin.ch/sesam-search-web/pages/downloadXmlGesamtliste.xhtml?lang=en&action=downloadXmlGesamtlisteAction", 400000)]
for name, url, cut in J:
    for a in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=300) as r:
                b = r.read()
            open("samples/" + name, "wb").write(b[:cut] if cut else b)
            print("OK", name, len(b)); break
        except Exception as e:
            print("ERR", name, a, e); time.sleep(10)
