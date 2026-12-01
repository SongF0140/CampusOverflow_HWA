"""隔离环境只读业务验收，不调用 Agent、内部接口或任何写接口。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
BASE = os.getenv("ACCEPTANCE_BACKEND", "http://127.0.0.1:8001")
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = {
    "student": "acceptance_student_a",
    "teacher": "acceptance_teacher_a",
    "admin": "acceptance_admin",
}

CASES = [
    ("anonymous", "GET", "/health", {200}),
    ("anonymous", "GET", "/api/health", {200}),
    ("anonymous", "GET", "/api/search?q=acceptance&page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/courses?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/courses/1", {401}),
    ("anonymous", "GET", "/api/courses/1/questions?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/questions?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/questions/2", {401}),
    ("anonymous", "GET", "/api/questions/2/answers?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/questions/2/comments?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/tags?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/tags/1", {401}),
    ("anonymous", "GET", "/api/users/6/questions?page=1&page_size=5", {401}),
    ("anonymous", "GET", "/api/users/6/reputation", {401}),
    ("student", "GET", "/api/search?q=acceptance&page=1&page_size=5", {200}),
    ("student", "GET", "/api/courses?page=1&page_size=5", {200}),
    ("student", "GET", "/api/courses/1", {200, 404}),
    ("student", "GET", "/api/courses/1/questions?page=1&page_size=5", {200, 404}),
    ("student", "GET", "/api/questions?page=1&page_size=5", {200}),
    ("student", "GET", "/api/questions/2", {200, 404}),
    ("student", "GET", "/api/questions/2/answers?page=1&page_size=5", {200, 404}),
    ("student", "GET", "/api/questions/2/comments?page=1&page_size=5", {200, 404}),
    ("student", "GET", "/api/tags?page=1&page_size=5", {200}),
    ("student", "GET", "/api/tags/1", {200, 404}),
    ("student", "GET", "/api/users/6/questions?page=1&page_size=5", {200, 404}),
    ("student", "GET", "/api/users/6/reputation", {200, 404}),
    ("student", "GET", "/api/users/me", {200}),
    ("student", "GET", "/api/users/6", {200, 404}),
    ("student", "GET", "/api/notifications?page=1&page_size=5", {200}),
    ("student", "GET", "/api/reputation/me", {200}),
    ("student", "GET", "/api/reputation/rank?page=1&page_size=5", {200}),
    ("student", "GET", "/api/courses/1/members?page=1&page_size=5", {200, 403, 404}),
    ("teacher", "GET", "/api/users/assistant-certifications?page=1&page_size=5", {200, 403}),
    ("teacher", "GET", "/api/courses/1/members?page=1&page_size=5", {200, 403, 404}),
    ("teacher", "GET", "/api/courses/1/knowledge-tree", {200, 403, 404}),
    ("teacher", "GET", "/api/courses/1/teaching-plan", {200, 403, 404}),
    ("teacher", "GET", "/api/courses/1/weekly-reports?page=1&page_size=5", {200, 403, 404}),
    ("admin", "GET", "/api/users?page=1&page_size=5", {200}),
    ("admin", "GET", "/api/governance/moderation/cases?page=1&page_size=5", {200}),
    ("admin", "GET", "/api/governance/appeals?page=1&page_size=5", {200}),
    ("admin", "GET", "/api/governance/moderation/marks?page=1&page_size=5", {200}),
]


def call(path: str, token: str | None) -> tuple[int, float]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = Request(f"{BASE}{path}", headers=headers)
    started = time.perf_counter()
    try:
        with urlopen(request, timeout=15) as response:
            status = response.status
    except HTTPError as error:
        status = error.code
    except (URLError, TimeoutError, OSError):
        status = 599
    return status, round((time.perf_counter() - started) * 1000, 2)


def login(username: str) -> str:
    body = json.dumps({"account": username, "password": PASSWORD}).encode()
    request = Request(
        f"{BASE}/api/auth/login",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=15) as response:
        return json.loads(response.read())["data"]["access_token"]


def main() -> None:
    tokens = {role: login(account) for role, account in ACCOUNTS.items()}
    results = []
    for role, method, path, expected in CASES:
        token = None if role == "anonymous" else tokens[role]
        status, elapsed_ms = call(path, token)
        results.append(
            {
                "role": role,
                "method": method,
                "path": path,
                "status": status,
                "expected_statuses": sorted(expected),
                "passed": status in expected,
                "elapsed_ms": elapsed_ms,
            }
        )
    output = {"backend": BASE, "read_only_cases": results}
    (ROOT / "evidence-readonly-api.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    passed = sum(item["passed"] for item in results)
    failed = len(results) - passed
    print(json.dumps({"cases": len(results), "passed": passed, "failed": failed}, ensure_ascii=False))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
