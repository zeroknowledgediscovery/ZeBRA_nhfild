from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List

def iter_patients(path: str) -> Iterable[Dict[str, Any]]:
    """
    Read patient records from either:
      - JSON list file (first non-whitespace char '[')
      - JSONL file (one JSON object per line)
    """
    with open(path, "r", encoding="utf-8") as f:
        # peek first non-whitespace
        pos = f.tell()
        ch = f.read(1)
        while ch and ch.isspace():
            ch = f.read(1)
        f.seek(pos)
        if ch == "[":
            data = json.load(f)
            for row in data:
                yield row
        else:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                yield json.loads(line)

def load_patients(path: str) -> List[Dict[str, Any]]:
    return list(iter_patients(path))
