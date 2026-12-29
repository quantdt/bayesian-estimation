# Fits the two small-area models to data/inputs.csv, and writes
# data/estimates.csv and data/model.json.
#
#   Rscript model/fit.R [data]
#
# 1. Fay-Herriot (FH): an area-level linear mixed model on the log scale,
#    fitted by REML with sae::mseFH. The MSE is the Prasad-Rao estimate.
#    The back-transformation has the crude bias correction,
#    exp(theta + MSE / 2) (Rao and Molina 2015, section 6.2.3).
# 2. Hierarchical Bayes (HB): the same area-level model, with a random
#    effect for each state as well as for each county, fitted with brms
#    (Stan). The county effects are integrated out: y_i ~ N(mu_i, psi_i +
#    tau^2), with mu_i = x_i'beta + v_state. For each posterior draw, theta_i
#    then comes from its exact conditional distribution,
#    N(g_i y_i + (1 - g_i) mu_i, g_i psi_i) with g_i = tau^2 / (tau^2 + psi_i).
#    This gives the same posterior as a model with an explicit effect for
#    each county, and Stan samples about 60 parameters instead of 3,200.
#    Each county's estimate is the posterior median of exp(theta), and the
#    90 percent interval is the 5th and 95th posterior percentiles.
#
# In both models, the sampling variance of each direct estimate is known.
# On the log scale it is (SE / estimate)^2, from the ACS margin of error.
# A county with no direct estimate gets the synthetic estimate of the model.

# Print an error as a GitHub annotation, which anyone can read without a
# sign-in, and stop with a failure.
options(error = function() {
  cat(sprintf("::error title=%s::%s\n", "model/fit.R", gsub("[\r\n]+", " ", geterrmessage())))
  quit(save = "no", status = 1)
})

suppressPackageStartupMessages({
  library(sae)
  library(brms)
  library(jsonlite)
})

args <- commandArgs(trailingOnly = TRUE)
data_dir <- if (length(args) >= 1) args[[1]] else "data"
quick <- identical(Sys.getenv("QDT_QUICK"), "1") # fewer draws, for tests only
set.seed(20261228)

inputs <- read.csv(file.path(data_dir, "inputs.csv"),
                   colClasses = c(fips = "character", state_fips = "character"))

covariates <- c("unemployment_rate", "log_avg_pay", "log_emp_per_capita",
                "log_population", "log_median_agi")
d <- within(inputs, {
  log_avg_pay <- log(avg_pay)
  log_emp_per_capita <- log(emp_per_capita)
  log_population <- log(population)
  log_median_agi <- log(median_agi)
})
# A county without covariates cannot have a model estimate (in 2020-2024,
# only Kalawao County, Hawaii, with about 80 residents).
no_covariates <- !complete.cases(d[, covariates])
excluded <- d[no_covariates, c("fips", "county", "state")]
d <- d[!no_covariates, ]
# Center and scale the covariates. The estimates do not change, and the
# Stan sampler is more efficient.
for (v in covariates) d[[paste0("z_", v)]] <- as.numeric(scale(d[[v]]))
zs <- paste0("z_", covariates)
in_sample <- !is.na(d$direct) & !is.na(d$direct_se) & d$direct_se > 0
d$y <- log(d$direct)
d$psi <- (d$direct_se / d$direct)^2 # sampling variance on the log scale
d$s <- sqrt(d$psi)
X <- cbind(1, as.matrix(d[, zs]))

# ---- 1. Fay-Herriot -------------------------------------------------------
fs <- d[in_sample, ]
fh <- sae::mseFH(reformulate(zs, response = "y"), vardir = psi, data = fs, method = "REML")
if (!isTRUE(fh$est$fit$convergence)) stop("The Fay-Herriot fit did not converge")
sigma2_u <- fh$est$fit$refvar
beta <- fh$est$fit$estcoef$beta
theta <- rep(NA_real_, nrow(d))
mse_log <- rep(NA_real_, nrow(d))
theta[in_sample] <- fh$est$eblup
mse_log[in_sample] <- fh$mse
# Synthetic estimate for a county with no direct estimate:
# x'beta, with MSE sigma2_u + x' Var(beta) x.
Xs <- X[in_sample, , drop = FALSE]
vbeta <- solve(crossprod(Xs, Xs / (sigma2_u + fs$psi)))
out_idx <- which(!in_sample)
theta[out_idx] <- X[out_idx, , drop = FALSE] %*% beta
mse_log[out_idx] <- sigma2_u + rowSums((X[out_idx, , drop = FALSE] %*% vbeta) * X[out_idx, , drop = FALSE])
d$fh <- exp(theta + mse_log / 2)
d$fh_cv <- sqrt(mse_log) # on the log scale, close to the relative error
d$fh_rmse <- d$fh * d$fh_cv
d$fh_gamma <- ifelse(in_sample, sigma2_u / (sigma2_u + d$psi), 0)

# The share of the variance of the county effects that the covariates explain.
null_fit <- sae::eblupFH(y ~ 1, vardir = psi, data = fs, method = "REML")
coef_tab <- fh$est$fit$estcoef
rownames(coef_tab) <- c("Intercept", covariates)
fh_summary <- list(
  sigma2_u = sigma2_u,
  sigma2_u_no_covariates = null_fit$fit$refvar,
  variance_explained = 1 - sigma2_u / null_fit$fit$refvar,
  coefficients = lapply(split(coef_tab, rownames(coef_tab)), as.list),
  method = "REML, log scale, Prasad-Rao MSE, crude bias-corrected back-transformation"
)

