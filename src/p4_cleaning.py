"""Part 4: Clean the data - fix what we can, flag what we can't, never delete rows."""
import re

import pandas as pd
from src.config import (
    NAME_PATTERN, NAME_LENGTH, EMAIL_PATTERN, PHONE_ANY_PATTERN,
    DATE_FORMAT, MAX_AGE, ADDRESS_LENGTH, MAX_INCOME, ALLOWED_STATUSES, EXPECTED_COLUMNS, RAW_DATA_PATH,
)
from src.p1_profiling import load_raw_data
from src.p3_validation import build_schema, validate, summarise_by_row, summarise_by_rule
from src.utils import (
    parse_date, current_date, age_in_years, save_report, save_csv, section,
)

# Text columns that may contain stray spaces
TEXT_COLUMNS = [
    "first_name", "last_name", "email", "phone", "date_of_birth",
    "address", "account_status", "created_date",
]


def record(log, df, mask, column, action, kind):
    """Add one log entry per row where mask is True.

    kind is "fixed" (value corrected) or "flagged" (problem we couldn't fix).
    """
    for row in df.index[mask]:
        log.append({
            "row": row,
            "customer_id": df.at[row, "customer_id"],
            "column": column,
            "action": action,
            "kind": kind,
        })


def trim_spaces(df, log):
    """Remove spaces at the start and end of every text value."""
    for col in TEXT_COLUMNS:
        trimmed = df[col].str.strip()
        changed = df[col].notnull() & (trimmed != df[col])
        record(log, df, changed, col, "trimmed spaces", "fixed")
        df[col] = trimmed


def flag_missing(df, log):
    """Flag values that were ALREADY empty in the source (we don't fill them in)."""
    for col in EXPECTED_COLUMNS:
        record(log, df, df[col].isnull(), col, "missing in source", "flagged")


def clean_names(df, log):
    """Blank and flag invalid names, then put the valid ones in Title Case."""
    for col in ["first_name", "last_name"]:
        is_valid = (
                df[col].str.match(NAME_PATTERN, na=False)
                & df[col].str.len().between(*NAME_LENGTH)
        )
        invalid = df[col].notnull() & ~is_valid
        record(log, df, invalid, col, "invalid name removed", "flagged")
        df.loc[invalid, col] = None

        titled = df[col].str.title()
        changed = df[col].notnull() & (titled != df[col])
        record(log, df, changed, col, "converted to Title Case", "fixed")
        df[col] = titled


def normalize_phone(value):
    """Return a real phone number as XXX-XXX-XXXX, or None if it isn't one."""
    if pd.isnull(value) or not re.match(PHONE_ANY_PATTERN, str(value)):
        return None
    digits = re.sub(r"\D", "", str(value))  # keep only the digits
    digits = digits[-10:]  # drop a leading country code 1
    return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"


def clean_contacts(df, log):
    """Lowercase emails and normalise phones; blank and flag invalid ones."""
    # Email
    lowered = df["email"].str.lower()
    changed = df["email"].notnull() & (lowered != df["email"])
    record(log, df, changed, "email", "converted to lowercase", "fixed")
    df["email"] = lowered

    invalid = df["email"].notnull() & ~df["email"].str.match(EMAIL_PATTERN, na=False)
    record(log, df, invalid, "email", "invalid email removed", "flagged")
    df.loc[invalid, "email"] = None

    # Phone
    normalised = df["phone"].apply(normalize_phone)
    fixed = normalised.notnull() & (normalised != df["phone"])
    invalid = df["phone"].notnull() & normalised.isnull()
    record(log, df, fixed, "phone", "normalised to XXX-XXX-XXXX", "fixed")
    record(log, df, invalid, "phone", "invalid phone removed", "flagged")
    df["phone"] = normalised


def normalize_date(value):
    """Return a date in any known format as YYYY-MM-DD, or None if it isn't a real date."""
    parsed = parse_date(value)
    if parsed is None:
        return None
    return parsed.strftime(DATE_FORMAT)


