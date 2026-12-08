# rules_ansur2.R -- fixed, rerunnable pointblank rules for Explorer's Investigate step.
# First case: ANSUR II (US Army, 2010-2012), frozen male and female public files.
# Example rules file for the Explorer role (first case: ANSUR II public files).
#
# SCOPE: mechanical checks only -- required columns present, stored types, unique subject
# ID, allowed codes, no zero/negative values, plausible ranges in the units the file
# STORES, missingness per column, and two self-report vs measured consistency rules (warn).
# Rules never convert units; any conversion shown in a rule expression is only there to
# compare two fields on one scale, and the inputs are read as stored.
# NOT CHECKED HERE (stay on Explorer's audit card, done by hand): segment/group makeup,
# unit and code MEANING, comparability of measurement methods, sampling frame.
# A clean rules report covers only the rules it runs and never turns the card green alone.
#
# Action levels: warn_at -> amber, stop_at -> red, neither -> green. An evaluation error
# is recorded as red. Actions are set as COUNTS (1 = one failing unit), not fractions.
#
# Run:  ANSUR_RAW_DIR=/path/to/raw RULES_OUT_DIR=/path/to/results Rscript rules_ansur2.R

library(tidyverse)
library(janitor)
library(pointblank)

`%not_in%` <- Negate(`%in%`)

# ---------------------------------------------------------------- CONFIG ----
RAW_DIR <- Sys.getenv("ANSUR_RAW_DIR", "data/raw")

# Bound sources (labels used in the rule table):
#   known-doc: ANSUR II release memo ANSURII-MFR.pdf (14 Apr 2017), pp. 2-3:
#     measured dimensions in mm except weightkg; "weightkg - Weight (in kg*10)";
#     Age in years; Heightin / Weightlbs self-reported in inches / pounds;
#     subjectid unique, 10027 to 920103; Gender, Component, Branch, WritingPreference
#     value lists; race digit codes 1-6, 8; Date 04-Oct-10 to 05-Apr-12.
#   known-doc: summary report ANSURII-TR15-007.pdf: age distribution 17 to 58.
#   generic: stated generic plausibility bound, not from a source document.

CONFIG <- list(
  out_root = Sys.getenv("RULES_OUT_DIR", "results"),
  run_date = format(Sys.Date(), "%Y-%m-%d"),
  files = tribble(
    ~dataset,        ~path,                                               ~expected_gender,
    "ansur2_male",   file.path(RAW_DIR, "ANSUR_II_MALE_Public.csv"),      "Male",
    "ansur2_female", file.path(RAW_DIR, "ANSUR_II_FEMALE_Public.csv"),    "Female"
  ),
  id_col      = "subject_id",
  id_aliases  = c("subjectid"),                 # male header spells it "subjectid"
  date_col    = "date",
  date_format = "%d-%b-%y",
  date_window = c(low = as.Date("2010-10-04"), high = as.Date("2012-04-05")),
  date_source = "known-doc: memo p. 2, Date 04-Oct-10 to 05-Apr-12",

  # column groups (after clean_names and id harmonisation)
  text_cols = c("subject_id", "gender", "date", "installation", "component", "branch",
                "primary_mos", "subjects_birth_location", "subject_numeric_race",
                "ethnicity", "dod_race", "writing_preference"),
  other_numeric_cols = c("weightkg", "age", "heightin", "weightlbs"),
  # the 93 directly measured body dimensions = all other columns (memo: 93 measured)

  # allowed codes (known-doc, memo pp. 2-3)
  allowed_codes = list(
    gender             = c("Male", "Female"),
    component          = c("Regular Army", "Army National Guard", "Army Reserve"),
    branch             = c("Combat Arms", "Combat Support", "Combat Service Support"),
    writing_preference = c("Right hand", "Left hand", "Either hand (No preference)")
  ),
  single_race_codes = c("1", "2", "3", "4", "5", "6", "8"),   # DODRace, single digit
  multi_race_regex  = "^[1-68]+$",                        # SubjectNumericRace digits

  # columns where a blank is recorded as amber rather than red (reason undocumented)
  missing_warn_cols = c("ethnicity"),

  # plausible ranges in STORED units: column -> list(low, high, source)
  ranges = tribble(
    ~column,     ~low,   ~high,  ~source,
    "measured",  1,      3000,   "generic: 1-3000 mm plausibility band for adult body dimensions (same band as earlier Explorer broad review bounds)",
    "weightkg",  300,    2500,   "generic: 300-2500 stored units = 30-250 kg, given known-doc stored unit tenths of kg (memo p. 3)",
    "age",       17,     58,     "known-doc: TR-15/007, participant age distribution 17 to 58",
    "heightin",  48,     84,     "generic: 48-84 in self-reported height plausibility band",
    "weightlbs", 70,     450,    "generic: 70-450 lb self-reported weight plausibility band",
    "subject_id", 10027, 920103, "known-doc: memo p. 2, subjectid 10027 to 920103"
  ),

  # self-report vs measured consistency (warn only). Tolerances stated here.
  consistency = tribble(
    ~rule,                          ~reported_col, ~measured_col, ~tol,  ~tol_label,
    "consistency_height_selfreport", "heightin",   "stature",     4,     "4 in (101.6 mm); generic, Explorer-reviewed 2026-12-07",
    "consistency_weight_selfreport", "weightlbs",  "weightkg",    20,    "20 lb (about 9.07 kg); generic, Explorer-reviewed 2026-12-07"
  ),
  in_per_mm_inv = 25.4,        # mm per inch, used only inside the comparison expression
  kg_per_lb     = 0.45359237,  # kg per lb, used only inside the comparison expression
  weightkg_scale = 10,         # stored weightkg = kg * 10 (known-doc, memo p. 3)

  # 9. amber outlier screen, per measured field, within this file (one sex per file):
  # flag |value - median| > k * MAD, MAD = mad() with default constant 1.4826 ("robust SD")
  outlier_k = 5,
  outlier_source = "generic: median +/- 5 robust SDs (mad default scaling), per field, per sex; warn only"
)

