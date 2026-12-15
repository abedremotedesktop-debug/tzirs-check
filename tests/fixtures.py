"""Test list files (made-up records in the official formats)."""
import os, json, datetime as dt


def chk(s6):
    return s6 + str(sum(int(s6[i]) * (7 - i) for i in range(6)) % 10)


def make_lists(D):
    L = os.path.join(D, "lists"); os.makedirs(L, exist_ok=True)
    V1=chk("923456"); V2=chk("912345"); V3=chk("934567"); CO=chk("512345")
    un=f"""<?xml version="1.0" encoding="UTF-8"?><CONSOLIDATED_LIST><INDIVIDUALS><INDIVIDUAL><DATAID>1</DATAID><FIRST_NAME>KIM</FIRST_NAME><SECOND_NAME>JONG</SECOND_NAME><THIRD_NAME>SIK</THIRD_NAME><UN_LIST_TYPE>DPRK</UN_LIST_TYPE><REFERENCE_NUMBER>KPi.001</REFERENCE_NUMBER><COMMENTS1>test</COMMENTS1><INDIVIDUAL_ALIAS><ALIAS_NAME>KIM J SIK</ALIAS_NAME></INDIVIDUAL_ALIAS></INDIVIDUAL></INDIVIDUALS>
    <ENTITIES><ENTITY><DATAID>2</DATAID><FIRST_NAME>OCEAN MARITIME MANAGEMENT COMPANY, LIMITED</FIRST_NAME><UN_LIST_TYPE>DPRK</UN_LIST_TYPE><REFERENCE_NUMBER>KPe.029</REFERENCE_NUMBER><COMMENTS1>IMO Company Number {CO}</COMMENTS1></ENTITY>
    <ENTITY><DATAID>3</DATAID><FIRST_NAME>CHON MA SAN</FIRST_NAME><UN_LIST_TYPE>DPRK</UN_LIST_TYPE><REFERENCE_NUMBER>KPe.V1</REFERENCE_NUMBER><COMMENTS1>Vessel, IMO number: {V2}</COMMENTS1></ENTITY></ENTITIES></CONSOLIDATED_LIST>"""
    open(f"{L}/UN.main.raw","w").write(un)
    eu=f"""<?xml version="1.0" encoding="UTF-8"?><export xmlns="http://eu.europa.ec/fpi/fsd/export" generationDate="2026-12-13">
    <sanctionEntity euReferenceNumber="EU.1.1" logicalId="1"><regulation programme="RUS"/><subjectType code="enterprise" classificationCode="E"/><nameAlias wholeName="Sovcomflot PJSC"/><nameAlias wholeName="SCF Group"/><remark>shipping</remark></sanctionEntity>
    <sanctionEntity euReferenceNumber="EU.2.2" logicalId="2"><regulation programme="RUS"/><subjectType code="person" classificationCode="P"/><nameAlias firstName="Ivan" lastName="Petrov" wholeName="Ivan Petrov"/></sanctionEntity>
    </export>"""
    open(f"{L}/EU.main.raw","w").write(eu)
    dma=f"""<html><body><table><tr><th>Vessel name</th><th>IMO no.</th><th>Date of application</th></tr>
    <tr><td>1</td><td>PRESTIGE STAR</td><td>{V3}</td><td>20.05.2025</td></tr><tr><td>2</td><td>CHON MA SAN</td><td>{V2}</td><td>20.05.2025</td></tr></table></body></html>"""
    open(f"{L}/EU_VESSELS.main.raw","w").write(dma)
    sdn=f'''36,"AEROCARIBBEAN AIRLINES","-0- ","CUBA","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","Havana, Cuba."
    9001,"SEA BREEZE ONE","vessel","IRAN","-0- ","9HA1","Crude Oil Tanker","-0- ","-0- ","Panama","-0- ","Vessel Registration Identification IMO {V1}; MMSI 123456789."
    9002,"GOLDEN HORIZON SHIPPING LLC","-0- ","IRAN-EO13846","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","Company Number IMO {CO}; Dubai, UAE."
    9003,"PETROV, Ivan Sergeyevich","individual","RUSSIA-EO14024","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","DOB 01 Jan 1970."
    '''
    open(f"{L}/OFAC_SDN.main.raw","w").write(sdn)
    open(f"{L}/OFAC_SDN.alt.raw","w").write('9001,1,"fka","OCEAN BREEZE","-0- "\n9002,2,"aka","GOLDEN HORIZON SHIP MANAGEMENT","-0- "\n')
    open(f"{L}/OFAC_CONS.main.raw","w").write('10,"SOME NONSDN CO","-0- ","SSI","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","-0- ","Moscow"\n')
    open(f"{L}/OFAC_CONS.alt.raw","w").write('')
    hdr='Last Updated,Unique ID,OFSI Group ID,UN Reference Number,Name 6,Name 1,Name 2,Name 3,Name 4,Name 5,Name type,Alias strength,Title,Name non-latin script,Non-latin script type,Non-latin script language,Regime Name,"Individual, Entity, Ship",Designation source,Sanctions Imposed,Other Information,IMO number,Current owner/operator(s)'
    uk='Report Date: 13-Dec-2026\n'+hdr+'\n'+f'01/01/2026,RUS1234,1,,NORDIC VOYAGER,,,,,,Primary name,,,,,,Russia,Ship,UK,Trade,"Oil tanker",{V3},Unknown LLC\n'+'01/01/2026,RUS2000,2,,KAPITAN SHIPPING LTD,,,,,,Primary name,,,,,,Russia,Entity,UK,Asset freeze,"",,\n'+'01/01/2026,RUS2000,2,,KAPITAN SHIP CO,,,,,,Alias,,,,,,Russia,Entity,UK,Asset freeze,"",,\n'
    open(f"{L}/UK.main.raw","w",encoding="utf-8").write(uk)
    now=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    json.dump({k:{"ok":True,"downloaded":now,"sizes":{},"error":None} for k in ["UN","EU","EU_VESSELS","OFAC_SDN","OFAC_CONS","UK"]},open(f"{L}/meta.json","w"))
    V4 = chk("945678")
    return {"V1": V1, "V2": V2, "V3": V3, "V4": V4, "CO": CO}


