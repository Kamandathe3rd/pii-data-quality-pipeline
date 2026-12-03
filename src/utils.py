"""Shared helpers used by more than one part of the project."""
from datetime import datetime

import pandas as pd

from src.config import KNOWN_DATE_FORMATS, OUTPUT_DIR


def parse_date(value):
    """Try each known date format. Return a datetime, or None if none fit."""
    if pd.isnull(value):
        return None
    text = str(value).strip()
    for fmt in KNOWN_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue  # this format didn't fit - try the next one
    return None


def save_report(text, filename, output_dir=OUTPUT_DIR):
    """Write a text report into the output folder and return its path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    path.write_text(text, encoding="utf-8")
    return path


def section(title):
    """Return a title with a line of '=' under it, for text reports."""
    return f"\n\n{title}\n{'=' * len(title)}"


def current_date():
    """Today's date at midnight, so comparisons ignore the time of day."""
    return pd.Timestamp.today().normalize()


def age_in_years(birth_dates, on_date):
    """Age in years on a given date (365.25 days per year allows for leap years)."""
    return (on_date - birth_dates).dt.days / 365.25


def save_csv(df, filename, output_dir=OUTPUT_DIR):
    """Write a DataFrame as CSV into the output folder and return its path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    df.to_csv(path, index=False)
    return path
