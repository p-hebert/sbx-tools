from pathlib import Path

# uv installs package data as ordinary files; no host helper installation needed.
ROOT = Path(__file__).resolve().parents[1] / "resources"
GUEST = ROOT / "guest"
STARTER = ROOT / "config-template"
