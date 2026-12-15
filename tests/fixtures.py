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
