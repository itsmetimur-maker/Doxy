import tempfile,unittest,json
from pathlib import Path
import adapter,semantic,audit,background as bg,ai_review,report_ru
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"data";bg.prepare(self.work)
    def tearDown(self):self.temp.cleanup()
    def make(self,text):
        p=self.root/"source.txt";p.write_text(text,encoding="utf-8")
        m=adapter.package(self.work,p);return self.work/"packages"/m["source_sha256"]
    def test_ranges_lists_scope_and_private_glyph(self):
        nodes=[{"id":f"n{i}","kind":"clause","scope":"main","label":str(i),"text":t,"source_line_ids":[f"l{i}"],"pages":[1]} for i,t in enumerate(["См. пункты 2 – 4.","См. пункты 3 и 4.","См. пункты 1 \uf02d 3.","См. пункты 2 – 5."],1)]
        nodes.append({"id":"a", "kind":"clause","scope":"appendix:1","label":"2","text":"См. пункт 2 приложения № 1.","source_line_ids":["a"],"pages":[2]})
        l=audit.resolve_links(nodes,[])
        self.assertEqual(l[0]["requested_numbers"],["2","3","4"])
        self.assertEqual(l[0]["state"],"linked_by_number")
        self.assertEqual(l[1]["requested_numbers"],["3","4"])
        self.assertEqual(l[2]["state"],"glyph_review_required")
        self.assertEqual(l[3]["state"],"unresolved")
        self.assertEqual(l[4]["target_candidates"],{"2":["a"]})
    def test_table_continuation_rows_preserved(self):
        raw=[{"rows":[["A","B"],["1","2"],["0",None]]},{"rows":[["A","B"],["1","2"],["","—"]]}]
        p=[{"id":"f1","source_table_index":0,"page":1,"columns":2},{"id":"f2","source_table_index":1,"page":2,"columns":2}]
        groups=[{"id":"t","number":"1","scope":"main","fragment_ids":["f1","f2"]}]
        out,issues=audit.normalize_tables(raw,groups,p)
        self.assertEqual(len(out[0]["rows"]),6);self.assertEqual(out[0]["rows"][-1]["cells"],["","—"])
        self.assertEqual(out[0]["rows"][2]["cells"],["0",None])
        self.assertEqual(sum(r["role"]=="repeated_header_candidate" for r in out[0]["rows"]),2)
        self.assertFalse(issues)
        raw[1]["rows"][0][0]="Different"
        out,issues=audit.normalize_tables(raw,groups,p);self.assertEqual(issues[0]["code"],"continuation_header_mismatch")
        self.assertEqual(sum(not r["display_in_combined_candidate"] for r in out[0]["rows"]),0)
    def test_special_font_formula_is_not_reconstructed(self):
        raw=[{"id":"l1","page":1,"bbox":[100,100,110,115],"text":"\uf03d","spans":[{"text":"\uf03d","font":"Symbol"}]},{"id":"l2","page":1,"bbox":[120,95,170,113],"text":"R"}]
        f=audit.formula_regions(raw,[]);self.assertEqual(len(f),1)
        self.assertEqual(f[0]["state"],"special_font_equation_candidate")
        self.assertIsNone(f[0]["expression"]);self.assertFalse(f[0]["executable"])
    def test_graph_integrity_and_immutable_upgrade(self):
        p=self.make("ГОСТ 99999-2020\nI. Общие положения\n1. Требование должно выполняться. См. пункт 2.\n2. Разрешается метод.")
        before={str(x.relative_to(p)):adapter.sha(x.read_bytes()) for x in p.rglob("*") if x.is_file()}
        self.assertTrue(bg.upgrade_one(self.work,lambda *_:None));self.assertFalse(bg.upgrade_one(self.work,lambda *_:None))
        out=self.work/"audit/v11"/p.name;m=audit.verify(out)
        self.assertEqual(m["state"],"audit_structural_pass_unverified");self.assertEqual(m["normative_release"],"blocked")
        g=adapter.read(out/"graph.json");ids={n["id"] for n in g["nodes"]}
        self.assertTrue(all(e["source"] in ids and e["target"] in ids for e in g["edges"]))
        self.assertEqual(before,{str(x.relative_to(p)):adapter.sha(x.read_bytes()) for x in p.rglob("*") if x.is_file()})
        h=next((self.work/"reports").glob("audit_*.html")).read_text(encoding="utf-8")
        self.assertIn("Проверка нормативного пакета",h);self.assertIn("Структурные проверки пройдены",h);self.assertNotIn("audit_structural_pass_unverified",h)
        self.assertIn("Нормативный выпуск заблокирован",h)
        (out/"graph.json").write_text("{}")
        with self.assertRaises(ValueError):audit.analyze(p,self.work)
    def test_quarantine_does_not_promote(self):
        p=self.make("ГОСТ 99999-2020\n1. Требование.\n3. Требование.")
        m=audit.analyze(p,self.work);self.assertEqual(m["state"],"audit_quarantine")
    def test_review_opt_in_and_quote_validation(self):
        self.assertIsNone(ai_review.config(self.work))
        c={"source_excerpt":"Пункт 1. Требование."}
        with self.assertRaises(ValueError):ai_review.validate_response({"assessment":"supports_candidate","evidence_quote":"Несуществующая цитата","comment_ru":"Проверено"},c)
        a=ai_review.validate_response({"assessment":"needs_review","evidence_quote":"Требование.","comment_ru":"Требуется сверка."},c)
        self.assertEqual(a["assessment"],"needs_review")
        adapter.jsonwrite(self.work/"ai_settings.json",{"enabled":True,"model":"test:local","max_cases":2})
        self.assertEqual(ai_review.config(self.work)["model"],"test:local")
        p=self.make("ГОСТ 99999-2020\n1. Требование. См. пункт 9.\n2. Допускается метод.")
        audit.analyze(p,self.work)
        r=ai_review.run(self.work,p.name,ai_review.config(self.work),lambda _,case:{"assessment":"needs_review","evidence_quote":case["source_excerpt"][:10],"comment_ru":"Требуется сверка."})
        self.assertEqual(r["reviewed"],1);self.assertEqual(r["normative_release"],"blocked")
    def test_report_escapes_data(self):
        h=report_ru.render({"kind":"import","completed_at":"2026-01-01T01:00:00+00:00","summary":{"total":1,"processed":0,"quarantined":0,"errors":1},"results":[{"filename":"<script>x</script>","state":"error","detail":"<img src=x>"}]})
        self.assertNotIn("<script>",h);self.assertIn("&lt;script&gt;",h)
if __name__=="__main__":unittest.main(verbosity=2)
