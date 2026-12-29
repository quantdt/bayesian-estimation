#!/usr/bin/env bash
# Builds the site into _site, from the stored files in data/. No step calls
# an API, and no step needs a key.
#
#   bash site/build.sh
#
# Set QUARTO to the Quarto program if it is not on the PATH.
set -euo pipefail
cd "$(dirname "$0")"

mkdir -p downloads
cp ../data/estimates.csv ../data/inputs.csv ../data/model.json ../data/check.json downloads/
cp ../data/nowcast/current.csv downloads/nowcast-current.csv
cp ../data/nowcast/backtest.csv.gz downloads/nowcast-backtest.csv.gz
cp ../data/nowcast/summary.json downloads/nowcast-summary.json

"${QUARTO:-quarto}" render

# Quarto writes into site/_site. The workflows publish _site at the root.
test -f _site/index.html
rm -rf ../_site
mv _site ../_site

# The text of the pages comes partly from the R code, so check the built
# pages for the STE writing rules. An error stops the build. County names
# such as "Loving County" give warnings only.
"${PYTHON:-python3}" ../.github/actions/ste-check/ste_check.py --config ../.ste.toml --format plain ../_site/*.html ../_site/state/*.html
echo "Built $(find ../_site -name '*.html' | wc -l) pages, $(du -sh ../_site | cut -f1)"

# QDT rule: a demo site has no links to its source code. The repository can
# become private, and the site must still look complete. No page links to
# github.com (also not to GitHub Actions run logs), and no page shows the
# words "Source code". tests/test_site.py has the same check.
"${PYTHON:-python3}" - <<'PY'
import pathlib, re, sys
bad = []
for page in pathlib.Path("../_site").rglob("*.html"):
    html = page.read_text(encoding="utf-8")
    # Quarto's own CSS has a comment with a GitHub address, which is not a link.
    body = re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", body)
    if re.search(r"""href=["'][^"']*github\.com""", body, re.I) or re.search(r"source code", text, re.I):
        bad.append(str(page))
if bad:
    print("::error::Pages with a source code or GitHub link: " + ", ".join(bad))
    sys.exit(1)
print("No source code links")
PY
