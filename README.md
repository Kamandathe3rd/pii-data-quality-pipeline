# PII Detection & Data Quality Validation Pipeline

A Python pipeline that profiles a messy fintech customer file, detects and scores PII,
validates it with **Pandera**, cleans it, masks the PII, and reports on every step,
all with **one command**.

AmaliTech Data Engineering mini project.

## Results at a glance

| Metric | Value |
|---|---|
| Rows in / out | 220 / 220 (no rows deleted) |
| Validation pass rate | **63.6% → 81.8%** (same Pandera schema before and after) |
| Validation failures | 95 → 40 (all 40 remaining are flagged in `dq_flags`) |
| Values fixed / flagged | 32 / 72 |
| PII columns | 8 of 10 (5 rated HIGH risk) |
| PII leaks after masking | **0** (8 automated checks) |
| Pipeline run time | about 0.5 seconds |

## Project structure

```
pii-data-quality-pipeline/
├── README.md
├── reflection.md              # Part 7: reflection & governance
├── requirements.txt           # pinned versions
├── .gitignore
├── data/
│   └── raw/                   # put customers_raw.csv here (NOT committed: contains PII)
├── src/
│   ├── config.py              # paths, schema, rules, patterns, limits (one source of truth)
│   ├── utils.py               # shared helpers: dates, ages, saving reports and CSVs
│   ├── p1_profiling.py        # Part 1: data quality profiling
│   ├── p2_pii_detection.py    # Part 2: PII detection and risk scoring
│   ├── p3_validation.py       # Part 3: Pandera validator
│   ├── p4_cleaning.py         # Part 4: cleaning + before/after validation
│   ├── p5_masking.py          # Part 5: PII masking + leak check
│   └── pipeline.py            # Part 6: end-to-end pipeline
├── output/                    # all deliverables (generated)
└── logs/                      # pipeline.log (generated, NOT committed)
```

## Requirements

- Windows, macOS or Linux
- **Python 3.11 or newer** (developed and tested on Python 3.14.8)
- Libraries (pinned in `requirements.txt`): **pandas 3.1.2**, **pandera 0.36.0**

## Setup (Windows, PowerShell)

```powershell
git clone https://github.com/Kamandathe3rd/pii-data-quality-pipeline.git
cd pii-data-quality-pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Then copy the input file to `data\raw\customers_raw.csv`.
The raw file is excluded from Git on purpose, because it contains PII.

## How to run

**Everything (recommended):**

```powershell
python -m src.pipeline
echo $LASTEXITCODE    # 0 = SUCCESS, 1 = FAILED
```

**One part at a time** (always from the project folder, always with `-m`):

| Command | Writes |
|---|---|
| `python -m src.p1_profiling` | `output/data_quality_report.txt` |
| `python -m src.p2_pii_detection` | `output/pii_detection_report.txt` |
| `python -m src.p3_validation` | `output/validation_results.txt` |
| `python -m src.p4_cleaning` | `output/customers_cleaned.csv`, `output/cleaning_log.txt` |
| `python -m src.p5_masking` | `output/customers_masked.csv`, `output/masked_sample.txt` (needs Part 4's output) |

> Close any output CSV that is open in Excel before running. Windows locks open files,
> which causes a `PermissionError`.

## Pipeline steps

| # | Step | What it does |
|---|---|---|
| 1 | Load | Reads the raw CSV; stops early if expected columns are missing |
| 2 | Profile | Completeness, types, formats, uniqueness, invalid values, categories |
| 3 | Detect PII | PII catalogue, email/phone regex, combination risk, risk scores, hidden-PII scan |
| 4 | Validate | Pandera schema on the raw data; failures by rule and by customer |
| 5 | Clean + re-validate | Fix, flag or keep each value; re-runs the same validator to prove the result |
| 6 | Mask + leak check | Masks PII; **quality gate**: the masked file is not saved if any PII leaks |
| - | Report (always, even on failure) | `pipeline_execution_report.txt`: status, timings, versions, file freshness |

Each step is timed and logged by one wrapper (`run_step`). The run stops at the first
failure, logs the full traceback to `logs/pipeline.log`, still writes the execution report,
and exits with code 1.

## Design decisions

- **One source of truth.** Patterns, limits and allowed values live in `config.py` and are
  shared by the PII detector, the validator and the cleaner. Shared logic (date parsing,
  age, report saving) lives once in `utils.py`.
- **Cleaning strategy: fix, flag, never delete.** Format problems are fixed. Wrong or
  impossible values are blanked and flagged. Missing values stay empty and are flagged.
  No placeholders are invented. Every row gets a `dq_flags` column.
- **Duplicate IDs.** The first use of an ID is kept; later uses get a new unused ID
  (221-224) and a "confirm with source" flag. They were different people, not copies.
- **Strict validation, flexible cleaning.** The validator only accepts `YYYY-MM-DD`;
  the cleaner reads 4 date formats and converts them.
- **No PII in reports or logs.** Reports show value *shapes* (`999-AAAA-AAA`); the
  cleaning log records actions, never values.

## Validation rules (Pandera)

| Column | Rules |
|---|---|
| `customer_id` | integer, required, unique, > 0 |
| `first_name`, `last_name` | required, 2-50 chars, letters (inner `'` or `-` allowed) |
| `email` | may be empty; valid email format |
| `phone` | may be empty; `XXX-XXX-XXXX` |
| `date_of_birth` | required; `YYYY-MM-DD`; real calendar date; age 0-150 |
| `address` | required; 10-200 chars |
| `income` | may be empty; 0 to 10,000,000 |
| `account_status` | required; `active`, `inactive` or `suspended` |
| `created_date` | required; `YYYY-MM-DD`; real calendar date; not in the future |

