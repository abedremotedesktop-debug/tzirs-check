// Checks the page's matching and TZIRS rules on the test data built by tests/test_build.py.
const fs = require("fs"), path = require("path"), assert = require("assert");
require(path.join(__dirname, "..", "site", "core.js"));
const TZ = globalThis.TZ;
const D = path.join(__dirname, "site_data");
const rd = f => JSON.parse(fs.readFileSync(path.join(D, f), "utf8"));
const imos = rd("imos.json"), ships = TZ.buildIndex(rd("ships.json").rows, "ships"), parties = TZ.buildIndex(rd("parties.json").rows, "parties");
const psc = rd("psc.json");

assert(TZ.imoValid("9074729") && !TZ.imoValid("9074728") && TZ.imoValid(imos.V1));

// OFAC ship by IMO, and the name the list gives is screened too
let r = TZ.screen({imo: imos.V1, parties: []}, ships, parties);
assert.deepStrictEqual(r.imoHits.map(h => h.list), ["OFAC_SDN"]);
assert(r.listNames.includes("SEA BREEZE ONE") && r.listNames.includes("OCEAN BREEZE"), r.listNames);

// UN entity record naming a ship IMO + EU ship table: both found by IMO
r = TZ.screen({imo: imos.V2, parties: []}, ships, parties);
assert.deepStrictEqual(r.imoHits.map(h => h.list).sort(), ["EU_VESSELS", "UN"]);

// UK and EU tables, plus a renamed ship found by name with a different IMO
r = TZ.screen({imo: imos.V3, parties: []}, ships, parties);
assert.deepStrictEqual(r.imoHits.map(h => h.list).sort(), ["EU_VESSELS", "UK"]);
r = TZ.screen({imo: "9074729", name: "Sea Breeze One", parties: []}, ships, parties);
assert(r.imoHits.length === 0 && r.nameHits.length === 1 && r.nameHits[0].strength.startsWith("name only"), r.nameHits);

// lists added in v4.1: found by IMO; a Japanese entry without a ship name gives no name to screen
for (const [k, list] of [["CA1", "CA"], ["AU1", "AU"], ["CH1", "CH"], ["NZ1", "NZ"], ["JP1", "JP"], ["UN1", "UN_1718"], ["GU1", "UA_GUR"]]) {
  r = TZ.screen({imo: imos[k], parties: []}, ships, parties);
  assert.deepStrictEqual(r.imoHits.map(h => h.list), [list], k);
  assert(TZ.LIST_NAMES[list], list);
}
r = TZ.screen({imo: imos.JP1, parties: []}, ships, parties);
assert(r.listNames.length === 0 && r.nameHits.length === 0, r);
r = TZ.screen({imo: imos.CHX, parties: []}, ships, parties);
assert(r.imoHits.length === 0);
r = TZ.screen({imo: "9074729", parties: [{role: "Technical manager", name: "Volga Tanker Management LLC"}]}, ships, parties);
assert(r.partyHits.some(h => h.list === "NZ"), r.partyHits);

// owners and people
r = TZ.screen({imo: "9074729", parties: [{role: "Registered owner", name: "Kapitan Shipping Limited"}, {role: "UBO", name: "Ivan Petrov"},
  {role: "Technical manager", name: "Golden Horizon Ship Management"}, {role: "Commercial operator", name: "Clean Harbour Trading"}]}, ships, parties);
const by = role => r.partyHits.filter(h => h.role === role);
assert(by("Registered owner").some(h => h.list === "UK" && h.strength === "strong"), r.partyHits);
assert(by("UBO").some(h => h.list === "EU") && by("UBO").some(h => h.list === "OFAC_SDN"), by("UBO"));
assert(by("Technical manager").some(h => h.list === "OFAC_SDN"), by("Technical manager"));
assert(by("Commercial operator").length === 0);

// PSC: two Black Sea detentions in 36 months (one in 12) -> AMBER High; ISM entry -> RED Critical
const today = new Date("2026-12-15T12:00:00Z");
const bs = psc.bsmou[imos.V4].map(d => ({date: d.d, serious: null}));
let p = TZ.pscAssess(bs, today);
assert(p.n36 === 2 && p.n12 === 1 && p.level === "AMBER - High" && p.unknown === 2, p);
p = TZ.pscAssess(bs.concat([{date: "2026-09-01", serious: true}, {date: bs[0].date, serious: false}]), today);
assert(p.level === "RED - Critical" && p.n36 === 3, p);
assert(TZ.pscAssess([], today).level === "GREEN - Low Risk");
assert(TZ.pscAssess([{date: "2022-01-01"}], today).n36 === 0);
assert(TZ.ageAssess(1994, "Oil tanker", today).tone === "red" && TZ.ageAssess(2000, "", today).tone === "amber" && TZ.ageAssess("", "", today).tone === "grey");
assert.deepStrictEqual(TZ.newsTopics("Tanker detained in Iran sanctions case"), ["C7", "E1"]);

// speed on a list the size of the real ones
const big = [];
for (let i = 0; i < 40000; i++) big.push(["OFAC_SDN", "X" + i, i % 3 ? "e" : "i", "P", ["Company " + i + " Maritime Trading " + (i * 7919 % 100000), "Alias " + i], "x"]);
let t0 = Date.now();
const bigIdx = TZ.buildIndex(big, "parties");
const tb = Date.now() - t0; t0 = Date.now();
TZ.nameHits(bigIdx, "Company 1234 Maritime Trading");
TZ.nameHits(bigIdx, "Golden Horizon Shipping");
const tq = Date.now() - t0;
console.log(`OK core (index 40000 records ${tb} ms, 2 name searches ${tq} ms)`);
