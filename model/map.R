# Downloads the county and state shapes for the maps, and writes
# data/map/counties.gpkg (layers "counties" and "states").
#
#   Rscript model/map.R [data] [year]
#
# The shapes are the Census Bureau cartographic boundary files at 1:20
# million, from TIGER/Line. They need no key. Alaska and Hawaii move to the
# lower left of the map (tigris::shift_geometry), in the Albers projection.

# Print an error as a GitHub annotation, which anyone can read without a
# sign-in, and stop with a failure.
options(error = function() {
  cat(sprintf("::error title=%s::%s\n", "model/map.R", gsub("[\r\n]+", " ", geterrmessage())))
  quit(save = "no", status = 1)
})

suppressPackageStartupMessages({
  library(sf)
  library(tigris)
})
options(tigris_use_cache = FALSE)

args <- commandArgs(trailingOnly = TRUE)
data_dir <- if (length(args) >= 1) args[[1]] else "data"
year <- if (length(args) >= 2) as.integer(args[[2]]) else 2024L

# 50 states and the District of Columbia.
keep <- sprintf("%02d", c(1:2, 4:6, 8:13, 15:42, 44:51, 53:56))
counties <- counties(cb = TRUE, resolution = "20m", year = year, progress_bar = FALSE)
counties <- shift_geometry(counties[counties$STATEFP %in% keep, c("GEOID", "NAME", "STATEFP")])
states <- states(cb = TRUE, resolution = "20m", year = year, progress_bar = FALSE)
states <- shift_geometry(states[states$STATEFP %in% keep, c("STATEFP", "STUSPS")])
stopifnot(nrow(states) == 51, nrow(counties) > 3100)

dir.create(file.path(data_dir, "map"), recursive = TRUE, showWarnings = FALSE)
out <- file.path(data_dir, "map", "counties.gpkg")
unlink(out)
st_write(counties, out, layer = "counties", quiet = TRUE)
st_write(states, out, layer = "states", quiet = TRUE, append = TRUE)
cat(sprintf("%d counties, %d states, %.1f MB\n", nrow(counties), nrow(states), file.size(out) / 1e6))
