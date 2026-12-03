"""Part 6: End-to-end pipeline - one command runs every part in order.

Run from the project folder:  python -m src.pipeline
"""
import logging
import platform
import sys
import time

import pandas as pd
import pandera

from src.config import LOG_DIR, OUTPUT_DIR, RAW_DATA_PATH
from src.p1_profiling import load_raw_data, check_schema, build_quality_report
from src.p2_pii_detection import build_pii_report
from src.p3_validation import build_validation_report
from src.p4_cleaning import clean_data, compare_before_after, build_cleaning_log
from src.p5_masking import mask_dataframe, leak_check, build_masked_sample
from src.utils import save_report, save_csv, section

logger = logging.getLogger("pipeline")

TOTAL_STEPS = 6  # number of run_step(...) calls in run_pipeline()

# Every file the pipeline should produce in output/
OUTPUT_FILES = [
    "data_quality_report.txt",
    "pii_detection_report.txt",
    "validation_results.txt",
    "customers_cleaned.csv",
    "cleaning_log.txt",
    "customers_masked.csv",
    "masked_sample.txt",
]


class PipelineError(Exception):
    """Raised when a step fails or a quality gate is not met."""


def setup_logging():
    """Send log messages to the screen AND to logs/pipeline.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        handlers=[
            logging.FileHandler(LOG_DIR / "pipeline.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def run_step(results, name, func, *args):
    """Run one pipeline step: time it, log it, record the result.

    func must return (output, details). If it raises any error, the error and its
    full traceback are logged, a FAILED result is recorded, and PipelineError is raised.
    """
    logger.info("START  %s", name)
    start = time.perf_counter()
    try:
        output, details = func(*args)
    except Exception as err:
        seconds = round(time.perf_counter() - start, 2)
        results.append({"step": name, "status": "FAILED", "seconds": seconds,
                        "details": f"{type(err).__name__}: {err}"})
        logger.exception("FAILED %s after %ss", name, seconds)
        raise PipelineError(f"Step '{name}' failed") from err

    seconds = round(time.perf_counter() - start, 2)
    results.append({"step": name, "status": "OK", "seconds": seconds, "details": details})
    logger.info("DONE   %s in %ss - %s", name, seconds, details)
    return output


def step_load(path):
    """Load the raw CSV and stop early if expected columns are missing."""
    df = load_raw_data(path)
    missing, extra = check_schema(df)
    if missing:
        raise PipelineError(f"missing columns: {missing}")
    if extra:
        logger.warning("Unexpected extra columns: %s", extra)
    return df, f"{len(df)} rows, {df.shape[1]} columns"


# --- Steps: each returns (output for the next step, short details for the log) ---

def step_profile(raw):
    """Part 1: write the data quality report."""
    path = save_report(build_quality_report(raw), "data_quality_report.txt")
    return None, f"{path.name} written"


def step_detect_pii(raw):
    """Part 2: write the PII detection report."""
    path = save_report(build_pii_report(raw), "pii_detection_report.txt")
    return None, f"{path.name} written"


def step_validate(raw):
    """Part 3: validate the raw data and write the results."""
    path = save_report(build_validation_report(raw), "validation_results.txt")
    return None, f"{path.name} written"


def step_clean(raw):
    """Part 4: clean, re-validate, save the cleaned CSV and the cleaning log."""
    cleaned, log = clean_data(raw)
    comparison, _, _ = compare_before_after(raw, cleaned)
    save_csv(cleaned, "customers_cleaned.csv")
    save_report(build_cleaning_log(raw, cleaned, log), "cleaning_log.txt")
    before = comparison.loc["pass_rate_pct", "before"]
    after = comparison.loc["pass_rate_pct", "after"]
    return cleaned, f"pass rate {before}% -> {after}%, {len(log)} changes logged"


def step_mask(cleaned):
    """Part 5: mask PII. Quality gate: if ANY PII leaks, do not save the masked file."""
    masked = mask_dataframe(cleaned)
    leaks = int(leak_check(masked)["leaks"].sum())
    if leaks > 0:
        raise PipelineError(f"{leaks} PII leak(s) found - masked file NOT saved")
    save_csv(masked, "customers_masked.csv")
    save_report(build_masked_sample(cleaned, masked), "masked_sample.txt")
    return masked, "0 leaks, customers_masked.csv written"


def run_pipeline(path=RAW_DATA_PATH):
    """Run every step in order. Stops at the first failure. Returns (status, results)."""
    results = []
    logger.info("Pipeline started")
    try:
        raw = run_step(results, "1. Load raw data", step_load, path)
        run_step(results, "2. Profile data quality", step_profile, raw)
        run_step(results, "3. Detect PII", step_detect_pii, raw)
        run_step(results, "4. Validate raw data", step_validate, raw)
        cleaned = run_step(results, "5. Clean + re-validate", step_clean, raw)
        run_step(results, "6. Mask PII + leak check", step_mask, cleaned)
        status = "SUCCESS"
    except PipelineError as err:
        logger.error("Pipeline stopped: %s", err)
        status = "FAILED"
    logger.info("Pipeline finished: %s", status)
    return status, results


def output_file_status(started):
    """One line per expected output file: does it exist, its size, and was it written this run?"""
    rows = []
    for name in OUTPUT_FILES:
        path = OUTPUT_DIR / name
        if not path.exists():
            rows.append({"file": name, "size_kb": None, "updated_this_run": "MISSING"})
            continue
        modified = pd.Timestamp.fromtimestamp(path.stat().st_mtime)
        rows.append({
            "file": name,
            "size_kb": round(path.stat().st_size / 1024, 1),
            "updated_this_run": "yes" if modified >= started else "NO (old file)",
        })
    return pd.DataFrame(rows)


def build_execution_report(status, results, started, finished):
    """Return the pipeline execution report as text."""
    lines = []

    # --- Header ---
    lines.append("PIPELINE EXECUTION REPORT")
    lines.append(f"Status:   {status}")
    lines.append(f"Started:  {started:%Y-%m-%d %H:%M:%S}")
    lines.append(f"Finished: {finished:%Y-%m-%d %H:%M:%S}")
    lines.append(f"Duration: {(finished - started).total_seconds():.2f} seconds")
    lines.append(f"Input:    {RAW_DATA_PATH.name}")
    lines.append(f"Versions: Python {platform.python_version()}, "
                 f"pandas {pd.__version__}, pandera {pandera.__version__}")

    # --- 1. Steps ---
    lines.append(section("1. STEPS"))
    lines.append(pd.DataFrame(results).to_string(index=False))
    steps_ok = sum(1 for r in results if r["status"] == "OK")
    lines.append(f"\nSteps completed: {steps_ok} of {TOTAL_STEPS}")

    # --- 2. Outputs ---
    lines.append(section("2. OUTPUT FILES (in output/)"))
    lines.append(output_file_status(started).to_string(index=False))

    # --- 3. Operations ---
    lines.append(section("3. HOW TO RUN AND MONITOR"))
    lines.append("Run:       python -m src.pipeline   (from the project folder)")
    lines.append("Log file:  logs/pipeline.log  (every step, with full error tracebacks)")
    lines.append("Exit code: 0 = SUCCESS, 1 = FAILED  (a scheduler can alert on 1)")
    lines.append("On failure: read the FAILED step above, fix the cause, re-run the whole pipeline.")

    return "\n".join(lines) + "\n"


def main():
    """Run the pipeline, always write the execution report, return the exit code."""
    setup_logging()
    started = pd.Timestamp.now()
    status, results = run_pipeline()
    finished = pd.Timestamp.now()

    report = build_execution_report(status, results, started, finished)
    path = save_report(report, "pipeline_execution_report.txt")
    logger.info("Execution report written: %s", path.name)
    print("\n" + report)
    return 0 if status == "SUCCESS" else 1


if __name__ == "__main__":
    sys.exit(main())
