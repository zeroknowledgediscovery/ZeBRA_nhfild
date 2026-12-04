# ZeBRA Open examples

This directory is distributed with the `zebra-open` Python package.

## Quickstart notebook

`quickstart.ipynb` demonstrates an end-to-end ZeBRA Open workflow using only synthetic data:

1. generate a longitudinal synthetic cohort;
2. inspect the generated cohort;
3. train a retrospective ZeBRA model;
4. evaluate discrimination and calibration; and
5. score patients with the fitted model.

No clinical or private data are required.

When working from a clone of the repository, install the package first:

```bash
python3 -m pip install -e ./python
```

After a PyPI release, the corresponding command is:

```bash
python3 -m pip install zebra-open
```

The installed notebook can also be located programmatically:

```python
from importlib.resources import files

notebook = files("zebra_open").joinpath("examples", "quickstart.ipynb")
print(notebook)
```
