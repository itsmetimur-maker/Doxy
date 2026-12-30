"""Persist explicitly approved publisher endpoints. Catalog links remain observations only."""
from pathlib import Path
from urllib.parse import urlparse
import argparse, re
import adapter, knowledge

def extra_path(root):return Path(root)/"monitor/additional_sources.json"
def valid_entry(s):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",s.get("id","")):raise ValueError("Invalid source ID")
    u=urlparse(s.get("url",""));host=u.hostname or ""
    if u.scheme!="https" or u.username or u.password or u.port not in (None,443) or u.fragment or host!=s.get("host") or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}",host):raise ValueError("Use an explicitly approved HTTPS publisher URL")
    if s.get("format") not in ("pdf","html") or s.get("kind") not in ("document","amendment","catalog","catalog_page"):raise ValueError("Invalid source format/kind")
    if s["kind"] in ("document","amendment") and (s["format"]!="pdf" or not knowledge.designation(s.get("expected_designation"))):raise ValueError("Direct normative source requires PDF and expected designation")
    return s
def load(root):
    p=extra_path(root);extra=adapter.read(p) if p.exists() else {"sources":[]}
    rows=[valid_entry(x) for x in extra["sources"]]
    return rows
def merged(root):
    original=adapter.read(Path(__file__).with_name("sources.json"))["sources"]
    all_rows=original+load(root)
    if len({s["id"] for s in all_rows})!=len(all_rows):raise ValueError("Duplicate monitor source ID")
    p=Path(root)/"monitor/effective_sources.json"
    adapter.jsonwrite(p,{"schema":"doxy.ntd.monitor.sources.v1","sources":all_rows});return p
def add(root,id,url,kind,designation):
    u=urlparse(url);s=valid_entry({"id":id,"url":url,"host":u.hostname,"format":"pdf","kind":kind,"expected_designation":designation})
    rows=load(root)
    defaults=adapter.read(Path(__file__).with_name("sources.json"))["sources"]
    if any(x["id"]==id for x in defaults+rows):raise ValueError("ID already exists; choose a different ID")
    rows.append(s);adapter.jsonwrite(extra_path(root),{"schema":"doxy.ntd.monitor.additional.v1","sources":rows});return s
def main():
    p=argparse.ArgumentParser(description="Register explicitly approved publisher PDF URLs")
    p.add_argument("--workspace",type=Path,required=True);p.add_argument("--id",required=True);p.add_argument("--url",required=True);p.add_argument("--kind",choices=["document","amendment"],required=True);p.add_argument("--designation",required=True)
    a=p.parse_args();print(knowledge.dump(add(a.workspace,a.id,a.url,a.kind,a.designation)))
if __name__=="__main__":main()
