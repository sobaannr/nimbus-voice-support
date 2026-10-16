import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parent

def db_path():
    return Path(os.getenv("SUPPORT_DB", "data/support.db"))

def timeout():
    return max(5, int(os.getenv("RUN_TIMEOUT_SECONDS", "120")))
