#!/usr/bin/env bash
# Installs what the site build needs on the GitHub Actions runner (Ubuntu):
# the system libraries of the R map packages, Quarto, and the R packages.
set -euo pipefail

QUARTO_VERSION="1.10.19"
QUARTO_SHA256="7f0c4769e7f0e55f50d922f44b18db5118fb388d2b8fd27291fe1f8beafb43eb"

sudo apt-get update -qq
sudo apt-get install -y -qq libgdal-dev libgeos-dev libproj-dev libudunits2-dev \
  libcurl4-openssl-dev libssl-dev libfontconfig1-dev libfreetype6-dev libpng-dev \
  libtiff5-dev libjpeg-dev libharfbuzz-dev libfribidi-dev

deb="quarto-${QUARTO_VERSION}-linux-amd64.deb"
curl -fsSL -o "/tmp/${deb}" \
  "https://github.com/quarto-dev/quarto-cli/releases/download/v${QUARTO_VERSION}/${deb}"
echo "${QUARTO_SHA256}  /tmp/${deb}" | sha256sum --check --strict
sudo dpkg -i "/tmp/${deb}"
quarto --version

Rscript model/install.R
