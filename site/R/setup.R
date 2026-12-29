# Shared code for the pages of the site. Each page runs it first.
# The pages read only the stored files in data/. No page calls an API.

suppressPackageStartupMessages({
  library(htmltools)
  library(jsonlite)
  library(ggplot2)
  library(sf)
})

# The pages are in site/ and in site/state/. Find data/ from either one.
data_dir <- if (dir.exists(file.path("..", "data"))) file.path("..", "data") else file.path("..", "..", "data")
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
# A table in a box that scrolls sideways on a small screen. The box is a
# labeled region that the keyboard can reach (WCAG 2.1.1).
# align: one code for each column. "l" = left, and the text wraps; "ln" =
# left, on one line; "r" = right, on one line (numbers). Without align, the
# first column is on the left and the other columns are numbers.
html_table <- function(df, caption, align = NULL, row_attrs = NULL, class = NULL) {
  if (is.null(align)) align <- c("l", rep("r", ncol(df) - 1))
  cls <- paste0("al-", align)
  header <- tags$thead(tags$tr(lapply(seq_along(df), function(j) tags$th(scope = "col", class = cls[j], names(df)[j]))))
  rows <- lapply(seq_len(nrow(df)), function(i) {
    cells <- lapply(seq_along(df), function(j) {
      if (j == 1) tags$th(scope = "row", class = cls[j], df[i, j]) else tags$td(class = cls[j], df[i, j])
    })
    attrs <- if (is.null(row_attrs)) list() else row_attrs[[i]]
    do.call(tags$tr, c(attrs, cells))
  })
  div(class = "table-wrap", tabindex = "0", role = "region", `aria-label` = caption,
      tags$table(class = paste(c("data", class), collapse = " "), tags$caption(caption), header, tags$tbody(rows)))
}

# ---- States ----------------------------------------------------------------
source(if (dir.exists("R")) file.path("R", "states.R") else file.path("..", "R", "states.R"))

# A menu that opens the page of the selected state. Without JavaScript, the
# list of states on the Counties page does the same work.
state_menu <- function(selected = NULL, prefix = "state/") {
  div(class = "toolbar state-menu", hidden = NA,
    div(tags$label(`for` = "statemenu", "State"),
        tags$select(id = "statemenu", `data-prefix` = prefix,
          if (is.null(selected)) tags$option(value = "", "Select a state"),
          lapply(names(state_names), function(s)
            tags$option(value = s, selected = if (identical(s, selected)) NA, state_names[[s]])))),
    tags$script(HTML("(function(){var m=document.getElementById('statemenu');if(!m)return;m.closest('.state-menu').hidden=false;m.addEventListener('change',function(){if(m.value)window.location.href=m.getAttribute('data-prefix')+m.value+'.html';});})();"))
  )
}

state_page <- function(abbr) {
  t <- est[est$state == abbr, ]
  t <- t[order(t$county), ]
  real <- !t$synthetic
  tagList(
    div(class = "hero",
      tags$p(class = "eyebrow", tags$a(href = "../counties.html", "Counties"), " / ", state_names[[abbr]]),
      tags$h1(state_names[[abbr]]),
      tags$p(class = "lead", sprintf("Median household income of each county, %s, in the dollars of %d.",
                                     period, inputs_meta$period[2]))),
    tags$ul(class = "stats", `aria-label` = "Key figures",
      stat("Counties", comma(nrow(t))),
      stat("Typical error (CV)", pct(100 * median(t$hb_cv[real], na.rm = TRUE)),
           from = pct(100 * median(t$direct_cv[real], na.rm = TRUE)),
           note = "Median CV of the counties of the state: ACS, then the Bayes model."),
      stat("Counties with a CV of more than 10%", comma(sum(t$hb_cv[real] > 0.10, na.rm = TRUE)),
           from = comma(sum(t$direct_cv[real] > 0.10, na.rm = TRUE)),
           note = "Number of counties: ACS, then the Bayes model.")
    ),
    div(class = "card-box",
      div(class = "toolbar-row", state_menu(abbr, prefix = ""),
          div(class = "toolbar county-tools", hidden = NA,
              div(tags$label(`for` = "countyfilter", "County name contains"),
                  tags$input(id = "countyfilter", type = "search", autocomplete = "off")),
              tags$p(id = "countycount", class = "fine-print", role = "status", `aria-live` = "polite"))),
      html_table(
        setNames(data.frame(
          t$county,
          comma(t$population),
          ifelse(is.na(t$direct), "No ACS estimate", paste0(dollars(t$direct), " \u00b1", dollars(t$direct_moe))),
          dollars(t$fh),
          dollars(t$hb),
          paste0(dollars(t$hb_lo90), "\u2013", dollars(t$hb_hi90)),
          pct(100 * t$direct_cv),
          pct(100 * t$hb_cv),
          dollars(t$saipe_mean)
        ), c("County", "Population", "ACS estimate (\u00b1 margin of error)", "Fay-Herriot",
             "Hierarchical Bayes", "Bayes 90% interval", "ACS CV", "Bayes CV", "SAIPE (mean of 5 years)")),
        caption = sprintf("Median household income by county, %s, %s", state_names[[abbr]], period),
        class = "county-table"
      ),
      tags$p(class = "fine-print",
        "CV is the coefficient of variation: the standard error divided by the estimate. ",
        "The 90% interval holds the 5th to the 95th percentile of the posterior distribution. ",
        "A county with no ACS estimate gets the synthetic estimate of the model, from its covariates only."),
      tags$script(HTML("(function(){var f=document.getElementById('countyfilter'),c=document.getElementById('countycount');var rows=[].slice.call(document.querySelectorAll('table.county-table tbody tr'));if(!f||!rows.length)return;f.closest('.county-tools').hidden=false;function u(){var q=f.value.trim().toLowerCase(),n=0;rows.forEach(function(r){var ok=!q||r.firstElementChild.textContent.toLowerCase().indexOf(q)!==-1;r.hidden=!ok;if(ok)n++;});c.textContent=n+(n===1?' county shown.':' counties shown.');}f.addEventListener('input',u);u();})();"))
    )
  )
}
