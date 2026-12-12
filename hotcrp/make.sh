#!/usr/bin/env bash
# Rebuild the HotCRP camera-ready bundle in this folder from the paper in the repository:
#   misfit.pdf           the PDF to upload
#   misfit-source.zip    the minimal LaTeX source that rebuilds exactly misfit.pdf
#   main.bbl, main.aux   the files for HotCRP's "References" field
#   abstract.txt         the abstract as plain text, numbers filled in
#   references.txt       the references as plain text, one per line
# ccs.xml and keywords.txt are kept by hand; they must match the CCSXML block and \keywords in main.tex.
# Usage: hotcrp/make.sh   (from anywhere; needs pdflatex, bibtex, pdftotext, zip, python3)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
S="$TMP/misfit-source"
mkdir -p "$S/sections" "$S/tables" "$S/figures"

cd "$ROOT"
cp main.tex acmart.cls ACM-Reference-Format.bst macros.tex "$S/"
cp sections/*.tex "$S/sections/"
cp tables/practice.tex tables/practice-macros.tex "$S/tables/"
for f in $(grep -h -o 'figures/[A-Za-z0-9_-]*\.pdf' main.tex sections/*.tex | sort -u); do cp "$f" "$S/figures/"; done

# bibliography with only the cited entries
python3 - "$S" <<'EOF'
import glob, re, sys
S = sys.argv[1]
keys = set()
for f in glob.glob(S + "/sections/*.tex"):
    for m in re.findall(r"\\cite\{([^}]*)\}", open(f).read()):
        keys |= {k.strip() for k in m.split(",")}
ents = [e for e in re.split(r"\n(?=@)", open("camera.bib").read())
        if (m := re.match(r"@\w+\{([^,]+),", e)) and m.group(1) in keys]
assert len(ents) == len(keys), "a cited key is missing from camera.bib"
open(S + "/camera.bib", "w").write("\n\n".join(e.strip() for e in ents) + "\n")
EOF

cat > "$S/README.txt" <<'EOF'
Is Serverless a Misfit for Agentic AI? -- LaTeX source (WoAIS '26)

Build with pdfLaTeX (TeX Live 2023 or newer):
  pdflatex main && bibtex main && pdflatex main && pdflatex main
main.bbl is included, so "pdflatex main" twice also works without BibTeX.
The result is the 6-page PDF submitted with this source.
EOF

cd "$S"
export max_print_line=10000
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
bibtex main >/dev/null
for i in 1 2 3; do pdflatex -interaction=nonstopmode main.tex >/dev/null; done
grep -q Overfull main.log && { echo "error: overfull boxes" >&2; exit 1; }
grep -q -E '(Citation|Reference) .* undefined' main.log && { echo "error: undefined references" >&2; exit 1; }
pages=$(pdfinfo main.pdf | awk '/^Pages:/ {print $2}')
[ "$pages" -le 6 ] || { echo "error: $pages pages" >&2; exit 1; }

cp main.pdf "$HERE/misfit.pdf"
cp main.bbl main.aux "$HERE/"
rm -f main.aux main.blg main.log main.out main.pdf          # keep main.bbl in the zip
cd "$TMP"
rm -f "$HERE/misfit-source.zip"
zip -q -r -X "$HERE/misfit-source.zip" misfit-source

# abstract with the macros filled in
cd "$ROOT"
python3 - "$HERE/abstract.txt" <<'EOF'
import re, sys
mac = dict(re.findall(r"\\newcommand\{\\(\w+)\}\{([^}]*)\}", open("macros.tex").read() + open("tables/practice-macros.tex").read()))
t = open("sections/00-abstract.tex").read()
t = re.sub(r"\\(\w+)\{\}", lambda m: mac[m.group(1)], t)
t = re.sub(r"\\(\w+)(?![A-Za-z])", lambda m: mac.get(m.group(1), "\\" + m.group(1)), t)
t = " ".join(t.replace("\\,", " ").replace("\\%", "%").replace("--", "\u2013").split())
assert "\\" not in t, t
open(sys.argv[1], "w").write(t + "\n")
EOF

# references as plain text, read column by column from the last page
{ pdftotext -layout -f "$pages" -l "$pages" -x 0 -y 0 -W 306 -H 792 "$HERE/misfit.pdf" -
  pdftotext -layout -f "$pages" -l "$pages" -x 306 -y 0 -W 306 -H 792 "$HERE/misfit.pdf" -; } | python3 -c '
import re, sys
BIB = open("camera.bib").read().lower().replace("{", "").replace("}", "")
t = sys.stdin.read(); t = t[t.index("References"):]
lines = [l.strip() for l in t.splitlines()[1:] if l.strip() and not re.fullmatch(r"\d+", l.strip())
         and "WoAIS" not in l and "et al." != l.strip() and "Asoodeh et al." not in l]
refs, cur = [], ""
for l in lines:
    if re.match(r"^\[\d+\]", l):
        if cur: refs.append(cur)
        cur = l
    elif re.search(r"(https?://\S*|doi:\S*)$", cur) and not cur.endswith(" "):
        cur += l                                   # a URL or DOI broken across lines
    elif cur.endswith("-"):                        # a word split at a line end: keep the hyphen only if
        w = re.split(r"\s", cur)[-1] + re.split(r"\s", l)[0]   # the bibliography spells the word with it
        cur = (cur if w.lower().strip(".,:;?") in BIB else cur[:-1]) + l
    else:
        cur += " " + l
refs.append(cur)
print("\n".join(re.sub(r"\s+", " ", r) for r in refs))' > "$HERE/references.txt"

# the CCS concepts and keywords given to HotCRP must be the ones in the PDF
diff <(sed -n '/<ccs2012>/,/<\/ccs2012>/p' "$ROOT/main.tex") "$HERE/ccs.xml" >/dev/null \
  || echo "warning: hotcrp/ccs.xml differs from the CCSXML block in main.tex" >&2

echo "hotcrp/: misfit.pdf ($pages pages), misfit-source.zip, main.bbl, main.aux, abstract.txt, references.txt ($(wc -l < "$HERE/references.txt") references)"
