"""Read-only local interface intended for Doxy's future AI agent and CLI diagnostics."""
import argparse,json,os,sys
from pathlib import Path
import knowledge

def main():
    p=argparse.ArgumentParser(description="Doxy local candidate knowledge base")
    p.add_argument("--workspace",type=Path,default=Path(os.environ.get("DOXY_NTD_WORKSPACE",r"D:\Doxy_NTD")))
    commands=p.add_subparsers(dest="command",required=True)
    commands.add_parser("status")
    q=commands.add_parser("search");q.add_argument("query");q.add_argument("--document");q.add_argument("--kind");q.add_argument("--limit",type=int,default=30);q.add_argument("--include-quarantine",action="store_true");q.add_argument("--include-amendments",action="store_true")
    e=commands.add_parser("evidence");e.add_argument("entry_id");e.add_argument("--generation")
    r=commands.add_parser("references");r.add_argument("--source");r.add_argument("--state");r.add_argument("--limit",type=int,default=100);r.add_argument("--offset",type=int,default=0)
    g=commands.add_parser("graph");g.add_argument("node_id");g.add_argument("--limit",type=int,default=100)
    a=p.parse_args()
    try:
        if a.command=="status":v=knowledge.status(a.workspace)
        elif a.command=="search":v=knowledge.search(a.workspace,a.query,a.document,a.kind,a.limit,a.include_quarantine,a.include_amendments)
        elif a.command=="evidence":v=knowledge.evidence(a.workspace,a.entry_id,a.generation)
        elif a.command=="references":v=knowledge.references(a.workspace,a.source,a.state,a.limit,a.offset)
        else:v=knowledge.neighborhood(a.workspace,a.node_id,a.limit)
        print(json.dumps(v,ensure_ascii=False,indent=2));return 0
    except Exception as e:
        print(json.dumps({"error":str(e),"normative_release":"blocked"},ensure_ascii=False));return 1
if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
