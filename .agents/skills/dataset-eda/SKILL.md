---
name: dataset-eda
description: >-
  Inspect, validate, and summarize tabular, text, or image datasets during hackathons.
  Use before preprocessing or training any ML model to catch missing values, leakage,
  imbalance, and data quality issues.
---

# Dataset Inspection & EDA

## Steps
1. **Inspect Schema & Volume**: Row/column counts, data types, memory footprint, and target column definition.
2. **Check Data Quality**: Count missing values, exact duplicates, constant columns, invalid ranges, and malformed dates/strings.
3. **Inspect Target Distribution**: For classification check class imbalance; for regression check skew and extreme outliers.
4. **Check Leakage Risks**: Flag IDs, timestamps, future-derived columns, or duplicates split across train/test.
5. **Explore Key Relationships**: Compute summary statistics, correlations, and domain-meaningful groupbys/plots.
6. **Document Findings**: Save a concise summary (top issues, cleaning rules, candidate features) without committing raw datasets to Git.

## Verification
- Confirm raw data stays ignored by `.gitignore`.
- Every cleaning decision traces back to an observed data issue.