# ---------------------------------------------------------------- prepare ---
# Read every field as text so the stored form is what the type rules see.
prepare <- function(path, cfg) {
  raw <- read_csv(path, col_types = cols(.default = col_character()),
                  locale = locale(encoding = "latin1"), show_col_types = FALSE) %>%
    clean_names() %>%
    rename(any_of(set_names(cfg$id_aliases, rep(cfg$id_col, length(cfg$id_aliases)))))

  measured_cols <- setdiff(names(raw), c(cfg$text_cols, cfg$other_numeric_cols))

  typed <- raw %>%
    mutate(
      across(all_of(c(measured_cols, cfg$other_numeric_cols)),
             ~ suppressWarnings(as.numeric(.x))),
      date_parsed = parse_date(.data[[cfg$date_col]], format = cfg$date_format,
                               locale = locale("en")),
      id_num = suppressWarnings(as.numeric(.data[[cfg$id_col]]))
    )
  list(raw = raw, typed = typed, measured_cols = measured_cols)
}

# ---------------------------------------------------------------- rules -----
rng <- function(cfg, col) cfg$ranges %>% filter(column == col)

build_agent <- function(prep, cfg, dataset) {
  stop_1 <- action_levels(stop_at = 1)
  warn_1 <- action_levels(warn_at = 1)
  required <- c(cfg$text_cols, cfg$other_numeric_cols, prep$measured_cols)
  int_regex <- "^-?[0-9]+$"
  expected_gender <- cfg$files %>% filter(dataset == !!dataset) %>% pull(expected_gender)
  ag <- create_agent(
    tbl = prep$raw, tbl_name = dataset,
    label = paste("Explorer Investigate rules v01 -", dataset),
    actions = action_levels(warn_at = 1, stop_at = 1)
  ) %>%
    # 1. required columns present
    col_exists(columns = all_of(required), actions = stop_1,
               brief = "Required columns present (known-doc memo variable list)") %>%
    # 2. stored types
    col_vals_regex(columns = all_of(cfg$id_col), regex = "^[0-9]+$", na_pass = TRUE,
                   actions = stop_1, brief = "Subject ID stored as digits (text identifier)") %>%
    col_vals_regex(columns = all_of(c(prep$measured_cols, cfg$other_numeric_cols)),
                   regex = int_regex, na_pass = TRUE, actions = stop_1,
                   brief = "Numeric field stored as an integer") %>%
    col_vals_regex(columns = all_of(cfg$date_col),
                   regex = "^[0-9]{1,2}-[A-Za-z]{3}-[0-9]{2}$", na_pass = TRUE,
                   actions = stop_1, brief = "Date stored as d-Mon-yy (memo p. 2)")

  # 3. unique, non-blank subject ID
  ag <- ag %>%
    rows_distinct(columns = all_of(cfg$id_col), actions = stop_1,
                  brief = "Subject ID unique (memo: unique number per participant)") %>%
    col_vals_not_null(columns = all_of(cfg$id_col), actions = stop_1,
                      brief = "Subject ID not blank")

  # 4. allowed codes
  # file-specific: the published sex group matches the file (memo: separate male/female files)
  ag <- ag %>%
    col_vals_in_set(columns = all_of("gender"), set = expected_gender, actions = stop_1,
                    brief = "Gender matches this file's published sex group (known-doc memo)")

  ag <- imap(cfg$allowed_codes, function(vals, col) {
    list(col = col, vals = vals)
  }) %>%
    reduce(function(a, s) {
      a %>% col_vals_in_set(columns = all_of(s$col), set = s$vals,
                            actions = stop_1,
                            brief = "Allowed codes (known-doc memo pp. 2-3)")
    }, .init = ag) %>%
    col_vals_in_set(columns = all_of("dod_race"), set = cfg$single_race_codes, actions = stop_1,
                    brief = "DODRace single digit in 1-6, 8 (known-doc memo p. 2)") %>%
    col_vals_regex(columns = all_of("subject_numeric_race"), regex = cfg$multi_race_regex,
                   na_pass = TRUE, actions = stop_1,
                   brief = "SubjectNumericRace digits from 1-6, 8 (known-doc memo p. 2)")

  ag
}