## Masking rules

| Column | Before | After |
|---|---|---|
| Names | `John` | `J***` |
| Email | `john.doe@gmail.com` | `j***@gmail.com` |
| Phone | `555-123-4567` | `***-***-4567` |
| Date of birth | `1985-03-15` | `1985-**-**` |
| Address | any | `[MASKED ADDRESS]` |
| Income (addition) | `117447.43` | `100k-150k` |

`customer_id`, `account_status`, `created_date` and `dq_flags` are kept. Empty values stay empty.

## Deliverables

| Deliverable | File | Produced by |
|---|---|---|
| Data quality report | `output/data_quality_report.txt` | `p1_profiling.build_quality_report` |
| PII detection report | `output/pii_detection_report.txt` | `p2_pii_detection.build_pii_report` |
| Validation results | `output/validation_results.txt` | `p3_validation.build_validation_report` |
| Cleaning log | `output/cleaning_log.txt` | `p4_cleaning.build_cleaning_log` |
| Cleaned data | `output/customers_cleaned.csv` | `p4_cleaning.clean_data` |
| Masked data | `output/customers_masked.csv` | `p5_masking.mask_dataframe` |
| Masked sample (before/after) | `output/masked_sample.txt` | `p5_masking.build_masked_sample` |
| Pipeline execution report | `output/pipeline_execution_report.txt` | `pipeline.build_execution_report` |
| Reflection | `reflection.md` | written |
| Python source code | `src/` | - |

## Known limitations

- The email regex is simplified (it covers realistic mistakes, not every valid address).
- Title Case changes names like McDonald to `Mcdonald`.
- An ambiguous date such as `01/02/2000` is read as month/day.
- Rules that compare with today's date (age, future dates) can give different counts on different days.
- Masked data is **not** anonymous: initial, birth year, email domain, last 4 digits and `customer_id` could still be combined with other data.

## Privacy note

The input data is synthetic training data. `data/raw/` is never committed. `customers_cleaned.csv`
and the "before" column of `masked_sample.txt` still contain (synthetic) PII because the brief asks
for them as deliverables. In a real project they would stay in secure storage, and only
`customers_masked.csv` would be shared.
