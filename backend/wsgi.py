import os
import sys

# Ensure project root is on sys.path for WSGI servers (Gunicorn, uWSGI, Waitress, etc.)
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402

app = create_app()
application = app

if __name__ == "__main__":
    port = int(os.getenv("PORT", Config.PORT))
    app.run(host="0.0.0.0", port=port, debug=Config.DEBUG)
