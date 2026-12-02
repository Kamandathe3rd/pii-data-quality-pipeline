"""Part 2: Detect personally identifiable information (PII)."""
import pandas as pd

from src.config import (
    RAW_DATA_PATH, PII_COLUMNS, EMAIL_PATTERN, PHONE_STANDARD_PATTERN, PHONE_ANY_PATTERN,
)
from src.p1_profiling import load_raw_data, value_pattern
from src.utils import save_report, section

# PII combinations that let an attacker do real harm: name -> pieces needed
RISK_COMBINATIONS = {
    "Identity theft kit (name + DOB + address)": ["full_name", "date_of_birth", "address"],
    "Phishing target (name + email)": ["full_name", "email"],
    "Scam-call / SIM-swap target (name + phone)": ["full_name", "phone"],
    "Full profile (all PII incl. income)": [
        "full_name", "email", "phone", "date_of_birth", "address", "income",
    ],
}

# Risk scoring: sensitivity weight x share of customers exposed (max score = 3)
SENSITIVITY_WEIGHT = {"Low": 1, "Medium": 2, "High": 3}

# What an attacker could do if each PII column leaked
BREACH_IMPACT = {
    "customer_id": "Links all records of one customer across systems",
    "first_name": "Makes phishing and scam messages look personal",
    "last_name": "With DOB + address, enables identity theft",
    "email": "Phishing, spam, account takeover attempts",
    "phone": "Scam calls, smishing, SIM-swap attacks on 2FA",
    "date_of_birth": "Answers security questions; key to identity theft",
    "address": "Identity theft, mail fraud, physical safety risk",
    "income": "Lets fraudsters target the richest customers",
}


def pii_inventory(df):
    """List each PII column with its category, sensitivity and value count."""
    inventory = pd.DataFrame.from_dict(PII_COLUMNS, orient="index")
    inventory["values_present"] = df[list(PII_COLUMNS)].notnull().sum()
    inventory["pct_of_rows"] = (inventory["values_present"] / len(df) * 100).round(2)
    return inventory


def label_by_patterns(series, patterns):
    """Give each value the label of the FIRST regex it matches.

    patterns: dictionary of label -> regex, checked in order.
    Values that match nothing are 'invalid'; empty values are 'missing'.
    """
    labels = pd.Series("invalid", index=series.index)
    unlabelled = series.notnull()
    for label, pattern in patterns.items():
        matches = unlabelled & series.str.match(pattern, na=False)
        labels[matches] = label
        unlabelled = unlabelled & ~matches
    labels[series.isnull()] = "missing"
    return labels


def detect_emails(series):
    """Label emails as 'valid', 'invalid' or 'missing'."""
    return label_by_patterns(series, {"valid": EMAIL_PATTERN})


def detect_phones(series):
    """Label phones as 'standard', 'other format', 'invalid' or 'missing'."""
    return label_by_patterns(series, {
        "standard": PHONE_STANDARD_PATTERN,
        "other format": PHONE_ANY_PATTERN,
    })


def pii_presence(df):
    """True/False table: does each customer have USABLE PII of each kind?"""
    email_labels = detect_emails(df["email"])
    phone_labels = detect_phones(df["phone"])
    return pd.DataFrame({
        "full_name": df["first_name"].notnull() & df["last_name"].notnull(),
        "email": email_labels == "valid",
        "phone": phone_labels.isin(["standard", "other format"]),
        "date_of_birth": df["date_of_birth"].notnull(),
        "address": df["address"].notnull(),
        "income": df["income"].notnull(),
    })


def combination_risk(df):
    """Count customers who have every piece of each risky PII combination."""
    has = pii_presence(df)
    rows = []
    for name, pieces in RISK_COMBINATIONS.items():
        count = int(has[pieces].all(axis=1).sum())
        rows.append({
            "combination": name,
            "customers": count,
            "pct_of_customers": round(count / len(df) * 100, 2),
        })
    return pd.DataFrame(rows)


def risk_level(score):
    """Turn a risk score (0-3) into HIGH / MEDIUM / LOW."""
    if score >= 2.5:
        return "HIGH"
    if score >= 1.5:
        return "MEDIUM"
    return "LOW"


def risk_assessment(df):
    """Score each PII column: sensitivity x how many customers are exposed."""
    inventory = pii_inventory(df)

    # Usable values: only real emails and phones count, not junk
    usable = inventory["values_present"].copy()
    usable["email"] = int((detect_emails(df["email"]) == "valid").sum())
    usable["phone"] = int(detect_phones(df["phone"]).isin(["standard", "other format"]).sum())

    exposure = usable / len(df)
    score = inventory["sensitivity"].map(SENSITIVITY_WEIGHT) * exposure

    result = pd.DataFrame({
        "sensitivity": inventory["sensitivity"],
        "usable_values": usable,
        "exposed_pct": (exposure * 100).round(2),
        "risk_score": score.round(2),
        "risk_level": score.apply(risk_level),
        "breach_impact": pd.Series(BREACH_IMPACT),
    })
    return result.sort_values("risk_score", ascending=False)


