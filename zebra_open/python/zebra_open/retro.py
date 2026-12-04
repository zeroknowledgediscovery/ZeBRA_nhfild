#!/usr/bin/env python3
"""
zebra_retro.py

Public ZeBRA-style retrospective pipeline:
- Build retrospective cohorts with strict temporal cutting:
    * Cases: cut features at t0 = first_target_date - (horizon + inference_window)
    * Controls: cut features at t0 = end_of_data - (horizon + inference_window + prediction_window + confidence_window)
- Enforce inclusion/exclusion windows (visibility rules):
    * Must have >= observation_window before t0
    * Cases: target must occur within [t0 + horizon, t0 + horizon + prediction_window]
            and no target occurs in [t0 - observation_window, t0] (anti-leakage)
    * Controls: must have no target in [t0 - observation_window, t0 + horizon + prediction_window + confidence_window]
- Train ZeBRA stack:
    * Presence vectors with hierarchical code prefixes 
    * Cubed odds-ratio dictionary  and 12-dim OR embedding via Ak
    * Six base models (Dx/Rx/Px) × (presence/OR) + final model on their risk outputs + demographics 
- Split: 66/34 train/val; inside train 60/40 for OR inference vs model fitting 
- Evaluate out-of-sample ROC/AUC on held-out validation; save ROC plot.

Input JSON schema (flexible):
Each patient record can be a dict with:
  - "patient_id" or "id"
  - "sex" or "gender" (optional)
  - "dob" (optional, ISO date)
  - "age" (optional numeric)
  - event channels (any of these keys accepted):
        Dx: "dx" or "diagnoses"
        Rx: "rx" or "medications"
        Px: "px" or "procedures"
    Each channel is a list of events with at least:
        - "code" (string)
        - "date" or "t" or "time" (ISO date or ISO datetime)
You may provide JSON Lines (one patient per line) or a JSON list.

NOTE:
- LightGBM is preferred. If unavailable, falls back to sklearn HistGradientBoostingClassifier.
- Enterprise hooks are marked clearly; keep them proprietary by not filling in those implementations here.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime, date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple, Set

import numpy as np

from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.preprocessing import OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer

import joblib

# Plotting (optional)
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _try_make_gbm(random_state: int = 0):
    """
    Prefer LightGBM (closest to described method). Fall back to sklearn.
    """
    try:
        import lightgbm as lgb  # type: ignore
        return ("lgbm", lgb.LGBMClassifier(
            n_estimators=600,
            learning_rate=0.03,
            num_leaves=31,
            subsample=0.85,
            colsample_bytree=0.85,
            reg_lambda=1.0,
            min_child_samples=20,
            random_state=random_state,
            n_jobs=-1
        ))
    except Exception:
        from sklearn.ensemble import HistGradientBoostingClassifier
        return ("sklearn_hgb", HistGradientBoostingClassifier(
            max_depth=6,
            learning_rate=0.08,
            max_iter=300,
            random_state=random_state
        ))


def parse_iso_date(s: str) -> date:
    # Accept YYYY-MM-DD, full ISO datetime, or MM-DD-YYYY (generator output)
    s = str(s).strip()
    if not s:
        raise ValueError("empty date")
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except Exception:
        pass
    # generator: "MM-DD-YYYY"
    try:
        return datetime.strptime(s, "%m-%d-%Y").date()
    except Exception:
        pass
    # last resort: try first 10 chars as YYYY-MM-DD
    return datetime.strptime(s[:10], "%Y-%m-%d").date()

def load_patients(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        txt = f.read().strip()
    if not txt:
        return []
    if txt[0] == "[":
        arr = json.loads(txt)
        if not isinstance(arr, list):
            raise ValueError("JSON list expected at top-level.")
        return arr
    # JSONL
    out = []
    for line in txt.splitlines():
        line = line.strip()
        if not line:
            continue
        out.append(json.loads(line))
    return out


def norm_patient_id(p: Dict[str, Any]) -> str:
    return str(p.get("patient_id", p.get("id", ""))).strip()

def get_patient_id(p):
    return norm_patient_id(p)

def get_channel_events(p: Dict[str, Any], channel: str) -> List[Tuple[str, date]]:
    """
    channel: "dx" | "rx" | "px"

    Accepts multiple key variants, including the ZeBRA pilot-style schema:
      - DX_record / RX_record / PROC_record (each event has {"date": "...", "code": "..."})
    """
    key_map = {
        "dx": ["dx", "diagnoses", "Dx", "DX", "DX_record", "Dx_record", "diagnosis", "Diagnosis"],
        "rx": ["rx", "medications", "Rx", "RX", "RX_record", "Rx_record"],
        "px": ["px", "procedures", "Px", "PX", "proc", "PROC", "PROC_record", "Proc_record"],
    }
    keys = key_map[channel]
    evs = None
    for k in keys:
        if k in p and isinstance(p[k], list):
            evs = p[k]
            break
    if evs is None:
        return []

    out: List[Tuple[str, date]] = []
    for e in evs:
        if not isinstance(e, dict):
            continue
        code = str(e.get("code", "")).strip()
        if not code:
            continue
        t = e.get("date", e.get("t", e.get("time", None)))
        if t is None:
            continue
        try:
            d = parse_iso_date(str(t))
        except Exception:
            continue
        out.append((code, d))
    out.sort(key=lambda x: x[1])
    return out

def patient_span(p: Dict[str, Any]) -> Optional[Tuple[date, date]]:
    all_dates: List[date] = []
    for ch in ("dx", "rx", "px"):
        all_dates.extend([d for _, d in get_channel_events(p, ch)])
    if not all_dates:
        return None
    return (min(all_dates), max(all_dates))


def load_code_list(path: str) -> Set[str]:
    codes: Set[str] = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # allow csv-ish
            for tok in line.split(","):
                tok = tok.strip()
                if tok:
                    codes.add(tok)
    return codes


def any_target_in_range(events: List[Tuple[str, date]], target_codes: Set[str], lo: date, hi: date) -> bool:
    # inclusive range [lo, hi]
    for c, d in events:
        if d < lo:
            continue
        if d > hi:
            break
        if c in target_codes:
            return True
    return False


def first_target_date(p: Dict[str, Any], target_codes: Set[str]) -> Optional[date]:
    best = None
    for ch in ("dx", "rx", "px"):
        for c, d in get_channel_events(p, ch):
            if c in target_codes:
                best = d if best is None else min(best, d)
                break
    return best


def prefixes_for_code(code: str, lengths: List[int]) -> Set[str]:
    out = set()
    for L in lengths:
        if len(code) >= L:
            out.add(code[:L])
    out.add(code)
    return out


@dataclass
class PrefixScheme:
    dx_lengths: List[int]
    rx_lengths: List[int]
    px_lengths: List[int]

    def lengths_for(self, channel: str) -> List[int]:
        if channel == "dx":
            return self.dx_lengths
        if channel == "rx":
            return self.rx_lengths
        if channel == "px":
            return self.px_lengths
        raise ValueError(channel)


DEFAULT_PREFIX_SCHEME = PrefixScheme(
    dx_lengths=[1, 2, 3, 5, 6],   # 
    rx_lengths=[3, 4, 5, 8],      # 
    px_lengths=[1, 2, 3, 4, 5],   # 
)


def codes_in_window(p: Dict[str, Any], channel: str, t0: date, obs_days: int) -> List[str]:
    lo = t0 - timedelta(days=obs_days)
    hi = t0
    evs = get_channel_events(p, channel)
    out: List[str] = []
    lengths = DEFAULT_PREFIX_SCHEME.lengths_for(channel)
    for c, d in evs:
        if d < lo:
            continue
        if d > hi:
            break
        out.extend(list(prefixes_for_code(c, lengths)))
    return out


def build_code_vocab(patients: List[Dict[str, Any]], channel: str, t0_map: Dict[str, date], obs_days: int) -> List[str]:
    vocab: Set[str] = set()
    for p in patients:
        pid = norm_patient_id(p)
        if not pid or pid not in t0_map:
            continue
        for c in codes_in_window(p, channel, t0_map[pid], obs_days):
            vocab.add(c)
    return sorted(vocab)


def presence_vector(p: Dict[str, Any], channel: str, t0: date, obs_days: int, vocab_index: Dict[str, int]) -> np.ndarray:
    vec = np.zeros((len(vocab_index),), dtype=np.float32)
    present = set(codes_in_window(p, channel, t0, obs_days))
    for c in present:
        j = vocab_index.get(c)
        if j is not None:
            vec[j] = 1.0
    return vec


def compute_or_dict(
    patients: List[Dict[str, Any]],
    y: np.ndarray,
    channel: str,
    t0_map: Dict[str, date],
    obs_days: int,
    vocab: List[str],
    eps: float = 1e-6
) -> Dict[str, float]:
    """
    OR_j(c) = ( P(c present | case) / P(c present | control) )^3 
    """
    idx = {c: i for i, c in enumerate(vocab)}
    case_counts = np.zeros((len(vocab),), dtype=np.float64)
    ctrl_counts = np.zeros((len(vocab),), dtype=np.float64)
    n_case = 0
    n_ctrl = 0

    for p, yi in zip(patients, y):
        pid = norm_patient_id(p)
        if not pid or pid not in t0_map:
            continue
        t0 = t0_map[pid]
        present = set(codes_in_window(p, channel, t0, obs_days))
        if yi == 1:
            n_case += 1
            for c in present:
                j = idx.get(c)
                if j is not None:
                    case_counts[j] += 1.0
        else:
            n_ctrl += 1
            for c in present:
                j = idx.get(c)
                if j is not None:
                    ctrl_counts[j] += 1.0

    # probabilities with smoothing
    p_case = (case_counts + eps) / max(1.0, n_case + 2 * eps)
    p_ctrl = (ctrl_counts + eps) / max(1.0, n_ctrl + 2 * eps)
    or_cubed = np.power(p_case / p_ctrl, 3.0)  # cube as described 

    return {c: float(or_cubed[i]) for i, c in enumerate(vocab)}


def ak_12(values: np.ndarray) -> np.ndarray:
    """
    Public, transparent 12-function aggregator vector.
    Enterprise hook: replace with the exact Ak list used internally (SDC2 in the PDF references this list).
    """
    if values.size == 0:
        return np.zeros((12,), dtype=np.float32)

    x = values.astype(np.float64)
    x_sorted = np.sort(x)
    n = x_sorted.size

    def q(p: float) -> float:
        if n == 1:
            return float(x_sorted[0])
        pos = p * (n - 1)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if lo == hi:
            return float(x_sorted[lo])
        w = pos - lo
        return float((1 - w) * x_sorted[lo] + w * x_sorted[hi])

    mean = float(x.mean())
    std = float(x.std(ddof=0))
    m3 = float(((x - mean) ** 3).mean())
    skew = 0.0 if std <= 1e-12 else float(m3 / (std ** 3))

    feats = np.array([
        float(n),                # count
        float(x.sum()),          # sum
        mean,                    # mean
        std,                     # std
        float(x.min()),          # min
        float(x.max()),          # max
        q(0.10),                 # q10
        q(0.25),                 # q25
        q(0.50),                 # median
        q(0.75),                 # q75
        q(0.90),                 # q90
        skew,                    # skew
    ], dtype=np.float32)
    return feats


def or_embedding_vector(
    p: Dict[str, Any],
    channel: str,
    t0: date,
    obs_days: int,
    or_dict: Dict[str, float]
) -> np.ndarray:
    vals: List[float] = []
    for c in set(codes_in_window(p, channel, t0, obs_days)):
        v = or_dict.get(c)
        if v is not None:
            vals.append(v)
    return ak_12(np.array(vals, dtype=np.float32))


def get_demographics_row(p: Dict[str, Any], t0: date) -> Dict[str, Any]:
    sex = p.get("sex", p.get("gender", None))
    if sex is not None:
        sex = str(sex).strip().lower()

    age = p.get("age", None)

    # Support common DOB fields
    dob = p.get("dob", None)
    birth_date = p.get("birth_date", None)  # generator field
    dob_val = dob if dob is not None else birth_date

    if age is None and dob_val is not None:
        try:
            dob_d = parse_iso_date(str(dob_val))
            age = (t0 - dob_d).days / 365.25
        except Exception:
            age = None

    return {
        "age": None if age is None else float(age),
        "sex": None if sex in (None, "", "unknown", "u") else sex,
    }


@dataclass
class RetroParams:
    observation_days: int
    inference_days: int
    horizon_days: int
    prediction_days: int
    confidence_days: int


def make_retro_labels_and_t0(
    patients: List[Dict[str, Any]],
    target_codes: Set[str],
    params: RetroParams,
) -> Tuple[List[Dict[str, Any]], np.ndarray, Dict[str, date], Dict[str, str]]:
    """
    Returns:
      - eligible patients (subset)
      - labels y (1 case, 0 control)
      - t0_map (patient_id -> t0 cut date)
      - role map: patient_id -> "case"/"control" (debugging)
    """
    elig: List[Dict[str, Any]] = []
    ys: List[int] = []
    t0_map: Dict[str, date] = {}
    role: Dict[str, str] = {}

    for p in patients:
        pid = norm_patient_id(p)
        if not pid:
            continue

        span = patient_span(p)
        if span is None:
            continue
        start_d, end_d = span

        t_target = first_target_date(p, target_codes)

        if t_target is not None:
            # CASE: cut before target appears
            t0 = t_target - timedelta(days=(params.horizon_days + params.inference_days))

            # inclusion: need enough history for observation window before t0
            if t0 - timedelta(days=params.observation_days) < start_d:
                continue

            # anti-leakage: no target in observation window up to t0
            for ch in ("dx", "rx", "px"):
                evs = get_channel_events(p, ch)
                if any_target_in_range(evs, target_codes, t0 - timedelta(days=params.observation_days), t0):
                    break
            else:
                # target must occur in prediction window after horizon
                lo = t0 + timedelta(days=params.horizon_days)
                hi = lo + timedelta(days=params.prediction_days)
                if not (lo <= t_target <= hi):
                    continue

                elig.append(p)
                ys.append(1)
                t0_map[pid] = t0
                role[pid] = "case"
        else:
            # CONTROL: cut before end of data
            # Need space for horizon + prediction + confidence after t0.
            buffer_days = params.horizon_days + params.inference_days + params.prediction_days + params.confidence_days
            t0 = end_d - timedelta(days=buffer_days)

            # inclusion: need enough history for observation window before t0
            if t0 - timedelta(days=params.observation_days) < start_d:
                continue

            # control must be target-free from start of observation through end of confidence window
            lo = t0 - timedelta(days=params.observation_days)
            hi = t0 + timedelta(days=params.horizon_days + params.prediction_days + params.confidence_days)
            has_target = False
            for ch in ("dx", "rx", "px"):
                evs = get_channel_events(p, ch)
                if any_target_in_range(evs, target_codes, lo, hi):
                    has_target = True
                    break
            if has_target:
                continue

            elig.append(p)
            ys.append(0)
            t0_map[pid] = t0
            role[pid] = "control"

    return elig, np.array(ys, dtype=np.int32), t0_map, role



def build_retro_cohort(
    patients: List[Dict[str, Any]],
    target_codes: Set[str],
    params: RetroParams,
    max_controls: int = 0,
    *,
    random_state: int = 0,
) -> Tuple[List[Dict[str, Any]], np.ndarray, Dict[str, date]]:
    """
    Build the retrospective cohort used for training and validation.

    Returns:
      - eligible patients (subset of input)
      - labels y (1 case, 0 control) aligned to eligible patients
      - t0_map (patient_id -> t0 cut date)

    Notes:
      - Uses the same eligibility and temporal-cut rules as make_retro_labels_and_t0().
      - If max_controls > 0, down-samples controls after eligibility filtering while keeping all cases.
    """
    elig, y, t0_map, role = make_retro_labels_and_t0(patients, target_codes, params)

    if max_controls and max_controls > 0:
        rs = np.random.RandomState(random_state)
        idx_cases = np.where(y == 1)[0]
        idx_ctrls = np.where(y == 0)[0]

        if len(idx_ctrls) > max_controls:
            keep_ctrls = rs.choice(idx_ctrls, size=max_controls, replace=False)
        else:
            keep_ctrls = idx_ctrls

        keep_idx = np.concatenate([idx_cases, keep_ctrls])
        keep_idx.sort()

        elig = [elig[i] for i in keep_idx]
        y = y[keep_idx]

        # t0_map already contains only eligible ids; it remains valid.

    return elig, y, t0_map

def stack_features(
    patients: List[Dict[str, Any]],
    t0_map: Dict[str, date],
    obs_days: int,
    vocabs: Dict[str, List[str]],
    or_dicts: Dict[str, Dict[str, float]],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, List[Dict[str, Any]]]:
    """
    Build feature blocks. If a channel is absent (empty vocab / missing OR dict), returns an (n,0) array for that block.
    """
    n = len(patients)

    dx_vocab = vocabs.get("dx", []) or []
    rx_vocab = vocabs.get("rx", []) or []
    px_vocab = vocabs.get("px", []) or []

    dx_idx = {c: i for i, c in enumerate(dx_vocab)}
    rx_idx = {c: i for i, c in enumerate(rx_vocab)}
    px_idx = {c: i for i, c in enumerate(px_vocab)}

    dx_or_dict = or_dicts.get("dx", {})
    rx_or_dict = or_dicts.get("rx", {})
    px_or_dict = or_dicts.get("px", {})

    X_dx_p: List[np.ndarray] = []
    X_rx_p: List[np.ndarray] = []
    X_px_p: List[np.ndarray] = []
    X_dx_or: List[np.ndarray] = []
    X_rx_or: List[np.ndarray] = []
    X_px_or: List[np.ndarray] = []
    demo_rows: List[Dict[str, Any]] = []

    for p_ in patients:
        pid = norm_patient_id(p_)
        t0 = t0_map[pid]

        # Presence
        X_dx_p.append(presence_vector(p_, "dx", t0, obs_days, dx_idx) if dx_vocab else np.zeros((0,), dtype=np.float32))
        X_rx_p.append(presence_vector(p_, "rx", t0, obs_days, rx_idx) if rx_vocab else np.zeros((0,), dtype=np.float32))
        X_px_p.append(presence_vector(p_, "px", t0, obs_days, px_idx) if px_vocab else np.zeros((0,), dtype=np.float32))

        # OR-embeddings (12-dim if channel exists, else empty)
        X_dx_or.append(or_embedding_vector(p_, "dx", t0, obs_days, dx_or_dict) if dx_vocab else np.zeros((0,), dtype=np.float32))
        X_rx_or.append(or_embedding_vector(p_, "rx", t0, obs_days, rx_or_dict) if rx_vocab else np.zeros((0,), dtype=np.float32))
        X_px_or.append(or_embedding_vector(p_, "px", t0, obs_days, px_or_dict) if px_vocab else np.zeros((0,), dtype=np.float32))

        demo_rows.append(get_demographics_row(p_, t0))

    def vstack0(rows: List[np.ndarray]) -> np.ndarray:
        if not rows:
            return np.zeros((0, 0), dtype=np.float32)
        if rows[0].size == 0:
            return np.zeros((n, 0), dtype=np.float32)
        return np.vstack(rows)

    return (
        vstack0(X_dx_p),
        vstack0(X_rx_p),
        vstack0(X_px_p),
        vstack0(X_dx_or),
        vstack0(X_rx_or),
        vstack0(X_px_or),
        demo_rows
    )


def fit_base_models(
    X_dx_p, X_rx_p, X_px_p,
    X_dx_or, X_rx_or, X_px_or,
    y_train: np.ndarray,
    random_state: int = 0
):
    """
    Fit base models for any non-empty feature blocks.

    For DX-only cohorts, rx_presence/px_presence will be empty (0 columns) and
    will be skipped automatically.

    Returns a dict with:
      - "_order": list of model block names in the order used for stacking
      - per-block entries: {name: {kind, model}}
    """
    blocks = [
        ("dx_presence", X_dx_p),
        ("rx_presence", X_rx_p),
        ("px_presence", X_px_p),
        ("dx_or", X_dx_or),
        ("rx_or", X_rx_or),
        ("px_or", X_px_or),
    ]

    models: Dict[str, Any] = {"_order": []}
    for name, X in blocks:
        if X is None:
            continue
        if getattr(X, "ndim", 0) != 2:
            continue
        if X.shape[1] == 0:
            # No features for this block (common for rx/px presence on DX-only data)
            continue
        kind, clf = _try_make_gbm(random_state=random_state)
        clf.fit(X, y_train)
        models[name] = {"kind": kind, "model": clf}
        models["_order"].append(name)

    if len(models["_order"]) == 0:
        raise RuntimeError("No non-empty feature blocks available to train base models.")

    return models


def predict_base(models, X_dx_p, X_rx_p, X_px_p, X_dx_or, X_rx_or, X_px_or) -> np.ndarray:
    """
    Predict base risk scores for the trained base models, stacked in the
    same order used during fitting.

    Returns: (n, k) where k = number of trained base models.
    """
    X_map = {
        "dx_presence": X_dx_p,
        "rx_presence": X_rx_p,
        "px_presence": X_px_p,
        "dx_or": X_dx_or,
        "rx_or": X_rx_or,
        "px_or": X_px_or,
    }

    order = models.get("_order", [])
    out = []
    for name in order:
        X = X_map.get(name)
        if X is None or X.shape[1] == 0:
            # Should not happen if fit/predict use the same schema, but keep safe.
            continue
        clf = models[name]["model"]
        p1 = clf.predict_proba(X)[:, 1]
        out.append(p1.reshape(-1, 1))

    if len(out) == 0:
        raise RuntimeError("No base predictions produced (all blocks empty at predict time).")

    return np.hstack(out).astype(np.float32)



def fit_final_model(base_scores: np.ndarray, demo_rows: List[Dict[str, Any]], y: np.ndarray, random_state: int = 0):
    """
    Final model takes base_scores + demographics (age, sex).
    """
    # Prepare a tabular matrix for demographics
    ages = np.array([r.get("age", None) for r in demo_rows], dtype=object).reshape(-1, 1)
    sexs = np.array([r.get("sex", None) for r in demo_rows], dtype=object).reshape(-1, 1)

    # Build pipeline: impute age; one-hot sex; concatenate with base scores
    # We'll handle concatenation manually for transparency.
    age_all_missing = True
    for v in ages.flatten().tolist():
        if v is None:
            continue
        try:
            if not (isinstance(v, float) and math.isnan(v)):
                age_all_missing = False
                break
        except Exception:
            age_all_missing = False
            break

    if age_all_missing:
        age_imputer = None
        age_f = np.zeros((ages.shape[0], 1), dtype=np.float32)
    else:
        age_imputer = SimpleImputer(strategy="median")
        age_f = age_imputer.fit_transform(ages).astype(np.float32)

    sex_imputer = SimpleImputer(strategy="most_frequent")
    sex_imp = sex_imputer.fit_transform(sexs)
    ohe = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    sex_f = ohe.fit_transform(sex_imp)

    X_final = np.hstack([base_scores, age_f, sex_f]).astype(np.float32)

    kind, clf = _try_make_gbm(random_state=random_state + 13)
    clf.fit(X_final, y)

    preproc = {
        "age_imputer": age_imputer,
        "sex_imputer": sex_imputer,
        "sex_ohe": ohe,
        "sex_categories": getattr(ohe, "categories_", None),
    }
    return {"kind": kind, "model": clf, "preproc": preproc}


def final_predict(final_model, base_scores: np.ndarray, demo_rows: List[Dict[str, Any]]) -> np.ndarray:
    ages = np.array([r.get("age", None) for r in demo_rows], dtype=object).reshape(-1, 1)
    sexs = np.array([r.get("sex", None) for r in demo_rows], dtype=object).reshape(-1, 1)

    age_imputer = final_model["preproc"]["age_imputer"]
    sex_imputer = final_model["preproc"]["sex_imputer"]
    ohe = final_model["preproc"]["sex_ohe"]

    if age_imputer is None:
        age_f = np.zeros((ages.shape[0], 1), dtype=np.float32)
    else:
        age_f = age_imputer.transform(ages).astype(np.float32)
    sex_imp = sex_imputer.transform(sexs)
    sex_f = ohe.transform(sex_imp)

    X_final = np.hstack([base_scores, age_f, sex_f]).astype(np.float32)
    clf = final_model["model"]
    p = clf.predict_proba(X_final)[:, 1]
    return p.astype(np.float32)


def save_roc_plot(y_true: np.ndarray, y_score: np.ndarray, out_png: str):
    fpr, tpr, _ = roc_curve(y_true, y_score)
    auc = roc_auc_score(y_true, y_score)
    plt.figure()
    plt.plot(fpr, tpr, linewidth=2)
    plt.plot([0, 1], [0, 1], linestyle="--", linewidth=1)
    plt.xlabel("False Positive Rate")
    plt.ylabel("True Positive Rate")
    plt.title(f"ROC (AUC={auc:.4f})")
    plt.tight_layout()
    plt.savefig(out_png, dpi=200)
    plt.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patients_json", required=True, help="Path to patients JSON or JSONL.")
    ap.add_argument("--target_codes", required=True, help="Text file with target codes (one per line or CSV).")
    ap.add_argument("--out_dir", required=True, help="Output directory.")

    # Retrospective windows
    ap.add_argument("--observation_days", type=int, default=730, help="Lookback window for features (before t0). Default 730 (~2y).")
    ap.add_argument("--inference_days", type=int, default=0, help="Gap between feature cut and horizon start.")
    ap.add_argument("--horizon_days", type=int, default=28, help="Time from t0 to start of prediction window.")
    ap.add_argument("--prediction_days", type=int, default=365, help="Length of prediction window.")
    ap.add_argument("--confidence_days", type=int, default=365, help="Extra target-free buffer for controls after prediction window.")

    ap.add_argument("--random_state", type=int, default=0)
    ap.add_argument("--val_frac", type=float, default=0.34, help="Held-out validation fraction (default 34%).")
    ap.add_argument("--or_infer_frac", type=float, default=0.80, help="Within train, fraction used for OR inference (default 80%).")

    # Optional: downsample controls for speed
    ap.add_argument("--max_controls", type=int, default=0, help="If >0, cap number of controls after eligibility filter.")

    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    patients = load_patients(args.patients_json)
    target = load_code_list(args.target_codes)

    params = RetroParams(
        observation_days=args.observation_days,
        inference_days=args.inference_days,
        horizon_days=args.horizon_days,
        prediction_days=args.prediction_days,
        confidence_days=args.confidence_days,
    )

    elig, y, t0_map, role = make_retro_labels_and_t0(patients, target, params)

    if len(elig) == 0:
        raise RuntimeError("No eligible patients after retrospective cohorting. Check your windows and target codes.")

    # Optional cap controls
    if args.max_controls and args.max_controls > 0:
        cases = [p for p in elig if role[norm_patient_id(p)] == "case"]
        ctrls = [p for p in elig if role[norm_patient_id(p)] == "control"]
        if len(ctrls) > args.max_controls:
            rng = np.random.default_rng(args.random_state)
            ctrls = list(rng.choice(ctrls, size=args.max_controls, replace=False))
        elig = cases + ctrls
        y = np.array([1] * len(cases) + [0] * len(ctrls), dtype=np.int32)

    # Train/val split (66/34) 
    idx = np.arange(len(elig))
    idx_train, idx_val = train_test_split(
        idx, test_size=args.val_frac, random_state=args.random_state, stratify=y
    )

    train_patients = [elig[i] for i in idx_train]
    val_patients = [elig[i] for i in idx_val]
    y_train = y[idx_train]
    y_val = y[idx_val]

    # Within train, split 60/40 for OR inference vs model fitting 
    idx_t = np.arange(len(train_patients))
    idx_or, idx_fit = train_test_split(
        idx_t, test_size=(1.0 - args.or_infer_frac), random_state=args.random_state + 1, stratify=y_train
    )
    or_patients = [train_patients[i] for i in idx_or]
    fit_patients = [train_patients[i] for i in idx_fit]
    y_or = y_train[idx_or]
    y_fit = y_train[idx_fit]

    # Build vocabs Cj from OR inference set (code inference set)
    vocabs = {
        "dx": build_code_vocab(or_patients, "dx", t0_map, args.observation_days),
        "rx": build_code_vocab(or_patients, "rx", t0_map, args.observation_days),
        "px": build_code_vocab(or_patients, "px", t0_map, args.observation_days),
    }

    # Compute OR dictionaries (cubed odds ratios) 
    or_dicts = {
        "dx": compute_or_dict(or_patients, y_or, "dx", t0_map, args.observation_days, vocabs["dx"]),
        "rx": compute_or_dict(or_patients, y_or, "rx", t0_map, args.observation_days, vocabs["rx"]),
        "px": compute_or_dict(or_patients, y_or, "px", t0_map, args.observation_days, vocabs["px"]),
    }

    # Vectorize fit + val
    X_dx_p_fit, X_rx_p_fit, X_px_p_fit, X_dx_or_fit, X_rx_or_fit, X_px_or_fit, demo_fit = stack_features(
        fit_patients, t0_map, args.observation_days, vocabs, or_dicts
    )
    X_dx_p_val, X_rx_p_val, X_px_p_val, X_dx_or_val, X_rx_or_val, X_px_or_val, demo_val = stack_features(
        val_patients, t0_map, args.observation_days, vocabs, or_dicts
    )

    # Fit base models (six)
    base_models = fit_base_models(
        X_dx_p_fit, X_rx_p_fit, X_px_p_fit,
        X_dx_or_fit, X_rx_or_fit, X_px_or_fit,
        y_fit, random_state=args.random_state
    )

    # Base predictions
    base_fit = predict_base(base_models,
                            X_dx_p_fit, X_rx_p_fit, X_px_p_fit,
                            X_dx_or_fit, X_rx_or_fit, X_px_or_fit)
    base_val = predict_base(base_models,
                            X_dx_p_val, X_rx_p_val, X_px_p_val,
                            X_dx_or_val, X_rx_or_val, X_px_or_val)

    # Fit final model on base risks + demographics
    final_model = fit_final_model(base_fit, demo_fit, y_fit, random_state=args.random_state)

    # Evaluate on held-out validation (OOS ROC/AUC)
    p_val = final_predict(final_model, base_val, demo_val)
    auc = roc_auc_score(y_val, p_val)

    # Save artifacts
    out_model = {
        "retro_params": params.__dict__,
        "prefix_scheme": DEFAULT_PREFIX_SCHEME.__dict__,
        "vocabs": vocabs,
        "or_dicts": or_dicts,
        "base_models": base_models,
        "final_model": final_model,
    }
    model_path = os.path.join(args.out_dir, "zebra_retro_model.joblib")
    joblib.dump(out_model, model_path)

    roc_png = os.path.join(args.out_dir, "roc_oos.png")
    save_roc_plot(y_val, p_val, roc_png)

    # Save a small run summary
    summary = {
        "n_total_loaded": len(patients),
        "n_eligible": int(len(elig)),
        "n_train": int(len(train_patients)),
        "n_val": int(len(val_patients)),
        "n_or_infer": int(len(or_patients)),
        "n_fit": int(len(fit_patients)),
        "val_auc": float(auc),
        "params": params.__dict__,
    }
    with open(os.path.join(args.out_dir, "run_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(json.dumps(summary, indent=2))
    print(f"Saved model: {model_path}")
    print(f"Saved ROC:   {roc_png}")




# ----------------------------
# Library-friendly entrypoints
# ----------------------------

def train_model_from_files(
    patients_json: str,
    target_codes: List[str],
    out_dir: str,
    *,
    observation_days: int = 365,
    inference_days: int = 0,
    horizon_days: int = 28,
    prediction_days: int = 365,
    confidence_days: int = 365,
    val_frac: float = 0.34,
    or_infer_frac: float = 0.60,
    random_state: int = 0,
    max_controls: int = 0,
) -> Dict[str, Any]:
    """
    Train the ZeBRA_open retrospective stack and write artifacts under out_dir.

    Returns the in-memory model bundle (same object that is serialized to joblib).
    """
    os.makedirs(out_dir, exist_ok=True)

    params = RetroParams(
        observation_days=observation_days,
        inference_days=inference_days,
        horizon_days=horizon_days,
        prediction_days=prediction_days,
        confidence_days=confidence_days,
    )

    patients = load_patients(patients_json)
    elig, y, t0_map = build_retro_cohort(
        patients,
        target_codes=set(target_codes),
        params=params,
        max_controls=max_controls,
        random_state=random_state,
    )

    if len(elig) < 50:
        raise ValueError(f"Too few eligible patients after filtering: {len(elig)}")

    train_patients, val_patients, y_train, y_val = train_test_split(
        elig, y, test_size=val_frac, random_state=random_state, stratify=y
    )

    # Inside train: OR inference vs model fitting split
    or_patients, fit_patients, y_or, y_fit = train_test_split(
        train_patients, y_train,
        test_size=max(0.0, 1.0 - or_infer_frac),
        random_state=random_state,
        stratify=y_train
    )

    # Build vocabs from OR-infer subset
    vocabs = {
        "dx": build_code_vocab(or_patients, "dx", t0_map, observation_days),
        "rx": build_code_vocab(or_patients, "rx", t0_map, observation_days),
        "px": build_code_vocab(or_patients, "px", t0_map, observation_days),
    }

    # Compute OR dictionaries
    or_dicts = {
        "dx": compute_or_dict(or_patients, y_or, "dx", t0_map, observation_days, vocabs["dx"]),
        "rx": compute_or_dict(or_patients, y_or, "rx", t0_map, observation_days, vocabs["rx"]),
        "px": compute_or_dict(or_patients, y_or, "px", t0_map, observation_days, vocabs["px"]),
    }

    # Vectorize fit + val
    X_dx_p_fit, X_rx_p_fit, X_px_p_fit, X_dx_or_fit, X_rx_or_fit, X_px_or_fit, demo_fit = stack_features(
        fit_patients, t0_map, observation_days, vocabs, or_dicts
    )
    X_dx_p_val, X_rx_p_val, X_px_p_val, X_dx_or_val, X_rx_or_val, X_px_or_val, demo_val = stack_features(
        val_patients, t0_map, observation_days, vocabs, or_dicts
    )

    base_models = fit_base_models(
        X_dx_p_fit, X_rx_p_fit, X_px_p_fit,
        X_dx_or_fit, X_rx_or_fit, X_px_or_fit,
        y_fit, random_state=random_state
    )

    base_fit = predict_base(base_models,
                            X_dx_p_fit, X_rx_p_fit, X_px_p_fit,
                            X_dx_or_fit, X_rx_or_fit, X_px_or_fit)
    base_val = predict_base(base_models,
                            X_dx_p_val, X_rx_p_val, X_px_p_val,
                            X_dx_or_val, X_rx_or_val, X_px_or_val)

    final_model = fit_final_model(base_fit, demo_fit, y_fit, random_state=random_state)
    p_val = final_predict(final_model, base_val, demo_val)
    auc = roc_auc_score(y_val, p_val)

    out_model = {
        "retro_params": params.__dict__,
        "prefix_scheme": DEFAULT_PREFIX_SCHEME.__dict__,
        "vocabs": vocabs,
        "or_dicts": or_dicts,
        "base_models": base_models,
        "final_model": final_model,
        "target_codes": list(target_codes),
    }

    model_path = os.path.join(out_dir, "zebra_retro_model.joblib")
    joblib.dump(out_model, model_path)

    roc_png = os.path.join(out_dir, "roc_oos.png")
    save_roc_plot(y_val, p_val, roc_png)

    summary = {
        "n_total_loaded": len(patients),
        "n_eligible": int(len(elig)),
        "n_train": int(len(train_patients)),
        "n_val": int(len(val_patients)),
        "n_or_infer": int(len(or_patients)),
        "n_fit": int(len(fit_patients)),
        "val_auc": float(auc),
        "params": params.__dict__,
        "model_path": model_path,
    }
    with open(os.path.join(out_dir, "run_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return out_model


def load_model(model_path: str) -> Dict[str, Any]:
    """Load a serialized ZeBRA_open model bundle."""
    return joblib.load(model_path)


def _infer_as_of_date(patient: Dict[str, Any]) -> Optional[date]:
    """
    Best-effort: infer an 'as of' date from the latest event across channels.
    """
    latest: Optional[date] = None
    for ch in ("dx", "diagnoses", "rx", "medications", "px", "procedures"):
        evs = patient.get(ch)
        if not evs:
            continue
        for e in evs:
            d = e.get("date") or e.get("t") or e.get("time")
            if not d:
                continue
            try:
                dd = parse_iso_date(str(d))
            except Exception:
                continue
            if latest is None or dd > latest:
                latest = dd
    return latest



def eval_retrospective_from_files(
    model_path: str,
    patients_json: str,
    out_csv: str,
    *,
    target_codes: Optional[List[str]] = None,
    out_summary_json: Optional[str] = None,
    max_controls: int = 0,
    calibration_bins: int = 10,
    calibration_csv: Optional[str] = None,
    calibration_plot: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Retrospective evaluation scoring.

    This mirrors the cohort construction used in training:
      - Cases: first target occurs within [t0+horizon, t0+horizon+prediction]
      - Controls: no target through end of confidence window
      - Features: built strictly from the observation window prior to t0

    Writes a CSV with columns: patient_id,t0,y,p and returns a summary dict
    containing counts and AUC (when computable).
    """
    import json as _json
    import pandas as _pd
    import numpy as _np
    from sklearn.metrics import roc_auc_score as _roc_auc_score

    model = load_model(model_path)

    # Determine targets
    if target_codes is None:
        target_codes = model.get("target_codes", None)
    if not target_codes:
        raise ValueError("No target codes provided and none found in model bundle.")
    target_set = set(target_codes)

    # Retro params from model
    rp = model.get("retro_params", {}) or {}
    params = RetroParams(
        observation_days=int(rp.get("observation_days", 365)),
        inference_days=int(rp.get("inference_days", 0)),
        horizon_days=int(rp.get("horizon_days", 28)),
        prediction_days=int(rp.get("prediction_days", 365)),
        confidence_days=int(rp.get("confidence_days", 365)),
    )

    patients = load_patients(patients_json)

    elig, y, t0_map = build_retro_cohort(
        patients=patients,
        target_codes=target_set,
        params=params,
        max_controls=max_controls,
        random_state=int(model.get("random_state", 0)),
    )

    observation_days = int(rp.get("observation_days", 365))
    vocabs = model["vocabs"]
    or_dicts = model["or_dicts"]

    X_dx_p, X_rx_p, X_px_p, X_dx_or, X_rx_or, X_px_or, demo = stack_features(
        elig, t0_map, observation_days, vocabs, or_dicts
    )

    base = predict_base(
        model["base_models"],
        X_dx_p, X_rx_p, X_px_p,
        X_dx_or, X_rx_or, X_px_or
    )
    p_hat = final_predict(model["final_model"], base, demo)

    rows: List[Dict[str, Any]] = []
    for ptn, yi, pr in zip(elig, y, p_hat):
        pid = get_patient_id(ptn)
        t0 = t0_map.get(pid)
        rows.append({
            "patient_id": pid,
            "t0": t0.isoformat() if hasattr(t0, "isoformat") else str(t0),
            "y": int(yi),
            "p": float(pr),
        })

    _pd.DataFrame(rows).to_csv(out_csv, index=False)

    # Calibration curve (reliability diagram) and binned stats (optional).
    # Writes calibration_csv with columns: bin, mean_pred, frac_pos.
    # Writes calibration_plot as a PNG reliability diagram.
    calibration_error: Optional[str] = None
    if calibration_csv is not None or calibration_plot is not None:
        try:
            from sklearn.calibration import calibration_curve as _calibration_curve

            y_true = _np.array([r["y"] for r in rows], dtype=_np.int32)
            y_prob = _np.array([r["p"] for r in rows], dtype=_np.float64)

            frac_pos, mean_pred = _calibration_curve(
                y_true,
                y_prob,
                n_bins=int(calibration_bins),
                strategy="uniform",
            )

            cal_rows: List[Dict[str, Any]] = []
            for i, (mp, fp) in enumerate(zip(mean_pred, frac_pos), start=1):
                cal_rows.append({"bin": i, "mean_pred": float(mp), "frac_pos": float(fp)})

            if calibration_csv is not None:
                _pd.DataFrame(cal_rows).to_csv(calibration_csv, index=False)

            if calibration_plot is not None:
                import matplotlib.pyplot as _plt
                _plt.figure()
                _plt.plot([0, 1], [0, 1], linestyle="--")
                _plt.plot(
                    [r["mean_pred"] for r in cal_rows],
                    [r["frac_pos"] for r in cal_rows],
                    marker="o",
                )
                _plt.xlabel("Mean predicted probability")
                _plt.ylabel("Fraction of positives")
                _plt.title("Calibration curve")
                _plt.tight_layout()
                _plt.savefig(calibration_plot, dpi=200)
                _plt.close()

        except Exception as e:
            calibration_error = str(e)

    summary: Dict[str, Any] = {
        "n": int(len(rows)),
        "cases": int(sum(r["y"] for r in rows)),
        "controls": int(len(rows) - sum(r["y"] for r in rows)),
        "target_codes": list(target_codes),
        "windows": {
            "observation_days": int(params.observation_days),
            "inference_days": int(params.inference_days),
            "horizon_days": int(params.horizon_days),
            "prediction_days": int(params.prediction_days),
            "confidence_days": int(params.confidence_days),
        },
        "calibration": {
            "bins": int(calibration_bins),
            "csv": calibration_csv,
            "plot": calibration_plot,
            "error": calibration_error,
        },
    }

    try:
        auc = float(_roc_auc_score([r["y"] for r in rows], [r["p"] for r in rows]))
        summary["auc"] = auc
    except Exception:
        # If only one class present, roc_auc_score throws.
        pass

    if out_summary_json is not None:
        with open(out_summary_json, "w", encoding="utf-8") as f:
            _json.dump(summary, f, indent=2)

    return summary


