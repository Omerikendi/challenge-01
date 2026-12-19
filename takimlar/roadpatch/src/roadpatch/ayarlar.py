import json
from pathlib import Path

TAKIM_DIZINI = Path(__file__).resolve().parents[2]
VARSAYILAN = TAKIM_DIZINI / "config" / "roadpatch.json"


def yukle(yol=None) -> dict:
    yol = Path(yol) if yol else VARSAYILAN
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def takim_yolu(goreli: str) -> Path:
    p = Path(goreli)
    return p if p.is_absolute() else TAKIM_DIZINI / p
