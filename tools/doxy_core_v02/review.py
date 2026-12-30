"""Traceable structural document review; no normative compliance assessment."""
from __future__ import annotations
import base64,contextlib,copy,datetime as dt,hashlib,io,json,re,sqlite3,uuid,zipfile
from pathlib import Path
import core

PROFILE_VERSION="0.2.1"
LIMIT_FINDINGS=180
COMMON=[
 ("identity","Номер или идентификатор документа",r"\b(?:номер|регистрационн\w* номер)\b|№\s*\S+"),
 ("object","Идентификация изделия / объекта",r"\b(?:издели\w*|объект\w*|деталь\w*|заводской номер|серийный номер)\b"),
 ("responsible","Ответственное лицо / подпись",r"\b(?:подпис\w*|исполнитель|ответственн\w*|ф\.?и\.?о\.?)\b"),
]
PROFILES={
 "general":("Общий технический документ",[]),
 "certificate":("Паспорт / сертификат качества",[
  ("material","Материал / марка",r"\b(?:материал\w*|марка\s+стали|сплав\w*)\b"),
  ("batch","Партия, плавка или серийный номер",r"\b(?:парти\w*|плавк\w*|серийный номер)\b"),
  ("maker","Изготовитель",r"\b(?:изготовител\w*|производител\w*)\b"),
  ("results","Результаты испытаний или характеристики",r"\b(?:результат\w*|характеристик\w*|испытани\w*)\b")]),
 "inspection":("Акт / протокол контроля",[
  ("method","Метод и объём контроля",r"\b(?:метод\w*|объ[её]м\s+контроля)\b"),
  ("equipment","Средства контроля",r"\b(?:прибор\w*|оборудовани\w*|средств\w*\s+измерени\w*)\b"),
  ("result","Результат / заключение",r"\b(?:результат\w*|заключени\w*)\b")]),
 "ndt":("Протокол неразрушающего контроля",[
  ("method","Метод контроля",r"\b(?:УЗК|ВИК|РК|ПВК|МПК|ПТ|метод\w*)\b"),
  ("area","Участок / сварное соединение",r"\b(?:шов\w*|соединени\w*|участ\w*)\b"),
  ("equipment","Приборы и настройки",r"\b(?:прибор\w*|дефектоскоп\w*|настройк\w*|чувствительност\w*)\b"),
  ("indication","Результаты / индикации",r"\b(?:результат\w*|индикаци\w*|дефект\w*)\b")]),
 "dimensions":("Протокол измерений / геометрии",[
  ("measure","Измеряемый размер / параметр",r"\b(?:размер\w*|параметр\w*|диаметр\w*)\b"),
  ("nominal","Номинальное значение",r"\b(?:номинал\w*|проектн\w*)\b"),
  ("actual","Фактическое измерение",r"\b(?:фактическ\w*|измерен\w*)\b"),
  ("tolerance","Допуск / предельное отклонение",r"\b(?:допуск\w*|отклонени\w*)\b|±"),
  ("instrument","Средство измерения",r"\b(?:прибор\w*|штангенциркул\w*|микрометр\w*|средств\w*\s+измерени\w*)\b")])
}
STATES={"pending":"Ожидает рассмотрения","confirmed":"Наблюдение подтверждено","dismissed":"Замечание отклонено","resolved":"Замечание отработано"}
OUTCOMES={"keyword_found":"Маркер найден (не проверка содержания)","keyword_missing":"Маркер не найден (проверить вручную)","observation":"Кандидат в замечание","reference":"Распознанная нормативная ссылка","manual":"Наблюдение специалиста"}
REF_STATES={"loaded_candidate":"Есть загруженный кандидат","not_indexed":"Не индексирован","mentioned_only":"Только упомянут","not_found":"Не найден","unknown":"Не определён"}
PLACEHOLDER=re.compile(r"\[(?:заполнить|указать|дата|номер|подпись)[^\]\n]*\]|_{3,}|\b(?:TODO|TBD|XXX)\b",re.I)
DATE=re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)")
def profiles():
    return {"version":PROFILE_VERSION,"profiles":[{"id":k,"title":v[0],"checks":[x[1] for x in COMMON+v[1]]} for k,v in PROFILES.items()]}
