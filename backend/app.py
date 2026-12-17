import os
import sys

# Ensure project root is on sys.path before importing the backend.app package
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", Config.PORT))
    debug = Config.DEBUG
    print(f"Starting CivicAI API Server on http://0.0.0.0:{port} (Debug={debug})")
    app.run(host="0.0.0.0", port=port, debug=debug)
