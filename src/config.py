"""Central place for file paths and constants used across the project."""
from pathlib import Path

# Project root = the folder that contains src/
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Input and output locations
RAW_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "customers_raw.csv"
OUTPUT_DIR = PROJECT_ROOT / "output"
LOG_DIR = PROJECT_ROOT / "logs"

# The schema the assignment says we should receive: column -> expected type
EXPECTED_TYPES = {
    "customer_id": "integer",
    "first_name": "string",
    "last_name": "string",
    "email": "string",
    "phone": "string",
    "date_of_birth": "date",
    "address": "string",
    "income": "numeric",
    "account_status": "string",
    "created_date": "date",
}

# Column names come from the dictionary above, so they're written only once
EXPECTED_COLUMNS = list(EXPECTED_TYPES)

# The standard "shape" each formatted column should have (9 = digit, A = letter)
STANDARD_FORMATS = {
    "phone": "999-999-9999",
    "date_of_birth": "9999-99-99",
    "created_date": "9999-99-99",
}

# The standard date format, as a strptime format and as a regex
DATE_FORMAT = "%Y-%m-%d"
DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"

# Date formats we know how to read, tried in this order
KNOWN_DATE_FORMATS = [
    DATE_FORMAT,  # 1992-02-22  (the standard)
    "%m/%d/%Y",  # 12/18/1995
    "%d-%m-%Y",  # 21-04-1964
    "%B %d, %Y",  # March 25, 1972
]

# Business-rule limits from the assignment
MAX_AGE = 150
MAX_INCOME = 10_000_000

# The only values allowed in account_status
ALLOWED_STATUSES = ["active", "inactive", "suspended"]

# PII catalogue: which columns hold personal data, what kind, and how sensitive
PII_COLUMNS = {
    "customer_id": {"category": "Indirect identifier", "sensitivity": "Low"},
    "first_name": {"category": "Name", "sensitivity": "Medium"},
    "last_name": {"category": "Name", "sensitivity": "Medium"},
    "email": {"category": "Contact", "sensitivity": "High"},
    "phone": {"category": "Contact", "sensitivity": "High"},
    "date_of_birth": {"category": "Sensitive personal", "sensitivity": "High"},
    "address": {"category": "Sensitive personal", "sensitivity": "High"},
    "income": {"category": "Financial", "sensitivity": "High"},
}

# Regex for a valid email: name part @ domain . extension (2+ letters)
EMAIL_PATTERN = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"

# Regex for phones: the standard format, and any recognisable US phone style
PHONE_STANDARD_PATTERN = r"^\d{3}-\d{3}-\d{4}$"
PHONE_ANY_PATTERN = r"^(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}$"

# Validation rules for text columns (from the assignment's rules table)
NAME_PATTERN = r"^[A-Za-z]+(?:['-][A-Za-z]+)*$"  # letters; inner ' or - allowed
NAME_LENGTH = (2, 50)
ADDRESS_LENGTH = (10, 200)

# The cleaned file written by Part 4 (input to Part 5 masking)
CLEANED_DATA_PATH = OUTPUT_DIR / "customers_cleaned.csv"
