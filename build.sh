#!/usr/bin/env bash
# Build main.pdf with its bibliography: pdflatex -> bibtex -> pdflatex x3.
# Camera-ready changes print in blue; \showchangesfalse in main.tex prints everything black.
# Usage: ./build.sh   (works from any directory; needs pdflatex, bibtex and pdfinfo)
set -euo pipefail
cd "$(dirname "$0")"

JOB=main
LIMIT=6                      # camera-ready: at most 6 pages INCLUDING references
AUX=("$JOB.aux" "$JOB.bbl" "$JOB.blg" "$JOB.log" "$JOB.out")
export max_print_line=10000  # keep TeX log lines unwrapped so the greps below work

fail() {  # $1 = step, $2 = log file, $3 = pattern of the lines worth showing
  echo "error: $1 failed (full log: $2)" >&2
  grep -E -i -A4 "$3" "$2" 2>/dev/null | head -25 >&2 || true
  exit 1
}
run_pdflatex() {
  pdflatex -interaction=nonstopmode -halt-on-error "$JOB.tex" >/dev/null 2>&1 \
    || fail pdflatex "$JOB.log" '^!'
}

rm -f "${AUX[@]}"  # start clean: a stale .aux/.bbl can break the build
run_pdflatex
bibtex "$JOB" >/dev/null 2>&1 || fail bibtex "$JOB.blg" "error|---line|couldn't"
run_pdflatex
run_pdflatex
run_pdflatex  # a fourth pass: when the page count drops, acmart prints a "Temporary page!" until rerun

# Every \cite must match an entry in camera.bib (otherwise the PDF shows [?]).
if grep -q -E '(Citation|Reference) .* undefined' "$JOB.log"; then
  echo "warning: unresolved citations/references (shown as [?] or ?? in the PDF):" >&2
  grep -o -E "(Citation|Reference) \`[^']+' on page [0-9]+ undefined" "$JOB.log" | sort -u >&2
fi

pages=$(pdfinfo "$JOB.pdf" 2>/dev/null | awk '/^Pages:/ {print $2}' || true)
rm -f "${AUX[@]}"
echo "built $JOB.pdf${pages:+ ($pages pages)}"
if [ -n "$pages" ] && [ "$pages" -gt "$LIMIT" ]; then
  echo "warning: main.pdf has $pages pages; the camera-ready allows $LIMIT, references included" >&2
fi
