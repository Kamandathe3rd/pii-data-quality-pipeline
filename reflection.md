# Reflection: PII Detection & Data Quality Pipeline

## 1. Top 5 data quality issues

| # | Issue | What I found | How I fixed it | Impact if left |
|---|---|---|---|---|
| 1 | Duplicate customer IDs | IDs 31, 57, 61 and 64 were each used by **two different people** (0 exact duplicate rows). Their emails ended in 165, 169, 201 and 202, exactly the IDs missing from the file. | Kept the first use, gave the repeats new IDs (221-224) and flagged them "confirm with source". | Looking up a customer by ID could return the wrong person's account. |
| 2 | Impossible and out-of-range values | 8 impossible dates (`2024-02-30`, `13/40/2026`, `not-a-date`), 8 birth dates giving an age over 150 or in the future, 4 negative incomes and 4 incomes over $10M. | Blanked and flagged. I did not guess (for example, I did not turn -15,292 into 15,292). | The 4 huge incomes pushed the **mean to about $873K** while the **median was about $127K**. Any analysis would have been wrong. |
| 3 | Inconsistent formats | 8 non-standard phones (4 fixable like `(796) 800-5240`, 4 junk like `555-CALL-NOW`), 4 birth dates like `March 25, 1972`, 8 names in the wrong case, 4 statuses in capitals. | Normalised to `XXX-XXX-XXXX`, `YYYY-MM-DD`, Title Case and lowercase. Junk was flagged. | Searches and joins silently miss records written a different way. |
| 4 | Hidden whitespace | 12 values in 4 rows such as `"  Mark  "` and `" suspended "`, invisible in Excel. | `strip()` as the first cleaning step. | On its own it caused 12 validation failures. |
| 5 | Missing and placeholder values | 21 empty cells across 5 columns (one was the text `N/A`) and 3 fake addresses (`1 A St`). | Left empty and flagged in a `dq_flags` column. No placeholders. | A placeholder like `"Unknown"` or `0` looks like real data and can even pass validation. |

Apart from the duplicate IDs, every bad row was at row 132 or later, which points to one bad batch import rather than random errors.

I chose to **fix, flag, and never delete**. Deleting every failing row would have thrown away 80 customers (36%), most of them over a single bad field. Result: the validation pass rate went from **63.6% to 81.8%**, failures from **95 to 40**, with **32 values fixed, 72 flagged and 0 rows deleted**. All 40 remaining failures are "required but empty" values, and every one of them is flagged.

## 2. Risk assessment

The file is high risk: **8 of 10 columns** hold PII or sensitive data, **1,739 values** in total. I scored each column as *sensitivity weight x share of customers exposed*. Date of birth (3.00), income (2.95), address (2.93), email (2.89) and phone (2.89) are **HIGH**, names are MEDIUM and `customer_id` is LOW.

The bigger danger is **combinations**. One email on its own is a nuisance, but **211 customers (96%)** had name + date of birth + address together, which is enough for identity theft. 208 could receive a phishing email that uses their real name, and **191 (87%)** had a full profile including income, so a fraudster could target the richest customers first. All 212 valid emails also contained the customer's name, so the email is a second copy of the name.

For customers, a leak means fraud, phishing and SIM-swap attacks. For the company it means lost trust, and under data protection laws such as GDPR or South Africa's POPIA, possible fines and the duty to report the breach.

## 3. Masking trade-offs: utility vs privacy

Each mask keeps one small useful piece and hides the rest:

| Column | Kept | Still useful for |
|---|---|---|
| Names | first letter (`J***`) | sorting, greetings |
| Email | domain (`j***@gmail.com`) | "how many customers use gmail?" |
| Phone | last 4 digits | support calls: "your number ending 4567?" |
| Date of birth | year | age-group analysis |
| Address | nothing | - |
| Income | 50k band (my addition) | income distribution |

I banded income instead of hiding it because Part 2 rated it HIGH, but the distribution is still useful. The smallest band still holds 16 people, so a band does not point to one person. A leak check that reuses my Part 2 detectors found **0 leaks** in 8 checks, and the pipeline refuses to save the masked file if it ever finds one.

The honest limit: **masked is not anonymous**. Initial + birth year + email domain + last 4 digits + `customer_id` could still narrow someone down if combined with another dataset. Next time I would replace `customer_id` with a random token and share only the columns a team actually needs. Also, `customers_cleaned.csv` and the "before" column of `masked_sample.txt` still contain PII. That is acceptable here because the data is synthetic and the brief asks for them, but in a real company those files would stay in secure storage and never go to GitHub.

## 4. Validation strategy

I used **Pandera** with one schema covering all 10 columns. On the raw data it found 95 failures across 17 rules, including my own custom checks for "real calendar date", "age 0-150" and "not in the future". All patterns and limits live in `config.py`, so the PII detector, the validator and the cleaner always use the same definition of a valid email or name. Running the **same** validator before and after cleaning is what proves the cleaning worked. My profiling, PII detection and validation also agreed on the same rows, which gave me confidence the checks were correct.

Design choices: email, phone and income are allowed to be empty ("valid format if present"), the name rule allows `'` and `-` so O'Brien and Mary-Jane pass, and validation is strict (`YYYY-MM-DD` only) while cleaning is flexible (it reads 4 date formats).

Limits: the email regex is simplified, Title Case turns McDonald into `Mcdonald`, an ambiguous date like `01/02/2000` is read as month/day, age uses 365.25 days per year, and date rules depend on the day you run them (one "future" date stopped failing between 2 and 3 December).

## 5. Production operations

`python -m src.pipeline` runs all 6 steps in about half a second. Each step is timed and logged to `logs/pipeline.log` with full tracebacks, the run stops at the first failure, the execution report shows which output files were **not** updated, and the exit code is 0 for success and 1 for failure.

This was tested for real: one run failed with a `PermissionError` because `customers_cleaned.csv` was open in Excel. The pipeline stopped cleanly, the log named the exact file, and I closed it and re-ran.

**Scheduling:** I would run it daily, after the source data arrives. In Airflow, each of the 6 steps would become a task, so a failed step can be retried on its own. Windows Task Scheduler or cron would also work for a single script.

**What I would add:** an email or Slack alert when the exit code is 1, a retry for temporary errors such as file locks, failing the run if the pass rate drops below a threshold (for example 80%), writing outputs to a temporary file and then renaming them so a failed run never leaves half-written files, keeping data in secure storage instead of Git, and `pytest` unit tests for the cleaning and masking functions.

## 6. Lessons learned

1. **Indentation is structure in Python.** Three times my code ran silently wrong or failed with a `NameError` because a block was indented inside another (repeated output, a nested `def`, functions placed after `return`). Now I check PyCharm's Structure view (Alt + 7) after pasting code.
2. **Remove duplication as soon as it appears.** The pattern labelling, age formula, date parsing and report headings each live in one shared function. My last review flagged duplicated logic, and this time I fixed it as I went.
3. **Investigate before deleting.** The duplicate IDs looked like copies, but they were different people. `drop_duplicates()` would have silently lost 4 customers.
4. **Prove it, don't claim it.** Breaking the data on purpose, re-running the same validator and scanning for leaks turned "I think it works" into numbers I can show.
5. **Reports can leak too.** My reports show value shapes such as `999-AAAA-AAA` instead of real values, because a PII report should not contain the PII it describes.