# Numeric, range and date rules run on the typed working copy (inputs unchanged).
build_agent_typed <- function(prep, cfg, dataset) {
  stop_1 <- action_levels(stop_at = 1)
  warn_1 <- action_levels(warn_at = 1)
  value_cols <- c(prep$measured_cols, cfg$other_numeric_cols)
  r_meas <- rng(cfg, "measured")
  ag <- create_agent(tbl = prep$typed, tbl_name = dataset) %>%
    # 5. no zero or negative values
    col_vals_gt(columns = all_of(value_cols), value = 0, na_pass = TRUE,
                actions = stop_1, brief = "No zero or negative value (stored units)")

  # 6. plausible ranges in stored units. One step per field, with a precondition that keeps
  # only rows > 0 for that field, so a zero/negative value is counted once (by family 5).
  range_spec <- tibble(column = prep$measured_cols) %>%
    mutate(low = r_meas$low, high = r_meas$high,
           source = paste("impossible-value band, stored mm -", r_meas$source)) %>%
    bind_rows(
      map(c("weightkg", "age", "heightin", "weightlbs"), function(col) {
        r <- rng(cfg, col)
        tibble(column = col, low = r$low, high = r$high,
               source = paste("stored units -", r$source))
      }) %>% list_rbind()
    )
  ag <- pmap(range_spec, function(column, low, high, source) {
    function(a) a %>% col_vals_expr(
      expr = expr(between(!!sym(column), !!low, !!high) | is.na(!!sym(column))),
      preconditions = as.formula(paste0("~ . %>% dplyr::filter(", column, " > 0)")),
      actions = stop_1,
      brief = paste("Plausible range,", source, "- rows <= 0 left to the zero/negative check")
    )
  }) %>% reduce(`%>%`, .init = ag)
  r_id <- rng(cfg, "subject_id")
  ag <- ag %>%
    col_vals_not_null(columns = all_of("date_parsed"), actions = stop_1,
                      brief = "Date parses as d-Mon-yy") %>%
    col_vals_between(columns = all_of("date_parsed"),
                     left = cfg$date_window[["low"]],
                     right = cfg$date_window[["high"]],
                     na_pass = TRUE, actions = stop_1,
                     brief = paste("Date within documented window -", cfg$date_source)) %>%
    col_vals_between(columns = all_of("id_num"), left = r_id$low, right = r_id$high,
                     na_pass = TRUE, actions = stop_1,
                     brief = paste("Subject ID within documented range -", r_id$source))

  # 7. missingness per column (blank or NA); ethnicity is amber because undocumented
  miss_stop <- setdiff(names(prep$raw), cfg$missing_warn_cols)
  ag <- ag %>%
    col_vals_not_null(columns = all_of(miss_stop), actions = stop_1,
                      brief = "Missingness: no blank or NA") %>%
    col_vals_not_null(columns = all_of(cfg$missing_warn_cols), actions = warn_1,
                      brief = "Missingness: blank or NA (amber; blank meaning undocumented)")

  # 8. self-report vs measured consistency (warn only). Tolerances from CONFIG.
  # Comparison expressions put both fields on one scale; stored inputs are not changed.
  h <- cfg$consistency %>% filter(rule == "consistency_height_selfreport")
  w <- cfg$consistency %>% filter(rule == "consistency_weight_selfreport")
  h_band <- rng(cfg, "heightin"); s_band <- rng(cfg, "measured")
  wl_band <- rng(cfg, "weightlbs"); wk_band <- rng(cfg, "weightkg")
  ag <- ag %>%
    col_vals_expr(
      expr = expr(abs(heightin * !!cfg$in_per_mm_inv - stature) <= !!h$tol * !!cfg$in_per_mm_inv |
                    is.na(heightin) | is.na(stature) |
                    !between(heightin, !!h_band$low, !!h_band$high) |
                    !between(stature, !!s_band$low, !!s_band$high)),
      actions = warn_1,
      brief = paste("Self-reported vs measured within", h$tol_label,
                    "- heightin vs stature (generic tolerance; rows outside a field's plausible range or missing are left to the range/missingness rules)")
    ) %>%
    col_vals_expr(
      expr = expr(abs(weightlbs - weightkg / !!cfg$weightkg_scale / !!cfg$kg_per_lb) <= !!w$tol |
                    is.na(weightlbs) | is.na(weightkg) |
                    !between(weightlbs, !!wl_band$low, !!wl_band$high) |
                    !between(weightkg, !!wk_band$low, !!wk_band$high)),
      actions = warn_1,
      brief = paste("Self-reported vs measured within", w$tol_label,
                    "- weightlbs vs weightkg (generic tolerance; rows outside a field's plausible range or missing are left to the range/missingness rules)")
    )
  # 9. amber outlier screen per measured field (warn only). Rows <= 0 or missing are left to
  # families 5 and 7. Centre and spread are computed on this file's positive values.
  outlier_spec <- map(prep$measured_cols, function(col) {
    v <- prep$typed[[col]]
    v <- v[!is.na(v) & v > 0]
    tibble(column = col, centre = median(v), spread = mad(v))
  }) %>% list_rbind()
  ag <- pmap(outlier_spec, function(column, centre, spread) {
    function(a) a %>% col_vals_expr(
      expr = expr(abs(!!sym(column) - !!centre) <= !!cfg$outlier_k * !!spread |
                    is.na(!!sym(column)) | !!sym(column) <= 0),
      actions = warn_1,
      brief = paste("Outlier screen, stored mm -", cfg$outlier_source)
    )
  }) %>% reduce(`%>%`, .init = ag)

  ag
}

