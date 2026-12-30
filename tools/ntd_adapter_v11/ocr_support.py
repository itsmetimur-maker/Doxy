"""Locate installed local OCR data; no installation, network, or guessed recognition."""
import locale,os,re,shutil,subprocess
from pathlib import Path
def locate(root=None):
    roots=[]
    if root:roots.append(Path(root)/"runtime"/"tessdata")
    if os.environ.get("TESSDATA_PREFIX"):roots.append(Path(os.environ["TESSDATA_PREFIX"]))
    for var in ("ProgramFiles","ProgramFiles(x86)","LOCALAPPDATA"):
        if os.environ.get(var):roots.append(Path(os.environ[var])/"Tesseract-OCR"/"tessdata")
    roots += [Path("/usr/share/tesseract-ocr/5/tessdata"),Path("/usr/share/tessdata")]
    def complete(p):return p.is_dir() and all((p/(x+".traineddata")).is_file() for x in ("rus","eng"))
    for p in roots:
        if complete(p):return p
    # Avoid PyMuPDF's shell-based discovery, which decodes localized Windows
    # diagnostics as UTF-8. Only query an executable actually present on PATH.
    exe=shutil.which("tesseract")
    if exe:
        roots.append(Path(exe).parent/"tessdata")
        try:
            r=subprocess.run([exe,"--list-langs"],capture_output=True,timeout=10,check=False)
            if r.returncode==0:
                encodings=["utf-8",locale.getpreferredencoding(False)]
                if os.name=="nt":encodings += ["mbcs","oem"]
                for enc in dict.fromkeys(encodings):
                    try:out=r.stdout.decode(enc)
                    except (UnicodeError,LookupError):continue
                    m=re.search(r'List of available languages in "([^"]+)"',out)
                    if m:roots.append(Path(m.group(1)))
        except (OSError,subprocess.SubprocessError):pass
    existing=[p for p in roots if p.is_dir()]
    return next((p for p in existing if complete(p)),next(iter(existing),None))
def status(root,language):
    path=locate(root);missing=[x for x in language.split("+") if not path or not (path/(x+".traineddata")).is_file()]
    return {"path":str(path) if path else None,"missing":missing}
