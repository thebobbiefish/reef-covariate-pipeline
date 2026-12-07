# How the matched covariate table would enter an occupancy model.
#
# Run from the repository root:
#   Rscript R/occupancy_from_covariates.R
#
# The rows are synthetic. This script does not fit a model and does not
# estimate occupancy for any real survey. It only builds the design matrices
# so the columns are in the right place.

cov_path <- "output/matched_covariates_demo.csv"
if (!file.exists(cov_path)) {
  stop("Run python -m pipeline.run_demo from the repository root first.")
}

cov <- read.csv(cov_path, stringsAsFactors = FALSE)
if (!all(cov$data_note == "FAKE_EXAMPLE_NOT_A_SURVEY_SITE")) {
  stop("This table is not the synthetic demo table. Refusing to continue.")
}

cov$log_pop_20km <- log1p(cov$pop_20km)

# One row is one survey. Tide, wind, and waves change what a diver can see,
# so they belong on detection. Temperature, chlorophyll, and nearby people
# change whether the animal is there, so they belong on occupancy.
# Depth, habitat, and benthic cover come from the dive itself. They are not
# in this file. Visibility and effort, when a survey has them, also go on
# detection.
psi <- model.matrix(~ sst_c + chl_a_mg_m3 + log_pop_20km, data = cov)
p <- model.matrix(~ tide_height_10am_local_m + wind_ms + swh_m, data = cov)

cat("Synthetic rows:", nrow(cov), "\n")
cat("Rows in the occupancy matrix:", nrow(psi), "\n")
cat("Rows in the detection matrix:", nrow(p), "\n")
cat("Occupancy columns:", paste(colnames(psi), collapse = ", "), "\n")
cat("Detection columns:", paste(colnames(p), collapse = ", "), "\n")
cat("\n")
cat("With a detection history y (sites by visits), unmarked would take\n")
cat("the same columns. This call is not run:\n")
cat("  occu(~ tide_height_10am_local_m + wind_ms + swh_m\n")
cat("       ~ sst_c + chl_a_mg_m3 + log_pop_20km, data = umf)\n")
cat("\n")
cat("On a single visit, tide and waves are still detection covariates.\n")
cat("They are constant within the visit, not a reason to move them onto occupancy.\n")