# ---------------------------------------------------------------- measure ---
rule_family <- function(assertion, brief) {
  case_when(
    assertion == "col_exists"                          ~ "1_required_columns",
    str_detect(brief, "^Subject ID stored|^Numeric field|^Date stored") ~ "2_stored_types",
    str_detect(brief, "^Subject ID unique|^Subject ID not blank")       ~ "3_unique_id",
    str_detect(brief, "Allowed codes|DODRace|SubjectNumericRace|Gender matches")       ~ "4_allowed_codes",
    str_detect(brief, "^No zero")                      ~ "5_no_zero_negative",
    str_detect(brief, "^Plausible range|^Date parses|^Date within|^Subject ID within") ~ "6_plausible_ranges",
    str_detect(brief, "^Missingness")                  ~ "7_missingness",
    str_detect(brief, "^Self-reported")                ~ "8_consistency",
    str_detect(brief, "^Outlier screen")               ~ "9_outlier_screen",
    TRUE                                               ~ "other"
  )
}

summarise_agent <- function(ag, dataset) {
  ag$validation_set %>%
    transmute(
      dataset = dataset,
      rule = rule_family(assertion_type, brief),
      assertion = assertion_type,
      columns = if_else(
        str_detect(brief, " - (heightin|weightlbs) vs "),
        str_extract(brief, "(heightin|weightlbs) vs \\w+"),
        as.character(column)
      ),
      detail = brief,
      n_units = n,
      n_pass = n_passed,
      n_fail = n_failed,
      status = case_when(
        eval_error ~ "red",
        stop       ~ "red",
        warn       ~ "amber",
        TRUE       ~ "green"
      )
    )
}

