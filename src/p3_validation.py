"""Part 3: Validate the data against the business rules using Pandera."""
import pandas as pd
import pandera.pandas as pa
from pandera import Check

from src.config import (
    NAME_PATTERN, NAME_LENGTH, ADDRESS_LENGTH, ALLOWED_STATUSES,
    EMAIL_PATTERN, PHONE_STANDARD_PATTERN,
    DATE_FORMAT, DATE_PATTERN, MAX_AGE, MAX_INCOME,
    RAW_DATA_PATH, PII_COLUMNS,
)
from src.p1_profiling import load_raw_data, value_pattern
from src.utils import current_date, age_in_years, save_report, section


# --- Custom checks: each takes a column and returns True/False per row ---

def to_date(series):
    """Strictly read YYYY-MM-DD text as dates; anything else becomes NaT."""
    return pd.to_datetime(series, format=DATE_FORMAT, errors="coerce")


def is_real_date(series):
    """True where the value is a real calendar date in YYYY-MM-DD."""
    return to_date(series).notnull()


def has_valid_age(series):
    """True where age is 0 to MAX_AGE. Unreadable dates pass here (is_real_date catches them)."""
    dates = to_date(series)
    age = age_in_years(dates, current_date())
    return dates.isnull() | age.between(0, MAX_AGE)


def is_not_in_future(series):
    """True where the date is today or earlier. Unreadable dates pass here."""
    dates = to_date(series)
    return dates.isnull() | (dates <= current_date())


def build_schema():
    """Return the Pandera schema: one entry per column with its rules."""
    name_checks = [
        Check.str_length(*NAME_LENGTH),
        Check.str_matches(NAME_PATTERN),
    ]

    date_checks = [
        Check.str_matches(DATE_PATTERN),
        Check(is_real_date, error="must be a real calendar date"),
    ]

    return pa.DataFrameSchema(
        {
            "customer_id": pa.Column(int, [Check.gt(0)], unique=True),
            "first_name": pa.Column(str, name_checks),
            "last_name": pa.Column(str, name_checks),
            "email": pa.Column(str, [Check.str_matches(EMAIL_PATTERN)], nullable=True),
            "phone": pa.Column(str, [Check.str_matches(PHONE_STANDARD_PATTERN)], nullable=True),
            "date_of_birth": pa.Column(str, date_checks + [
                Check(has_valid_age, error=f"age must be 0-{MAX_AGE}"),
            ]),
            "address": pa.Column(str, [Check.str_length(*ADDRESS_LENGTH)]),
            "income": pa.Column(float, [
                Check.ge(0),
                Check.le(MAX_INCOME),
            ], nullable=True),
            "account_status": pa.Column(str, [Check.isin(ALLOWED_STATUSES)]),
            "created_date": pa.Column(str, date_checks + [
                Check(is_not_in_future, error="must not be in the future"),
            ]),
        },
        strict=True,  # fail if the file has extra, unexpected columns
    )


def validate(df, schema):
    """Check every rule on every row. Return a table of failures (empty = all passed)."""
    try:
        schema.validate(df, lazy=True)
        return pd.DataFrame(columns=["column", "check", "failure_case", "index"])
    except pa.errors.SchemaErrors as err:
        failures = err.failure_cases
        return failures.sort_values(["column", "index"]).reset_index(drop=True)


def join_unique(values):
    """Turn ['phone', 'email', 'phone'] into 'email, phone'."""
    return ", ".join(sorted(set(values)))


def summarise_by_rule(failures):
    """One line per (column, rule) with how many failures it has."""
    return failures.groupby(["column", "check"]).size().reset_index(name="failures")


def summarise_by_row(df, failures):
    """One line per failing row: its customer_id, number of failures and columns."""
    per_row = failures.dropna(subset=["index"]).copy()
    per_row["index"] = per_row["index"].astype(int)
    summary = per_row.groupby("index").agg(
        failures=("check", "size"),
        failed_columns=("column", join_unique),
    )
    summary.insert(0, "customer_id", df.loc[summary.index, "customer_id"].values)
    return summary.reset_index(names="row")


def describe_rules(schema):
    """One line per column listing every rule in the schema."""
    rows = []
    for name, column in schema.columns.items():
        rules = [f"type {column.dtype}"]
        rules.append("may be empty" if column.nullable else "required")
        if column.unique:
            rules.append("unique")
        rules += [check.error for check in column.checks]
        rows.append({"column": name, "rules": "; ".join(rules)})
    return pd.DataFrame(rows)


def hide_pii(column, value):
    """Show PII as its shape (9 = digit, A = letter); show other values as they are."""
    if column in PII_COLUMNS and column != "customer_id":
        return value_pattern(value)
    return value


def build_validation_report(df, source_name=RAW_DATA_PATH.name):
    """Validate df and return the full validation report as text."""
    schema = build_schema()
    failures = validate(df, schema)
    by_rule = summarise_by_rule(failures)
    by_row = summarise_by_row(df, failures)
    passing = len(df) - len(by_row)
    file_level = int(failures["index"].isnull().sum())

    lines = []

    # --- Header ---
    lines.append("VALIDATION RESULTS (Pandera)")
    lines.append(f"Source file: {source_name}")
    lines.append(f"Generated:   {pd.Timestamp.now():%Y-%m-%d %H:%M:%S}")
    lines.append(f"RESULT: {'PASS' if failures.empty else 'FAIL'}")
    lines.append("Note: PII values are shown as shapes (9 = digit, A = letter).")

    # --- 1. Summary ---
    lines.append(section("1. SUMMARY"))
    lines.append(f"Rows checked:                 {len(df)}")
    lines.append(f"Rows passing every rule:      {passing} ({passing / len(df) * 100:.1f}%)")
    lines.append(f"Rows failing at least 1 rule: {len(by_row)}")
    lines.append(f"Total failures:               {len(failures)}")
    lines.append(f"Rules broken:                 {len(by_rule)}")
    lines.append(f"File-level failures:          {file_level}")

    # --- 2. Rules ---
    lines.append(section("2. RULES CHECKED"))
    lines.append(describe_rules(schema).to_string(index=False))

    # --- 3. By rule ---
    lines.append(section("3. FAILURES BY RULE"))
    lines.append(by_rule.to_string(index=False) if len(by_rule) else "None")

    # --- 4. By customer ---
    lines.append(section("4. FAILURES BY CUSTOMER (row = position in file, from 0)"))
    lines.append(by_row.to_string(index=False) if len(by_row) else "None")

    # --- 5. Detail ---
    lines.append(section("5. FAILURE DETAIL"))
    detail = failures.dropna(subset=["index"]).copy()
    if len(detail):
        detail["index"] = detail["index"].astype(int)
        detail["customer_id"] = df.loc[detail["index"], "customer_id"].values
        detail["value"] = [
            hide_pii(col, val) for col, val in zip(detail["column"], detail["failure_case"])
        ]
        detail = detail.sort_values(["customer_id", "column"])
        lines.append(detail[["customer_id", "column", "check", "value"]].to_string(index=False))
    else:
        lines.append("None")

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    df = load_raw_data()
    report = build_validation_report(df)
    print(report)
    path = save_report(report, "validation_results.txt")
    print(f"Report saved to: {path}")