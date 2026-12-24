"""Rules shared with the npm CLI, which ships an identical copy of rules.json."""

import json
from pathlib import Path

RULES = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8"))
