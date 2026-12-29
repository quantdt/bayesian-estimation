# County Income Estimates

Bayesian small-area estimates of the median household income of each U.S. county. Also, a real-time nowcast of the unemployment rate of each county in Virginia, Maryland and the District of Columbia.

**Live demo:** [quantdt.github.io/bayesian-estimation](https://quantdt.github.io/bayesian-estimation/)

Built by Quantitative Data Technologies (QDT) with public Census Bureau, BLS and IRS data. Not affiliated with or endorsed by the U.S. Census Bureau, the U.S. Bureau of Labor Statistics or the Internal Revenue Service.

## What it shows

The ACS 5-year release gives the median household income of each county, with a margin of error. In a small county, the ACS sample is small, so the margin of error is large. This showcase uses two small-area models to make the estimates more precise:

- **Fay-Herriot model:** an area-level linear mixed model on the log scale. The R package `sae` fits it by REML.
- **Hierarchical Bayes model:** the same model, with an effect for each state as well as for each county. The R package `brms` fits it in Stan.

The models combine the ACS estimate of each county with a prediction from administrative data. The data has no sampling error at the county level:

- the median adjusted gross income from IRS Statistics of Income
- the average annual pay and the jobs for each resident from the Quarterly Census of Employment and Wages (QCEW)
- the unemployment rate from Local Area Unemployment Statistics (LAUS)

A check compares the estimates with the Census Bureau's own model estimates, the Small Area Income and Poverty Estimates (SAIPE). The models do not use SAIPE.

The site shows the main results on its first page, with a map of the estimates and a map of the decrease in the error. The **Counties** page gives the values for each county. The **Method** page gives the equations and the limits.

**Unemployment nowcast (part B).** BLS publishes the unemployment rate of each county approximately five weeks after the month. The nowcast gives an estimate earlier, for the 158 counties of Virginia, Maryland and the District of Columbia:

- The early nowcast is on the day BLS publishes the national rate. The late nowcast is on the day BLS publishes the state rate.
- Four models start from the last published county rate and its five-year seasonal norm. Three of them add the unexpected change of the national rate, of the state's weekly unemployment claims, or of the state rate.
- A Bayesian model average (dynamic model averaging) combines the models, with weights from their real-time accuracy.
- The backtest starts in 2012. Each nowcast uses only the data vintages that existed on its day (ALFRED), and the score is against the first published county rate.

Standards:

- Reproducible code and a documented method.
- Section 508: each build of the site does automatic accessibility checks (WCAG 2 AA) with axe and HTML_CodeSniffer. Each chart has a text alternative, and the values are in tables.
- A software bill of materials (SBOM), and code metadata in `code.json` (SHARE IT Act).
- `manifest.yml`, so an agency can serve the built site on cloud.gov with the static file buildpack (cloud.gov-ready).
- The documents use ASD-STE100 Simplified Technical English.

## Data sources

| Source | Publisher | Use |
| --- | --- | --- |
| [ACS 5-year](https://www.census.gov/data/developers/data-sets/acs-5year.html), tables B19013 and B01003 | U.S. Census Bureau | Direct estimates, margins of error and population |
| [SAIPE](https://www.census.gov/data/developers/data-sets/Poverty-Statistics.html) | U.S. Census Bureau | Check only |
| [LAUS](https://www.bls.gov/developers/) | U.S. Bureau of Labor Statistics | Covariate |
| [QCEW open data](https://www.bls.gov/cew/additional-resources/open-data/) | U.S. Bureau of Labor Statistics | Covariates |
| [SOI county data](https://www.irs.gov/statistics/soi-tax-stats-county-data) | Internal Revenue Service | Covariate |
| [ALFRED and FRED](https://alfred.stlouisfed.org/) | Federal Reserve Bank of St. Louis (data from BLS and the U.S. Department of Labor) | Nowcast: the vintages of the county, state and national rates and of the weekly state claims |
| [Cartographic boundary files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) | U.S. Census Bureau | Maps |

This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau. BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov. This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.

## How it works

No page of the site calls an API. Two GitHub Actions workflows make and publish the results:

| Workflow | When | What it does |
| --- | --- | --- |
| **Annual estimates** (`annual.yml`) | Each year on February 5, after the ACS 5-year release. Also when the code of the load or of the models changes. | The `load-data` job loads the data with the API keys, and checks the data for the key values. The `model` job gets no keys. It fits the models in R, runs the tests, commits `data/` to `main`, and starts the **Site** workflow. |
| **Unemployment nowcast** (`nowcast.yml`) | Each weekday at 16:20 UTC. Also when the code of the nowcast changes. | The `load-data` job loads all ALFRED vintages with the FRED key, and checks them for the key value. The `nowcast` job gets no keys. It runs the backtest and the newest nowcast, runs the tests, and commits `data/nowcast/` when ALFRED has new vintages. Then it starts the **Site** workflow. |
| **Site** (`site.yml`) | At each push to `main`, and when the **Annual estimates** workflow starts it | Builds the site with Quarto from the files in `data/`. Then it scans the site for secrets, checks its accessibility, and deploys it to GitHub Pages. |
| **Tests** (`tests.yml`) | At each push and pull request | Runs the tests of the data load and of the stored results. |

Only the `load-data` job gets the keys. The keys are secrets of the `data` environment, which only the `main` branch can use.

## Files

| Path | Contents |
| --- | --- |
| `load/` | Python data load: ACS, SAIPE, LAUS, QCEW and IRS. `python -m load.inputs` writes `data/inputs.csv`. `python -m load.nowcast_inputs` writes the ALFRED vintages to `data/nowcast/`. |
| `nowcast/` | Python nowcast: `realtime.py` (the data as they were on a date), `model.py` (the models and the model average), `run.py` (the backtest and the newest nowcast) |
| `model/` | R code: `fit.R` (the two models), `check.R` (precision and the check against SAIPE), `map.R` (map shapes), `install.R` (packages) |
| `site/` | The Quarto site. `build.sh` builds it into `_site/`. |
| `data/` | The stored results. The site reads only these files. |
| `tests/` | Tests of the data load and of the stored results |

## Run it on your computer

You must have Python 3.12 or later, R 4.4 or later, and Quarto. On Windows, RStudio includes Quarto.

1. Get a [Census API key](https://api.census.gov/data/key_signup.html), a [BLS API key](https://data.bls.gov/registrationEngine/) and a [FRED API key](https://fred.stlouisfed.org/docs/api/api_key.html).
2. Copy `.env.example` to `.env`, and write the three keys in it. Git does not track `.env`.
3. Install the Python packages: `pip install -r requirements.txt`.
4. Load the data: `python -m load.inputs --out data`.
5. Install the R packages: `Rscript model/install.R`.
6. Download the map shapes: `Rscript model/map.R data`.
7. Fit the models: `Rscript model/fit.R data`. This step takes approximately 10 minutes.
8. Calculate the check: `Rscript model/check.R data`.
9. Load the nowcast data: `python -m load.nowcast_inputs --out data/nowcast`. Then run the nowcast: `python -m nowcast.run --data data/nowcast`. The second step takes approximately 3 minutes.
10. Run the tests: `python -m pytest`.
11. Build the site: `bash site/build.sh`. If Quarto is not on the PATH, set `QUARTO` to the Quarto program first.

## Data dictionary

The file `data/estimates.csv` has one row for each county. The key is the five-digit county FIPS code. Money values are in the dollars of the last year of the ACS period.

| Column | Meaning |
| --- | --- |
| `fips`, `state_fips`, `state`, `county` | County FIPS code, state FIPS code, state abbreviation and county name |
| `population` | ACS 5-year population |
| `direct`, `direct_moe`, `direct_se`, `direct_cv` | ACS estimate, its margin of error (90%), standard error and coefficient of variation |
| `fh`, `fh_rmse`, `fh_cv` | Fay-Herriot estimate, its root mean squared error and coefficient of variation |
| `fh_gamma` | Weight of the ACS estimate in the Fay-Herriot estimate (0 to 1) |
| `hb`, `hb_lo90`, `hb_hi90`, `hb_sd`, `hb_cv` | Hierarchical Bayes estimate (posterior median), 90% interval, posterior standard deviation and coefficient of variation |
| `synthetic` | `TRUE` if the county has no ACS estimate. Then its value comes from the covariates only. |
| `unemployment_rate`, `avg_pay`, `emp_per_capita`, `median_agi` | Covariates: means over the period |
| `saipe_mean`, `saipe_years` | Geometric mean of the SAIPE values of the period, and the number of years |
| `saipe_last`, `saipe_last_moe` | SAIPE value of the last year, and its margin of error |

The file `data/nowcast/current.csv` has one row for each county of Virginia, Maryland and the District of Columbia:

| Column | Meaning |
| --- | --- |
| `month`, `horizon`, `nowcast_day` | The month of the nowcast, `early` or `late`, and the date of the data |
| `fips`, `county`, `state`, `last_month`, `naive` | The county, and its last published rate and month |
| `bma`, `bma_sd`, `lo90`, `hi90` | The model average, its standard deviation and its 90% interval, in percent |
| `seasonal`, `national`, `claims`, `state_rate` | The nowcast of each model |
| `w_seasonal`, `w_national`, `w_claims`, `w_state_rate` | The weight of each model in the model average |

## License

Apache License 2.0. See `LICENSE` and `NOTICE`. The Public Sans font files in `site/fonts/` have the SIL Open Font License 1.1.
