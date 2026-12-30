import tempfile,unittest,json
from pathlib import Path
import adapter,semantic,background as bg
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.work=self.root/"data"
    def tearDown(self):self.temp.cleanup()
    def make(self,text):
        p=self.root/"source.txt";p.write_text(text,encoding="utf-8")
        m=adapter.package(self.work,p);return self.work/"packages"/m["source_sha256"]
    def test_scoped_numbering_and_note(self):
        p=self.make("ГОСТ 99999-2020\nI. Общие положения\n1. Требование должно выполняться.\n2. Допускается метод.\nПриложение № 1\n1. Оборудование должно быть безопасным.\nПримечания: 1. Уточнение.\n2. Допускается исключение.\n")
        j=semantic.analyze(p,self.work);m=j["metrics"]
        self.assertEqual(m["numbered_clauses"],3);self.assertEqual(m["appendices"],1);self.assertEqual(m["notes"],2)
        self.assertEqual(j["state"],"semantic_candidates_unverified")
        self.assertEqual(j["checks"]["source_line_partition"],"PASS")
    def test_gaps_and_quarantine(self):
        p=self.make("ГОСТ 99998-2020\nI. Раздел\n1. Требование.\n3. Требование.")
        j=semantic.analyze(p,self.work);self.assertEqual(j["state"],"semantic_quarantine")
        self.assertIn("simple_clause_number_gaps",[x["code"] for x in j["issues"]])
    def test_dotted_and_explicit_article(self):
        p=self.make("СТО ТЕСТ 10.001-2020\n1. ОБЩИЕ ПОЛОЖЕНИЯ\n1.1 Значение должно быть положительным.\n1.1.1 Если условие выполнено.\nСтатья 2. Требования\nа) Допускается метод.\n")
        j=semantic.analyze(p,self.work);m=j["metrics"]
        self.assertEqual(m["numbered_clauses"],2);self.assertEqual(m["sections"],1);self.assertEqual(m["articles"],1);self.assertEqual(m["list_items"],1)
        n=adapter.read(self.work/"semantic/v11"/p.name/"structure.json")
        a=next(x for x in n if x["label"]=="1.1");b=next(x for x in n if x["label"]=="1.1.1");self.assertEqual(b["parent_id"],a["id"])
    def test_layout_partition(self):
        raw=[{"id":"a","text":"1. Оборудование","page":1,"bbox":[100,100,170,115]},{"id":"b","text":"должно работать","page":1,"bbox":[190,100,280,115]},{"id":"c","text":"1","page":1,"bbox":[300,20,310,30]},{"id":"d","text":"ячейка","page":1,"bbox":[100,200,170,215]}]
        rows,roles,tables=semantic.split_layout(raw,[{"page":1,"height":800,"width":600}],[{"page":1,"bbox":[90,195,400,240]}])
        self.assertEqual(rows[0]["text"],"1. Оборудование должно работать")
        self.assertEqual(rows[0]["source_line_ids"],["a","b"])
        self.assertEqual(roles["c"],"page_furniture");self.assertEqual(tables[1],["d"])
    def test_immutable_upgrade(self):
        bg.prepare(self.work);p=self.make("ГОСТ 99999-2020\n1.1 Требование.")
        before={str(x.relative_to(p)):adapter.sha(x.read_bytes()) for x in p.rglob("*") if x.is_file()}
        calls=[];self.assertTrue(bg.upgrade_one(self.work,lambda *a:calls.append(a)))
        self.assertFalse(bg.upgrade_one(self.work,lambda *a:calls.append(a)))
        self.assertEqual(len(calls),1)
        after={str(x.relative_to(p)):adapter.sha(x.read_bytes()) for x in p.rglob("*") if x.is_file()}
        self.assertEqual(before,after)
    def test_tampered_layer(self):
        p=self.make("ГОСТ 99999-2020\n1.1 Требование.")
        semantic.analyze(p,self.work);out=self.work/"semantic/v11"/p.name
        (out/"structure.json").write_text("[]")
        with self.assertRaises(ValueError):semantic.analyze(p,self.work)
if __name__=="__main__":unittest.main(verbosity=2)
