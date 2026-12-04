# ILD validation performance in UKHC

Dataset: `ukhc_edw_pace_tst`.

## Target definitions

1. **No SNOMED (NOSNOMED):** A positive target is defined using only ICD-10-CM codes marking ILD.
2. **SNOMED:** A positive target is defined using the same ILD ICD-10-CM codes plus a narrowly selected set of SNOMED codes for ILD.
3. **SNOMED Plus (SNOMEDPLUS):** A positive target is defined using the same ILD ICD-10-CM codes plus a widely selected set of SNOMED codes for ILD.

## Validation performance

The table combines the rows at FPR = 0.01 (99% specificity) and FPR = 0.05 (95% specificity) from the three screenshots. Prevalence values are those supplied for each target definition. Columns beginning with `expected_` and the `threshold` column are omitted.

| Setting | Prevalence | fpr | tpr | ppv | acc | npv | LR+ | LR- | AUC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| No SNOMED | 4.3% | 0.01 | 0.115 ± 0.008 | 0.341 ± 0.021 | 0.952 ± 0.001 | 0.961 ± 0.000 | 11.488 ± 1.4… | 0.894 ± 0.009 | 0.774 ± 0.007 |
| No SNOMED | 4.3% | 0.05 | 0.303 ± 0.012 | 0.214 ± 0.009 | 0.922 ± 0.002 | 0.968 ± 0.000 | 6.064 ± 0.383 | 0.733 ± 0.013 | 0.774 ± 0.007 |
| SNOMED | 5.3% | 0.01 | 0.105 ± 0.006 | 0.369 ± 0.019 | 0.943 ± 0.001 | 0.952 ± 0.000 | 10.506 ± 1.1… | 0.904 ± 0.007 | 0.756 ± 0.006 |
| SNOMED | 5.3% | 0.05 | 0.278 ± 0.009 | 0.237 ± 0.008 | 0.914 ± 0.001 | 0.959 ± 0.001 | 5.557 ± 0.301 | 0.760 ± 0.010 | 0.756 ± 0.006 |
| SNOMED Plus | 13.0% | 0.01 | 0.092 ± 0.004 | 0.580 ± 0.016 | 0.873 ± 0.001 | 0.879 ± 0.000 | 9.191 ± 0.838 | 0.917 ± 0.004 | 0.746 ± 0.004 |
| SNOMED Plus | 13.0% | 0.05 | 0.256 ± 0.006 | 0.435 ± 0.008 | 0.860 ± 0.002 | 0.895 ± 0.001 | 5.124 ± 0.226 | 0.783 ± 0.007 | 0.746 ± 0.004 |

FPR: false-positive rate; TPR: sensitivity; PPV: positive predictive value; ACC: accuracy; NPV: negative predictive value; LR+/LR-: positive/negative likelihood ratio; AUC: area under the ROC curve.

**Source limitation:** The No SNOMED and SNOMED screenshots truncate the LR+ uncertainty at FPR = 0.01. The visible digits are retained with an ellipsis; missing digits have not been estimated.

## Survival plots at 99% specificity

### No SNOMED

![No SNOMED survival plots at 99% specificity](<ILD_UKHC_NOSNOMED.png>)

### SNOMED

![SNOMED survival plots at 99% specificity](<ILD_UKHC_SNOMED.png>)

### SNOMED Plus

![SNOMED Plus survival plots at 99% specificity](<ILD_UKHC_SNOMEDPLUS.png>)