# ---------------------------------------------------------------- reference -
# Independent recount (base R) of two checks: duplicate IDs and the weight consistency.
reference_check <- function(prep, summary_tbl, cfg) {
  ids <- prep$raw[[cfg$id_col]]
  dup_ref <- sum(duplicated(ids))
  dup_pb <- summary_tbl %>% filter(assertion == "rows_distinct") %>% pull(n_fail)

  t <- prep$typed
  w <- cfg$consistency %>% filter(rule == "consistency_weight_selfreport")
  wl_band <- rng(cfg, "weightlbs"); wk_band <- rng(cfg, "weightkg")
  ok <- !is.na(t$weightlbs) & !is.na(t$weightkg) &
    between(t$weightlbs, wl_band$low, wl_band$high) &
    between(t$weightkg, wk_band$low, wk_band$high)
  wdiff <- abs(t$weightlbs - t$weightkg / cfg$weightkg_scale / cfg$kg_per_lb)
  w_ref <- sum(ok & wdiff > w$tol)
  w_pb <- summary_tbl %>% filter(rule == "8_consistency", str_detect(detail, "weightlbs vs weightkg")) %>% pull(n_fail)

  out <- tibble(
    check = c("duplicate subject IDs", "weight self-report disagreements"),
    independent = c(dup_ref, w_ref),
    pointblank = c(dup_pb, w_pb)
  ) %>% mutate(ok = independent == pointblank)
  if (!all(out$ok)) stop("Reference check failed:\n", paste(capture.output(print(out)), collapse = "\n"))
  out
}

# ---------------------------------------------------------------- publish ---
publish <- function(ag_raw, ag_typed, summary_tbl, ref_tbl, cfg, dataset, out_dir) {
  export_report(ag_raw, filename = paste0(dataset, "_rules_stored.html"), path = out_dir)
  export_report(ag_typed, filename = paste0(dataset, "_rules_values.html"), path = out_dir)
  write_csv(summary_tbl, file.path(out_dir, paste0(dataset, "_rules_summary.csv")))
  write_csv(ref_tbl, file.path(out_dir, paste0(dataset, "_reference_check.csv")))
}

run_dataset <- function(dataset, path, expected_gender, cfg, out_dir) {
  prep <- prepare(path, cfg)
  ag_raw <- build_agent(prep, cfg, dataset) %>% interrogate()
  ag_typed <- build_agent_typed(prep, cfg, dataset) %>% interrogate()
  summary_tbl <- bind_rows(summarise_agent(ag_raw, dataset),
                           summarise_agent(ag_typed, dataset)) %>%
    arrange(rule, columns)
  ref_tbl <- reference_check(prep, summary_tbl, cfg)
  publish(ag_raw, ag_typed, summary_tbl, ref_tbl, cfg, dataset, out_dir)
  summary_tbl
}

main <- function(cfg = CONFIG) {
  out_dir <- file.path(cfg$out_root, cfg$run_date)
  dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
  results <- pmap(cfg$files, function(dataset, path, expected_gender)
                  run_dataset(dataset, path, expected_gender, cfg, out_dir)) %>%
    list_rbind()
  write_csv(results, file.path(out_dir, "all_rules_summary.csv"))
  tally <- results %>% count(dataset, rule, status) %>%
    pivot_wider(names_from = status, values_from = n, values_fill = 0)
  print(tally, n = Inf)
  invisible(results)
}

main()
