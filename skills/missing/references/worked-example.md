# Worked Example: ML Model Comparison Gate

## 1. Initial Assessment (`missing assess --format json`)
- **Claim:** Model B outperforms Model A on latency-adjusted accuracy on WidgetBench v2.
- **Root Truth:** `UNKNOWN`
- **Status:** `ABSTAIN_MISSING_PREREQUISITES`
- **Hard Unknowns:** `["data_parity"]`
- **Minimal Hitting Sets:**
  1. `["data_parity", "hw_matched_bench"]`
  2. `["data_parity", "hw_flops_proxy"]`
- **Top Ranked Acquisition:**
  - `act_verify_split` (`corpus_query`): `EVSI/cost = 6.96` (cost `1.0`, targets `data_parity`)

## 2. Acquire Missing Split Receipt
```bash
missing acquire --node data_parity --outcome SATISFIED \
  --source widgetbench_v2_split_manifest.json \
  --summary "Verified identical 10,000-sample test split SHA-256."
```

## 3. Re-evaluate (`missing answer`)
- **Status:** `CONDITIONALLY_ANSWERABLE`
- **Answer:** Model B achieves +2.4 Macro-F1 over Model A on WidgetBench v2 at 1.18x throughput.
- **Parameterized Assumption:** `[hw_matched_bench] Assumes Model A and Model B were timed on equivalent GPU SKUs.`
