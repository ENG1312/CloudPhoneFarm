"""Pytest configuration: isolated SQLite DB + test-only settings.

Environment variables are assigned (not setdefault) so a developer's local .env
can never leak into the test run.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

# Make "app" importable when pytest is launched from anywhere.
sys.path.insert(0, str(BACKEND_DIR))
# Use the in-repo runtime package even if it was not pip-installed.
_runtime = REPO_ROOT / "runtime"
if _runtime.is_dir():
    sys.path.insert(0, str(_runtime))

_TMP = tempfile.mkdtemp(prefix="cpf-tests-")

os.environ["ENVIRONMENT"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production-use"
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TMP, "test.db")
os.environ["LOCAL_RUNTIME_ENABLED"] = "false"
os.environ["INITIAL_ADMIN_EMAIL"] = "admin@test.local"
os.environ["INITIAL_ADMIN_PASSWORD"] = "test-admin-password-123"
os.environ["POLL_INTERVAL_SECONDS"] = "3600"
os.environ["METRICS_INTERVAL_SECONDS"] = "3600"
os.environ["HOST_HEALTH_INTERVAL_SECONDS"] = "3600"
os.environ["ADB_SHELL_ALLOWLIST"] = "getprop,dumpsys,pm list,settings get,wm,am start,pm path"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"