def hidden_pii_scan(df):
    """Search EVERY column for emails or phone numbers in the wrong place."""
    # Same patterns as above, without ^ and $ so they can be found INSIDE text
    searches = {
        "email": EMAIL_PATTERN.strip("^$"),
        "phone": PHONE_ANY_PATTERN.strip("^$"),
    }
    rows = []
    for col in df.columns:
        text = df[col].astype(str)
        for pii_type, pattern in searches.items():
            if col == pii_type:
                continue  # emails belong in 'email', phones in 'phone'
            found = int(text.str.contains(pattern, na=False).sum())
            rows.append({"column": col, "looking_for": pii_type, "found": found})
    return pd.DataFrame(rows)


def email_contains_name(df):
    """True where the part before @ contains the customer's first or last name."""
    local_parts = df["email"].str.split("@").str[0].str.lower()
    results = []
    for local, first, last in zip(local_parts, df["first_name"], df["last_name"]):
        if pd.isnull(local):
            results.append(False)
            continue
        names = [str(n).strip().lower() for n in (first, last) if pd.notnull(n)]
        results.append(any(name in local for name in names))
    return pd.Series(results, index=df.index)


def build_pii_report(df, source_name=RAW_DATA_PATH.name):
    """Run every PII check and return the full report as text."""
    lines = []
    risk = risk_assessment(df)
    overall = "HIGH" if (risk["risk_level"] == "HIGH").any() else "MEDIUM/LOW"

    # --- Header ---
    lines.append("PII DETECTION REPORT")
    lines.append(f"Source file: {source_name}")
    lines.append(f"Generated:   {pd.Timestamp.now():%Y-%m-%d %H:%M:%S}")
    lines.append(f"Customers:   {len(df)}")
    lines.append(f"OVERALL RISK: {overall}")
    lines.append("Note: values are shown as shapes (9 = digit, A = letter) "
                 "so this report does not copy PII.")

    # --- 1. Inventory ---
    lines.append(section("1. PII INVENTORY"))
    inventory = pii_inventory(df)
    lines.append(inventory.to_string())
    lines.append(f"\nPII columns: {len(inventory)} of {df.shape[1]}")
    lines.append(f"Total PII values: {inventory['values_present'].sum()}")

    # --- 2. Emails ---
    lines.append(section("2. EMAIL DETECTION (regex)"))
    lines.append(f"Pattern: {EMAIL_PATTERN}")
    email_labels = detect_emails(df["email"])
    lines.append(email_labels.value_counts().to_string())
    invalid = df.loc[email_labels == "invalid", ["customer_id"]]
    if len(invalid) > 0:
        invalid["email_shape"] = df.loc[invalid.index, "email"].apply(value_pattern)
        lines.append("\nInvalid emails:")
        lines.append(invalid.to_string(index=False))

    # --- 3. Phones ---
    lines.append(section("3. PHONE DETECTION (regex)"))
    lines.append(f"Standard pattern: {PHONE_STANDARD_PATTERN}")
    lines.append(f"Any-style pattern: {PHONE_ANY_PATTERN}")
    phone_labels = detect_phones(df["phone"])
    lines.append(phone_labels.value_counts().to_string())
    odd = df.loc[phone_labels.isin(["other format", "invalid"]), ["customer_id"]]
    if len(odd) > 0:
        odd["phone_shape"] = df.loc[odd.index, "phone"].apply(value_pattern)
        odd["label"] = phone_labels[odd.index]
        lines.append("\nPhones not in the standard format:")
        lines.append(odd.to_string(index=False))

    # --- 4. Combinations ---
    lines.append(section("4. RE-IDENTIFICATION RISK (PII combinations)"))
    lines.append(combination_risk(df).to_string(index=False))

    # --- 5. Risk assessment ---
    lines.append(section("5. RISK ASSESSMENT (score = sensitivity weight x exposure)"))
    lines.append("Weights: Low = 1, Medium = 2, High = 3.  "
                 "Levels: HIGH >= 2.5, MEDIUM >= 1.5, else LOW")
    lines.append(risk.to_string())

    # --- 6. Hidden PII ---
    lines.append(section("6. HIDDEN PII SCAN"))
    scan = hidden_pii_scan(df)
    lines.append(f"{len(scan)} checks run, {scan['found'].sum()} hidden values found")
    if scan["found"].sum() > 0:
        lines.append(scan[scan["found"] > 0].to_string(index=False))
    lines.append(f"Emails that contain the customer's name: {email_contains_name(df).sum()}")

    # --- 7. Recommendations ---
    lines.append(section("7. RECOMMENDATIONS"))
    high_cols = ", ".join(risk.index[risk["risk_level"] == "HIGH"])
    lines.append(f"- Mask before sharing (HIGH): {high_cols}")
    lines.append("- Mask names too: they turn the HIGH columns into targeted attacks")
    lines.append("- Mask the WHOLE part of the email before '@': it repeats the name")
    lines.append("- Never commit or email the raw file; restrict access to the data team")

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    df = load_raw_data()
    report = build_pii_report(df)
    print(report)
    path = save_report(report, "pii_detection_report.txt")
    print(f"Report saved to: {path}")