def sha(data):return hashlib.sha256(data).hexdigest()
def chunks(text,filename,data):
    core.require(isinstance(text,str) and len(text)<=400000,"Текст слишком большой")
    items=[];warnings=[];length=0
    def add(t,coord):
        nonlocal length
        if not t.strip():return
        length+=len(t);core.require(length<=400000 and len(items)<12000,"Слишком большой объём извлечённого текста")
        items.append({"text":t,"coord":coord})
    if data is not None:
        core.require(not text.strip(),"Выберите файл или текст, не оба одновременно")
        name=core.trim(filename,240,"Имя файла");ext=Path(name).suffix.lower()
        core.require(ext in (".pdf",".docx",".txt",".md"),"Неподдерживаемый тип файла")
        core.require(isinstance(data,str) and len(data)<=15*1024*1024,"Файл слишком большой")
        try:raw=base64.b64decode(data,validate=True)
        except Exception:raise ValueError("Неверное кодирование файла")
        core.require(0<len(raw)<=core.LIMIT,"Файл пуст или больше 10 МиБ")
        if ext==".pdf":
            import fitz
            with fitz.open(stream=raw,filetype="pdf") as doc:
                core.require(not doc.needs_pass and len(doc)<=200,"PDF защищён или превышает 200 страниц")
                for i,p in enumerate(doc,1):
                    t=p.get_text()
                    if not t.strip():warnings.append(f"Стр. {i}: нет текстового слоя; требуется OCR/визуальная проверка.")
                    for j,line in enumerate(t.splitlines(),1):add(line,f"Стр. {i}, строка извлечения {j}")
            warnings.append("PDF: координаты относятся к порядку извлечения текста, не к визуальной разметке. Таблицы/графика не проверены.")
        elif ext==".docx":
            from docx import Document
            from docx.oxml.ns import qn
            from docx.text.paragraph import Paragraph
            from docx.table import Table
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                infos=z.infolist();core.require(len(infos)<=2000 and sum(x.file_size for x in infos)<=40*1024*1024,"DOCX слишком большой после распаковки")
            d=Document(io.BytesIO(raw));pi=ti=0
            for child in d.element.body:
                if child.tag==qn("w:p"):
                    pi+=1
                    for j,t in enumerate(Paragraph(child,d).text.splitlines(),1):add(t,f"Абзац {pi}, строка {j}")
                elif child.tag==qn("w:tbl"):
                    ti+=1;table=Table(child,d);seen=set()
                    for ri,row in enumerate(table.rows,1):
                        for ci,cell in enumerate(row.cells,1):
                            if cell._tc in seen:continue
                            seen.add(cell._tc)
                            for pn,p in enumerate(cell.paragraphs,1):
                                for j,t in enumerate(p.text.splitlines(),1):add(t,f"Таблица {ti}, строка {ri}, ячейка {ci}, абзац {pn}, строка {j}")
            warnings.append("DOCX: основной текст и верхнеуровневые таблицы; вложенные таблицы, колонтитулы, изображения, формулы не проверены.")
        else:
            try:decoded=raw.decode("utf-8-sig")
            except UnicodeDecodeError:decoded=raw.decode("cp1251",errors="replace");warnings.append("TXT прочитан как Windows-1251.")
            for i,line in enumerate(decoded.splitlines(),1):add(line,f"Строка {i}")
        digest=sha(raw);kind=ext[1:]
        name=name.replace("\\","/").rsplit("/",1)[-1]
    else:
        raw=text.encode("utf-8");digest=sha(raw);name="Вставленный текст";kind="text"
        for i,line in enumerate(text.splitlines(),1):add(line,f"Строка {i}")
    core.require(items,"Не удалось извлечь текст. Для сканов требуется OCR.")
    return items,{"name":name,"format":kind,"sha256":digest,"bytes":len(raw),"extracted_chars":length,"chunks":len(items)},warnings

