#!/usr/bin/env python3
"""
zebra_open.generator

DX-only synthetic cohort generator with controllable case fraction and target code.
Optional OpenAI-driven comorbidity and age distribution inference, enabled only
with --enable_private_llm_pack.

OpenAI call uses the Responses API via the OpenAI Python SDK. 
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple, Optional


DATE_FMT_OUT = "%m-%d-%Y"


def fmt(d: date) -> str:
    return d.strftime(DATE_FMT_OUT)


def parse_yyyy_mm_dd(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def clamp(x: int, lo: int, hi: int) -> int:
    return lo if x < lo else hi if x > hi else x


def clamp_f(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def weighted_choice(rng: random.Random, items: List[Tuple[str, float]]) -> str:
    total = sum(w for _, w in items)
    u = rng.random() * total
    acc = 0.0
    for item, w in items:
        acc += w
        if u <= acc:
            return item
    return items[-1][0]


def is_valid_icd10cm(code: str) -> bool:
    code = code.strip().upper()
    if not code:
        return False
    if "." in code:
        parts = code.split(".")
        if len(parts) != 2:
            return False
        a, b = parts
        if len(a) != 3 or len(b) < 1 or len(b) > 4:
            return False
        core = a + b
    else:
        core = code
        if len(core) < 3 or len(core) > 7:
            return False
    if len(core) < 3 or len(core) > 7:
        return False
    if not core[0].isalpha():
        return False
    if not core[1].isdigit():
        return False
    for ch in core[2:]:
        if not (ch.isdigit() or ch.isalpha()):
            return False
    return True


# Common ICD-10-CM pools (curated, not exhaustive).
CLUSTERS: Dict[str, List[Tuple[str, float]]] = {
    "cardiometabolic": [
        ("I10", 10.0), ("E11.9", 8.0), ("E78.5", 7.0), ("E78.2", 5.0),
        ("E66.9", 6.0), ("R73.03", 4.0), ("I25.10", 3.0), ("I50.9", 2.0),
        ("I48.91", 2.0), ("I73.9", 1.5), ("E03.9", 3.0), ("E55.9", 2.5),
        ("Z79.4", 1.0), ("Z79.84", 1.0),
    ],
    "renal": [
        ("N18.9", 4.0), ("N18.3", 2.0), ("N18.4", 1.0), ("N17.9", 1.0),
        ("R80.9", 1.2), ("N39.0", 3.0),
    ],
    "respiratory": [
        ("J45.909", 4.0), ("J44.9", 3.0), ("J06.9", 6.0), ("J20.9", 3.0),
        ("J18.9", 1.0), ("R05.9", 5.0), ("R06.02", 3.0), ("J30.9", 3.0),
        ("J32.9", 1.5), ("G47.33", 2.0),
    ],
    "msk_pain": [
        ("M54.5", 6.0), ("M54.2", 2.0), ("M17.9", 3.0), ("M19.90", 2.0),
        ("M79.1", 2.0), ("R52", 3.0), ("M25.561", 2.0), ("M25.562", 2.0),
        ("M81.0", 1.5), ("M85.80", 1.0),
    ],
    "mental_health": [
        ("F41.9", 4.0), ("F32.9", 3.0), ("F33.1", 2.0), ("F43.10", 1.0),
        ("G47.00", 3.0), ("F17.210", 2.0),
    ],
    "gi": [
        ("K21.9", 4.5), ("K59.00", 2.0), ("K58.9", 1.5), ("R10.9", 3.0),
        ("K76.0", 2.0), ("R19.7", 2.5),
    ],
    "neuro": [
        ("G43.909", 2.0), ("R42", 2.0), ("R51.9", 3.0), ("G62.9", 1.2),
    ],
    "derm_allergy": [
        ("L30.9", 2.0), ("L20.9", 1.5), ("L40.9", 0.8), ("T78.40XA", 0.6),
        ("R21", 2.0),
    ],
    "general": [
        ("Z00.00", 3.0), ("Z12.11", 0.8), ("Z12.31", 0.8),
        ("Z13.220", 0.5), ("Z68.30", 0.6), ("Z68.41", 0.4),
        ("R53.83", 3.0), ("R07.9", 1.3), ("R11.2", 1.0),
        ("R20.2", 1.0), ("R60.9", 1.0), ("R50.9", 1.0),
    ],
}

EPISODIC: List[Tuple[str, float]] = [
    ("J06.9", 6.0), ("R05.9", 6.0), ("R50.9", 2.5), ("R11.2", 1.5),
    ("R19.7", 2.0), ("N39.0", 2.0), ("M79.1", 1.5), ("R51.9", 2.5),
    ("H66.90", 0.8), ("H10.9", 1.0), ("S93.409A", 0.3), ("S39.012A", 0.3),
]

CHRONIC_CORE: List[Tuple[str, float]] = [
    ("I10", 12.0), ("E11.9", 8.0), ("E78.5", 7.0), ("K21.9", 5.0),
    ("M54.5", 5.0), ("F41.9", 3.0), ("F32.9", 2.5), ("J45.909", 2.0),
    ("N18.9", 1.2), ("G47.33", 1.5),
]

# Optional built-in heuristic packs (baseline)
TARGET_COMORBIDITY_PACKS: Dict[str, Dict[str, float]] = {
    "J84.11": {
        "R06.02": 2.2,
        "R05.9": 1.8,
        "K21.9": 1.7,
        "G47.33": 1.4,
        "I10": 1.4,
        "E78.5": 1.2,
        "F17.210": 1.2,
        "J84.10": 1.4,
        "J84.9": 1.2,
    }
}


def build_target_pack(target_code: str) -> Dict[str, float]:
    tc = target_code.strip().upper()
    return dict(TARGET_COMORBIDITY_PACKS.get(tc, {}))


def apply_pack_to_pool(pool: List[Tuple[str, float]], pack: Dict[str, float]) -> List[Tuple[str, float]]:
    if not pack:
        return pool
    wmap = {c: float(w) for c, w in pool}
    for c, mult in pack.items():
        if c in wmap:
            wmap[c] *= float(mult)
        else:
            wmap[c] = 0.6 * float(mult)
    return [(c, w) for c, w in wmap.items()]


@dataclass
class AgeSpec:
    mean: float
    sd: float
    min_age: int
    max_age: int


DEFAULT_AGE_SPEC = AgeSpec(mean=62.0, sd=11.0, min_age=40, max_age=85)


def sample_age_years(rng: random.Random, spec: AgeSpec) -> int:
    # truncated normal
    for _ in range(50):
        a = rng.gauss(spec.mean, max(spec.sd, 1e-6))
        ai = int(round(a))
        if spec.min_age <= ai <= spec.max_age:
            return ai
    # fallback
    return clamp(int(round(spec.mean)), spec.min_age, spec.max_age)


def sample_birth_date(rng: random.Random, end_date: date, spec: AgeSpec) -> date:
    age = sample_age_years(rng, spec)
    doy = rng.randint(1, 365)
    return end_date - timedelta(days=int(age * 365.25)) - timedelta(days=doy)


def sample_utilization_years(rng: random.Random) -> int:
    u = rng.random()
    if u < 0.10:
        return 2
    if u < 0.45:
        return 3
    if u < 0.75:
        return 4
    if u < 0.90:
        return 5
    return rng.randint(6, 8)


def sample_utilization_level(rng: random.Random) -> str:
    u = rng.random()
    if u < 0.65:
        return "low"
    if u < 0.92:
        return "med"
    return "high"


def encounters_per_year(level: str) -> float:
    return 2.2 if level == "low" else 6.0 if level == "med" else 14.0


def level_from_encounters_per_year(lam: int) -> str:
    """Map an encounters-per-year mean to a coarse utilization level."""
    if lam <= 4:
        return "low"
    if lam <= 10:
        return "med"
    return "high"



def poisson(rng: random.Random, lam: float) -> int:
    L = math.exp(-lam)
    k = 0
    p = 1.0
    while p > L:
        k += 1
        p *= rng.random()
    return k - 1


def random_date_between(rng: random.Random, lo: date, hi: date) -> date:
    delta = (hi - lo).days
    if delta <= 0:
        return lo
    return lo + timedelta(days=rng.randint(0, delta))


def choose_patient_clusters(rng: random.Random, is_case: bool, target_pack: Dict[str, float]) -> List[str]:
    base_weights = {
        "cardiometabolic": 1.8,
        "msk_pain": 1.4,
        "respiratory": 1.1,
        "mental_health": 0.9,
        "gi": 0.8,
        "renal": 0.6,
        "neuro": 0.6,
        "derm_allergy": 0.5,
        "general": 1.0,
    }
    if is_case and target_pack:
        base_weights["respiratory"] *= 1.35
        base_weights["cardiometabolic"] *= 1.10
        base_weights["gi"] *= 1.10

    clusters = list(CLUSTERS.keys())
    k = 1 if rng.random() < 0.55 else 2 if rng.random() < 0.80 else 3
    chosen = set()
    while len(chosen) < k:
        # weighted choice without helper to keep stable
        total = sum(base_weights[c] for c in clusters)
        u = rng.random() * total
        acc = 0.0
        pick = clusters[-1]
        for c in clusters:
            acc += base_weights[c]
            if u <= acc:
                pick = c
                break
        chosen.add(pick)
    chosen.add("general")
    return sorted(chosen)


def pick_chronic_problem_list(
    rng: random.Random,
    clusters: List[str],
    target_pack: Dict[str, float],
    is_case: bool,
    min_n: int,
    max_n: int,
) -> List[str]:
    min_n = int(min_n)
    max_n = int(max_n)
    if max_n < min_n:
        min_n, max_n = max_n, min_n
    min_n = clamp(min_n, 0, 200)
    max_n = clamp(max_n, 0, 200)
    n = rng.randint(min_n, max_n) if max_n >= min_n else min_n

    pool: List[Tuple[str, float]] = []
    for c in clusters:
        pool.extend(CLUSTERS[c])
    pool.extend(CHRONIC_CORE)

    if is_case and target_pack:
        pool = apply_pack_to_pool(pool, target_pack)

    out: List[str] = []
    seen = set()
    # cap n to pool size
    n = min(n, len(pool))
    attempts = 0
    while len(out) < n and attempts < n * 10 + 10:
        attempts += 1
        code = weighted_choice(rng, pool)
        if code in seen:
            continue
        seen.add(code)
        out.append(code)
    return out


def generate_encounter_dates(
    rng: random.Random,
    patient_start: date,
    patient_end: date,
    level: str,
    missingness_encounter_drop: float,
    lam_override: Optional[float] = None,
) -> List[date]:
    lam = float(lam_override) if lam_override is not None else encounters_per_year(level)
    n_years = max(1, int((patient_end - patient_start).days / 365.25))
    encounter_dates: List[date] = []
    for y in range(n_years):
        year_lo = patient_start + timedelta(days=int(y * 365.25))
        year_hi = min(patient_end, year_lo + timedelta(days=364))
        n_enc = poisson(rng, lam)
        if len(encounter_dates) == 0 and rng.random() < 0.85:
            n_enc = max(1, n_enc)
        for _ in range(n_enc):
            if rng.random() < missingness_encounter_drop:
                continue
            encounter_dates.append(random_date_between(rng, year_lo, year_hi))
    encounter_dates.sort()
    return encounter_dates


def choose_codes_for_encounter(
    rng: random.Random,
    d: date,
    clusters: List[str],
    chronic_list: List[str],
    level: str,
    is_case: bool,
    target_pack: Dict[str, float],
    missingness_code_drop: float,
    target_code_upper: str,
) -> List[str]:
    chronic_p = 0.55 if level == "low" else 0.70 if level == "med" else 0.82

    u = rng.random()
    n_codes = 1 if u < 0.55 else 2 if u < 0.82 else 3 if u < 0.94 else 4

    codes_today: List[str] = []

    if chronic_list and rng.random() < chronic_p:
        k = 1 if rng.random() < 0.75 else 2
        tmp = chronic_list[:]
        rng.shuffle(tmp)
        codes_today.extend(tmp[:k])

    pool: List[Tuple[str, float]] = []
    for c in clusters:
        pool.extend(CLUSTERS[c])
    pool.extend(CHRONIC_CORE)

    if d.month in (11, 12, 1, 2, 3):
        pool.extend([("J06.9", 2.5), ("R05.9", 2.0), ("J20.9", 1.0)])

    if rng.random() < (0.18 if level == "low" else 0.25 if level == "med" else 0.32):
        codes_today.append(weighted_choice(rng, EPISODIC))

    if is_case and target_pack:
        pool = apply_pack_to_pool(pool, target_pack)

    tries = 0
    while len(codes_today) < n_codes and tries < 30:
        tries += 1
        c = weighted_choice(rng, pool)
        if c not in codes_today:
            codes_today.append(c)

    if rng.random() < 0.03:
        codes_today.append("Z00.00")

    final: List[str] = []
    for c in codes_today:
        if rng.random() < missingness_code_drop:
            continue
        # hard guard: target must not appear except via explicit insertion
        if c.strip().upper() == target_code_upper:
            continue
        final.append(c)

    if not final:
        final = [weighted_choice(rng, CLUSTERS["general"])]

    for c in final:
        if not is_valid_icd10cm(c):
            raise ValueError(f"Invalid ICD-10-CM code produced: {c}")
    return final


def insert_target_events(
    rng: random.Random,
    dx_records: List[Dict[str, str]],
    encounter_dates: List[date],
    target_code: str,
    min_occ: int,
    max_occ: int,
    target_last_third: bool,
    patient_start: date,
    min_days_to_target: int,
    max_days_to_target: int,
) -> None:
    tc = target_code.strip().upper()
    if not encounter_dates:
        return

    # base candidates (optionally last-third restriction)
    if target_last_third:
        start_idx = max(0, int(len(encounter_dates) * (2.0 / 3.0)))
        candidates = encounter_dates[start_idx:] if start_idx < len(encounter_dates) else encounter_dates[-1:]
    else:
        candidates = encounter_dates

    # placement window from patient_start
    lo = int(min_days_to_target)
    hi = int(max_days_to_target)
    if hi < lo:
        lo, hi = hi, lo

    windowed = [d for d in candidates if lo <= (d - patient_start).days <= hi]
    if windowed:
        candidates = windowed

    k = rng.randint(int(min_occ), int(max_occ))
    k = max(1, k)

    chosen = set()
    for _ in range(k):
        chosen.add(rng.choice(candidates))

    for d in sorted(chosen):
        dx_records.append({"date": fmt(d), "code": tc})



@dataclass
class GenParams:
    n_patients: int
    case_frac: float
    target_code: str
    start_date: date
    end_date: date
    seed: int
    output: str
    jsonl: bool

    # Target insertion
    target_min_occurrences: int
    target_max_occurrences: int
    target_last_third: bool

    # Missingness
    missingness_encounter_drop: float
    missingness_code_drop: float

    # Utilization controls
    min_encounters_per_year: int = 2
    max_encounters_per_year: int = 12

    # Chronic/problem list controls
    min_problem_list: int = 0
    max_problem_list: int = 5

    # Target placement window (days from patient_start)
    min_days_to_target: int = 30
    max_days_to_target: int = 2000
# --- function signature changes (remove temperature parameter) ---

def openai_fetch_pack_and_age(
    target_code: str,
    model: str,
    timeout_s: int,
    max_output_tokens: Optional[int] = None,
) -> Tuple[Dict[str, float], AgeSpec]:
    """
    Calls OpenAI API (Responses endpoint) to fetch:
      - comorbidity multipliers: {icd10cm_code: multiplier}
      - age distribution: mean, sd, min, max

    Uses Responses API. 
    """
    try:
        from openai import OpenAI  # type: ignore
    except Exception as e:
        raise RuntimeError("OpenAI SDK not installed. Install with: pip install openai") from e

    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is not set in the environment.")

    client = OpenAI()

    prompt = f"""
