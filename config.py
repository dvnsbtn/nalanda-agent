"""Settings shared by every file. Values come from the .env file."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)  # .env wins over anything exported in the shell

ROOT = Path(__file__).parent
DOWNLOADS = ROOT / "downloads"   # raw slide files from Nalanda
NOTES = ROOT / "notes"           # finished notes: notes/<course>/<lecture>/notes.tex + notes.pdf
SITE = ROOT / "site"             # the generated website
LOGS = ROOT / "logs"             # one log file per run
DB_PATH = ROOT / "state.db"      # the agent's memory of what it already did

NALANDA_URL = "https://nalanda.bits-pilani.ac.in"
NALANDA_TOKEN = os.environ.get("NALANDA_TOKEN", "")

MODEL = os.environ.get("MODEL", "gemini-3.8-flash")
MAX_LECTURES_PER_RUN = int(os.environ.get("MAX_LECTURES_PER_RUN", "3"))

for folder in (DOWNLOADS, NOTES, SITE, LOGS):
    folder.mkdir(exist_ok=True)