def anchor(item,match):
    # one-based inclusive character coordinates measured in Unicode code points
    start,end=match.span()
    return {"coordinate":item["coord"],"start":start+1,"end":end,"quote":item["text"][max(0,start-60):min(len(item["text"]),end+60)][:400],"matched":match.group()[:180]}
def first(items,pattern):
    for item in items:
        m=pattern.search(item["text"])
        if m:return anchor(item,m)
    return None

def analyze(ntd,data):
    profile=data.get("profile","general");core.require(isinstance(profile,str) and profile in PROFILES,"Неизвестный тип документа")
    title=core.trim(data.get("title",""),180,"Название")
    custom=core.trim(data.get("custom",""),3000,"Контрольный лист")
    checks=[(a,b,re.compile(c,re.I)) for a,b,c in COMMON+PROFILES[profile][1]]
    lines=[x.strip() for x in custom.splitlines() if x.strip()];core.require(len(lines)<=15,"Не более 15 дополнительных проверок")
    for i,line in enumerate(lines,1):
        parts=line.split("|");core.require(len(parts)==2 and all(x.strip() for x in parts),"Доп. проверка: название | буквальная фраза")
        label,word=(x.strip() for x in parts);core.require(len(label)<=120 and len(word)<=120,"Длинная дополнительная проверка")
        checks.append((f"custom_{i}",label,re.compile(re.escape(word),re.I)))
    items,source,warnings=chunks(data.get("text",""),data.get("filename"),data.get("data"))
    findings=[];truncated=False
    def add(rule,title,outcome,detail,loc=None,ref=None):
        nonlocal truncated
        if len(findings)>=LIMIT_FINDINGS:truncated=True;return
        findings.append({"id":f"F{len(findings)+1:03d}","rule":rule,"title":title,"outcome":outcome,"detail":detail,"anchor":loc,"reference":ref,"status":"pending","note":"","links":[]})
    for key,label,pat in checks:
        found=first(items,pat)
        add(key,label,"keyword_found" if found else "keyword_missing","Проверить смысл и полноту реквизита." if found else "Маркер не найден в извлечённом тексте; проверить исходник.",found)
    valid_dates=0;valid_anchor=None
    for item in items:
        for m in DATE.finditer(item["text"]):
            try:
                dt.date(int(m[3]),int(m[2]),int(m[1]));valid_dates+=1
                if valid_anchor is None:valid_anchor=anchor(item,m)
            except ValueError:add("invalid_date","Некорректная календарная дата","observation","Дата не существует в календаре.",anchor(item,m))
        for m in PLACEHOLDER.finditer(item["text"]):add("placeholder","Возможное незаполненное поле","observation","Проверьте необходимость заполнения.",anchor(item,m))
    add("date","Явная календарная дата","keyword_found" if valid_dates else "keyword_missing","Распознано корректных дат: "+str(valid_dates)+". Формат ДД.ММ.ГГГГ, ДД/ММ/ГГГГ или ДД-ММ-ГГГГ.",valid_anchor)
    # Adapter pattern is the same one used by the NTD index. Match each extracted line, not across lines.
    matches=[]
    for item in items:
        for m in ntd.designation_pattern.finditer(item["text"]):
            if len(matches)<100:matches.append((item,m,ntd.canonical_designation(m.group())))
            else:truncated=True
    if matches:
        # Only pass designation strings to the index registry, not full document.
        registry={r["designation"]:r for r in ntd.citations("\n".join(dict.fromkeys(m.group() for _,m,_ in matches)))}
        for item,m,key in matches:
            ref=registry.get(key,{"designation":key,"state":"unknown","official_status":"not_verified"})
            add("normative_reference","Нормативная ссылка","reference",REF_STATES.get(ref["state"],ref["state"])+". Проверить редакцию, пункт и применимость.",anchor(item,m),ref)
    else:add("normative_reference","Распознаваемые ссылки на НТД","keyword_missing","Шаблон не нашёл явных обозначений НТД; полнота не гарантируется.")
    if truncated:warnings.append("Достигнут предел 180 строк проверки или 100 ссылок; отчёт неполный.")
    warnings.extend(["Контрольный лист — организационный шаблон, не требования конкретного НТД. Маркеры не доказывают содержание или соответствие.",core.WARNING])
    return {"schema":"doxy.review.v1","id":uuid.uuid4().hex,"title":title or source["name"],"created":core.now(),"updated":core.now(),"revision":1,"profile":profile,"profile_title":PROFILES[profile][0],"profile_version":PROFILE_VERSION,"custom":custom,"source":source,"findings":findings,"warnings":warnings,"events":[],"state":"review_required","normative_release":"blocked","original_retained":False}
