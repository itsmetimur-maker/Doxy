"""Explicit, non-destructive environment provisioning for Doxy v1.1."""
from __future__ import annotations
import argparse, datetime as dt, json, os, struct, subprocess, sys, uuid
from pathlib import Path
TESTS=("test_adapter","test_background","test_semantic","test_audit","test_visual","test_knowledge","test_revisions","test_e2e","test_quality")
def require(value,message):
    if not value:raise ValueError(message)
def runtime_python(workspace):
    v=Path(workspace)/"runtime"/"venv"
    return v/("Scripts/python.exe" if os.name=="nt" else "bin/python")
def clean_env():
    env=os.environ.copy()
    for k in ("PYTHONHOME","PYTHONPATH","VIRTUAL_ENV","CONDA_PREFIX"):env.pop(k,None)
    if os.name=="nt":env["PATH"]=os.pathsep.join(x for x in env.get("PATH","").split(os.pathsep) if not any(w in x.casefold() for w in ("anaconda","miniconda","python39")))
    return env
def probe(executable,dependencies=True):
    script='import sys,struct,json; print(json.dumps({"version":list(sys.version_info[:3]),"bits":struct.calcsize("P")*8,"executable":sys.executable}))'
    if dependencies:
        script='import pymupdf, docx; assert pymupdf.VersionBind=="1.26.6" and docx.__version__.split(".")[0]=="1" and tuple(map(int,docx.__version__.split(".")[:2]))>=(1,2); '+script
    try:
        p=subprocess.run([str(executable),"-I","-c",script],capture_output=True,timeout=45,check=True,env=clean_env())
        d=json.loads(p.stdout.decode("utf-8").strip());require(d["version"][:2]>=[3,10] and d["bits"]==64,"Python >=3.10, 64-bit required");return d
    except Exception as e:raise RuntimeError(f"Runtime check failed: {executable}: {e}") from e
def environment(workspace):
    w=Path(workspace).resolve();temp=w/"temp";temp.mkdir(parents=True,exist_ok=True)
    env=clean_env()
    env.update(PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1",DOXY_NTD_WORKSPACE=str(w),TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),PIP_CACHE_DIR=str(w/"runtime/pip-cache"))
    return env
def run(args,env,cwd=None):
    subprocess.run([str(a) for a in args],env=env,cwd=cwd,check=True)
def prepare(workspace,base,requirements,*,rebuild=False):
    workspace=Path(workspace).resolve();exe=runtime_python(workspace);venv=exe.parent.parent
    if exe.is_file():
        try:
            d=probe(exe); print(f"PASS existing runtime: {d['version']}, {d['bits']} bit",flush=True);return exe
        except RuntimeError:
            require(rebuild,"Existing runtime is incompatible. Use -RebuildRuntime after stopping both services. Existing files not altered.")
    elif venv.exists():require(rebuild,"Incomplete virtual environment. Use -RebuildRuntime; no files removed.")
    require(not Path(base).resolve().is_relative_to(venv.resolve()),"Select an external base Python for environment rebuild")
    probe(base,False);env=environment(workspace);backup=None
    if venv.exists():
        backup=venv.with_name("venv_backup_"+uuid.uuid4().hex)
        venv.rename(backup);print("Runtime backup:",backup,flush=True)
    try:
        run([base,"-m","venv",venv],env)
        probe(exe,False)
        run([exe,"-m","pip","install","-r",requirements],env)
        probe(exe)
    except Exception:
        if venv.exists():venv.rename(venv.with_name("venv_failed_"+uuid.uuid4().hex))
        if backup is not None:backup.rename(venv)
        raise
    print("PASS runtime:",exe,flush=True);return exe
def test_adapter(exe,adapter,workspace):
    run([exe,"-m","unittest","-v",*TESTS],environment(workspace),adapter)
def main():
    p=argparse.ArgumentParser();p.add_argument("--workspace",type=Path,required=True);p.add_argument("--rebuild",action="store_true");a=p.parse_args()
    adapter=Path(__file__).resolve().parent
    exe=prepare(a.workspace,sys.executable,adapter/"requirements.txt",rebuild=a.rebuild)
    test_adapter(exe,adapter,a.workspace)
    print("SUCCESS: Doxy NTD Adapter v1.1 runtime and tests")
if __name__=="__main__":main()
