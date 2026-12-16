from pathlib import Path

from dotenv import load_dotenv

# Contract tests against live servers read their URLs from .env, like the CLI does.
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
