"use strict";
const fs=require("fs"),path=require("path"),assert=require("assert/strict"),nav=require("./doxy_navigation.js");
const root=path.resolve(process.argv[2]||".");
const read=p=>{const t=fs.readFileSync(path.join(root,p),"utf8").replace(/^\uFEFF/,"");return p.endsWith(".json")?JSON.parse(t):t};
const d=Object.fromEntries(Object.entries(nav.paths).map(([k,p])=>[k,read(p)])),m=nav.model(d);
assert.equal(m.statusById.size,140);assert.deepEqual(m.status.primary.edition_gap.missing_changes,[6]);assert.equal(m.status.release_gate.state,"blocked");assert.equal(m.pages.size,103);assert.equal(m.objects.size,181);assert.equal(m.externals.size,140);assert.equal(m.occ.size,363);assert.equal(m.edges.size,374);assert.equal(m.symbols.size,138);
const tables=new Map();let text=0,cells=0;
for(const o of m.occ.values()){
 const a=o.local_anchors;assert.ok(m.byExternal.get(o.external_document_id).includes(o));const l=m.locate(o);
 if(a.document){assert.ok(m.pages.get(o.pdf.page).some(x=>x.number===a.document.line_1based));text++}
 if(a.table_cell){const c=a.table_cell;if(!tables.has(c.file))tables.set(c.file,read(c.file));const v=tables.get(c.file).table.rows[c.row_index].cells[c.cell_index].text;assert.equal(nav.cp(v,c.char_start,c.char_end_exclusive),c.raw);cells++}
 if(a.amendment){assert.equal(l.type,"amendment");assert.equal(nav.cp(m.paragraphs.get(l.id).text,a.amendment.char_start,a.amendment.char_end_exclusive),a.amendment.raw)}
 assert.equal(l.focus,o.id)
}
assert.equal(text,286);assert.equal(cells,72);
for(const o of m.externals.values())assert.ok(m.find(o.id,"external").some(x=>x.id===o.id));
for(const o of m.objects.values())assert.ok(m.find(o.id,o.type).some(x=>x.id===o.id));
assert.deepEqual(m.status.primary.edition_gap.assembled_changes,[1,2,3,4,5,6]);
assert.equal(m.paragraphs.size,5);
assert.equal(m.additionsByLine.get(49).length,1);assert.equal(m.additionsByLine.get(1627).length,4);
assert.ok(m.find("компьютерной радиографии","amendment").length>=3);
assert.equal(m.find("SR_B","symbol")[0].id,"am6:sym:SR_B");
assert.equal(m.byExternal.get("ext:60eca62f8ad03db17433").length,3);
assert.equal(m.byExternal.get("am6:ext:gost-iso-17636-2-2017").length,2);
assert.equal(m.locate(m.occ.get("am6:ref:4")).id,"am6:p:3");
for(const alter of [x=>x.amendment.operations[0].anchor.after_base_line=1,x=>x.amendment.reference_occurrences[0].char_end_exclusive=1,x=>x.amendment.source.sha256="0",x=>x.amendment.symbols[0].char_start=0,x=>x.amendment.relationships[0].target_id="missing"]){const copy=structuredClone(d);alter(copy);assert.throws(()=>nav.model(copy));}
console.log("PASS: amendment search, exact anchors, merged graph, symbol links, five negative cases");
console.log("PASS: 103 pages, 181 objects, 140 external documents, 363 bidirectional locators, 374 edges, 138 symbol records.");

assert.equal(m.statusById.get("am6:ext:rtn-468-2018").stage9_6_assessment,"owner_confirmation");assert.equal(m.statusById.get("ext:812d5b7cf3b6485fad43").status_for_examined_edition,"withdrawn_in_rf");assert.equal(m.status.stage9_6.reviewed_historical,53);assert.equal(m.status.stage9_6.reviewed_amendment,2);console.log("PASS: Stage 9.6 status projection");

assert(m.statusById.get("am6:ext:rtn-468-2018").note.includes("2018-10-27"));assert(m.statusById.get("am6:ext:rtn-468-2018").note.includes("2018-09-27"));console.log("PASS: preserved both amendment citation dates");
