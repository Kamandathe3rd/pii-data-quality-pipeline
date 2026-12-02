"""Part 1: Exploratory data quality analysis (profiling)."""
import re

import pandas as pd
from pandas.api import types as ptypes

from src.config import (
    RAW_DATA_PATH, EXPECTED_COLUMNS, EXPECTED_TYPES, STANDARD_FORMATS,
    MAX_AGE, MAX_INCOME, ALLOWED_STATUSES,
)

from src.utils import parse_date, save_report

# Show every column when printing (instead of "...")
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 200)

# Which pandas test to use for each expected type
TYPE_CHECKS = {
    "integer": ptypes.is_integer_dtype,
    "string": ptypes.is_string_dtype,
    "numeric": ptypes.is_numeric_dtype,
    "date": ptypes.is_datetime64_any_dtype,
}

def load_raw_data(path=RAW_DATA_PATH):
    """Load the raw customer CSV exactly as it is - no cleaning yet."""
    return pd.read_csv(path)


def check_schema(df):
    """Compare the CSV's columns with the expected schema."""
    missing = [col for col in EXPECTED_COLUMNS if col not in df.columns]
    extra = [col for col in df.columns if col not in EXPECTED_COLUMNS]
    return missing, extra


def missing_value_summary(df):
    """Count and % of missing values per column, worst first."""
    missing_count = df.isnull().sum()
    missing_pct = (missing_count / len(df) * 100).round(2)

    summary = pd.DataFrame({
        "missing_count": missing_count,
        "missing_pct": missing_pct,
    })
    return summary.sort_values("missing_pct", ascending=False)

def data_type_summary(df):
    """Compare each column's actual dtype with the expected type."""
    rows = []
    for col, expected in EXPECTED_TYPES.items():
        actual = df[col].dtype
        rows.append({
            "column": col,
            "expected": expected,
            "actual": str(actual),
            "ok": TYPE_CHECKS[expected](actual),
        })
    return pd.DataFrame(rows)


def find_unparseable_dates(series):
    """Return the non-empty values that are NOT valid YYYY-MM-DD dates."""
    parsed = pd.to_datetime(series, format="%Y-%m-%d", errors="coerce")
    bad = parsed.isnull() & series.notnull()
    return series[bad]


def value_pattern(value):
    """Turn a value into its 'shape': every digit -> 9, every letter -> A."""
    if pd.isnull(value):
        return "<missing>"
    text = re.sub(r"[0-9]", "9", str(value))
    return re.sub(r"[A-Za-z]", "A", text)


def format_issues(df, col, standard):
    """Count each pattern in a column and return the non-standard rows."""
    patterns = df[col].apply(value_pattern)
    is_bad = (patterns != standard) & (patterns != "<missing>")
    return patterns.value_counts(), df.loc[is_bad, ["customer_id", col]]

def uniqueness_check(df, col="customer_id"):
    """Check that an ID column is unique and positive."""
    all_copies = df[col].duplicated(keep=False)
    return {
        "is_unique": df[col].is_unique,
        "unique_ids": df[col].nunique(),
        "extra_copies": int(df[col].duplicated().sum()),
        "duplicate_rows": df[all_copies].sort_values(col),
        "exact_duplicate_rows": int(df.duplicated().sum()),
        "non_positive_ids": int((df[col] <= 0).sum()),
    }

def invalid_values(df, today=None):
    """Find impossible values and business-rule breaks.

    Returns a dictionary: check name -> the rows that fail it.
    """
    if today is None:
        today = pd.Timestamp.today().normalize()
    else:
        today = pd.Timestamp(today)

    dob = pd.to_datetime(df["date_of_birth"].apply(parse_date))
    created = pd.to_datetime(df["created_date"].apply(parse_date))
    age = (today - dob).dt.days / 365.25

    # check name -> (column to show, True/False for each row)
    checks = {
        "impossible date_of_birth": ("date_of_birth", dob.isnull() & df["date_of_birth"].notnull()),
        "impossible created_date": ("created_date", created.isnull() & df["created_date"].notnull()),
        f"age over {MAX_AGE}": ("date_of_birth", age > MAX_AGE),
        "date_of_birth in the future": ("date_of_birth", age < 0),
        "created_date in the future": ("created_date", created > today),
        "negative income": ("income", df["income"] < 0),
        f"income over {MAX_INCOME:,}": ("income", df["income"] > MAX_INCOME),
    }

    results = {}
    for name, (col, failed) in checks.items():
        results[name] = df.loc[failed, ["customer_id", col]]
    return results

def categorical_check(series, allowed):
    """Sort each value into: valid, fixable (case/spaces) or invalid."""
    tidy = series.str.strip().str.lower()

    is_valid = series.isin(allowed)
    is_fixable = ~is_valid & tidy.isin(allowed)
    is_invalid = ~is_valid & ~is_fixable & series.notnull()

    summary = pd.DataFrame({
        "value": series,
        "category": "valid",
    })
    summary.loc[is_fixable, "category"] = "fixable"
    summary.loc[is_invalid, "category"] = "invalid"
    return summary.value_counts().sort_index()

