# Installs the R packages of the models and the site.
#
#   Rscript model/install.R
#
# On Linux (GitHub Actions), the Posit Public Package Manager gives binary
# packages, so the runner does not compile them. On Windows and macOS, CRAN
# gives binaries.

pkgs <- c(
  "sae", "brms", "rstan", "posterior", "jsonlite", # models
  "sf", "tigris",                                  # maps
  "ggplot2", "ragg", "scales", "htmltools",        # charts and pages
  "knitr", "rmarkdown"                             # Quarto's R engine
)

if (Sys.info()[["sysname"]] == "Linux") {
  codename <- system2("lsb_release", "-cs", stdout = TRUE)
  options(
    repos = c(CRAN = sprintf("https://packagemanager.posit.co/cran/__linux__/%s/latest", codename)),
    HTTPUserAgent = sprintf("R/%s R (%s)", getRversion(),
                            paste(getRversion(), R.version$platform, R.version$arch, R.version$os))
  )
} else {
  options(repos = c(CRAN = "https://cloud.r-project.org"))
}

missing <- setdiff(pkgs, rownames(installed.packages()))
if (length(missing)) install.packages(missing, Ncpus = 4)
for (p in pkgs) {
  if (!requireNamespace(p, quietly = TRUE)) {
    cat(sprintf("::error::The R package %s did not install\n", p))
    quit(status = 1)
  }
}
cat("R packages:", paste(sprintf("%s %s", pkgs, sapply(pkgs, function(p) as.character(packageVersion(p)))), collapse = ", "), "\n")
