"""Preview or stage only the approved code of this release. Never commit or push."""
import argparse,subprocess
from pathlib import Path
import install_completion as i
def main():
    p=argparse.ArgumentParser();p.add_argument("--release",type=Path,required=True);p.add_argument("--repo",type=Path,required=True);p.add_argument("--stage",action="store_true");a=p.parse_args()
    i.repo_check(a.repo);m=i.verify_release(a.release)
    i.require(i.git(a.repo,"branch","--show-current").strip()==b"main","Expected main branch")
    remote=i.git(a.repo,"remote","get-url","--push","origin").decode().strip().rstrip("/")
    i.require(remote in ("https://github.com/itsmetimur-maker/Doxy.git","https://github.com/itsmetimur-maker/Doxy"),"Unexpected origin")
    i.require(not i.git(a.repo,"diff","--cached","--name-only").strip(),"Index is not empty. Review existing staging first.")
    selected=[f["path"] for f in m["files"] if f.get("publish")]
    rows=i.plan(a.repo,m)
    i.require(all(r["state"]=="unchanged" for r in rows),"Install the verified package first")
    for path in selected:print("CODE:",path)
    print("Selected:",len(selected),"No PDFs, workspace data, example reports, settings or databases.")
    if a.stage:
        subprocess.run(["git","-C",str(a.repo),"add","--",*selected],check=True)
        changed=i.git(a.repo,"diff","--cached","--name-only","-z").decode().split("\0")
        i.require(set(filter(None,changed))<=set(selected),"Unexpected staged paths; stop and inspect index")
        subprocess.run(["git","-C",str(a.repo),"diff","--cached","--stat"],check=True)
        print("STAGED ONLY. Review git diff --cached before committing. Nothing was pushed.")
    else:print("PREVIEW ONLY. Use -Stage after inspection.")
if __name__=="__main__":main()
