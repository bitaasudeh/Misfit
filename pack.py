#!/usr/bin/env python3
"""Write misfit-overleaf.zip, everything Overleaf needs to compile main.tex and main-clean.tex.
Upload it as a new Overleaf project and set the main document to either file. The zip is not tracked.
Usage: python3 pack.py
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ZIP = "misfit-overleaf.zip"

files = (["main.tex", "main-clean.tex", "macros.tex", "camera.bib", "references.bib", "survey.bib", "acmart.cls",
          "ACM-Reference-Format.bst"]
         + sorted(str(p.relative_to(ROOT)) for d in ("sections", "tables") for p in (ROOT / d).glob("*.tex"))
         + sorted(str(p.relative_to(ROOT)) for p in (ROOT / "figures").glob("*.pdf")))
with zipfile.ZipFile(ROOT / ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(ROOT / f, f)
print(f"{ZIP}: {len(files)} files")
