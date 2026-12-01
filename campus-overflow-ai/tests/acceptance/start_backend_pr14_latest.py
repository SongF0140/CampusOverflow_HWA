from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


root = Path(__file__).resolve().parents[2]
backend = root / "backend"
log = Path(__file__).with_name("backend-8002-pr14-latest.log")
err = Path(__file__).with_name("backend-8002-pr14-latest.err")
env = os.environ.copy()
env.update(
    {
        "BACKEND_DATABASE_URL": os.environ["TEST_DATABASE_URL"],
        "BACKEND_JWT_SECRET": "acceptance-only-jwt-secret-2026-strong-value",
        "BACKEND_DEBUG": "true",
        "BACKEND_CORS_ORIGINS": "http://127.0.0.1:3001",
        "BACKEND_THREADPOOL_TOKENS": "200",
    }
)
with log.open("w", encoding="utf-8") as stdout, err.open("w", encoding="utf-8") as stderr:
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8002", "--workers", "1"],
        cwd=backend,
        env=env,
        stdout=stdout,
        stderr=stderr,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
print(process.pid)
