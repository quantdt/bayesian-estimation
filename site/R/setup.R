# Shared code for the pages of the site. Each page runs it first.
# The pages read only the stored files in data/. No page calls an API.

suppressPackageStartupMessages({
  library(htmltools)
  library(jsonlite)
  library(ggplot2)
  library(sf)
})

data_dir <- file.path("..", "data")
est <- read.csv(file.path(data_dir, "estimates.csv"),
                colClasses = c(fips = "character", state_fips = "character"))
inputs_meta <- fromJSON(file.path(data_dir, "inputs.json"))
model <- fromJSON(file.path(data_dir, "model.json"))
check <- fromJSON(file.path(data_dir, "check.json"))
period <- sprintf("%d\u2013%d", inputs_meta$period[1], inputs_meta$period[2])

# ---- Formats ---------------------------------------------------------------
dollars <- function(x) ifelse(is.na(x), "\u2014", paste0("$", formatC(round(x), format = "d", big.mark = ",")))
comma <- function(x) formatC(round(x), format = "d", big.mark = ",")
pct <- function(x, digits = 1) ifelse(is.na(x), "\u2014", paste0(formatC(x, format = "f", digits = digits), "%"))

# One key figure: a label, a value (optionally "from -> to") and a note.
stat <- function(label, value, note = NULL, from = NULL) {
  tags$li(
    class = "stat",
    tags$p(class = "stat-label", label),
    tags$p(class = "stat-value",
           if (!is.null(from)) tagList(tags$span(class = "from", from), " \u2192 "),
           value),
    if (!is.null(note)) tags$p(class = "stat-note", note)
  )
}

# ---- Charts ----------------------------------------------------------------
blue_ramp <- c("#e7f2f8", "#aacdec", "#73b3e7", "#2378c3", "#1a4480", "#162e51")
theme_qdt <- function(base = 13) {
  theme_minimal(base_size = base) +
    theme(
      plot.title.position = "plot",
      panel.grid.minor = element_blank(),
      legend.position = "top",
      legend.justification = "left",
      axis.title = element_text(colour = "#1b1b1b"),
      axis.text = element_text(colour = "#1b1b1b")
    )
}

map_layers <- function() {
  gpkg <- file.path(data_dir, "map", "counties.gpkg")
  list(counties = st_read(gpkg, layer = "counties", quiet = TRUE),
       states = st_read(gpkg, layer = "states", quiet = TRUE))
}

county_map <- function(values, breaks, labels, legend_title, na_label = "No estimate") {
  layers <- map_layers()
  shapes <- merge(layers$counties, data.frame(GEOID = est$fips, value = values),
                  by = "GEOID", all.x = TRUE)
  shapes$bin <- cut(shapes$value, breaks = breaks, labels = labels, right = FALSE, include.lowest = TRUE)
  ggplot() +
    geom_sf(data = shapes, aes(fill = bin), colour = NA) +
    geom_sf(data = layers$states, fill = NA, colour = "#ffffff", linewidth = 0.25) +
    scale_fill_manual(values = setNames(blue_ramp[seq_along(labels)], labels),
                      na.value = "#a9aeb1", name = legend_title, drop = FALSE,
                      labels = function(x) ifelse(is.na(x), na_label, x),
                      guide = guide_legend(nrow = 1, title.position = "top")) +
    coord_sf(datum = NA) +
    theme_void(base_size = 13) +
    theme(legend.position = "top", legend.justification = "left",
          legend.title = element_text(face = "bold"))
}

# ---- Tables ----------------------------------------------------------------
html_table <- function(df, caption, align_left = 1, row_attrs = NULL, id = NULL) {
  header <- tags$thead(tags$tr(lapply(names(df), function(n) tags$th(scope = "col", n))))
  rows <- lapply(seq_len(nrow(df)), function(i) {
    cells <- lapply(seq_along(df), function(j) {
      if (j == 1) tags$th(scope = "row", df[i, j]) else tags$td(df[i, j])
    })
    attrs <- if (is.null(row_attrs)) list() else row_attrs[[i]]
    do.call(tags$tr, c(attrs, cells))
  })
  div(class = "table-wrap",
      tags$table(class = "data", id = id, tags$caption(caption), header, tags$tbody(rows)))
}
