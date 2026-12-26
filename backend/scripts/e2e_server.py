"""Ephemeral local server used only by Playwright browser E2E tests.

Starts the real Flask application serving the built single-origin SPA from
``frontend/dist`` backed by a temporary SQLite database. Two modes are used:

* ``dev``        - development configuration with the local dev sign-in and demo mode.
* ``production`` - production configuration (no dev sign-in, secure cookie settings,
  ``AUTO_CREATE_SCHEMA=false``) used only to verify configuration-dependent
  rendering and health/readiness contracts. It is NOT a deployment.

Never point this script at real cloud credentials or a production database.
"""

from __future__ import annotations

import argparse
import base64
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _configure_environment(mode: str, port: int, db_file: Path) -> None:
    production = mode == "production"
    base_url = f"http://127.0.0.1:{port}"
    values = {
        "APP_ENV": "production" if production else "development",
        "ENVIRONMENT": "production" if production else "development",
        "TESTING": "false",
        "FLASK_SECRET_KEY": secrets.token_urlsafe(48),
        "CREDENTIAL_MASTER_KEY": base64.b64encode(os.urandom(32)).decode("ascii"),
        "DATABASE_URL": f"sqlite+pysqlite:///{db_file.as_posix()}",
        "BACKEND_URL": base_url,
        "FRONTEND_URL": base_url,
        "CORS_ORIGINS": base_url,
        "FRONTEND_DIST_DIR": str(ROOT / "frontend" / "dist"),
        "DEV_AUTH_ENABLED": "false" if production else "true",
        "DEMO_MODE_ENABLED": "true",
        "COOKIE_SECURE": "true" if production else "false",
        "COOKIE_SAMESITE": "None" if production else "Lax",
        "AUTO_CREATE_SCHEMA": "false" if production else "true",
        "RATE_LIMIT_ENABLED": "true",
        "TRUST_PROXY": "false",
        "LOG_LEVEL": "WARNING",
        "APP_RELEASE": f"e2e-{mode}",
        "ADMIN_EMAILS": "",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "GOOGLE_REDIRECT_URI": "",
        "GITHUB_CLIENT_ID": "",
        "GITHUB_CLIENT_SECRET": "",
        "GITHUB_REDIRECT_URI": "",
        "AWS_VERIFIED_ACCOUNT_IDS": "",
        "GCP_VERIFIED_PROJECT_IDS": "",
        "SENTRY_DSN": "",
        "SENTRY_TRACES_SAMPLE_RATE": "0.0",
        "LOG_DRAIN_URL": "",
        "LOG_DRAIN_TOKEN": "",
    }
    os.environ.update(values)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("dev", "production"), default="dev")
    parser.add_argument("--port", type=int, default=5055)
    args = parser.parse_args()

    db_file = Path(tempfile.gettempdir()) / f"multicloud-e2e-{args.mode}-{os.getpid()}.db"
    try:
        db_file.unlink()
    except FileNotFoundError:
        pass

    _configure_environment(args.mode, args.port, db_file)

    engine = None
    try:
        from app import create_app
        from app.config import Settings
        from app.db import build_engine
        from app.models import Base

        settings = Settings.from_env()
        if args.mode == "production":
            # Simulate the migration step (alembic upgrade head) before app startup.
            migration_engine = build_engine(settings)
            Base.metadata.create_all(migration_engine)
            migration_engine.dispose()

        app = create_app(settings)
        engine = app.extensions.get("engine")
        if not (ROOT / "frontend" / "dist" / "index.html").is_file():
            print("frontend/dist/index.html not found; run `npm run build` first.", file=sys.stderr, flush=True)
            return 2
        print(
            f"E2E {args.mode} server listening on http://127.0.0.1:{args.port} "
            f"(ephemeral SQLite in {db_file.parent})",
            flush=True,
        )
        app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False, threaded=True)
        return 0
    finally:
        if engine is not None:
            engine.dispose()
        try:
            db_file.unlink()
        except FileNotFoundError:
            pass
        except PermissionError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