def score_patients_from_files(
    model_path: str,
    patients_json: str,
    out_csv: Optional[str] = None,
    *,
    as_of: Optional[str] = None,
) -> np.ndarray:
    """
    Score patients using a trained model bundle.

    If as_of is provided (YYYY-MM-DD), all patients are scored as of that date.
    Otherwise each patient is scored as of their latest observed event date.
    """
    model = load_model(model_path)
    params = model["retro_params"]
    observation_days = int(params.get("observation_days", 365))

    patients = load_patients(patients_json)

    if as_of is not None:
        as_of_date = parse_iso_date(as_of)
    else:
        as_of_date = None

    # Build t0_map for scoring
    t0_map: Dict[str, date] = {}
    for p in patients:
        pid = get_patient_id(p)
        d = as_of_date if as_of_date is not None else _infer_as_of_date(p)
        if d is None:
            # If no events, set to today; features will be empty
            d = date.today()
        t0_map[pid] = d

    vocabs = model["vocabs"]
    or_dicts = model["or_dicts"]

    X_dx_p, X_rx_p, X_px_p, X_dx_or, X_rx_or, X_px_or, demo = stack_features(
        patients, t0_map, observation_days, vocabs, or_dicts
    )

    base = predict_base(model["base_models"],
                        X_dx_p, X_rx_p, X_px_p,
                        X_dx_or, X_rx_or, X_px_or)

    p_hat = final_predict(model["final_model"], base, demo)

    if out_csv is not None:
        import pandas as pd
        rows = []
        for p, pr in zip(patients, p_hat):
            rows.append({"patient_id": get_patient_id(p), "p": float(pr)})
        pd.DataFrame(rows).to_csv(out_csv, index=False)

    return p_hat


if __name__ == "__main__":
    main()
