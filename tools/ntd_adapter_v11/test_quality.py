"""Regression cases for independent normative input, no network."""
import tempfile,unittest
from pathlib import Path
import adapter,semantic,audit,revisions,visual,background as bg,ocr_support
from unittest.mock import patch
class QualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.work=self.root/"data"
    def tearDown(self):self.tmp.cleanup()
    def test_definitions_and_intro_not_definition(self):
        p=self.root/"t.txt";p.write_text("ГОСТ 99991-2020\n3. ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ\n3.1. В настоящем стандарте применяют следующие термины с соответствующими определениями:\n3.1.1 труба: Изделие.\n3.1.2 гиб: Криволинейный участок.\n3.2. В настоящем стандарте применены следующие сокращения:\nОТК - отдел технического контроля.",encoding="utf-8")
        pkg=adapter.package(self.work,p);d=pkg["source_sha256"];semantic.analyze(self.work/"packages"/d,self.work)
        terms=adapter.read(self.work/"semantic/v11"/d/"definitions.json");self.assertEqual([t["term"] for t in terms],["труба","гиб"])
    def test_recurring_margins_and_body(self):
        pages=[{"page":i,"height":842,"width":595} for i in range(1,5)];raw=[]
        for i in range(1,5):
            for k,t,y in (("a","Страница "+str(i),12),("b","Название документа",12),("c","Основной текст",100),("d","Служебное примечание",815)):
                raw.append({"id":f"{i}{k}","page":i,"text":t,"bbox":[20,y,110,y+8]})
        _,roles,_=semantic.split_layout(raw,pages,[])
        self.assertEqual(sum(v=="page_furniture" for v in roles.values()),12)
        self.assertEqual(sum(v=="narrative" for v in roles.values()),4)
    def test_external_object_and_local_reference(self):
        n={"id":"n","kind":"clause","scope":"main","label":"1","text":"См. таблицах 21 и 22 ТУ 14-3P-55. См. РД 2730.940.102 (таблица 4). См. таблице 13.1.","source_line_ids":["x"],"pages":[1]}
        g={"id":"g","number":"13.1","scope":"main"};r=audit.resolve_links([n],[g])
        self.assertEqual([x["state"] for x in r],["external_object_candidate","external_object_candidate","linked_by_number"])
        self.assertEqual(r[0]["external_owner_candidate"],"ТУ 14-3P-55")
    def test_cross_page_caption_and_nonmerge(self):
        lines=[{"id":"l","page":1,"bbox":[30,750,300,770],"text":"Таблица 13.1"}]
        cap={"id":"c","label":"13.1","scope":"main","logical_line_ids":["l"],"object_kind":"table"}
        t=[{"page":2,"bbox":[30,50,300,250],"rows":[["a","b"]]},{"page":3,"bbox":[30,50,300,250],"rows":[["c","d"]]}]
        gs,parts=semantic.table_map(t,{1:[],2:[]},[cap],lines)
        self.assertEqual(gs[0]["number"],"13.1");self.assertEqual(len(gs),2)
    def test_split_edition_header(self):
        d={"source_sha256":"a"*64,"kind":"document","state":"indexed_unverified","designation_key":"СТО ТЕСТ 10.003-2007"}
        raw=[{"id":"x","page":1,"bbox":None,"text":"СТО ТЕСТ 10.003-2007 (с"},{"id":"y","page":1,"bbox":None,"text":"Изменениями N 1-5)"}]
        self.assertEqual(revisions.metadata(d,raw)["integrated_number_candidates"],[1,2,3,4,5])
    def test_ocr_data_discovery(self):
        p=self.root/"runtime/tessdata";p.mkdir(parents=True)
        for k in ("rus","eng"):(p/(k+".traineddata")).write_bytes(b"fixture")
        self.assertEqual(ocr_support.status(self.root,"rus+eng")["missing"],[])
    def test_ocr_localized_subprocess(self):
        import subprocess
        p=self.root/"tessdata";p.mkdir()
        (p/"eng.traineddata").touch()
        with patch.object(Path,"is_dir",lambda candidate:candidate==p), patch.object(ocr_support.shutil,"which",return_value=str(self.root/"tesseract")), patch.object(ocr_support.subprocess,"run",return_value=subprocess.CompletedProcess([],1,b"",b"\xcd\xad")) as run:
            # Localized failure output is never decoded as strict UTF-8.
            self.assertEqual(ocr_support.status(self.root,"rus+eng")["missing"],["rus"])
            run.assert_called_once()
    def test_old_layers_preserved_during_upgrade(self):
        p=self.root/"t.txt";p.write_text("ГОСТ 99991-2020\n1. Требование.\n2. Контроль.",encoding="utf-8")
        bg.prepare(self.work);d=adapter.package(self.work,p)["source_sha256"];old=self.work/"semantic/v03"/d/"manifest.json";old.parent.mkdir(parents=True);old.write_text("old",encoding="utf-8")
        self.assertTrue(bg.upgrade_one(self.work,send=lambda *_:None));self.assertEqual(old.read_text(),"old")
        self.assertTrue((self.work/"audit/v11"/d/"manifest.json").exists())
if __name__=="__main__":unittest.main()
