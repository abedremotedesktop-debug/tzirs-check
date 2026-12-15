/* Vessel check: matching and risk rules. Runs in the browser; also loaded by tests/test_core.js in Node. */
(function (root) {
  "use strict";
  const LEGAL = new Set(("LTD LIMITED LLC INC INCORPORATED CORP CORPORATION CO COMPANY SA AS AG GMBH BV NV PLC PTE PVT FZE FZCO FZC FZ " +
    "LLP LP SRL SPA OOO ZAO OAO PAO AO JSC PJSC CJSC SDN BHD SAS SARL KFT DOO AB OY KG TIC STI SAN VE LTDA THE OF AND").split(" "));
  const WEAK = new Set(("SHIPPING SHIP MARITIME MARINE NAVIGATION TRADING TRADE INTERNATIONAL GLOBAL GROUP HOLDING HOLDINGS MANAGEMENT " +
    "SERVICES SERVICE OCEAN SEA STAR LINE LINES TANKER TANKERS CARRIERS ENTERPRISE ENTERPRISES INVESTMENT INVESTMENTS LOGISTICS ENERGY " +
    "OIL PETROLEUM GAS GENERAL INDUSTRIAL DEVELOPMENT COMMERCIAL GEMI HIZMETLERI DENIZCILIK TICARET NAKLIYAT AL EL BIN ABU ABD MOHAMMAD " +
    "MOHAMMED MUHAMMAD ALI AHMAD AHMED HASSAN HUSSEIN").split(" "));
  const MATCH = 85, STRONG = 95;
  const LIST_NAMES = {
    UN: "UN Security Council", EU: "EU consolidated list", EU_VESSELS: "EU designated ships", OFAC_SDN: "OFAC SDN (USA)",
    OFAC_CONS: "OFAC non-SDN (USA)", UK: "UK sanctions list", CA: "Canada", AU: "Australia", CH: "Switzerland (SECO)",
    NZ: "New Zealand", JP: "Japan", UN_1718: "UN 1718 DPRK ships", UA_GUR: "Ukraine (GUR War & Sanctions)"
  };

  function imoDigits(s) { return String(s || "").replace(/\D/g, ""); }
  function imoValid(s) {
    s = imoDigits(s);
    if (s.length !== 7) return false;
    let t = 0;
    for (let i = 0; i < 6; i++) t += +s[i] * (7 - i);
    return t % 10 === +s[6];
  }
  function normName(s) {
    s = String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toUpperCase().replace(/&/g, " AND ");
    s = s.replace(/[^A-Z0-9؀-ۿЀ-ӿ ]+/g, " ");
    return s.split(/\s+/).filter(t => t && !LEGAL.has(t)).join(" ");
  }
  function tokens(s) { return s.split(" ").filter(t => t.length >= 3); }

  function lcs(a, b) {
    if (!a.length || !b.length) return 0;
    let prev = new Array(b.length + 1).fill(0), cur = new Array(b.length + 1).fill(0);
    for (let i = 1; i <= a.length; i++) {
      for (let j = 1; j <= b.length; j++) cur[j] = a[i - 1] === b[j - 1] ? prev[j - 1] + 1 : Math.max(prev[j], cur[j - 1]);
      [prev, cur] = [cur, prev];
    }
    return prev[b.length];
  }
  function ratio(a, b) { return a.length + b.length ? 200 * lcs(a, b) / (a.length + b.length) : 0; }
  function sortTok(s) { return s.split(" ").sort().join(" "); }
  function setRatio(a, b) {
    const A = new Set(a.split(" ")), B = new Set(b.split(" "));
    const inter = [...A].filter(x => B.has(x)).sort().join(" ");
    const da = [...A].filter(x => !B.has(x)).sort().join(" "), db = [...B].filter(x => !A.has(x)).sort().join(" ");
    const s1 = (inter + " " + da).trim(), s2 = (inter + " " + db).trim();
    return Math.max(ratio(inter, s1), ratio(inter, s2), ratio(s1, s2));
  }
  function similarity(a, b) {
    if (!a || !b) return 0;
    if (a === b) return 100;
    let sc = Math.max(ratio(sortTok(a), sortTok(b)), ratio(a, b));
    if (Math.min(a.length, b.length) >= 8) sc = Math.max(sc, 0.97 * setRatio(a, b));
    return sc;
  }

  /* rows: ships.json  [list, id, type, program, names, imos, info, listed]
           parties.json [list, id, type, program, names, info, listed]   (listed: YYYY-MM-DD or "") */
  function buildIndex(rows, kind) {
    const recs = [], byImo = new Map(), tok = new Map(), names = [];
    for (const r of rows) {
      const rec = kind === "ships"
        ? { list: r[0], id: r[1], type: r[2], program: r[3], names: r[4], imos: r[5] || [], info: r[6] || "", listed: r[7] || "" }
        : { list: r[0], id: r[1], type: r[2], program: r[3], names: r[4], imos: [], info: r[5] || "", listed: r[6] || "" };
      const ri = recs.push(rec) - 1;
      for (const imo of rec.imos) { if (!byImo.has(imo)) byImo.set(imo, []); byImo.get(imo).push(ri); }
      for (const n of rec.names) {
        const nn = normName(n);
        if (!nn) continue;
        const ni = names.push([nn, ri, n]) - 1;
        for (const t of new Set(tokens(nn))) { if (!tok.has(t)) tok.set(t, []); tok.get(t).push(ni); }
      }
    }
    return { recs, byImo, tok, names };
  }

  function nameHits(idx, query, kinds, threshold, limit) {
    threshold = threshold || MATCH; limit = limit || 8;
    const q = normName(query);
    if (!q || !idx) return [];
    const qt = new Set(tokens(q)), strong = [...qt].filter(t => !WEAK.has(t));
    const cand = new Set();
    for (const t of (strong.length ? strong : [...qt])) for (const ni of (idx.tok.get(t) || [])) cand.add(ni);
    const best = new Map();
    const qs = new Set(q.split(" "));
    for (const ni of cand) {
      const [nn, ri, orig] = idx.names[ni];
      const rec = idx.recs[ri];
      if (kinds && !kinds.includes(rec.type)) continue;
      let sc = similarity(q, nn);
      const bs = new Set(nn.split(" "));
      const small = qs.size <= bs.size ? qs : bs, big = small === qs ? bs : qs;
      if (small.size >= 2 && [...small].every(x => big.has(x)) && [...small].some(x => !WEAK.has(x))) sc = Math.max(sc, 90);
      if (sc >= threshold && sc > ((best.get(ri) || [0])[0])) best.set(ri, [sc, orig]);
    }
    return [...best.entries()].sort((a, b) => b[1][0] - a[1][0]).slice(0, limit).map(([ri, [sc, orig]]) => {
      const r = idx.recs[ri];
      return { list: r.list, listName: LIST_NAMES[r.list] || r.list, id: r.id, type: r.type, program: r.program, imos: r.imos,
               info: r.info, listed: r.listed, matched: orig, score: Math.round(sc), strength: sc >= STRONG ? "strong" : "possible" };
    });
  }

  /* case: {imo, name, formerNames:[...], parties:[{role, name}]}  */
  function screen(c, ships, parties) {
    const imo = imoDigits(c.imo), out = { imoHits: [], nameHits: [], partyHits: [], listNames: [] };
    const seen = new Set();
    for (const ri of (ships.byImo.get(imo) || [])) {
      const r = ships.recs[ri];
      seen.add(r.list + "|" + r.id);
      out.imoHits.push({ list: r.list, listName: LIST_NAMES[r.list] || r.list, id: r.id, type: r.type, program: r.program,
                         imos: r.imos, info: r.info, listed: r.listed, matched: r.names[0], score: 100, strength: "IMO match" });
      for (const n of r.names) if (r.type === "v" && !/^IMO \d{7}\b/.test(n) && !out.listNames.some(x => normName(x) === normName(n))) out.listNames.push(n);
    }
    const vnames = [c.name, ...(c.formerNames || []), ...out.listNames].filter(x => x && x.trim());
    const done = new Set();
    for (const vn of vnames) {
      const k = normName(vn);
      if (!k || done.has(k)) continue;
      done.add(k);
      for (const h of nameHits(ships, vn, ["v", "u", "e"], 90)) {
        if (seen.has(h.list + "|" + h.id)) continue;
        if (h.type === "e" && !h.imos.length) continue;
        seen.add(h.list + "|" + h.id);
        if (imo && h.imos.length && !h.imos.includes(imo)) h.strength = "name only (listed IMO differs)";
        out.nameHits.push(Object.assign(h, { subject: vn }));
      }
    }
    for (const p of (c.parties || [])) {
      if (!p.name || !p.name.trim()) continue;
      const kinds = p.role === "UBO" ? ["i", "u", "e"] : ["e", "i", "u"];
      for (const idx of [parties, ships]) {
        if (!idx) continue;
        for (const h of nameHits(idx, p.name, kinds)) out.partyHits.push(Object.assign(h, { subject: p.name, role: p.role }));
      }
    }
    return out;
  }

  /* dets: [{date:"YYYY-MM-DD" or "YYYY-MM", serious: true|false|null, source}] */
  function dayOf(s) {
    s = String(s || "");
    if (/^\d{4}-\d{2}-\d{2}/.test(s)) return new Date(s.slice(0, 10) + "T12:00:00Z");
    if (/^\d{4}-\d{2}$/.test(s)) return new Date(s + "-15T12:00:00Z");
    return null;
  }
  function pscAssess(dets, today) {
    today = today || new Date();
    const list = [];
    for (const d of dets) {
      const t = dayOf(d.date);
      if (!t) continue;
      if (list.some(x => Math.abs(x._t - t) <= 3 * 864e5)) continue;
      list.push(Object.assign({}, d, { _t: t }));
    }
    const within = m => list.filter(d => d._t <= today && d._t >= new Date(today - m * 30.44 * 864e5));
    const d36 = within(36), d12 = within(12), d6 = within(6);
    const serious = d36.filter(d => d.serious === true), unknown = d36.filter(d => d.serious == null);
    let level, tone, action;
    if (serious.length) { level = "RED - Critical"; tone = "red"; action = "Escalate immediately regardless of total count. Do not proceed without compliance clearance."; }
    else if (d36.length >= 3) { level = "RED - Unacceptable"; tone = "red"; action = "Escalate for compliance review. Senior approval needed; rejection likely."; }
    else if (d12.length >= 1) { level = "AMBER - High"; tone = "amber"; action = "Seek written commitment from owner on corrective actions before proceeding. Consider conditional acceptance."; }
    else if (d36.length >= 1) { level = "AMBER - Elevated"; tone = "amber"; action = "Proceed with caution. Request explanation from owner/manager. Flag for enhanced monitoring."; }
    else { level = "GREEN - Low Risk"; tone = "green"; action = "Proceed. Standard monitoring."; }
    const notes = [];
    if (d36.length === 3) notes.push("3 detentions sits on the line between AMBER (1-3) and RED (3+); this tool applies RED.");
    if (d6.length) notes.push(d6.length + " detention(s) in the last 6 months: needs a closer review before proceeding, whatever the total.");
    if (unknown.length) notes.push(unknown.length + " detention(s) not marked as ISM, SOLAS or MARPOL related or not: read the grounds (USCG report, Equasis) to decide.");
    return { n36: d36.length, n12: d12.length, n6: d6.length, serious: serious.length, unknown: unknown.length, level, tone, action, notes,
             detentions: list.sort((a, b) => b._t - a._t).map(d => { const x = Object.assign({}, d); delete x._t; return x; }) };
  }

  function ageAssess(year, shipType, today) {
    today = today || new Date();
    const y = parseInt(String(year || "").slice(0, 4), 10);
    if (!y || y < 1900) return { age: null, tone: "grey", level: "Not known", note: "Year built not known: enter it from Equasis or the ship's papers." };
    const age = today.getUTCFullYear() - y, tanker = /tanker/i.test(shipType || "");
    if (age > 30) return { age, tone: "red", level: "RED", note: age + " years old (built " + y + "): over 30, needs senior review before proceeding." };
    if (age > 25) return { age, tone: "amber", level: "AMBER", note: age + " years old (built " + y + "): over 25, additional assessment required" + (tanker ? " (tanker: pay particular attention)." : ".") };
    return { age, tone: "green", level: "GREEN", note: age + " years old (built " + y + ")." };
  }

  const NEWS_TOPICS = [
    ["C6", "DPRK / North Korea", /north korea|dprk|pyongyang|nampo/i],
    ["C7", "Russia / Iran", /russia|iran|irisl|shadow fleet|price cap/i],
    ["E1", "Sanctions, detention, arrest, dark fleet", /sanction|detain|detention|arrest|seiz|dark fleet|spoof|ship-to-ship|smuggl|blacklist/i]
  ];
  function newsTopics(title) { return NEWS_TOPICS.filter(t => t[2].test(title || "")).map(t => t[0]); }

  root.TZ = { imoValid, imoDigits, normName, similarity, buildIndex, nameHits, screen, pscAssess, ageAssess, newsTopics, NEWS_TOPICS, LIST_NAMES };
})(typeof window !== "undefined" ? window : globalThis);
