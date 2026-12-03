"""zebra_open

Research-grade reference implementation of a ZeBRA-style retrospective risk modeling framework.

The CLI entry points are the recommended interface. Core functions are also
importable for scripting and integration.
"""

from .generator import AgeSpec, GenParams, generate_dx_cohort, write_manifest, write_patients_jsonl
from .cohort import summarize_file, summarize_patients, summarize_aggregate
from .retro import (
    train_model_from_files,
    eval_retrospective_from_files,
    score_patients_from_files,
    load_model,
)
from .model import ZebraModel

__all__ = [
    "AgeSpec",
    "GenParams",
    "generate_dx_cohort",
    "write_patients_jsonl",
    "write_manifest",
    "summarize_file",
    "summarize_patients",
    "summarize_aggregate",
    "train_model_from_files",
    "eval_retrospective_from_files",
    "score_patients_from_files",
    "load_model",
    "ZebraModel",
]
