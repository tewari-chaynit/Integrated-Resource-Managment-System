"""One-command development launcher for College IRMS.

Run this file directly from VS Code or execute ``python app.py``.
"""

import os

from app import create_app
from app.extensions import db
from app.seed import seed_database
from app.db_startup import ensure_database_current


app = create_app()


if __name__ == "__main__":
    # Make a first run work without separately invoking Flask CLI commands.
    with app.app_context():
        try:
            ensure_database_current()
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc
        seed_database()

    vscode_debug = os.getenv("IRMS_VSCODE_DEBUG") == "1"
    app.run(host="127.0.0.1", port=5000, debug=not vscode_debug,
            use_reloader=not vscode_debug, use_debugger=not vscode_debug)
