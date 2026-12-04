"""Start ShuttleTrack locally:  python run.py   →  http://127.0.0.1:5000"""
import os
from pathlib import Path

from shuttletrack import create_app
from shuttletrack.config import Config
from shuttletrack.db import Database
from shuttletrack.seed import seed

if __name__ == "__main__":
    if not Path(Config.DATABASE).exists():
        print("No database found – creating one with sample data…")
        seed(Database(Config.DATABASE))
    app = create_app()
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)), debug=Config.ENV == "development")
