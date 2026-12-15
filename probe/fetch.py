import os, sys, time, urllib.request
UA = "TZIRS-DD-Web/4.1 (vessel due diligence index; daily build)"
os.makedirs("samples", exist_ok=True)
for line in open("probe/fetch.txt"):
    line = line.strip()
    if not line or line.startswith("#"): continue
    name, url = line.split(" ", 1)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=90) as r:
            b = r.read()
        open("samples/" + name, "wb").write(b)
        print("OK", name, len(b))
    except Exception as e:
        open("samples/" + name + ".err", "w").write(f"{type(e).__name__}: {e}")
        print("ERR", name, e)
    time.sleep(1)
