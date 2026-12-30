"""Portable extended acceptance: runs only in an isolated temporary workspace, no real network."""
from __future__ import annotations
import argparse, datetime as dt, json, tempfile, time
from pathlib import Path
import adapter, background as bg, diagnostics, knowledge, revisions

def run(root,count):
    import fitz
    from docx import Document
    checks=[];metrics={};started=time.monotonic()
    def check(name,condition,detail):
        checks.append({"name":name,"state":"PASS" if condition else "FAIL","detail":str(detail)})
        if not condition:raise AssertionError(name+": "+str(detail))
    with tempfile.TemporaryDirectory(prefix="acceptance-v10-",dir=root/"temp") as temp:
        t=Path(temp);inputs=t/"inputs";inputs.mkdir();work=t/"storage";bg.prepare(work)
        cfg=bg.settings(work);cfg["monitor_enabled"]=False;adapter.jsonwrite(work/"settings.json",cfg)
        paths=[]
        for i in range(count):
            n=40000+i;other=40000+(i+1)%count
            p=inputs/f"{n}.txt";p.write_text(f"ГОСТ {n}-2020 (без изменений)\n1. Толщина 10 мм должна быть проверена.\n2. См. ГОСТ {other}-2020.\n",encoding="utf-8");paths.append(p)
        notice=inputs/"amendment.txt";notice.write_text("Извещение об изменении № 1 ГОСТ 40000-2020\nСОДЕРЖАНИЕ ИЗМЕНЕНИЯ\n1. В пункте 1 слова «10 мм» заменить словами «12 мм».",encoding="utf-8");paths.append(notice)
        duplicate=inputs/"duplicate"/paths[0].name;duplicate.parent.mkdir();duplicate.write_bytes(paths[0].read_bytes());paths.append(duplicate)
        bad=inputs/"broken.pdf";bad.write_bytes(b"not a PDF");paths.append(bad)
        unknown=inputs/"unknown.txt";unknown.write_text("1. Неизвестный документ.\n2. Контроль.",encoding="utf-8");paths.append(unknown)
        p=inputs/"table.docx";doc=Document();doc.add_paragraph("ГОСТ 49999-2020");doc.add_paragraph("1. Контроль.");doc.add_paragraph("2. Требование.")
        table=doc.add_table(rows=2,cols=2);table.cell(0,0).text="Толщина";table.cell(0,1).text="10";table.cell(1,0).text="Давление";table.cell(1,1).text="0";doc.save(p);paths.append(p)
        pdf=inputs/"formula.pdf"
        with fitz.open() as f:
            page=f.new_page();page.insert_text((50,50),"Formula A = 12. Extra words for native PDF extraction.");f.save(pdf)
        paths.append(pdf)
        original={str(p):adapter.sha(p.read_bytes()) for p in paths}
        try:
            j=bg.enqueue(work,paths)
            (work/"jobs/pending"/j).rename(work/"jobs/running"/j);bg.recover(work,send=lambda *_:None)
            check("Восстановление очереди после прерывания",(work/"jobs/pending"/j).is_dir(),j)
            begin=time.monotonic();bg.process_one(work,lambda *_:None);metrics["batch_seconds"]=round(time.monotonic()-begin,3)
            r=adapter.read(work/"reports"/f"import_{j}.json");metrics["job_summary"]=r["summary"]
            check("Все входные файлы учтены",r["summary"]["total"]==len(paths),r["summary"])
            check("Повреждённый PDF изолирован",r["summary"]["errors"]==1,r["summary"])
            check("Карантин не повышен",r["summary"]["quarantined"]>=2,r["summary"])
            inv=knowledge.inventory(work);metrics["unique_sources"]=len(inv);metrics["inputs"]=len(paths)
            check("Дедупликация по SHA-256",len(inv)==count+4,f"{len(paths)} входов; {len(inv)} исходников")
            check("Исходные файлы сохранены",all(adapter.sha(Path(p).read_bytes())==d for p,d in original.items()),len(original))
            begin=time.monotonic();bg.knowledge_tick(work,lambda *_:None);bg.revision_tick(work,lambda *_:None);metrics["index_seconds"]=round(time.monotonic()-begin,3)
            _,km=knowledge.snapshot(work,check_current=True);rp,rm=revisions.snapshot(work,check_current=True)
            metrics["knowledge"]=km["metrics"];metrics["revisions"]=rm["metrics"]
            check("Междокументные связи",km["metrics"]["knowledge_exact_candidates"]>=count,count)
            v=knowledge.search(work,"толщина",document="ГОСТ 40000-2020",kind="requirement",limit=3)
            e=knowledge.evidence(work,v["results"][0]["id"],v["generation"])
            check("Поиск и проверка исходного доказательства",e["integrity"]=="source_and_layers_hash_verified" and "10 мм" in e["entry"]["text"],e["document"]["designation_candidate"])
            reg=adapter.read(rp/"revision_registry.json");g=next(x for x in reg["groups"] if x["designation"]=="ГОСТ 40000-2020")
            check("Изолированный проект поправки",len(g["drafts"])==1 and rm["normative_release"]=="blocked",rm["metrics"]["revision_drafts"])
            overlay=adapter.read(rp/g["drafts"][0]["overlay_path"])
            check("Проект не изменил источник",overlay["overlay"][0]["after"].find("12 мм")>=0 and "10 мм" in e["entry"]["text"],overlay["state"])
            v=knowledge.search(work,"давление",kind="table_row",include_quarantine=True)
            e=knowledge.evidence(work,v["results"][0]["id"],v["generation"])
            check("DOCX: исходное значение ячейки",e["entry"]["locator"]["cells"]==["Давление","0"],e["entry"]["locator"]["cells"])
            vm=adapter.read(work/"visual/v11"/adapter.sha(pdf.read_bytes())/"manifest.json")
            check("PDF: визуальное доказательство",vm["metrics"]["visual_evidence_prepared"]>0,vm["metrics"])
            before={str(p):adapter.sha(p.read_bytes()) for k in knowledge.LAYERS for p in (work/k).rglob("*") if p.is_file()}
            j2=bg.enqueue(work,[duplicate]);bg.process_one(work,lambda *_:None)
            check("Повторная загрузка не меняет неизменяемые слои",before=={str(p):adapter.sha(p.read_bytes()) for k in knowledge.LAYERS for p in (work/k).rglob("*") if p.is_file()},len(before))
            check("Неизменившийся инвентарь не пересоздаёт снимки",not bg.knowledge_tick(work,lambda *_:None) and not bg.revision_tick(work,lambda *_:None),km["generation"])
            cfg=bg.settings(work);cfg["monitor_enabled"]=True;adapter.jsonwrite(work/"settings.json",cfg)
            calls=[]
            def fake(*_):calls.append(1);return [{"id":"synthetic-publisher","result":"changed","checked_at":adapter.now()}]
            t0=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)
            bg.monitor_tick(work,t0,poller=fake,send=lambda *_:None)
            bg.monitor_tick(work,t0+dt.timedelta(days=6),poller=fake,send=lambda *_:None)
            bg.monitor_tick(work,t0+dt.timedelta(days=7),poller=fake,send=lambda *_:None)
            check("Недельное расписание (имитация издателя)",len(calls)==1,len(calls))
            bg.revision_tick(work,lambda *_:None);_,m=revisions.snapshot(work,check_current=True)
            check("Наблюдение монитора интегрировано",m["metrics"]["revision_monitor_observations"]==1,m["metrics"]["revision_monitor_observations"])
            d=diagnostics.inspect(work);metrics["diagnostics_state"]=d["state"]
            check("Итоговая целостность хранилища",d["state"] in ("PASS","PASS_WITH_REVIEW"),d["state"])
            check("Нормативный выпуск заблокирован",all(x["normative_release"]=="blocked" for x in (r,km,rm,d)),"blocked")
        except Exception as exc:
            if not checks or checks[-1]["state"]!="FAIL":checks.append({"name":"Сквозное испытание","state":"FAIL","detail":str(exc)})
    metrics["elapsed_seconds"]=round(time.monotonic()-started,3)
    return {"schema":"doxy.ntd.extended_acceptance.v1","created_at":adapter.now(),"adapter_version":"1.1","state":"FAIL" if any(x["state"]=="FAIL" for x in checks) else "PASS","checks":checks,"metrics":metrics,"synthetic_documents":count,"normative_release":"blocked","official_status":"not_verified","scope":"isolated_synthetic_batch_no_network"}
def main():
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);p.add_argument("--count",type=int,default=100);a=p.parse_args()
    if not 2<=a.count<=500:p.error("count must be 2–500")
    (a.workspace/"temp").mkdir(parents=True,exist_ok=True)
    v=run(a.workspace,a.count);h,j=diagnostics.save(a.workspace,v,"acceptance","Сквозные испытания Doxy v1.1")
    print(json.dumps({"state":v["state"],"checks":len(v["checks"]),"metrics":v["metrics"],"report_html":str(h),"report_json":str(j)},ensure_ascii=False,indent=2))
    return 0 if v["state"]=="PASS" else 1
if __name__=="__main__":raise SystemExit(main())