class ReviewStore:
    def __init__(self,root):
        self.db=Path(root)/"reviews.sqlite3"
        with contextlib.closing(self.connect()) as c:
            c.execute("CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY,title TEXT NOT NULL,updated TEXT NOT NULL,revision INTEGER NOT NULL,payload TEXT NOT NULL)")
            c.commit()
    def connect(self):return sqlite3.connect(self.db,timeout=10)
    def create(self,case):
        with contextlib.closing(self.connect()) as c,c:
            c.execute("INSERT INTO reviews VALUES(?,?,?,?,?)",(case["id"],case["title"],case["updated"],case["revision"],core.jdump(case)))
        return case
    def list(self):
        with contextlib.closing(self.connect()) as c:
            rows=c.execute("SELECT id,title,updated,revision FROM reviews ORDER BY updated DESC").fetchall()
        return [dict(zip(("id","title","updated","revision"),r)) for r in rows]
    def get(self,id):
        core.require(isinstance(id,str) and re.fullmatch(r"[a-f0-9]{32}",id),"Неверный ID дела")
        with contextlib.closing(self.connect()) as c:
            r=c.execute("SELECT payload FROM reviews WHERE id=?",(id,)).fetchone()
        core.require(r is not None,"Дело не найдено");return json.loads(r[0])
    def mutate(self,id,revision,change):
        result=self.get(id);core.require(type(revision)==int and result["revision"]==revision,"Дело изменилось; откройте его заново")
        core.require(len(result["events"])<500,"Достигнут лимит истории (500 изменений); создайте новое дело")
        event=change(result);result["revision"]+=1;result["updated"]=core.now()
        result["events"].append({"revision":result["revision"],"time":result["updated"],**event})
        with contextlib.closing(self.connect()) as c,c:
            cur=c.execute("UPDATE reviews SET updated=?,revision=?,payload=? WHERE id=? AND revision=?",(result["updated"],result["revision"],core.jdump(result),id,revision))
            core.require(cur.rowcount==1,"Дело изменилось; откройте его заново")
        return result
    @staticmethod
    def finding(case,fid):
        row=next((x for x in case["findings"] if x["id"]==fid),None);core.require(row is not None,"Замечание не найдено");return row
    def update(self,data):
        state=data.get("status");core.require(state in STATES,"Некорректный статус")
        note=core.trim(data.get("note",""),2000,"Комментарий");core.require(state=="pending" or note,"Укажите обоснование решения")
        def change(case):
            f=self.finding(case,data.get("finding_id"));old={"status":f["status"],"note":f["note"]};f.update(status=state,note=note)
            return {"action":"review","finding_id":f["id"],"before":old,"after":{"status":state,"note":note}}
        return self.mutate(data.get("id"),data.get("revision"),change)
    def manual(self,data):
        title=core.trim(data.get("title",""),180,"Замечание");detail=core.trim(data.get("detail",""),2000,"Описание");coord=core.trim(data.get("coordinate",""),180,"Место")
        core.require(title and detail and coord,"Заполните замечание, описание и место")
        def change(case):
            core.require(len(case["findings"])<LIMIT_FINDINGS+30,"Лимит замечаний")
            f={"id":f"F{len(case['findings'])+1:03d}","rule":"manual","title":title,"detail":detail,"outcome":"manual","anchor":{"coordinate":coord,"quote":"","matched":"","start":None,"end":None,"manual":True},"reference":None,"status":"pending","note":"","links":[]}
            case["findings"].append(f);return {"action":"manual","finding_id":f["id"]}
        return self.mutate(data.get("id"),data.get("revision"),change)
    def link(self,ntd,data):
        layer=data.get("layer");entry=data.get("entry_id");gen=data.get("generation")
        core.require(layer in ("curated","automatic") and isinstance(entry,str) and isinstance(gen,str),"Неверный источник")
        ev=ntd.evidence(layer,entry,gen)
        core.require(re.fullmatch(r"[a-f0-9]{64}",ev["source_sha256"]) is not None,"Нет контрольной суммы")
        core.require(ev.get("normative_release")=="blocked","Неизвестный нормативный статус")
        link={"layer":layer,"entry_id":entry,"generation":gen,"designation":ev["designation"],"kind":ev["kind"],"edition":ev["edition"],"locator":ev["locator"],"source_sha256":ev["source_sha256"],"excerpt":ev["text"][:1500],"linked_at":core.now(),"state":"candidate_only"}
        def change(case):
            f=self.finding(case,data.get("finding_id"));core.require(len(f["links"])<5,"Не более 5 источников на наблюдение")
            core.require(not any((x["layer"],x["entry_id"],x["generation"])==(layer,entry,gen) for x in f["links"]),"Источник уже связан")
            f["links"].append(link);return {"action":"link","finding_id":f["id"],"source":link}
        return self.mutate(data.get("id"),data.get("revision"),change)

