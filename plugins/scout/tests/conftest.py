"""Put gate/ and tools/ on the import path, as the hooks and commands run them."""

import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PLUGIN / "gate"), str(PLUGIN / "tools")]
