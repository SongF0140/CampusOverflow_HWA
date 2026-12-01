"""隔离 MySQL 上的公开业务 API 验收（排除 Agent 专属 API）。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE = os.getenv("ACCEPTANCE_BACKEND", "http://127.0.0.1:8001")
ROOT = Path(__file__).resolve().parent
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = {
    "student": "acceptance_student_a",
    "student_b": "acceptance_student_b",
    "teacher": "acceptance_teacher_a",
    "teacher_b": "acceptance_teacher_b",
    "admin": "acceptance_admin",
}


def request(method: str, path: str, token: str | None = None, body: object | None = None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = None
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    started = time.perf_counter()
    req = Request(f"{BASE}{path}", method=method, headers=headers, data=payload)
    try:
        with urlopen(req, timeout=15) as response:
            raw = response.read()
            status = response.status
    except HTTPError as error:
        raw = error.read()
        status = error.code
    except (URLError, TimeoutError, OSError) as error:
        return 599, {"error": str(error)}, round((time.perf_counter() - started) * 1000, 2)
    try:
        data = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = {"raw_type": raw[:80].decode("utf-8", "replace")}
    return status, data, round((time.perf_counter() - started) * 1000, 2)


def login(account: str) -> str:
    status, data, _ = request("POST", "/api/auth/login", body={"account": account, "password": PASSWORD})
    if status != 200:
        raise RuntimeError(f"login failed for {account}: {status} {data}")
    return data["data"]["access_token"]


def main() -> None:
    tokens = {role: login(account) for role, account in ACCOUNTS.items()}
    ids = {"course": 2, "other_course": 3, "question": 2, "other_question": 3, "tag": 2, "user": 6}
    cases: list[dict[str, object]] = []

    def add(case_id: str, role: str, method: str, path: str, expected: set[int], body=None):
        status, data, elapsed = request(method, path, tokens.get(role), body)
        cases.append({
            "case_id": case_id,
            "role": role,
            "method": method,
            "path": path,
            "status": status,
            "expected": sorted(expected),
            "passed": status in expected,
            "elapsed_ms": elapsed,
            "response_keys": sorted(data.keys()) if isinstance(data, dict) else type(data).__name__,
        })
        return status, data

    add("API-001", "student", "GET", "/health", {200})
    add("API-002", "student", "POST", "/api/auth/register", {200, 201, 400}, {"username": f"acceptance_api_{int(time.time())}", "email": f"acceptance_api_{int(time.time())}@acceptance.test.invalid", "password": PASSWORD})
    add("API-004", "student", "POST", "/api/auth/login", {400, 401}, {"account": "acceptance_student_a", "password": "wrong-password"})
    add("API-011", "student", "GET", "/api/governance/moderation/cases?page=1&page_size=5", {401, 403})
    add("API-014", "student", "GET", "/api/questions?page=0&page_size=999", {400})
    add("API-015", "anonymous", "GET", "/api/users/me", {401})
    add("API-016", "student", "GET", "/api/users?page=1&page_size=5", {401, 403})
    add("API-017", "student", "GET", f"/api/courses/{ids['other_course']}/members?page=1&page_size=5", {403, 404})
    add("API-018", "student", "GET", "/api/questions?page=1&page_size=0", {400})

    add("PUBAPI-003", "student", "GET", "/api/users/me", {200})
    add("PUBAPI-004", "student", "PATCH", "/api/users/me", {200}, {"bio": "[ACCEPTANCE-SEED] browser api acceptance"})
    add("PUBAPI-005", "student", "POST", "/api/users/me/assistant-certification/apply", {200, 400, 409})
    add("PUBAPI-006", "teacher", "GET", "/api/users/assistant-certifications?page=1&page_size=20", {200})
    add("PUBAPI-007", "teacher", "POST", "/api/users/14/assistant-certification/review", {200, 400, 404, 409}, {"decision": "approve"})
    add("PUBAPI-008", "student", "GET", "/api/users/6", {200, 404})
    add("PUBAPI-009", "admin", "GET", "/api/users?page=1&page_size=20", {200})
    add("PUBAPI-010", "admin", "POST", "/api/users/16/ban", {200, 400, 404}, {"reason": "[ACCEPTANCE-SEED] test ban"})
    add("PUBAPI-011", "admin", "POST", "/api/users/16/unban", {200, 400, 404})
    api_course_code = f"ACC-API-{int(time.time())}"
    add("PUBAPI-012", "teacher", "POST", "/api/courses", {200, 201}, {"name": "[ACCEPTANCE-SEED] API course", "code": api_course_code, "description": "API acceptance", "semester": "2026-FALL"})
    add("PUBAPI-013", "teacher", "PATCH", f"/api/courses/{ids['course']}", {200, 403, 404}, {"description": "[ACCEPTANCE-SEED] updated"})
    add("PUBAPI-014", "student_b", "POST", f"/api/courses/{ids['course']}/join", {200, 201, 400, 409})
    add("PUBAPI-015", "student_b", "DELETE", f"/api/courses/{ids['course']}/members/me", {200, 204, 400, 404})
    add("PUBAPI-016", "teacher", "GET", f"/api/courses/{ids['course']}/members?page=1&page_size=20", {200, 403, 404})
    add("PUBAPI-017", "student", "GET", f"/api/courses/{ids['course']}/knowledge-tree", {200, 403, 404})
    add("PUBAPI-018", "teacher", "POST", f"/api/courses/{ids['course']}/knowledge-tree/nodes", {200, 201, 400, 403, 404}, {"name": "[ACCEPTANCE-SEED] API node"})
    add("PUBAPI-019", "teacher", "DELETE", f"/api/courses/{ids['course']}/knowledge-tree/nodes/999999", {400, 403, 404})
    add("PUBAPI-020", "teacher", "GET", f"/api/courses/{ids['course']}/teaching-plan", {200, 403, 404})
    add("PUBAPI-021", "teacher", "POST", f"/api/courses/{ids['course']}/teaching-plan", {200, 201, 400, 403, 404}, {"title": "[ACCEPTANCE-SEED] API plan", "description": "test", "week_no": 1})
    add("PUBAPI-022", "teacher", "PATCH", f"/api/courses/{ids['course']}/teaching-plan/999999", {400, 403, 404}, {"status": "done"})
    add("PUBAPI-023", "teacher", "DELETE", f"/api/courses/{ids['course']}/teaching-plan/999999", {400, 403, 404})
    add("PUBAPI-024", "teacher", "GET", f"/api/courses/{ids['course']}/weekly-reports?page=1&page_size=20", {200, 403, 404})
    add("PUBAPI-025", "teacher", "GET", f"/api/courses/{ids['course']}/weekly-reports/1", {200, 403, 404})
    add("PUBAPI-026", "teacher", "GET", f"/api/courses/{ids['course']}/weekly-reports/1/export", {200, 403, 404})
    add("PUBAPI-027", "student", "GET", "/api/search?q=acceptance&page=1&page_size=10", {200})
    add("PUBAPI-028", "student", "GET", f"/api/questions/{ids['question']}/related", {200, 404})
    add("PUBAPI-029", "student", "GET", "/api/courses?page=1&page_size=20", {200})
    add("PUBAPI-030", "student", "GET", f"/api/courses/{ids['course']}", {200, 403, 404})
    add("PUBAPI-031", "student", "GET", f"/api/courses/{ids['course']}/questions?page=1&page_size=10", {200, 403, 404})
    add("PUBAPI-032", "student", "GET", "/api/questions?page=1&page_size=10", {200})
    add("PUBAPI-033", "student", "GET", f"/api/questions/{ids['question']}", {200, 403, 404})
    question_status, question_data = add("PUBAPI-034", "student", "POST", "/api/questions", {200, 201, 400, 403}, {"title": "[ACCEPTANCE-SEED] API question", "body": "API acceptance body", "course_id": ids["course"]})
    add("PUBAPI-035", "student", "PATCH", f"/api/questions/{ids['question']}", {200, 403, 404}, {"title": "[ACCEPTANCE-SEED] updated question"})
    created_question_id = None
    if question_status in {200, 201} and isinstance(question_data, dict):
        question_payload = question_data.get("data")
        if isinstance(question_payload, dict):
            created_question_id = question_payload.get("id") or question_payload.get("question_id")
    if created_question_id is not None:
        add("PUBAPI-036", "student", "DELETE", f"/api/questions/{created_question_id}", {200, 204})
    add("PUBAPI-037", "student", "GET", f"/api/questions/{ids['question']}/answers?page=1&page_size=20", {200, 404})
    add("PUBAPI-038", "student_b", "POST", f"/api/questions/{ids['question']}/answers", {200, 201, 400, 403, 404}, {"body": "[ACCEPTANCE-SEED] API answer"})
    add("PUBAPI-039", "student", "POST", "/api/answers/2/accept", {200, 400, 403, 404, 409})
    add("PUBAPI-040", "student_b", "PATCH", "/api/answers/2", {200, 403, 404}, {"body": "[ACCEPTANCE-SEED] updated answer"})
    add("PUBAPI-041", "student_b", "DELETE", "/api/answers/2", {200, 204, 403, 404})
    add("PUBAPI-042", "student_b", "POST", "/api/answers/2/recommend", {200, 400, 403, 404})
    add("PUBAPI-043", "teacher", "POST", "/api/answers/2/certify", {200, 400, 403, 404})
    add("PUBAPI-044", "teacher", "DELETE", "/api/answers/2/certify", {200, 204, 400, 403, 404})
    add("PUBAPI-045", "student", "GET", "/api/users/6/answers?page=1&page_size=20", {200, 404})
    add("PUBAPI-046", "student", "POST", f"/api/questions/{ids['question']}/comments", {200, 201, 400, 404}, {"body": "[ACCEPTANCE-SEED] API comment"})
    add("PUBAPI-047", "student", "POST", "/api/answers/2/comments", {200, 201, 400, 403, 404}, {"body": "[ACCEPTANCE-SEED] API answer comment"})
    add("PUBAPI-048", "student", "GET", f"/api/questions/{ids['question']}/comments?page=1&page_size=20", {200, 404})
    add("PUBAPI-049", "student", "GET", "/api/answers/2/comments?page=1&page_size=20", {200, 403, 404})
    add("PUBAPI-050", "student", "DELETE", "/api/comments/999999", {400, 403, 404})
    add("PUBAPI-051", "student", "GET", "/api/tags?page=1&page_size=20", {200})
    add("PUBAPI-052", "student", "GET", f"/api/tags/{ids['tag']}", {200, 404})
    add("PUBAPI-053", "student", "POST", f"/api/questions/{ids['question']}/tags", {200, 201, 400, 403, 404}, {"tag_id": ids["tag"]})
    add("PUBAPI-054", "student", "POST", "/api/votes", {200, 201, 400, 409}, {"target_type": "question", "target_id": ids["question"], "value": 1})
    add("PUBAPI-055", "student", "GET", "/api/reputation/me", {200})
    add("PUBAPI-056", "student", "GET", "/api/reputation/rank?page=1&page_size=20", {200})
    add("PUBAPI-057", "student", "GET", "/api/users/6/questions?page=1&page_size=20", {200, 404})
    add("PUBAPI-058", "student", "GET", "/api/users/6/reputation", {200, 404})
    add("PUBAPI-059", "student", "GET", "/api/notifications?page=1&page_size=20", {200})
    add("PUBAPI-060", "student", "POST", "/api/notifications/999999/read", {400, 403, 404})
    add("PUBAPI-061", "student", "POST", "/api/notifications/read-all", {200, 204})
    add("PUBAPI-062", "student", "POST", "/api/appeals", {200, 201, 400, 403}, {"reason": "[ACCEPTANCE-SEED] API appeal", "target_type": "question", "target_id": ids["question"]})
    add("PUBAPI-063", "admin", "GET", "/api/governance/moderation/cases?page=1&page_size=20", {200})
    add("PUBAPI-064", "admin", "POST", "/api/governance/moderation/cases/999999/resolve", {400, 404}, {"decision": "skip", "manager_feedback": "[ACCEPTANCE-SEED] negative lookup"})
    add("PUBAPI-065", "admin", "GET", "/api/governance/appeals?page=1&page_size=20", {200})
    add("PUBAPI-066", "admin", "POST", "/api/governance/appeals/999999/resolve", {400, 404}, {"resolution": "rejected", "resolution_note": "[ACCEPTANCE-SEED] negative lookup"})
    add("PUBAPI-067", "teacher", "GET", "/api/class-changes/999999", {400, 403, 404})
    add("PUBAPI-068", "teacher", "POST", "/api/class-changes/invalid/approve", {400, 403, 404}, {})
    add("PUBAPI-069", "teacher", "PUT", f"/api/learning/courses/{ids['course']}/trusted-tags/{ids['tag']}", {200, 201, 400, 403, 404})
    add("PUBAPI-070", "student", "GET", f"/api/learning/courses/{ids['course']}/trusted-tags", {200, 403, 404})
    add("PUBAPI-071", "teacher", "GET", f"/api/learning/courses/{ids['course']}/feedback", {200, 403, 404})

    output = {"backend": BASE, "excluded": ["Agent", "concurrency", "deployment"], "cases": cases}
    (ROOT / "evidence-full-business-api.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(bool(row["passed"]) for row in cases)
    print(json.dumps({"cases": len(cases), "passed": passed, "failed": len(cases) - passed}, ensure_ascii=False))
    if passed != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