def clean_dates(df, log):
    """Convert dates to YYYY-MM-DD; blank and flag impossible or out-of-range ones."""
    for col in ["date_of_birth", "created_date"]:
        converted = df[col].apply(normalize_date)
        fixed = converted.notnull() & (converted != df[col])
        invalid = df[col].notnull() & converted.isnull()
        record(log, df, fixed, col, "converted to YYYY-MM-DD", "fixed")
        record(log, df, invalid, col, "impossible date removed", "flagged")
        df[col] = converted

    today = current_date()

    # Date of birth must give an age between 0 and MAX_AGE
    dob = pd.to_datetime(df["date_of_birth"], format=DATE_FORMAT)
    age = age_in_years(dob, today)
    bad_age = dob.notnull() & ~age.between(0, MAX_AGE)
    record(log, df, bad_age, "date_of_birth", f"age outside 0-{MAX_AGE} removed", "flagged")
    df.loc[bad_age, "date_of_birth"] = None

    # An account can't be created in the future
    created = pd.to_datetime(df["created_date"], format=DATE_FORMAT)
    future = created > today
    record(log, df, future, "created_date", "future date removed", "flagged")
    df.loc[future, "created_date"] = None


def clean_address(df, log):
    """Blank and flag addresses that are too short or too long to be real."""
    bad = df["address"].notnull() & ~df["address"].str.len().between(*ADDRESS_LENGTH)
    record(log, df, bad, "address", "placeholder address removed", "flagged")
    df.loc[bad, "address"] = None


def clean_income(df, log):
    """Blank and flag incomes below 0 or above MAX_INCOME."""
    bad = (df["income"] < 0) | (df["income"] > MAX_INCOME)
    record(log, df, bad, "income", "income out of range removed", "flagged")
    df.loc[bad, "income"] = None


def clean_status(df, log):
    """Lowercase allowed statuses; blank and flag anything else."""
    lowered = df["account_status"].str.lower()
    is_allowed = lowered.isin(ALLOWED_STATUSES)

    invalid = df["account_status"].notnull() & ~is_allowed
    record(log, df, invalid, "account_status", "unknown status removed", "flagged")

    changed = is_allowed & (lowered != df["account_status"])
    record(log, df, changed, "account_status", "converted to lowercase", "fixed")

    df["account_status"] = lowered.where(is_allowed)


def fix_duplicate_ids(df, log):
    """Keep the first use of each customer_id; give later repeats a new, unused ID."""
    repeated = df["customer_id"].duplicated(keep="first")
    next_id = df["customer_id"].max() + 1
    for row in df.index[repeated]:
        old_id = df.at[row, "customer_id"]
        action = f"duplicate ID {old_id} reassigned to {next_id} (confirm with source)"
        record(log, df, df.index == row, "customer_id", action, "flagged")
        df.at[row, "customer_id"] = next_id
        next_id += 1


def add_flag_column(df, log):
    """Add a dq_flags column listing every flagged problem in each row."""
    flagged = pd.DataFrame(log, columns=["row", "column", "action", "kind"])
    flagged = flagged[flagged["kind"] == "flagged"]
    text = flagged["column"] + ": " + flagged["action"]
    per_row = text.groupby(flagged["row"]).agg("; ".join)
    df["dq_flags"] = per_row.reindex(df.index, fill_value="")


def clean_data(df):
    """Run every cleaning step on a COPY of df. Returns (cleaned df, change log)."""
    df = df.copy()
    log = []
    trim_spaces(df, log)
    flag_missing(df, log)  # must run BEFORE other steps blank any values
    clean_names(df, log)
    clean_contacts(df, log)
    clean_dates(df, log)
    clean_address(df, log)
    clean_income(df, log)
    clean_status(df, log)
    fix_duplicate_ids(df, log)
    add_flag_column(df, log)
    return df, pd.DataFrame(log)