# ---- 2. Hierarchical Bayes -----------------------------------------------
# se(s, sigma = TRUE): the residual standard deviation "sigma" is tau, the
# standard deviation of the county effects.
hb_formula <- bf(as.formula(paste("y | se(s, sigma = TRUE) ~", paste(zs, collapse = " + "),
                                  "+ (1 | state)")))
priors <- c(
  prior(normal(0, 0.5), class = "b"),
  prior(student_t(3, 11, 2.5), class = "Intercept"),
  prior(exponential(5), class = "sd"),
  prior(exponential(5), class = "sigma")
)
hb_fit <- brm(
  hb_formula, data = d[in_sample, ], family = gaussian(), prior = priors,
  # The intercept and the state effects mix slowly, so the chains are long.
  # Each chain keeps every third draw: 4 x 1,000 = 4,000 draws.
  chains = 4, cores = 4, iter = if (quick) 600 else 4000,
  warmup = if (quick) 300 else 1000, thin = if (quick) 1 else 3,
  seed = 20261228, refresh = 0,
  control = list(adapt_delta = 0.9), backend = "rstan", silent = 2
)
# mu: the linear predictor with the state effect, for each draw and county.
newdata <- d
newdata$y[!in_sample] <- 0 # not used by the linear predictor
newdata$s[!in_sample] <- 1
mu <- posterior_linpred(hb_fit, newdata = newdata, re_formula = NULL)
tau <- as.numeric(as_draws_df(hb_fit, variable = "sigma")$sigma)
n_draws <- nrow(mu)
theta <- matrix(NA_real_, n_draws, nrow(d))
for (i in seq_len(nrow(d))) {
  if (in_sample[i]) {
    g <- tau^2 / (tau^2 + d$psi[i])
    theta[, i] <- rnorm(n_draws, g * d$y[i] + (1 - g) * mu[, i], sqrt(g * d$psi[i]))
  } else {
    theta[, i] <- rnorm(n_draws, mu[, i], tau) # a new county effect
  }
}
draws <- exp(theta)
q <- apply(draws, 2, quantile, probs = c(0.05, 0.5, 0.95))
d$hb <- q[2, ]
d$hb_lo90 <- q[1, ]
d$hb_hi90 <- q[3, ]
d$hb_sd <- apply(draws, 2, sd)
d$hb_cv <- d$hb_sd / d$hb

hb_sum <- posterior::summarise_draws(posterior::as_draws_df(hb_fit),
                                     "median", "rhat", "ess_bulk", "ess_tail")
np <- nuts_params(hb_fit)
hb_summary <- list(
  sd_state = hb_sum$median[hb_sum$variable == "sd_state__Intercept"],
  sd_county = hb_sum$median[hb_sum$variable == "sigma"],
  coefficients = setNames(as.list(hb_sum$median[hb_sum$variable %in% c("b_Intercept", paste0("b_", zs))]),
                          c("Intercept", covariates)),
  max_rhat = max(hb_sum$rhat, na.rm = TRUE),
  min_ess_bulk = min(hb_sum$ess_bulk, na.rm = TRUE),
  min_ess_tail = min(hb_sum$ess_tail, na.rm = TRUE),
  divergent = sum(np$Value[np$Parameter == "divergent__"]),
  draws = n_draws,
  priors = "b ~ normal(0, 0.5) on scaled covariates; Intercept ~ student_t(3, 11, 2.5); sd_state, tau ~ exponential(5)"
)

# ---- Results --------------------------------------------------------------
out <- d
out$synthetic <- !in_sample
cols <- c("fips", "state_fips", "state", "county", "population",
          "direct", "direct_moe", "direct_se", "direct_cv",
          "fh", "fh_rmse", "fh_cv", "fh_gamma",
          "hb", "hb_lo90", "hb_hi90", "hb_sd", "hb_cv", "synthetic",
          "unemployment_rate", "avg_pay", "emp_per_capita", "median_agi",
          "saipe_mean", "saipe_years", "saipe_last", "saipe_last_moe")
out <- out[order(out$fips), cols]
write.csv(out, file.path(data_dir, "estimates.csv"), row.names = FALSE, na = "")

meta <- fromJSON(file.path(data_dir, "inputs.json"))
model <- list(
  period = meta$period,
  counties_modeled = nrow(out),
  counties_synthetic = sum(out$synthetic),
  excluded = excluded,
  covariates = covariates,
  fh = fh_summary,
  hb = hb_summary,
  r_version = R.version.string,
  packages = list(sae = as.character(packageVersion("sae")),
                  brms = as.character(packageVersion("brms")),
                  rstan = as.character(packageVersion("rstan"))),
  fitted_utc = format(Sys.time(), "%Y-%m-%dT%H:%M:%SZ", tz = "UTC")
)
write_json(model, file.path(data_dir, "model.json"), auto_unbox = TRUE,
           pretty = TRUE, digits = NA, na = "null")
cat(sprintf("FH sigma2_u = %.5f; HB sd_county = %.4f, max Rhat = %.3f, divergent = %d\n",
            sigma2_u, hb_summary$sd_county, hb_summary$max_rhat, hb_summary$divergent))
