# Vessel check (web version 4.2)

A free website for vessel sanctions and port state control screening. Open it on a phone or any computer, type an IMO number and the result shows at once. Save it as a PDF with the **Save as PDF** button.

## What it checks by itself

- **Sanctions:** each match shows the date the list gives for the listing (or says the list gives none); UN, UN 1718 Committee DPRK ships, EU, OFAC SDN and non-SDN (USA), UK FCDO list, the EU ship designations table, Canada (SEMA), Australia (DFAT), Switzerland (SECO), New Zealand (MFAT Russia register), Japan (MOF asset freeze list and ships banned from Japanese ports), and Ukraine's GUR War & Sanctions ship database (facts only, credited to the Defence Intelligence of Ukraine, with a link to each ship's page). Exact IMO match on every list, then the names the lists give for that IMO, your ship names and the owner, manager, operator and beneficial owners you type in.
- **Port state control:** each detention shows its date (and the release date where the source gives it); US Coast Guard detentions (yearly reports for the last 3 years and this year's list, with the grounds) and its banned ships list, Black Sea MoU monthly detention lists for the last 36 months, Indian Ocean MoU watch list and under-performing ships list. The TZIRS PSC level (green, amber, red) is worked out from these and from any detention you add from Equasis.
- **Age:** over 25 amber, over 30 red.
- **News:** world news of the last 3 months from the GDELT Project, plus ready Google searches.
- **Ship facts** from Wikidata, where it has the ship.

The site downloads all lists once a day (04:15 UTC) and builds a small index, so each check takes about a second. The date of every list is shown on the result.

## Not checked automatically, and why

| Source | Why |
|---|---|
| Equasis, IMO GISIS | Need your own login. |
| Paris MoU / THETIS | No free data file; terms do not allow storing or passing on the data without permission. |
| Mediterranean MoU | Its data is only in THETIS-Med, under the same terms. |
| Tokyo MoU, Abuja MoU, Black Sea BSIS | Terms do not allow commercial use without permission. |
| Riyadh MoU | No published list; its search page has a robot check. |
| Indian Ocean MoU | Its site refuses GitHub's servers, so the daily update usually cannot read it. |
| US Coast Guard PSIX (inspections) | Its data service cannot be called from a web page (USCG detention reports are used). |
| Ukraine NSDC register | No public data file; it lists people and companies, not ships (GUR's ship database is used). |
| France (Trésor) asset freeze list | Its file does not answer the daily update; it mostly follows the EU and UN lists. |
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

This tool is a screening aid; it does not replace your own due diligence. News data: The GDELT Project. Ship data: Wikidata (CC0).
