# Methods

## Overview

ZeBRA_open implements a retrospective risk modeling framework for predicting future documentation of a pre-specified clinical target (for example, an ICD-10 defined condition) from longitudinal electronic health record (EHR) data.

Core design principles:

- Strict temporal cutting to prevent label leakage
- Channel-wise modeling (Dx, Rx, Proc)
- Dual embedding strategy (binary presence and odds-ratio embedding)
- Stacked ensemble architecture using gradient boosting

This document summarizes the implemented methodology. Formal derivations and attribution theory are maintained in associated publications and, for Λ-OR, in the public `lambda_or` repository.

## Prediction task

For each patient $x$, a screening index time $t_0$ is defined. The model estimates the probability that the target condition will be documented within a future prediction window. Separate models can be trained for different horizons.

## Temporal windows

Each patient record is partitioned into four windows:

- Observation window: historical data prior to $t_0$ used for feature extraction
- Horizon window: gap between $t_0$ and start of prediction window to prevent leakage
- Prediction window: interval in which first target occurrence defines case status
- Confidence window: additional target-free buffer for controls

This structure supports temporally valid retrospective risk estimation.

## Data channels

Three EHR channels are modeled independently:

- Dx: diagnostic codes
- Rx: prescription codes
- Proc: procedural codes

Each channel produces two embeddings per patient:

1. Binary presence embedding
2. Odds-ratio embedding

## Binary presence embedding

Let $C_j$ denote the vocabulary of codes (including hierarchical prefixes) for channel $j$.

For patient $x$, define:

$$
x^{presence}_{j,i}(x) =
\begin{cases}
1 & \text{if code } c_i \in C_j \text{ appears in the observation window} \\
0 & \text{otherwise}
\end{cases}
$$

Hierarchical prefixes are included to allow generalization across code granularities. Prefix lengths are channel-specific. This yields a high-dimensional sparse binary feature vector per channel.

## Odds-ratio embedding

### Code-level odds ratios

Using a training subset (the code inference set), we compute channel-specific odds ratios:

$$
OR_j(c) =
\left(
\frac{P(c \mid \text{case})}{P(c \mid \text{control})}
\right)^3
$$

Cubing increases dynamic range and separation between discriminative and non-discriminative codes.

### Patient-level OR vector

For patient $x$, let $W_j(x)$ denote observed codes in the observation window. The OR vector is:

$$
x^{OR}_j = \{ OR_j(c) : c \in W_j(x) \}
$$

### 12-dimensional aggregated embedding

Each patient’s OR vector is mapped to a 12-dimensional embedding using aggregation operators:

1. mean  
2. max  
3. sum  
4. standard deviation  
5. range  
6. geometric mean  
7. coefficient of variation  
8. mean × std  
9. mean × range  
10. mean + std  
11. geometric mean × range  
12. $\sqrt{\text{geomean} \times \text{sum}}$

This yields a compact, modality-specific representation.

## Model architecture

ZeBRA is a stacked ensemble of LightGBM models.

### Base models

For each channel $j \in \{Dx, Rx, Proc\}$ and embedding type $k \in \{presence, OR\}$:

$$
\mathcal{P}_{j,k}(x) = f^{base}_{j,k}(x^k_j)
$$

Six base classifiers are trained independently.

### Final model

The outputs of the six base models, along with demographic variables (for example, age and sex), are used to train a final LightGBM classifier:

$$
\mathcal{P}(x) = f^{final}(\{\mathcal{P}_{j,k}(x)\} \cup \text{demographics})
$$

This stacked architecture preserves modality structure while limiting parameter growth and improving robustness under sparsity and population shift.

## Training procedure

1. Eligible patients are split into training and validation cohorts (commonly 66/34).
2. The training set is further split into:
   - an odds-ratio estimation subset
   - a model fitting subset

This prevents circularity in odds-ratio computation. Stratified sampling is used to preserve class balance.

## Evaluation

Typical evaluation includes:

- Area Under the ROC Curve (AUC)
- Sensitivity and specificity
- Positive and negative predictive value
- Likelihood ratios

Confidence intervals for AUC can be computed using the Mann–Whitney U statistic equivalence. Bootstrap resampling can be used for empirical stability assessment.

## Attribution and Λ-OR

Feature attribution in large observational datasets is complicated by label noise and large-sample inflation of naive effect sizes.

The Lambda-Odds Ratio (Λ-OR) provides a misclassification-corrected odds ratio estimator with ridge-regularized inversion of a noisy contingency table. Λ-OR is implemented and maintained in a separate repository:

- https://github.com/zeroknowledgediscovery/lambda_or

ZeBRA_open may interface with Λ-OR outputs for post-hoc attribution analysis. Formal derivations and variance corrections are maintained in the dedicated repository.

## Scope

ZeBRA_open is a research implementation of the retrospective modeling framework described above. Production deployment infrastructure, regulatory validation pipelines, and operational integrations are out of scope for this repository.
