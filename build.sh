#!/usr/bin/env bash
# Build both versions of the paper, each with its bibliography (pdflatex -> bibtex -> pdflatex x3):
#   main.tex       -> main.pdf        every camera-ready change marked (added blue, deleted red and struck)
#   main-clean.tex -> main-clean.pdf  the same paper without the marks, the version to upload
# Usage: ./build.sh [main|main-clean]   (no argument builds both; works from any directory;
#        needs pdflatex, bibtex and pdfinfo)
set -euo pipefail
cd "$(dirname "$0")"

LIMIT=6                      # camera-ready: at most 6 pages INCLUDING references (checked on main-clean.pdf)
export max_print_line=10000  # keep TeX log lines unwrapped so the greps below work

fail() {  # $1 = step, $2 = log file, $3 = pattern of the lines worth showing
  echo "error: $1 failed (full log: $2)" >&2
  grep -E -i -A4 "$3" "$2" 2>/dev/null | head -25 >&2 || true
  exit 1
}
run_pdflatex() {  # $1 = job name
  pdflatex -interaction=nonstopmode -halt-on-error "$1.tex" >/dev/null 2>&1 \
    || fail pdflatex "$1.log" '^!'
}

build() {  # $1 = job name: main or main-clean
  local job=$1 pages
  local aux=("$job.aux" "$job.bbl" "$job.blg" "$job.log" "$job.out")
  rm -f "${aux[@]}"  # start clean: a stale .aux/.bbl can break the build
  run_pdflatex "$job"
  bibtex "$job" >/dev/null 2>&1 || fail bibtex "$job.blg" "error|---line|couldn't"
  run_pdflatex "$job"
  run_pdflatex "$job"
  run_pdflatex "$job"  # a fourth pass: when the page count drops, acmart prints a "Temporary page!" until rerun

  # Every \cite must match an entry in camera.bib (otherwise the PDF shows [?]).
  if grep -q -E '(Citation|Reference) .* undefined' "$job.log"; then
    echo "warning: $job: unresolved citations/references (shown as [?] or ?? in the PDF):" >&2
    grep -o -E "(Citation|Reference) \`[^']+' on page [0-9]+ undefined" "$job.log" | sort -u >&2
  fi

  pages=$(pdfinfo "$job.pdf" 2>/dev/null | awk '/^Pages:/ {print $2}' || true)
  rm -f "${aux[@]}"
  echo "built $job.pdf${pages:+ ($pages pages)}"
  if [ "$job" = main-clean ] && [ -n "$pages" ] && [ "$pages" -gt "$LIMIT" ]; then
    echo "warning: main-clean.pdf has $pages pages; the camera-ready allows $LIMIT, references included" >&2
  fi
}

targets=("$@")
[ ${#targets[@]} -gt 0 ] || targets=(main main-clean)
for job in "${targets[@]}"; do
  job=${job%.tex}
  [ -f "$job.tex" ] || { echo "error: no $job.tex (use main or main-clean)" >&2; exit 1; }
  build "$job"
done
