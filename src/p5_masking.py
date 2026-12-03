"""Part 5: Mask PII so the data can be shared safely."""
import pandas as pd

from src.config import CLEANED_DATA_PATH, DATE_PATTERN
from src.p2_pii_detection import detect_emails, detect_phones, hidden_pii_scan
from src.utils import save_csv, save_report, section

MASK = "***"

INCOME_BAND = 50_000  # width of each income range, in dollars


# --- One function per PII type. Inputs are CLEANED values (never empty). ---

def mask_name(name):
    """'John' -> 'J***'"""
    return name[0] + MASK


def mask_email(email):
    """'john.doe@gmail.com' -> 'j***@gmail.com'"""
    local_part, domain = email.split("@", 1)
    return local_part[0] + MASK + "@" + domain


def mask_phone(phone):
    """'555-123-4567' -> '***-***-4567'"""
    return "***-***-" + phone[-4:]


def mask_address(address):
    """'12 Main Street, Springfield' -> '[MASKED ADDRESS]'"""
    return "[MASKED ADDRESS]"


def mask_dob(date_of_birth):
    """'1985-03-15' -> '1985-**-**'"""
    return date_of_birth[:4] + "-**-**"


def mask_income(income):
    """117447.43 -> '100k-150k' (the exact amount becomes a range)"""
    lower = int(income // INCOME_BAND) * INCOME_BAND
    upper = lower + INCOME_BAND
    return f"{lower // 1000}k-{upper // 1000}k"


# Which mask to use for each PII column (customer_id stays: it's needed to join data)
MASK_RULES = {
    "first_name": mask_name,
    "last_name": mask_name,
    "email": mask_email,
    "phone": mask_phone,
    "date_of_birth": mask_dob,
    "address": mask_address,
    "income": mask_income,
}


def load_cleaned_data(path=CLEANED_DATA_PATH):
    """Load the cleaned CSV from Part 4 (empty dq_flags come back as NaN, so refill '')."""
    df = pd.read_csv(path)
    df["dq_flags"] = df["dq_flags"].fillna("")
    return df


def mask_dataframe(df):
    """Return a masked COPY of df. Empty values stay empty."""
    masked = df.copy()
    for col, mask_func in MASK_RULES.items():
        masked[col] = masked[col].map(mask_func, na_action="ignore")
    return masked


def leak_check(masked):
    """Count real PII still visible in the masked data. Every count should be 0."""
    checks = {
        "real emails (Part 2 detector)": (detect_emails(masked["email"]) == "valid").sum(),
        "real phones (Part 2 detector)": detect_phones(masked["phone"]).isin(["standard", "other format"]).sum(),
        "emails/phones hidden in other columns": hidden_pii_scan(masked)["found"].sum(),
        "full first names": (~masked["first_name"].str.fullmatch(r".\*\*\*", na=True)).sum(),
        "full last names": (~masked["last_name"].str.fullmatch(r".\*\*\*", na=True)).sum(),
        "full dates of birth": masked["date_of_birth"].str.match(DATE_PATTERN, na=False).sum(),
        "real addresses": (masked["address"].notnull() & (masked["address"] != "[MASKED ADDRESS]")).sum(),
        "exact incomes": pd.to_numeric(masked["income"], errors="coerce").notnull().sum(),
    }
    return pd.DataFrame({"check": list(checks), "leaks": [int(v) for v in checks.values()]})


# Customers shown in the before/after sample: a clean row, a fixed phone,
# a missing email, a blanked date of birth and a missing phone
SAMPLE_IDS = [1, 197, 181, 148, 137]


def describe_masking_rules():
    """One line per masked column, using each mask function's docstring as the example."""
    rows = [
        {"column": col, "function": func.__name__, "example": func.__doc__}
        for col, func in MASK_RULES.items()
    ]
    return pd.DataFrame(rows)


def before_after(cleaned, masked, customer_id):
    """Side-by-side table of one customer's PII columns before and after masking."""
    row = cleaned.index[cleaned["customer_id"] == customer_id][0]
    cols = list(MASK_RULES)
    return pd.DataFrame({
        "before": cleaned.loc[row, cols],
        "after": masked.loc[row, cols],
    })


def build_masked_sample(cleaned, masked):
    """Return the masked_sample.txt report as text."""
    leaks = leak_check(masked)
    lines = []

    # --- Header ---
    lines.append("MASKED SAMPLE (before / after)")
    lines.append(f"Source file: {CLEANED_DATA_PATH.name}")
    lines.append(f"Generated:   {pd.Timestamp.now():%Y-%m-%d %H:%M:%S}")
    lines.append(f"Rows masked: {len(masked)}   Total leaks found: {leaks['leaks'].sum()}")

    # --- 1. Rules ---
    lines.append(section("1. MASKING RULES"))
    lines.append(describe_masking_rules().to_string(index=False))
    lines.append("\nNot masked: customer_id (needed to join data), account_status,")
    lines.append("created_date, dq_flags (no PII). Empty values stay empty.")

    # --- 2. Sample ---
    lines.append(section(f"2. BEFORE / AFTER FOR {len(SAMPLE_IDS)} CUSTOMERS"))
    for customer_id in SAMPLE_IDS:
        lines.append(f"\nCustomer {customer_id}:")
        lines.append(before_after(cleaned, masked, customer_id).to_string())

    # --- 3. Leak check ---
    lines.append(section("3. LEAK CHECK ON ALL ROWS (every count should be 0)"))
    lines.append(leaks.to_string(index=False))

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    cleaned = load_cleaned_data()
    masked = mask_dataframe(cleaned)

    csv_path = save_csv(masked, "customers_masked.csv")
    report = build_masked_sample(cleaned, masked)
    print(report)
    report_path = save_report(report, "masked_sample.txt")

    print(f"Masked data saved to: {csv_path}")
    print(f"Masked sample saved to: {report_path}")
