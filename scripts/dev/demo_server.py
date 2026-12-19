"""Run an isolated, disposable campus dataset for browser verification."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from flask_migrate import upgrade
from app import create_app
from app.seed import seed_database

app = create_app()
with app.app_context():
    upgrade(directory=str(ROOT / "migrations"))
    seed_database()
app.run(host="127.0.0.1", port=int(os.environ.get("IRMS_DEMO_PORT", "5058")), threaded=True)
