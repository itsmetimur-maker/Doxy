"""Read-only revision snapshot interface; data is candidate evidence, not an active edition."""
import argparse,json,os,sys
from pathlib import Path
import adapter,knowledge,revisions
def main():
    p=argparse.ArgumentParser(description="Doxy revision candidate registry")
    p.add_argument("--workspace",type=Path,default=Path(os.environ.get("DOXY_NTD_WORKSPACE",r"D:\Doxy_NTD")))
    commands=p.add_subparsers(dest="command",required=True);commands.add_parser("status")
    r=commands.add_parser("registry");r.add_argument("--designation")
    o=commands.add_parser("operation");o.add_argument("notice_sha256");o.add_argument("operation_id")
    commands.add_parser("observations")
    a=p.parse_args()
    try:
        path,m=revisions.snapshot(a.workspace,check_current=True)
        if a.command=="status":v=m
        elif a.command=="observations":v={"results":adapter.read(path/"monitor_history.json"),"normative_release":"blocked"}
        else:
            reg=adapter.read(path/"revision_registry.json")
            if a.command=="registry":
                v=reg if not a.designation else {"groups":[x for x in reg["groups"] if x["designation"]==knowledge.designation(a.designation)],"normative_release":"blocked"}
            else:
                found=[o for g in reg["groups"] for o in g["operations"] if o["notice_sha256"]==a.notice_sha256 and o["operation_id"]==a.operation_id]
                if len(found)!=1:raise ValueError("Operation not found or ambiguous")
                v=found[0]
        print(json.dumps(v,ensure_ascii=False,indent=2));return 0
    except Exception as e:
        print(json.dumps({"error":str(e),"normative_release":"blocked"},ensure_ascii=False));return 1
if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
