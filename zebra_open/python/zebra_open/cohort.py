#!/usr/bin/env python3
"""
zebra_open.cohort

Cohort summarization utilities.

This module is derived from code/cohort_visualizer.py and provides reusable
functions to summarize patient DX history and target-prefix presence.

It does not perform ZeBRA retrospective window labeling. It is intended for
data sanity checks, dataset characterization, and quick QC before model runs.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple
import json

import pandas as pd

DATE_FMT = "%m/%d/%Y"


def parse_mmddyyyy(s: str) -> date:
    return datetime.strptime(s, DATE_FMT).date()


def norm_code(code: str) -> str:
    return (code or "").strip().upper()


def code_matches_prefix(code: str, target_prefix: str) -> bool:
    c = norm_code(code)
    t = norm_code(target_prefix)
    return c.startswith(t) if t else False


def load_patients(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        first = f.read(1)
        f.seek(0)
        if first == "[":
            return json.load(f)
        out = []
        for line in f:
            line = line.strip()
            if not line:
                continue
            out.append(json.loads(line))
        return out


def extract_dx_records(p: Dict[str, Any]) -> List[Tuple[date, str]]:
    dx = p.get("DX_record", []) or []
    out: List[Tuple[date, str]] = []
    for r in dx:
        d = r.get("date")
        c = r.get("code")
        if not d or not c:
            continue
        try:
            out.append((parse_mmddyyyy(d), norm_code(c)))
        except Exception:
            continue
    out.sort(key=lambda t: t[0])
    return out


def summarize_patient(p: Dict[str, Any], target_prefix: str) -> Dict[str, Any]:
    pid = p.get("patient_id", p.get("pid", p.get("id", None)))
    pid = "" if pid is None else str(pid)

    dx = extract_dx_records(p)
    n_dx = len(dx)
    uniq = len(set(c for _, c in dx))

    if n_dx == 0:
        return {
            "patient_id": pid,
            "target_prefix": target_prefix,
            "target": 0,
            "n_dx_records": 0,
            "n_unique_dx_codes": 0,
            "first_observed_date": None,
            "last_observed_date": None,
            "duration_days": None,
            "first_target_date": None,
            "days_before_first_target": None,
            "days_after_first_target": None,
        }

    first_d = dx[0][0]
    last_d = dx[-1][0]
    duration_days = (last_d - first_d).days

    first_t: Optional[date] = None
    for d, c in dx:
        if code_matches_prefix(c, target_prefix):
            first_t = d
            break

    is_case = 1 if first_t is not None else 0

    if first_t is None:
        return {
            "patient_id": pid,
            "target_prefix": target_prefix,
            "target": 0,
            "n_dx_records": n_dx,
            "n_unique_dx_codes": uniq,
            "first_observed_date": first_d.strftime(DATE_FMT),
            "last_observed_date": last_d.strftime(DATE_FMT),
            "duration_days": duration_days,
            "first_target_date": None,
            "days_before_first_target": None,
            "days_after_first_target": None,
        }

    return {
        "patient_id": pid,
        "target_prefix": target_prefix,
        "target": is_case,
        "n_dx_records": n_dx,
        "n_unique_dx_codes": uniq,
        "first_observed_date": first_d.strftime(DATE_FMT),
        "last_observed_date": last_d.strftime(DATE_FMT),
        "duration_days": duration_days,
        "first_target_date": first_t.strftime(DATE_FMT),
        "days_before_first_target": (first_t - first_d).days,
        "days_after_first_target": (last_d - first_t).days,
    }


def summarize_patients(patients: Iterable[Dict[str, Any]], target_prefix: str) -> pd.DataFrame:
    rows = [summarize_patient(p, target_prefix=target_prefix) for p in patients]
    return pd.DataFrame(rows)


def summarize_file(in_path: str, target_prefix: str, out_path: Optional[str] = None) -> pd.DataFrame:
    pats = load_patients(in_path)
    df = summarize_patients(pats, target_prefix=target_prefix)
    if out_path:
        if out_path.endswith(".parquet"):
            df.to_parquet(out_path, index=False)
        else:
            df.to_csv(out_path, index=False)
    return df


def summarize_aggregate(df: pd.DataFrame) -> Dict[str, Any]:
    # Basic aggregate stats for quick QC.
    n = int(df.shape[0])
    n_cases = int(df["target"].sum()) if "target" in df.columns else 0
    n_controls = int(n - n_cases)
    out: Dict[str, Any] = {"n": n, "cases": n_cases, "controls": n_controls}

    if "duration_days" in df.columns:
        d = pd.to_numeric(df["duration_days"], errors="coerce")
        out["duration_days"] = {
            "n_finite": int(d.notna().sum()),
            "min": float(d.min()) if d.notna().any() else None,
            "median": float(d.median()) if d.notna().any() else None,
            "max": float(d.max()) if d.notna().any() else None,
        }

    if "n_dx_records" in df.columns:
        x = pd.to_numeric(df["n_dx_records"], errors="coerce")
        out["n_dx_records"] = {
            "min": float(x.min()) if x.notna().any() else None,
            "median": float(x.median()) if x.notna().any() else None,
            "max": float(x.max()) if x.notna().any() else None,
        }
    return out
