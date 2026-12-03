from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from . import retro

@dataclass
class ZebraConfig:
    observation_days: int = 365
    inference_days: int = 0
    horizon_days: int = 28
    prediction_days: int = 365
    confidence_days: int = 365
    val_frac: float = 0.34
    or_infer_frac: float = 0.60
    random_state: int = 0
    max_controls: int = 0

class ZebraModel:
    def __init__(self, cfg: ZebraConfig):
        self.cfg = cfg
        self.model_path: Optional[str] = None
        self.bundle: Optional[Dict[str, Any]] = None

    @classmethod
    def from_config(cls, **kwargs) -> "ZebraModel":
        return cls(ZebraConfig(**kwargs))

    def fit(self, patients_json: str, target_codes: Sequence[str], out_dir: str) -> "ZebraModel":
        self.bundle = retro.train_model_from_files(
            patients_json=patients_json,
            target_codes=list(target_codes),
            out_dir=out_dir,
            observation_days=self.cfg.observation_days,
            inference_days=self.cfg.inference_days,
            horizon_days=self.cfg.horizon_days,
            prediction_days=self.cfg.prediction_days,
            confidence_days=self.cfg.confidence_days,
            val_frac=self.cfg.val_frac,
            or_infer_frac=self.cfg.or_infer_frac,
            random_state=self.cfg.random_state,
            max_controls=self.cfg.max_controls,
        )
        self.model_path = str(retro.os.path.join(out_dir, "zebra_retro_model.joblib"))
        return self

    @classmethod
    def load(cls, model_path: str) -> "ZebraModel":
        bundle = retro.load_model(model_path)
        params = bundle.get("retro_params", {})
        cfg = ZebraConfig(
            observation_days=int(params.get("observation_days", 365)),
            inference_days=int(params.get("inference_days", 0)),
            horizon_days=int(params.get("horizon_days", 28)),
            prediction_days=int(params.get("prediction_days", 365)),
            confidence_days=int(params.get("confidence_days", 365)),
        )
        m = cls(cfg)
        m.bundle = bundle
        m.model_path = model_path
        return m

    def predict_proba(self, patients_json: str, *, as_of: Optional[str] = None, out_csv: Optional[str] = None) -> np.ndarray:
        if self.model_path is None and self.bundle is None:
            raise RuntimeError("Model is not fitted or loaded.")
        model_path = self.model_path
        if model_path is None:
            # temporary: persist bundle to temp file is not supported; require path
            raise RuntimeError("Model path is missing; load from disk or fit with out_dir.")
        return retro.score_patients_from_files(model_path=model_path, patients_json=patients_json, out_csv=out_csv, as_of=as_of)


    def eval_retrospective(
        self,
        patients_json: str,
        *,
        out_csv: str,
        target_codes: Optional[Sequence[str]] = None,
        out_summary_json: Optional[str] = None,
        max_controls: int = 0,
        calibration_bins: int = 10,
        calibration_csv: Optional[str] = None,
        calibration_plot: Optional[str] = None,
    ) -> Dict[str, Any]:
        if self.model_path is None:
            raise RuntimeError("Model path is missing; load from disk or fit with out_dir.")
        tc = list(target_codes) if target_codes is not None else None
        return retro.eval_retrospective_from_files(
            model_path=self.model_path,
            patients_json=patients_json,
            out_csv=out_csv,
            target_codes=tc,
            out_summary_json=out_summary_json,
            max_controls=max_controls,
            calibration_bins=calibration_bins,
            calibration_csv=calibration_csv,
            calibration_plot=calibration_plot,
        )
