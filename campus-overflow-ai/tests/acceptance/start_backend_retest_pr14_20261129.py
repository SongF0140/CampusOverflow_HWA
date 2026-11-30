from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


root = Path(__file__).resolve().parents[2]
backend = root / "backend"
evidence = Path(__file__).resolve().parent
environment = os.environ.copy()
environment.update(
    {
        "BACKEND_DATABASE_URL": (
            os.environ["TEST_DATABASE_URL"]
        ),
        "BACKEND_JWT_SECRET": "acceptance-only-jwt-secret-2026-strong-value",
        "BACKEND_DEBUG": "true",
        "BACKEND_CORS_ORIGINS": "http://127.0.0.1:3001",
        "BACKEND_THREADPOOL_TOKENS": "200",
    }
)
stdout = (evidence / "backend-retest-pr14-20261129.log").open("w", encoding="utf-8")
stderr = (evidence / "backend-retest-pr14-20261129.err").open("w", encoding="utf-8")
process = subprocess.Popen(
    [
    str(backend / ".venv" / "Scripts" / "python.exe"),
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8002",
        "--workers",
        "1",
    ],
    cwd=backend,
    env=environment,
    stdout=stdout,
    stderr=stderr,
    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
)
print(process.pid)
