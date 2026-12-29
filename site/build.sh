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
