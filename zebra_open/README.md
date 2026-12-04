# ZeBRA Open — reference modeling core

This directory contains the standalone ZeBRA Open Python reference implementation (version 0.1.0), copied from the canonical `python/` package on the source main branch at commit `d64228577b646f1e48d42261ab775ce6bd91e3c3`. It is intended for reproducible research, not clinical use. It is distinct from the trained ZeBRA-PH model exposed by the [PH workbench](../API/README.md).

## Installation

From the root of this repository:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ./zebra_open/python
zebra-train -h
```

See the [package guide](python/README.md) for synthetic cohort generation, training, evaluation and scoring, the [synthetic quickstart notebook](python/zebra_open/examples/quickstart.ipynb), and [methods](METHODS.md) for the modeling approach. No trained weights, clinical datasets, research analyses, generated results or experimental branches are included. Notebook outputs were cleared for distribution. See [license](LICENSE) and [clinical use notice](CLINICAL_USE_NOTICE.md).