def report_lines(case):
    src=case["source"]
    yield "Отчёт о проверке документа — ПРОЕКТ"
    yield f"{case['title']} | Дело {case['id']} | Редакция {case['revision']}"
    yield f"Создано: {case['created']} | Изменено: {case['updated']}"
    yield f"Исходник: {src['name']} | SHA-256: {src['sha256']}"
    yield f"Извлечено: {src['extracted_chars']} символов; участков: {src['chunks']}"
    yield f"Контрольный лист: {case['profile_title']} ({case['profile_version']})"
    if case["custom"]:yield "Дополнительные пользовательские пункты:\n"+case["custom"]
    yield "Нормативный допуск: заблокирован. Результат не является заключением о соответствии."
    yield "Ограничения:"
    yield from case["warnings"]
    for f in case["findings"]:
        yield f"{f['id']} — {f['title']} | {OUTCOMES[f['outcome']]} | {STATES[f['status']]}"
        yield f["detail"]
        a=f["anchor"]
        if a:
            yield a["coordinate"]+(f", символы {a['start']}–{a['end']}" if a["start"] else " (указано специалистом)")
            if a["quote"]:yield "Выдержка: "+a["quote"]
        if f["note"]:yield "Решение специалиста: "+f["note"]
        for x in f["links"]:
            yield f"Связанный кандидат НТД: {x['designation']} | {x['edition']} | {x['layer']} | {x['locator']}"
            yield f"ID: {x['entry_id']} | Снимок: {x['generation']} | SHA-256: {x['source_sha256']}"
            yield x["excerpt"]
    yield "История изменений:"
    for e in case["events"]:
        yield f"Ред. {e['revision']} | {e['time']} | "+{"review":"Решение специалиста","link":"Привязка источника НТД","manual":"Добавление ручного наблюдения"}.get(e["action"],e["action"])+f" | {e['finding_id']}"
        if e["action"]=="review":
            yield "Было: "+STATES[e["before"]["status"]]+" — "+e["before"]["note"]
            yield "Стало: "+STATES[e["after"]["status"]]+" — "+e["after"]["note"]
        if e["action"]=="link":yield "Источник: "+e["source"]["designation"]+" | "+str(e["source"]["locator"])
def export(case,format):
    core.require(format in ("json","md","docx"),"Неизвестный формат")
    if format=="json":raw=(json.dumps(case,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    elif format=="md":raw=("\n\n".join(report_lines(case))+"\n").encode("utf-8")
    else:
        from docx import Document
        d=Document();lines=iter(report_lines(case));d.add_heading(next(lines),0)
        for t in lines:
            # XML 1.0 does not permit control chars.
            d.add_paragraph(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","�",t))
        b=io.BytesIO();d.save(b);raw=b.getvalue()
    return {"filename":f"Doxy_review_{case['id']}_r{case['revision']}.{format}","base64":base64.b64encode(raw).decode("ascii"),"sha256":sha(raw)}