def mkpdf(lines):
    body = "BT /F1 9 Tf 40 800 Td " + " ".join(f"({l}) Tj 0 -12 Td" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", f"<< /Length {len(body)} >>\nstream\n{body}\nendstream"]
    out, offs = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n{o}\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offs)
    out += f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF"
    return out.encode("latin-1")


def make_extra(D):
    """Small files in the formats of the lists added in v4.1 (Canada, Australia, Switzerland, New Zealand,
    Japan, UN 1718 ships, Ukraine GUR). Returns the test IMO numbers."""
    import openpyxl
    L = os.path.join(D, "lists"); os.makedirs(L, exist_ok=True)
    CA1, AU1, CH1, NZ1, JP1, UN1, GU1, CHX = (chk(x) for x in ("961111", "962222", "963333", "964444", "965555", "966666", "967777", "968888"))
    open(f"{L}/CA.main.raw", "w").write(f"""<?xml version="1.0" encoding="utf-8"?><data-set>
<record><Country-Pays>Russia / Russie</Country-Pays><EntityOrShip-EntiteOuNavire>Polar Fox</EntityOrShip-EntiteOuNavire><TitleOrShipType-TitreOuTypeDeNavire>Crude Oil Tanker</TitleOrShipType-TitreOuTypeDeNavire><ShipIMONumber-NumeroOMIDuNavire>{CA1}</ShipIMONumber-NumeroOMIDuNavire><Schedule-Annexe>1.1</Schedule-Annexe><Item-NumeroDarticle>7</Item-NumeroDarticle><DateOfListing-DateDinscription>2025-02-21</DateOfListing-DateDinscription></record>
<record><Country-Pays>Russia / Russie</Country-Pays><EntityOrShip-EntiteOuNavire>Arctic Bridge Shipping LLC</EntityOrShip-EntiteOuNavire><Aliases-Alias>Arktik Bridzh</Aliases-Alias><Schedule-Annexe>1, Part 2</Schedule-Annexe><Item-NumeroDarticle>9</Item-NumeroDarticle></record>
<record><Country-Pays>Belarus</Country-Pays><LastName-NomDeFamille>Orlov</LastName-NomDeFamille><GivenName-Prenom>Pavel</GivenName-Prenom><Schedule-Annexe>1, Part 1</Schedule-Annexe><Item-NumeroDarticle>3</Item-NumeroDarticle></record></data-set>""")

    def xlsx(path, sheets):
        wb = openpyxl.Workbook(); wb.remove(wb.active)
        for name, rows in sheets.items():
            ws = wb.create_sheet(name)
            for r in rows:
                ws.append(r)
        wb.save(path)
    xlsx(f"{L}/AU.main.raw", {"Consolidated List": [
        ["Reference", "Name of Individual or Entity", "Type", "Name Type", "Alias Strength", "Date of Birth", "Place of Birth", "Citizenship",
         "Address", "Additional Information", "Listing Information", "IMO Number", "Committees", "Control Date", "Instrument of Designation"],
        ["8300", "GREY HERON", "Vessel", "Primary Name", None, None, None, None, None, "Previous names include ASTER", None, int(AU1), "Autonomous (Vessels)", dt.datetime(2025, 6, 18), "Designation 2025"],
        ["8300a", "ASTER", "Vessel", "Alias", None, None, None, None, None, None, None, None, "Autonomous (Vessels)", None, None],
        ["12", "Northern Lights Trading FZE", "Entity", "Primary Name", None, None, None, None, "Dubai", None, None, None, "Autonomous (Russia)", dt.datetime(2024, 1, 2), None]]})
    xlsx(f"{L}/NZ.main.raw", {
        "Russia Sanctions Register": [["Sanction Type", "Link"], [], ["Type", "Unique Identifier", "First name", "Middle name(s)", "Last name", "Name of Asset",
            "Name of Service", "DOB", "Title", "Alias/Alternate Spellings", "Address", "Place of Birth", "Citizenship", "Citizenship 2", "Citizenship 3",
            "Passport Number", "Sanction Status", "Date of Sanction"],
            ["Entity", "ENT-9", "Volga Tanker Management", None, None, None, None, None, None, "VTM", "Moscow", None, None, None, None, None, "Sanctioned", dt.datetime(2025, 3, 1)]],
        "Ships": [["Type", "Unique Identifier", "IMO Number", "Name of Ship as of Date of Sanction", "Date of Sanction", "Alias/Alternate Names", "Date of Additional Sanction",
                   "Sanction Status", "Travel Ban", "Asset Freeze", "Aircraft Ban", "Ship Ban", "Service Prohibition", "Dealing with Securities", "Date Record Deleted", "Record Deleted Flag"],
                  ["Ship", "SHP-9", int(NZ1), "Sea Lynx", dt.datetime(2025, 6, 19), "Lynx", None, "Sanctioned", None, None, None, "Yes"]]})
    open(f"{L}/JP.alt.raw", "w", encoding="utf-8-sig").write(f"区分,番号,告示日付,告示番号,IMO番号\n1,001-000001,2026.10.2,1,{JP1}\n")
    open(f"{L}/JP.main.raw", "w", encoding="utf-8-sig").write("区分,番号,告示日付,告示番号,個人・団体,氏名（日本語）,氏名（英語）,別名・別称（日本語）,別名・別称（英語）,旧称（日本語）,旧称（英語）,国連参照番号,リスト掲載日,その他の情報\n"
        "1,001-000002,2022.3.1,2,団体,テスト,Baltic Star Shipping Co.,,BSS Co.,,,,,住所 Address St Petersburg\n")
    open(f"{L}/UN_1718.main.raw", "w").write("#,vessel_name,imo_number,mmsi,flag,call_sign,type,other_information,date_of_designation,designated_owner\n"
        f'1,1: KUM SAN 2: Golden Way,{UN1},,1: Togo 2: Sierra Leone,,Tanker,"Ship-to-ship transfer of oil, 2018.",30-Mar-18,\n')
    card = lambda i, name, imo: (f'<a class="d-block component-link item-cell h-100" data-pjax="0" href="https://war-sanctions.gur.gov.ua/en/transport/ships/{i}">'
        f'<div class="col-4 text-white">\n Ship name\n</div>\n<div class="col-8 yellow font-weight-bold text-uppercase">\n{name}\n</div>\n</div>\n</div>'
        f'<div class="col-4 text-white">\n IMO\n</div>\n<div class="col-8 yellow font-weight-bold">\n{imo}\n</div>\n</div>\n</div>'
        f'<div class="col-4 text-white">\n Flag (current)\n</div>\n<div class="col-8 yellow font-weight-bold">\n<span class=\'text-nowrap\'><img src=\'x.svg\' alt=\'Gabon\'> Gabon</span>\n</div>\n</div>\n</div>'
        f'<div class="long-text-multiline text-left">Shadow fleet tanker.<br>On May 20, 2025, the EU imposed sanctions on the vessel.</div></a>')
    open(f"{L}/UA_GUR.main.raw", "w").write("<html>Total: 2" + card(11, "DARK ORCA", GU1) + card(12, "PALE MOON", chk("969999")) + "</html>")
    nm = lambda n: f'<name name-type="primary-name"><name-part order="1" name-part-type="whole-name"><value>{n}</value></name-part></name>'
    open(f"{L}/CH.main.raw", "w").write(f"""<?xml version="1.0" encoding="UTF-8"?><swiss-sanctions-list list-type="whole-list" date="2026-12-12">
<sanctions-program ssid="1"><program-key lang="eng">Russia</program-key><sanctions-set ssid="77" lang="eng">annex 30 (Ships)</sanctions-set></sanctions-program>
<target ssid="501"><sanctions-set-id>77</sanctions-set-id><object object-type="vessel"><identity main="true">{nm("Kestrel Star")}</identity><other-information>IMO Number: {CH1}</other-information></object>
<modification modification-type="listed" effective-date="2025-05-20"/></target>
<target ssid="502"><sanctions-set-id>77</sanctions-set-id><object object-type="vessel"><identity main="true">{nm("Old Delisted")}</identity><other-information>IMO Number: {CHX}</other-information></object>
<modification modification-type="de-listed" effective-date="2025-09-01"><added><target ssid="502"><object object-type="vessel"><identity>{nm("Old Delisted")}</identity></object></target></added></modification>
<modification modification-type="listed" effective-date="2024-01-01"/></target>
<target ssid="503"><sanctions-set-id>77</sanctions-set-id><entity><identity main="true">{nm("Kestrel Maritime Ltd")}</identity></entity></target>
</swiss-sanctions-list>""")
    meta = json.load(open(f"{L}/meta.json"))
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for k in ("CA", "AU", "CH", "NZ", "JP", "UN_1718", "UA_GUR"):
        meta[k] = {"ok": True, "downloaded": now, "sizes": {}, "error": None}
    json.dump(meta, open(f"{L}/meta.json", "w"))
    return {"CA1": CA1, "AU1": AU1, "CH1": CH1, "CHX": CHX, "NZ1": NZ1, "JP1": JP1, "UN1": UN1, "GU1": GU1}
