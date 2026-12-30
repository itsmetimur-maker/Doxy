"""Acceptance on the real local archive; never enables fixture mode."""
import argparse,sys
from pathlib import Path
def main():
    p=argparse.ArgumentParser()
    for name in ("repo","ntd","work","adapter","bridge","core"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.core.resolve()))
    import core,check_core
    n=core.NTD(a.ntd,a.repo,adapterdir=a.adapter,bridgedir=a.bridge)
    core.check_paths(a.ntd,a.repo,a.work)
    r,path=check_core.acceptance(n,a.work);print("PASS real integrated archive and Core workflow:",path)
if __name__=="__main__":main()
