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

# Date formats we know how to read, tried in this order
KNOWN_DATE_FORMATS = [
    "%Y-%m-%d",    # 1992-02-22  (the standard)
    "%m/%d/%Y",    # 12/18/1995
    "%d-%m-%Y",    # 21-04-1964
    "%B %d, %Y",   # March 25, 1972
]

# Business-rule limits from the assignment
MAX_AGE = 150
MAX_INCOME = 10_000_000

# The only values allowed in account_status
ALLOWED_STATUSES = ["active", "inactive", "suspended"]