def section(title):
    """Return a title with a line of '=' under it, for the text report."""
    return f"\n\n{title}\n{'=' * len(title)}"


def build_quality_report(df, source_name=RAW_DATA_PATH.name):
    """Run every profiling check and return the full report as text."""
    lines = []
    summary = []  # (issue, rows affected) pairs for the final summary table

    # --- Header ---
    missing_cols, extra_cols = check_schema(df)
    lines.append("DATA QUALITY REPORT")
    lines.append(f"Source file: {source_name}")
    lines.append(f"Generated:   {pd.Timestamp.now():%Y-%m-%d %H:%M:%S}")
    lines.append(f"Rows: {len(df)}   Columns: {df.shape[1]}")
    lines.append(f"Missing columns: {missing_cols or 'none'}")
    lines.append(f"Unexpected columns: {extra_cols or 'none'}")

    # --- 1. Completeness ---
    lines.append(section("1. COMPLETENESS (missing values)"))
    lines.append(missing_value_summary(df).to_string())
    rows_with_missing = int(df.isnull().any(axis=1).sum())
    lines.append(f"\nTotal missing cells: {int(df.isnull().sum().sum())}")
    lines.append(f"Rows with at least one missing value: {rows_with_missing}")
    summary.append(("Rows with missing values", rows_with_missing))

    # --- 2. Data types ---
    lines.append(section("2. DATA TYPES (expected vs actual)"))
    types = data_type_summary(df)
    lines.append(types.to_string(index=False))
    for col in ["date_of_birth", "created_date"]:
        bad_dates = find_unparseable_dates(df[col])
        lines.append(f"\n{col}: {len(bad_dates)} values are not valid YYYY-MM-DD dates")
        lines.append(str(bad_dates.tolist()))
    summary.append(("Columns with wrong data type", int((~types["ok"]).sum())))

    # --- 3. Format issues ---
    lines.append(section("3. FORMAT ISSUES (9 = digit, A = letter)"))
    for col, standard in STANDARD_FORMATS.items():
        counts, bad_rows = format_issues(df, col, standard)
        lines.append(f"\n{col} (standard: {standard})")
        lines.append(counts.to_string())
        lines.append(f"Non-standard values: {len(bad_rows)}")
        if len(bad_rows) > 0:
            lines.append(bad_rows.to_string(index=False))
        summary.append((f"Non-standard {col} format", len(bad_rows)))

    # --- 4. Uniqueness ---
    lines.append(section("4. UNIQUENESS (customer_id)"))
    result = uniqueness_check(df)
    lines.append(f"customer_id is unique: {result['is_unique']}")
    lines.append(f"Unique IDs: {result['unique_ids']} of {len(df)} rows")
    lines.append(f"Extra copies of an ID: {result['extra_copies']}")
    lines.append(f"Exactly duplicated rows: {result['exact_duplicate_rows']}")
    lines.append(f"IDs that are zero or negative: {result['non_positive_ids']}")
    if result["extra_copies"] > 0:
        show_cols = ["customer_id", "created_date", "account_status"]
        lines.append("\nRows sharing an ID:")
        lines.append(result["duplicate_rows"][show_cols].to_string(index=False))
    summary.append(("Duplicate customer_id (extra copies)", result["extra_copies"]))

    # --- 5. Invalid values ---
    lines.append(section("5. INVALID VALUES"))
    for name, rows in invalid_values(df).items():
        lines.append(f"\n{name}: {len(rows)}")
        if len(rows) > 0:
            lines.append(rows.to_string(index=False))
        summary.append((name, len(rows)))

    # --- 6. Categorical validity ---
    lines.append(section("6. CATEGORICAL VALIDITY (account_status)"))
    lines.append(f"Allowed: {ALLOWED_STATUSES}")
    status_counts = categorical_check(df["account_status"], ALLOWED_STATUSES)
    lines.append(status_counts.to_string())
    totals = status_counts.groupby(level="category").sum()
    lines.append("\nTotal per category:")
    lines.append(totals.to_string())
    summary.append(("account_status fixable (case/spaces)", int(totals.get("fixable", 0))))
    summary.append(("account_status invalid", int(totals.get("invalid", 0))))

    # --- Summary ---
    lines.append(section("SUMMARY OF ISSUES"))
    summary_table = pd.DataFrame(summary, columns=["issue", "rows_affected"])
    lines.append(summary_table.to_string(index=False))

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    df = load_raw_data()
    report = build_quality_report(df)
    print(report)
    path = save_report(report, "data_quality_report.txt")
    print(f"Report saved to: {path}")