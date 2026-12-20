#!/usr/bin/env bash
# Compiles the TROPIC documents. Fails on LaTeX errors and on undefined references.
set -uo pipefail
cd "$(dirname "$0")/../reports"
[ -d "$APPDATA/TinyTeX/bin/windows" ] && export PATH="$(cygpath "$APPDATA")/TinyTeX/bin/windows:$PATH"
mkdir -p ../logs/final; bad=0
for d in TROPIC_Research_Paper TROPIC_Mathematical_Model TROPIC_Research_Defense; do
  [ -f $d.tex ] || continue
  l=../logs/final/$d
  for c in 1 b 2 3 4; do
    if [ $c = b ]; then grep -q '\\bibliography{' $d.tex && bibtex $d > $l.bib.log 2>&1; continue; fi
    pdflatex -interaction=nonstopmode -halt-on-error $d.tex > $l.tex.log 2>&1 || { grep -A6 '^!' $l.tex.log; bad=1; break; }
  done
  grep -E "Output written" $l.tex.log
  grep -E "undefined|multiply|Overfull .hbox \(([2-9]|[0-9]{2,})[0-9.]*pt" $l.tex.log && bad=1
  grep -i "warning" $l.bib.log 2>/dev/null
  rm -f $d.{aux,bbl,blg,log,out,toc}
done
exit $bad