def validation_summary(df):
    """Validate the data columns of df; return (failures table, summary numbers)."""
    failures = validate(df[EXPECTED_COLUMNS], build_schema())
    failing_rows = summarise_by_row(df, failures)
    summary = {
        "rows": len(df),
        "failures": len(failures),
        "rows_failing": len(failing_rows),
        "rows_passing": len(df) - len(failing_rows),
        "pass_rate_pct": round((len(df) - len(failing_rows)) / len(df) * 100, 1),
    }
    return failures, summary


def compare_before_after(raw, cleaned):
    """Run the Part 3 validator on raw and cleaned data and compare the results."""
    before_failures, before = validation_summary(raw)
    after_failures, after = validation_summary(cleaned)
    comparison = pd.DataFrame({"before": before, "after": after})
    comparison["change"] = comparison["after"] - comparison["before"]
    return comparison, before_failures, after_failures


def build_cleaning_log(raw, cleaned, log, source_name=RAW_DATA_PATH.name):
    """Return the cleaning log report as text (actions only - no PII values)."""
    comparison, _, after_failures = compare_before_after(raw, cleaned)
    fixed = log[log["kind"] == "fixed"]
    flagged = log[log["kind"] == "flagged"]
    flagged_rows = int((cleaned["dq_flags"] != "").sum())

    lines = []

    # --- Header ---
    lines.append("CLEANING LOG")
    lines.append(f"Source file: {source_name}")
    lines.append(f"Generated:   {pd.Timestamp.now():%Y-%m-%d %H:%M:%S}")
    lines.append(f"Rows in: {len(raw)}   Rows out: {len(cleaned)}   Rows deleted: {len(raw) - len(cleaned)}")
    lines.append("Note: this log records actions only, never the old or new PII values.")

    # --- 1. Strategy ---
    lines.append(section("1. STRATEGY"))
    lines.append("- Fix values that have the right meaning but the wrong format:")
    lines.append("  spaces, name case, email case, phone format, date format, status case.")
    lines.append("- Blank and FLAG values that are wrong or impossible (we never guess or invent).")
    lines.append("- Values missing in the source stay empty and are FLAGGED (no placeholders).")
    lines.append("- Duplicate customer_id: first use kept, repeats get a new unused ID + flag.")
    lines.append("- No rows are deleted. Column dq_flags lists every flagged problem per row.")

    # --- 2. Before vs after ---
    lines.append(section("2. VALIDATION BEFORE vs AFTER (same Pandera schema)"))
    lines.append(comparison.to_string(float_format="{:g}".format))

    # --- 3. Totals ---
    lines.append(section("3. TOTALS"))
    lines.append(f"Values fixed:   {len(fixed)}")
    lines.append(f"Values flagged: {len(flagged)}")
    lines.append(f"Rows with at least one flag: {flagged_rows} of {len(cleaned)}")
    lines.append(f"Rows with no flags:          {len(cleaned) - flagged_rows}")

    # --- 4. Changes by type ---
    lines.append(section("4. CHANGES BY TYPE"))
    by_type = log.groupby(["kind", "column", "action"]).size().reset_index(name="rows")
    lines.append(by_type.to_string(index=False))

    # --- 5. Remaining failures ---
    lines.append(section("5. FAILURES REMAINING AFTER CLEANING (all flagged)"))
    remaining = summarise_by_rule(after_failures)
    lines.append(remaining.to_string(index=False) if len(remaining) else "None")

    # --- 6. Full log ---
    lines.append(section("6. EVERY CHANGE (customer_id = ID in the raw file)"))
    full = log.sort_values(["row", "column"])[["row", "customer_id", "column", "action", "kind"]]
    lines.append(full.to_string(index=False))

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raw = load_raw_data()
    cleaned, log = clean_data(raw)

    csv_path = save_csv(cleaned, "customers_cleaned.csv")
    report = build_cleaning_log(raw, cleaned, log)
    print(report)
    report_path = save_report(report, "cleaning_log.txt")

    print(f"Cleaned data saved to: {csv_path}")
    print(f"Cleaning log saved to: {report_path}")
