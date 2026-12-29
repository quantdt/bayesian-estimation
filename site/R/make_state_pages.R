# Writes one page for each state, site/state/<abbreviation>.qmd, before
# Quarto renders the site. Quarto runs this script from site/ (pre-render).
source(file.path("R", "states.R"))
est <- read.csv(file.path("..", "data", "estimates.csv"), colClasses = c(fips = "character"))
dir.create("state", showWarnings = FALSE)
unlink(list.files("state", pattern = "\\.qmd$", full.names = TRUE))
for (s in sort(unique(est$state))) {
  writeLines(c(
    "---",
    sprintf("pagetitle: \"Counties of %s\"", state_names[[s]]),
    "---",
    "",
    "```{r}",
    "source(\"../R/setup.R\")",
    sprintf("state_page(\"%s\")", s),
    "```"
  ), file.path("state", paste0(s, ".qmd")))
}
cat(sprintf("Wrote %d state pages\n", length(unique(est$state))))
