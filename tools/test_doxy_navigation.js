"use strict";
const fs=require("fs"),path=require("path"),assert=require("assert/strict"),nav=require("./doxy_navigation.js");
const root=path.resolve(process.argv[2]||".");
const read=p=>{const t=fs.readFileSync(path.join(root,p),"utf8").replace(/^\uFEFF/,"");return p.endsWith(".json")?JSON.parse(t):t};
const d=Object.fromEntries(Object.entries(nav.paths).map(([k,p])=>[k,read(p)])),m=nav.model(d);
assert.equal(m.statusById.size,137);assert.deepEqual(m.status.primary.edition_gap.missing_changes,[6]);assert.equal(m.status.release_gate.state,"blocked");assert.equal(m.pages.size,103);assert.equal(m.objects.size,181);assert.equal(m.externals.size,137);assert.equal(m.occ.size,358);assert.equal(m.edges.size,369);assert.equal(m.symbols.size,136);
const tables=new Map();let text=0,cells=0;
for(const o of m.occ.values()){
 const a=o.local_anchors;assert.ok(m.byExternal.get(o.external_document_id).includes(o));const l=m.locate(o);
 if(a.document){assert.ok(m.pages.get(o.pdf.page).some(x=>x.number===a.document.line_1based));text++}
 if(a.table_cell){const c=a.table_cell;if(!tables.has(c.file))tables.set(c.file,read(c.file));const v=tables.get(c.file).table.rows[c.row_index].cells[c.cell_index].text;assert.equal(nav.cp(v,c.char_start,c.char_end_exclusive),c.raw);cells++}
 assert.equal(l.focus,o.id)
}
assert.equal(text,286);assert.equal(cells,72);
for(const o of m.externals.values())assert.ok(m.find(o.id,"external").some(x=>x.id===o.id));
for(const o of m.objects.values())assert.ok(m.find(o.id,o.type).some(x=>x.id===o.id));
console.log("PASS: 103 pages, 181 objects, 137 external documents, 358 bidirectional locators, 369 edges, 136 symbol records.");