You are assisting with synthetic EHR-like diagnosis history generation.
Given a target ICD-10-CM diagnosis code: "{target_code}", return JSON with:

1) "comorbidities": a list of objects each with:
   - "code": ICD-10-CM code (realistic and common)
   - "multiplier": float in [1.05, 3.0] indicating how much to upweight this code in CASES vs CONTROLS

2) "age": an object with:
   - "mean": typical age at diagnosis (years)
   - "sd": standard deviation (years)
   - "min": plausible minimum age (integer)
   - "max": plausible maximum age (integer)

Constraints:
- Output must be STRICT JSON. No comments, no markdown.
- Provide 10 to 25 comorbidity codes.
- Prefer outpatient-relevant codes and symptom codes that plausibly precede the target.
- Do not include the target code itself as a comorbidity.
""".strip()

    # IMPORTANT: do NOT send temperature for GPT-5 reasoning models
    resp = client.responses.create(
        model=model,
        input=[{"role": "user", "content": prompt}],
        **({"max_output_tokens": int(max_output_tokens)} if max_output_tokens is not None else {}),
    )

    text = getattr(resp, "output_text", None)
    if not text:
        try:
            text = resp.output[0].content[0].text  # type: ignore
        except Exception as e:
            raise RuntimeError("Could not extract text from OpenAI response.") from e

    obj = json.loads(text)

    pack: Dict[str, float] = {}
    age_spec = DEFAULT_AGE_SPEC

    age = obj.get("age", {})
    try:
        mean = float(age.get("mean", DEFAULT_AGE_SPEC.mean))
        sd = float(age.get("sd", DEFAULT_AGE_SPEC.sd))
        mn = int(age.get("min", DEFAULT_AGE_SPEC.min_age))
        mx = int(age.get("max", DEFAULT_AGE_SPEC.max_age))
        mn = clamp(mn, 0, 120)
        mx = clamp(mx, mn + 1, 120)
        mean = clamp_f(mean, mn, mx)
        sd = clamp_f(sd, 1.0, 40.0)
        age_spec = AgeSpec(mean=mean, sd=sd, min_age=mn, max_age=mx)
    except Exception:
        age_spec = DEFAULT_AGE_SPEC

    items = obj.get("comorbidities", [])
    if isinstance(items, list):
        for it in items:
            if not isinstance(it, dict):
                continue
            code = str(it.get("code", "")).strip().upper()
            if not code or code == target_code.strip().upper():
                continue
            if not is_valid_icd10cm(code):
                continue
            try:
                mult = float(it.get("multiplier", 1.0))
            except Exception:
                continue
            mult = clamp_f(mult, 1.05, 3.0)
            pack[code] = mult

    return pack, age_spec

















def generate_patient(
    rng: random.Random,
    pid: str,
    params: GenParams,
    is_case: bool,
    target_pack: Dict[str, float],
    age_spec: AgeSpec,
) -> Dict[str, object]:
    sex = "M" if rng.random() < 0.48 else "F"
    birth_date = sample_birth_date(rng, params.end_date, age_spec)

    years = sample_utilization_years(rng)

    # Patient-specific utilization intensity (encounters/year)
    lam_per_year = rng.randint(int(params.min_encounters_per_year), int(params.max_encounters_per_year))
    lam_per_year = max(1, int(lam_per_year))
    level = level_from_encounters_per_year(lam_per_year)

    patient_end = random_date_between(rng, params.start_date + timedelta(days=365), params.end_date)
    patient_start = max(params.start_date, patient_end - timedelta(days=int(years * 365.25)))

    clusters = choose_patient_clusters(rng, is_case=is_case, target_pack=target_pack)
    chronic_list = pick_chronic_problem_list(
        rng,
        clusters,
        target_pack,
        is_case=is_case,
        min_n=params.min_problem_list,
        max_n=params.max_problem_list,
    )

    encounter_dates = generate_encounter_dates(
        rng,
        patient_start=patient_start,
        patient_end=patient_end,
        level=level,
        missingness_encounter_drop=params.missingness_encounter_drop,
        lam_override=float(lam_per_year),
    )

    dx_records: List[Dict[str, str]] = []
    target_upper = params.target_code.strip().upper()

    for d in encounter_dates:
        codes_today = choose_codes_for_encounter(
            rng=rng,
            d=d,
            clusters=clusters,
            chronic_list=chronic_list,
            level=level,
            is_case=is_case,
            target_pack=target_pack,
            missingness_code_drop=params.missingness_code_drop,
            target_code_upper=target_upper,
        )
        for c in codes_today:
            dx_records.append({"date": fmt(d), "code": c})

    if not dx_records:
        d = random_date_between(rng, patient_start, patient_end)
        dx_records = [{"date": fmt(d), "code": "Z00.00"}]
        encounter_dates = [d]

    if is_case:
        insert_target_events(
            rng=rng,
            dx_records=dx_records,
            encounter_dates=encounter_dates,
            target_code=params.target_code,
            min_occ=params.target_min_occurrences,
            max_occ=params.target_max_occurrences,
            target_last_third=params.target_last_third,
            patient_start=patient_start,
            min_days_to_target=params.min_days_to_target,
            max_days_to_target=params.max_days_to_target,
        )

    dx_records.sort(key=lambda r: datetime.strptime(r["date"], DATE_FMT_OUT).date())

    if not is_case:
        for r in dx_records:
            if r["code"].strip().upper() == target_upper:
                raise RuntimeError("Control contains target code, invariant violated.")

    return {
        "patient_id": pid,
        "birth_date": fmt(birth_date),
        "sex": sex,
        "DX_record": dx_records,
        "RX_record": [],
        "PROC_record": [],
    }


# ----------------------------
# Library entry points
# ----------------------------

def generate_dx_cohort(
    params: GenParams,
    *,
    enable_openai_pack: bool = False,
    openai_model: str = "gpt-5-nano",
    openai_timeout_s: int = 30,
    openai_max_output_tokens: Optional[int] = None,
) -> Tuple[List[Dict[str, object]], Dict[str, object]]:
    """Generate a synthetic DX-only cohort.

    Returns (patients, manifest). Patients are records compatible with the
    ZeBRA Pilot JSONL schema: patient_id, birth_date, and DX_record.
    """
    rng = random.Random(int(params.seed))

    pack = build_target_pack(params.target_code)
    age_spec = DEFAULT_AGE_SPEC

    if enable_openai_pack:
        try:
            llm_pack, llm_age = openai_fetch_pack_and_age(
                target_code=params.target_code,
                model=openai_model,
                timeout_s=openai_timeout_s,
                max_output_tokens=openai_max_output_tokens,
            )
            for c, mult in llm_pack.items():
                if c in pack:
                    pack[c] = clamp_f(pack[c] * mult, 1.05, 3.0)
                else:
                    pack[c] = clamp_f(mult, 1.05, 3.0)
            age_spec = llm_age
        except Exception as e:
            # Best-effort only: fall back to heuristic pack and default age spec.
            print(
                f"[warn] OpenAI enrichment failed, using heuristic pack and default age spec. reason={e}",
                file=os.sys.stderr,
            )

    n_cases = int(round(params.n_patients * params.case_frac))
    n_controls = params.n_patients - n_cases

    labels = [1] * n_cases + [0] * n_controls
    rng.shuffle(labels)

    patients: List[Dict[str, object]] = []
    for i, y in enumerate(labels, start=1):
        pid = f"P{(i):06d}"
        patients.append(
            generate_patient(
                rng=rng,
                pid=pid,
                params=params,
                is_case=(y == 1),
                target_pack=pack,
                age_spec=age_spec,
            )
        )

    manifest: Dict[str, object] = {
        "n": params.n_patients,
        "case_frac": params.case_frac,
        "n_cases": n_cases,
        "n_controls": n_controls,
        "target_code": params.target_code,
        "target_min_occ": params.target_min_occurrences,
        "target_max_occ": params.target_max_occurrences,
        "target_last_third": params.target_last_third,
        "missingness_encounter_drop": params.missingness_encounter_drop,
        "missingness_code_drop": params.missingness_code_drop,
        "pack_size": len(pack),
        "age_spec": {"mean": age_spec.mean, "sd": age_spec.sd, "min": age_spec.min_age, "max": age_spec.max_age},
        "start": fmt(params.start_date),
        "end": fmt(params.end_date),
        "seed": params.seed,
        "openai_enabled": bool(enable_openai_pack),
        "openai_model": str(openai_model) if enable_openai_pack else None,
    }
    return patients, manifest


def write_patients_jsonl(patients: List[Dict[str, object]], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for rec in patients:
            f.write(json.dumps(rec) + "\n")


def write_manifest(manifest: Dict[str, object], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)


