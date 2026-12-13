import os
import sys
from pathlib import Path

# Run tests offline & deterministic: no Gemini, no network job APIs, in-memory DB.
os.environ["GEMINI_API_KEY"] = ""
os.environ["ENABLE_REMOTIVE"] = "false"
os.environ["ADZUNA_APP_ID"] = ""
os.environ["JSEARCH_API_KEY"] = ""
os.environ["DB_BACKEND"] = "memory"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
