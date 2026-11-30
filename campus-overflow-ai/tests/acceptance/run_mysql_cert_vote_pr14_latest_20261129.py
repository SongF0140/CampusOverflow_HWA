from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


backend = Path(__file__).resolve().parents[2] / "backend"
env = os.environ.copy()
if not env.get("TEST_MYSQL_DATABASE_URL"):
    raise SystemExit("必须通过 TEST_MYSQL_DATABASE_URL 显式指定隔离 MySQL 测试库")
cmd = [
    sys.executable,
    "-m",
    "pytest",
    "-q",
    "tests/test_qa_certify_mysql.py",
    "tests/test_interaction_mysql_concurrency.py",
    "-k",
    "mysql_toggle or mysql_vote_response_matches_db",
]
result = subprocess.run(cmd, cwd=backend, env=env, text=True)
raise SystemExit(result.returncode)
