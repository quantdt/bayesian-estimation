# Compares the estimates with the direct estimates and with SAIPE, and
# writes data/check.json for the site and the tests.
#
#   Rscript model/check.R [data]
#
# Precision: the coefficient of variation (CV) of each estimate. For the
# direct estimate it comes from the ACS margin of error. For the
# Fay-Herriot estimate it is the root MSE on the log scale. For the
# hierarchical Bayes estimate it is the posterior standard deviation
# divided by the posterior median.
#
# Agreement with SAIPE: SAIPE gives one value for each year, in the dollars
# of that year. The ACS 5-year values are in the dollars of the last year.
# The check uses the geometric mean of the SAIPE values over the same five
# years, and it removes one national ratio for each estimator (the median
# of estimate / SAIPE over all counties). The result is the median of
# |log(estimate / SAIPE) - log(national ratio)|, in percent.

# Print an error as a GitHub annotation, which anyone can read without a
# sign-in, and stop with a failure.
options(error = function() {
  cat(sprintf("::error title=%s::%s\n", "model/check.R", gsub("[\r\n]+", " ", geterrmessage())))
  quit(save = "no", status = 1)
})

suppressPackageStartupMessages(library(jsonlite))

args <- commandArgs(trailingOnly = TRUE)
data_dir <- if (length(args) >= 1) args[[1]] else "data"
est <- read.csv(file.path(data_dir, "estimates.csv"),
                colClasses = c(fips = "character", state_fips = "character"))

size_groups <- c("Under 10,000", "10,000 to 49,999", "50,000 to 249,999", "250,000 or more")
est$size <- cut(est$population, c(0, 1e4, 5e4, 2.5e5, Inf), right = FALSE, labels = size_groups)

agreement <- function(x, ref) {
  ok <- is.finite(x) & is.finite(ref)
  r <- log(x[ok] / ref[ok])
  100 * abs(r - median(r))
}
saipe_ok <- is.finite(est$saipe_mean)
dev_direct <- rep(NA_real_, nrow(est))
dev_fh <- dev_hb <- dev_direct
ok <- saipe_ok & is.finite(est$direct)
dev_direct[ok] <- agreement(est$direct[ok], est$saipe_mean[ok])
dev_fh[ok] <- agreement(est$fh[ok], est$saipe_mean[ok])
dev_hb[ok] <- agreement(est$hb[ok], est$saipe_mean[ok])

summ <- function(rows) {
  list(
    counties = sum(rows),
    median_cv_direct = 100 * median(est$direct_cv[rows], na.rm = TRUE),
    median_cv_fh = 100 * median(est$fh_cv[rows], na.rm = TRUE),
    median_cv_hb = 100 * median(est$hb_cv[rows], na.rm = TRUE),
    cv_over_10_direct = sum(est$direct_cv[rows] > 0.10, na.rm = TRUE),
    cv_over_10_fh = sum(est$fh_cv[rows] > 0.10, na.rm = TRUE),
    cv_over_10_hb = sum(est$hb_cv[rows] > 0.10, na.rm = TRUE),
    saipe_gap_direct = median(dev_direct[rows], na.rm = TRUE),
    saipe_gap_fh = median(dev_fh[rows], na.rm = TRUE),
    saipe_gap_hb = median(dev_hb[rows], na.rm = TRUE),
    median_gamma = median(est$fh_gamma[rows & !est$synthetic], na.rm = TRUE)
  )
}
in_sample <- !est$synthetic
by_size <- lapply(size_groups, function(g) c(list(group = g), summ(in_sample & est$size == g)))
overall <- summ(in_sample)
overall$cv_lower_fh <- sum(est$fh_cv[in_sample] < est$direct_cv[in_sample], na.rm = TRUE)
overall$cv_lower_hb <- sum(est$hb_cv[in_sample] < est$direct_cv[in_sample], na.rm = TRUE)
overall$fh_hb_median_gap <- 100 * median(abs(log(est$hb / est$fh)), na.rm = TRUE)
overall$corr_log_direct_saipe <- cor(log(est$direct[ok]), log(est$saipe_mean[ok]))
overall$corr_log_hb_saipe <- cor(log(est$hb[ok]), log(est$saipe_mean[ok]))

check <- list(
  counties = nrow(est),
  synthetic = est$fips[est$synthetic],
  overall = overall,
  by_size = by_size,
  method = paste(
    "Median absolute difference from SAIPE (geometric mean of the same five years),",
    "on the log scale, in percent, after one national ratio for each estimator."
  )
)
write_json(check, file.path(data_dir, "check.json"), auto_unbox = TRUE,
           pretty = TRUE, digits = 6, na = "null")
cat(sprintf("Median CV: direct %.2f%%, FH %.2f%%, HB %.2f%%. Gap to SAIPE: direct %.2f%%, FH %.2f%%, HB %.2f%%\n",
            overall$median_cv_direct, overall$median_cv_fh, overall$median_cv_hb,
            overall$saipe_gap_direct, overall$saipe_gap_fh, overall$saipe_gap_hb))
