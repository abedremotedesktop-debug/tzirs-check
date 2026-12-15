# TZIRS vessel check (web version 4.0)

A free website for the TZIRS agent due diligence checks. Open it on a phone or any computer, type an IMO number and the result shows at once. Save it as a PDF with the **Save as PDF** button.

## What it checks by itself

- **Sanctions (C1 to C5):** UN, EU, OFAC SDN and non-SDN (USA), UK FCDO list, and the EU ship designations table. Exact IMO match on every list, then the names the lists give for that IMO, your ship names and the owner, manager, operator and beneficial owners you type in.
- **Port state control (D):** Black Sea MoU monthly detention lists for the last 36 months, Indian Ocean MoU watch list and under-performing ships list. The TZIRS PSC level (green, amber, red) is worked out from these and from any detention you add from Equasis.
- **Age:** over 25 amber, over 30 red.
- **News (C6, C7, E1):** world news of the last 3 months from the GDELT Project, plus ready Google searches.
- **Ship facts** from Wikidata, where it has the ship.

The site downloads all lists once a day (04:15 UTC) and builds a small index, so each check takes about a second. The date of every list is shown on the result.

## Not checked automatically, and why

| Source | Why |
|---|---|
| Equasis, IMO GISIS | Need your own login. |
| Paris MoU / THETIS | Terms do not allow storing or passing on the data without permission. |
| Tokyo MoU, Abuja MoU, Black Sea BSIS | Terms do not allow commercial use without permission. |
| Mediterranean MoU | No data service a website can use. |
| US Coast Guard PSIX | Its data service cannot be called from a web page. |
| MarineTraffic, VesselFinder, Google | Terms do not allow automated use. |

The result page has one-click links to all of them. Equasis shows inspections from every region, so check it for each ship.

## Set up (once, about 10 minutes, free)

1. Make a free account at https://github.com if you do not have one.
2. Click **+** (top right) > **New repository**. Name: `tzirs-check`. Choose **Public** (free websites need a public repository; it holds only the tool and public lists, never your checks). Click **Create repository**.
3. On the new page click **uploading an existing file**. Unzip `TZIRS_Web_Check.zip` on your computer, open the `tzirs-check` folder, select everything inside it (including the `.github` folder) and drag it into the browser. Click **Commit changes**.
   - If the `.github` folder does not upload: click **Add file > Create new file**, type the name `.github/workflows/update.yml`, paste the contents of that file from the zip, and click **Commit changes**.
4. Click **Settings > Pages**. Under **Source** choose **GitHub Actions**.
5. Click **Actions > Update lists and website > Run workflow**. Wait about 5 minutes until it shows a green tick.
6. Open `https://YOUR-GITHUB-NAME.github.io/tzirs-check/` on your phone and add it to the home screen.

From then on the lists update every day by themselves. If a list fails one day, the site keeps the last good copy and the result says which list is not current.

## إعداد سريع بالعربي (مرة واحدة)

1. أنشئ حسابًا مجانيًا على github.com.
2. اضغط + ثم New repository، الاسم `tzirs-check`، اختر Public، ثم Create repository.
3. اضغط uploading an existing file، فك ضغط الملف، وافتح مجلد `tzirs-check` واسحب كل ما بداخله (ومعه مجلد `.github`) إلى المتصفح، ثم Commit changes.
4. Settings ثم Pages، وتحت Source اختر GitHub Actions.
5. Actions ثم Update lists and website ثم Run workflow، وانتظر 5 دقائق حتى تظهر العلامة الخضراء.
6. افتح `https://اسمك.github.io/tzirs-check/` من الهاتف وأضفه إلى الشاشة الرئيسية.

بعدها تتحدث القوائم كل يوم وحدها.

## Files

- `site/index.html`, `site/core.js`: the page and its matching rules.
- `builder/build_index.py`: downloads the lists and builds `site/data/*.json` (uses the parsers in `builder/tzirs_dd.py`).
- `.github/workflows/update.yml`: runs the builder every day and publishes the site.
- `tests/`: `python tests/test_build.py` builds from made-up test lists and runs `tests/test_core.js` (needs Node).

This tool helps with the TZIRS agent checks; it does not replace them, and the agent signs the declaration. News data: The GDELT Project. Ship data: Wikidata (CC0).
