# ZeBRA-PH: pulmonary hypertension risk prediction

ZeBRA-PH is a research demonstration for longitudinal pulmonary hypertension risk scoring from routinely collected diagnosis, medication and procedure histories. The interactive workbench uses the native ZeBRA C++ scorer and provides calibrated probability estimates and uncertainty bounds.

## Access the workbench

- **Web application:** https://zebra-ph-gp7m2nymma-ue.a.run.app
- **Public demonstration password:** `ZeBRA_ph#`

Open the application and sign in. Select **Upload / paste JSON** to submit one or more patient histories, **Codes & dates** for structured entry, or **Describe in words (LLM)** to convert a narrative history into structured input. Review the extracted codes and dates before scoring. The LLM performs extraction; ZeBRA calculates risk.

The web application replaces the legacy API invocation in this documentation.

## Input Format

Input is provided as a JSON file containing a list of patient records. Each patient record is represented as a JSON object with the fields below.

- `patient_id` - numeric value, can be deidentified ID.
- `birth_date` - Format: "MM-DD-YYYY". Does not have to be exact date of birth, but has to be approximate enough to estimate patient's age.
- `sex` (required) - "M" and "F" values are accepted.
- `DX_record` - A list of dictionaries, each containing a date of diagnosis in "MM-DD-YYYY" format (`date`), and a diagnostic code in ICD-10 or ICD-9 format (`code`).
- `RX_record` - A list of dictionaries, each containing a date of prescription in "MM-DD-YYYY" format (`date`), and a prescription code in [NDC (National Drug Code) format](https://www.fda.gov/drugs/drug-approvals-and-databases/national-drug-code-directory) (`code`).
- `PROC_record` - A list of dictionaries, each containing a date of procedure in "MM-DD-YYYY" format (`date`), and a procedural code in CPT, HCPCS, or ICD format (`code`).

Dates use MM-DD-YYYY. Each patient requires at least 365 days of diagnosis history; the last diagnosis date is the scoring index. The native model uses a 730-day lookback. Empty medication or procedure lists are accepted.

## Three-patient JSON example

Copy the entire array into **Upload / paste JSON** in the [workbench](https://zebra-ph-gp7m2nymma-ue.a.run.app). These fictional patients illustrate different clinical histories; actual risk ordering has not been verified.

```json
[
  {
    "patient_id": 90001,
    "sex": "M",
    "birth_date": "01-01-1954",
    "DX_record": [
      {"date":"01-15-2024","code":"J84.112"},
      {"date":"07-15-2024","code":"J96.11"},
      {"date":"01-15-2025","code":"J84.112"},
      {"date":"11-15-2025","code":"R06.09"},
      {"date":"11-15-2025","code":"J96.11"}
    ],
    "RX_record": [],
    "PROC_record": [
      {"date":"01-15-2024","code":"71250"},
      {"date":"11-15-2025","code":"93306"}
    ]
  },
  {
    "patient_id": 90002,
    "sex": "F",
    "birth_date": "01-01-1961",
    "DX_record": [
      {"date":"01-15-2024","code":"M06.9"},
      {"date":"07-15-2024","code":"J84.9"},
      {"date":"01-15-2025","code":"R05.3"},
      {"date":"11-15-2025","code":"J84.9"}
    ],
    "RX_record": [],
    "PROC_record": [
      {"date":"07-15-2024","code":"71250"},
      {"date":"01-15-2025","code":"94010"}
    ]
  },
  {
    "patient_id": 90003,
    "sex": "F",
    "birth_date": "01-01-1972",
    "DX_record": [
      {"date":"01-15-2024","code":"I10"},
      {"date":"07-15-2024","code":"J30.9"},
      {"date":"01-15-2025","code":"M17.9"},
      {"date":"11-15-2025","code":"I10"},
      {"date":"11-15-2025","code":"E78.5"}
    ],
    "RX_record": [],
    "PROC_record": [
      {"date":"11-15-2025","code":"80061"}
    ]
  }
]
```

## 25-patient JSON example

This fully synthetic batch is provided for public demonstration of multi-patient scoring. It is not the private native model test fixture. Copy the entire block into the workbench.

<details>
<summary>Expand and copy 25-patient JSON</summary>

```json
[
  {"patient_id":91001,"sex":"M","birth_date":"01-01-1950","DX_record":[{"date":"01-15-2024","code":"J84.112"},{"date":"06-12-2024","code":"J96.11"},{"date":"02-10-2025","code":"R06.09"},{"date":"11-15-2025","code":"J84.112"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"93306"}]},
  {"patient_id":91002,"sex":"F","birth_date":"01-01-1957","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"M06.9"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91003,"sex":"M","birth_date":"01-01-1964","DX_record":[{"date":"01-15-2024","code":"I10"},{"date":"06-12-2024","code":"E78.5"},{"date":"02-10-2025","code":"M17.9"},{"date":"11-15-2025","code":"I10"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"99213"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91004,"sex":"F","birth_date":"01-01-1971","DX_record":[{"date":"01-15-2024","code":"J44.9"},{"date":"06-12-2024","code":"R06.09"},{"date":"02-10-2025","code":"I10"},{"date":"11-15-2025","code":"J44.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91005,"sex":"M","birth_date":"01-01-1978","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"G47.33"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91006,"sex":"F","birth_date":"01-01-1955","DX_record":[{"date":"01-15-2024","code":"J84.112"},{"date":"06-12-2024","code":"J96.11"},{"date":"02-10-2025","code":"R06.09"},{"date":"11-15-2025","code":"J84.112"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"93306"}]},
  {"patient_id":91007,"sex":"M","birth_date":"01-01-1962","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"M06.9"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91008,"sex":"F","birth_date":"01-01-1969","DX_record":[{"date":"01-15-2024","code":"I10"},{"date":"06-12-2024","code":"E78.5"},{"date":"02-10-2025","code":"M17.9"},{"date":"11-15-2025","code":"I10"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"99213"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91009,"sex":"M","birth_date":"01-01-1976","DX_record":[{"date":"01-15-2024","code":"J44.9"},{"date":"06-12-2024","code":"R06.09"},{"date":"02-10-2025","code":"I10"},{"date":"11-15-2025","code":"J44.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91010,"sex":"F","birth_date":"01-01-1953","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"G47.33"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91011,"sex":"M","birth_date":"01-01-1960","DX_record":[{"date":"01-15-2024","code":"J84.112"},{"date":"06-12-2024","code":"J96.11"},{"date":"02-10-2025","code":"R06.09"},{"date":"11-15-2025","code":"J84.112"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"93306"}]},
  {"patient_id":91012,"sex":"F","birth_date":"01-01-1967","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"M06.9"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91013,"sex":"M","birth_date":"01-01-1974","DX_record":[{"date":"01-15-2024","code":"I10"},{"date":"06-12-2024","code":"E78.5"},{"date":"02-10-2025","code":"M17.9"},{"date":"11-15-2025","code":"I10"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"99213"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91014,"sex":"F","birth_date":"01-01-1951","DX_record":[{"date":"01-15-2024","code":"J44.9"},{"date":"06-12-2024","code":"R06.09"},{"date":"02-10-2025","code":"I10"},{"date":"11-15-2025","code":"J44.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91015,"sex":"M","birth_date":"01-01-1958","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"G47.33"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91016,"sex":"F","birth_date":"01-01-1965","DX_record":[{"date":"01-15-2024","code":"J84.112"},{"date":"06-12-2024","code":"J96.11"},{"date":"02-10-2025","code":"R06.09"},{"date":"11-15-2025","code":"J84.112"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"93306"}]},
  {"patient_id":91017,"sex":"M","birth_date":"01-01-1972","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"M06.9"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91018,"sex":"F","birth_date":"01-01-1979","DX_record":[{"date":"01-15-2024","code":"I10"},{"date":"06-12-2024","code":"E78.5"},{"date":"02-10-2025","code":"M17.9"},{"date":"11-15-2025","code":"I10"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"99213"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91019,"sex":"M","birth_date":"01-01-1956","DX_record":[{"date":"01-15-2024","code":"J44.9"},{"date":"06-12-2024","code":"R06.09"},{"date":"02-10-2025","code":"I10"},{"date":"11-15-2025","code":"J44.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91020,"sex":"F","birth_date":"01-01-1963","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"G47.33"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91021,"sex":"M","birth_date":"01-01-1970","DX_record":[{"date":"01-15-2024","code":"J84.112"},{"date":"06-12-2024","code":"J96.11"},{"date":"02-10-2025","code":"R06.09"},{"date":"11-15-2025","code":"J84.112"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"93306"}]},
  {"patient_id":91022,"sex":"F","birth_date":"01-01-1977","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"M06.9"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91023,"sex":"M","birth_date":"01-01-1954","DX_record":[{"date":"01-15-2024","code":"I10"},{"date":"06-12-2024","code":"E78.5"},{"date":"02-10-2025","code":"M17.9"},{"date":"11-15-2025","code":"I10"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"99213"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91024,"sex":"F","birth_date":"01-01-1961","DX_record":[{"date":"01-15-2024","code":"J44.9"},{"date":"06-12-2024","code":"R06.09"},{"date":"02-10-2025","code":"I10"},{"date":"11-15-2025","code":"J44.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]},
  {"patient_id":91025,"sex":"M","birth_date":"01-01-1968","DX_record":[{"date":"01-15-2024","code":"J84.9"},{"date":"06-12-2024","code":"G47.33"},{"date":"02-10-2025","code":"R05.3"},{"date":"11-15-2025","code":"J84.9"}],"RX_record":[],"PROC_record":[{"date":"06-12-2024","code":"94010"},{"date":"11-15-2025","code":"99214"}]}
]
```

</details>

## Example text inputs

Paste any of the following fictional patient histories into the **Describe in words (LLM)** tab. The LLM extracts demographics, clinical codes and approximate dates; review the resulting JSON before scoring. The native ZeBRA model, not the LLM, calculates risk. The labels below indicate intended illustrative risk profiles, not verified model outputs.

### Example 1 — Higher-risk profile

```text
A 72-year-old man. About two years ago he was diagnosed with idiopathic pulmonary fibrosis and underwent chest CT and pulmonary function testing. Eighteen months ago he developed chronic hypoxemic respiratory failure and started home oxygen. About a year ago he was hospitalized for worsening interstitial lung disease and shortness of breath. Six months ago he had another admission for hypoxemia and was prescribed furosemide for peripheral edema. Last month he was seen for progressive exertional dyspnea, chronic respiratory failure and bilateral leg swelling, and underwent echocardiography. He has no documented diagnosis of pulmonary hypertension.
```

### Example 2 — Intermediate-risk profile

```text
A 65-year-old woman. About two years ago she was diagnosed with rheumatoid arthritis and hypertension. Eighteen months ago she developed a persistent cough and was diagnosed with rheumatoid arthritis-associated interstitial lung disease following chest CT. About a year ago she underwent pulmonary function testing and was prescribed mycophenolate. Six months ago she had an outpatient visit for exertional shortness of breath. Last month she returned for follow-up of interstitial lung disease and hypertension. She has not required supplemental oxygen and has no documented pulmonary hypertension.
```

### Example 3 — Lower-risk profile

```text
A 54-year-old woman. About two years ago she was diagnosed with essential hypertension and started amlodipine. Eighteen months ago she was treated for seasonal allergic rhinitis. About a year ago she was seen for knee osteoarthritis and prescribed topical diclofenac. Six months ago she had a routine outpatient visit for hypertension and hyperlipidemia and started atorvastatin. Last month she returned for hypertension follow-up and lipid testing. She has no known chronic lung disease, heart failure or pulmonary hypertension.
```

All examples include a diagnosis history spanning more than one year and omit an existing PH diagnosis. Approximate dates are resolved at extraction time. Actual risk ordering and probabilities must be checked by running the examples through the deployed model.

## Interpreting results

The native output distinguishes the uncalibrated `predicted_risk` score from calibrated `probability`, `probability_lower` and `probability_upper`. The examples are illustrative and not validated predictions.

## Research use

Use fictional or appropriately authorized de-identified data only. Do not upload protected health information or identifiable clinical notes to this public demonstration. Narrative extraction may send text to an external LLM service. The workbench is not a clinical decision support system or medical device and is not intended for diagnosis or treatment.
