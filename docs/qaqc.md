# qaqc - assay QA/QC

Checks the control samples inserted with routine assays (certified reference materials, blanks and
duplicates), decides which laboratory batches pass, and draws the standard QA/QC charts. Status: **stable**.

## What it checks

| Control | Check | Default rule | Severity |
|---|---|---|---|
| CRM | z-score `(value - certified) / sd` | \|z\| > 2 | warning |
| CRM | z-score | \|z\| > 3 | error (batch fails) |
| CRM | consecutive warnings of the same CRM and element on the same side of the mean | 2 in a row | error (batch fails) |
| CRM | mean bias over all results of a CRM | \|bias\| > 5 % | warning (programme level) |
| CRM | CRM or element without a certified value ("missing standard certificate") | - | error (not scored) |
| CRM | certificate SD zero, negative or missing | - | error (not scored) |
| blank | value as a multiple of the detection limit | > 5 x DL | error (batch fails) |
| blank | optional warning band | > 3 x DL | warning |
| duplicate | HARD `\|a - b\| / (a + b) x 100` (or RD = 2 x HARD) per pair | > limit of the duplicate type | error (batch fails; configurable) |
| duplicate | pairs with mean below 10 x DL | - | not assessed |
| duplicate | pass rate per duplicate type and element | < minimum pass rate | warning (programme level) |
| duplicate | original sample not found in the assay table | - | warning |
| duplicate | sample ID repeated in the assay table (ambiguous original) | - | error |

Every threshold is set in the YAML configuration. The **batch status table** gives one row per batch:
`fail` if it has any error, `warning` if it has warnings only, `pass` otherwise, with the reasons and the number
of CRMs, blanks and duplicates inserted.

Charts (PNG): a control chart per CRM and element (results in analytical sequence, certified value labelled,
±2 SD and ±3 SD lines), a blank chart per element (detection limit and failure threshold, log scale) and a
duplicate scatter per duplicate type and element (log axes, 1:1 line and the precision-limit lines).

## Quick start

```bash
pip install -e .
geotoolkit example-data --out examples/data          # synthetic programme with planted QA/QC failures
geotoolkit qaqc examples/qaqc/config.yaml --out qaqc_report --charts
```

Expected output: 3 failed batches out of 11, each with one error - `B002` (field duplicate, 40 % HARD),
`B003` (CRM `STD-B` Au at +4 SD) and `B004` (blank Au at 70 x DL). The other 8 batches pass. Files written to
`qaqc_report/`: `batch_status.csv`, `issues.csv`, `summary.csv`, `crm_results.csv`, `crm_bias.csv`,
`blank_results.csv`, `duplicate_pairs.csv`, `duplicate_precision.csv` and `charts/*.png`.

## Use it on your own data

Three CSV tables are needed (map your column names under `columns`):

| Table | Standard columns |
|---|---|
| `qaqc` | `batch`, `qc_type`, `qc_name`, `sample_id`, `parent_id` (original of a duplicate), one column per element, optional `order` (analytical sequence) |
| `standards` | `qc_name`, `element`, `certified`, `sd` |
| `assay` | `sample_id`, `batch`, one column per element |

```yaml
columns:
  qaqc: {batch: JOB_NO, qc_type: QC_CATEGORY, qc_name: STANDARD_ID, sample_id: SAMPLE, parent_id: ORIGINAL}
detection_limits: {Au: 0.005, Cu: 0.001}
duplicates:
  types:
    FDUP: {limit_pct: 20, min_pass_rate: 90}
    PDUP: {limit_pct: 10, min_pass_rate: 90}
```

From Python:

```python
from geotoolkit.qaqc import run_qaqc, write_charts
result = run_qaqc(qaqc, standards, assay, elements=["Au", "Cu"], detection_limits={"Au": 0.005, "Cu": 0.001},
                  settings={"crm": {"fail_sd": 3}, "blanks": {"fail_multiple": 10}})
result.batches              # pass / warning / fail per batch with reasons
result.failed_batches()
write_charts(result, "charts")
```

The single checks (`crm_results`, `check_crm`, `blank_results`, `check_blanks`, `duplicate_pairs`,
`assess_pairs`, `check_duplicates`, `batch_status`) and charts (`plot_crm_control`, `plot_blanks`,
`plot_duplicates`) can also be called on their own.

## Errors

Problems in the QC values are issues; a table that cannot be scored at all raises
`geotoolkit.common.DataError` (a `ValueError` subclass).

| Bad input | Result |
|---|---|
| CRM with no certified value in the standards table | issue `crm_no_standard`, severity error, results not scored |
| certificate SD of zero, below zero or empty | issue `crm_invalid_sd`, severity error, results not scored (no infinite z-scores) |
| certified value of zero | bias % is NaN, not infinite |
| the same CRM and element listed twice in the standards table | `DataError` naming the pairs |
| sample ID repeated in the routine assay table | issue `assay_duplicate_sample_id`, severity error; the first row is used for pairing |
| results stored as text (`"<0.01"`) | `DataError` naming the column and example values |
| detection limit zero, negative or not a number | `DataError` |
| missing required column (after the column mapping), empty CSV file | `DataError` naming the columns / file |
| no elements given, or none of them is a column of the QC table | `DataError` |
| empty QC table | empty result tables, no issues |

## Limits

* Values must be numeric in the same units as the certified values and detection limits; convert below-detection
  codes and text such as `<0.005` before loading.
* The analytical sequence is the `order` column or, without it, the file order; the consecutive-warning rule is
  only meaningful when that order is the real laboratory sequence.
* Duplicate precision uses pairwise HARD / RD against a fixed limit; it does not fit precision models
  (e.g. Thompson-Howarth) or test for bias between original and duplicate.
* A failed batch is a flag for review and re-assay decisions; the rules are mechanical and need a geologist's
  judgement (CRM matrix match, grade range, sample type) before results are accepted or rejected.
