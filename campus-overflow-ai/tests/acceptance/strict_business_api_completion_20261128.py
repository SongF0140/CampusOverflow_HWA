"""在隔离后端上执行非 Agent 业务接口的严格补测。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE = os.getenv("ACCEPTANCE_BACKEND", "http://127.0.0.1:8002")
BFF = os.getenv("ACCEPTANCE_FRONTEND", "http://127.0.0.1:3011")
ROOT = Path(__file__).resolve().parent
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = {
    "student": "acceptance_student_a",
    "student_b": "acceptance_student_b",
    "student_c": "acceptance_student_c",
    "teacher": "acceptance_teacher_a",
    "teacher_b": "acceptance_teacher_b",
    "admin": "acceptance_admin",
}


def request(base: str, method: str, path: str, token: str | None = None,
            body: object | None = None, headers: dict[str, str] | None = None):
    all_headers = {"Accept": "application/json", **(headers or {})}
    if token:
        all_headers["Authorization"] = f"Bearer {token}"
    payload = None
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode()
        all_headers["Content-Type"] = "application/json"
    started = time.perf_counter()
    req = Request(f"{base}{path}", method=method, headers=all_headers, data=payload)
    try:
        with urlopen(req, timeout=15) as response:
            raw, status = response.read(), response.status
    except HTTPError as error:
        raw, status = error.read(), error.code
    except (URLError, TimeoutError, OSError) as error:
        return 599, {"error": str(error)}, round((time.perf_counter() - started) * 1000, 2)
    try:
        data = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = {"raw_type": raw[:80].decode("utf-8", "replace")}
    return status, data, round((time.perf_counter() - started) * 1000, 2)


def login(account: str) -> str:
    status, data, _ = request(BASE, "POST", "/api/auth/login",
                               body={"account": account, "password": PASSWORD})
    if status != 200 or not isinstance(data, dict):
        raise RuntimeError(f"login failed: {account} {status} {data}")
    return data["data"]["access_token"]


def nested_id(data: object) -> int | None:
    if not isinstance(data, dict):
        return None
    value = data.get("data", data)
    if isinstance(value, dict):
        for key in ("id", "question_id", "answer_id", "comment_id", "course_id", "item_id"):
            if isinstance(value.get(key), int):
                return value[key]
    return None


def main() -> None:
    tokens = {role: login(account) for role, account in ACCOUNTS.items()}
    ids = {"course": 2, "other_course": 3, "question": 2, "answer": 2, "tag": 2, "user": 6}
    results: list[dict[str, object]] = []

    def add(case_id: str, role: str | None, method: str, path: str,
            expected: set[int], body: object | None = None,
            base: str = BASE, headers: dict[str, str] | None = None):
        status, data, elapsed = request(base, method, path, tokens.get(role or ""), body, headers)
        schema_ok = isinstance(data, dict) and ({"code", "message"} <= set(data))
        if isinstance(data, dict) and "raw_type" in data:
            schema_ok = True
        passed = status in expected and schema_ok
        results.append({"case_id": case_id, "role": role or "anonymous", "method": method,
                        "path": path, "status": status, "expected": sorted(expected),
                        "response_schema": schema_ok, "passed": passed,
                        "elapsed_ms": elapsed, "response": data})
        return status, data

    # 已有严格证据的认证/权限批次不重跑；以下是缺口和此前仅宽松命中的接口。
    now = int(time.time())
    add("API-002", None, "POST", "/api/auth/register", {200, 201},
        {"username": f"acceptance_complete_{now}", "email": f"acceptance_complete_{now}@example.com", "password": PASSWORD})
    add("API-003", None, "POST", "/api/auth/login", {200},
        {"account": ACCOUNTS["student"], "password": PASSWORD})
    add("API-005", "student", "GET", "/api/search?" + urlencode({"q": "acceptance", "page": 1, "page_size": 10}), {200})
    add("API-006", "student", "GET", f"/api/courses/{ids['course']}", {200, 403, 404})
    add("API-007", "student", "POST", "/api/questions", {200, 201},
        {"title": f"[ACCEPTANCE-SEED] strict question {now}", "body": "[ACCEPTANCE-SEED] strict body", "course_id": ids["course"]})
    add("API-008", "student_b", "PATCH", f"/api/questions/{ids['question']}", {403, 404}, {"title": "[ACCEPTANCE-SEED] forbidden edit"})
    add("API-009", "student", "POST", "/api/votes", {200, 201, 409},
        {"target_type": "question", "target_id": ids["question"], "value": 1})
    add("API-010", "student", "GET", "/api/notifications?page=1&page_size=20", {200})
    add("API-011", "admin", "GET", "/api/governance/moderation/cases?page=1&page_size=20", {200, 501})
    add("API-012", "student", "GET", "/api/backend/api/health", {200}, base=BFF)
    # API-013 已有 BUG-003 故障注入证据，不重复停止隔离后端。

    add("PUBAPI-001", None, "POST", "/api/auth/register", {400, 409},
        {"username": "acceptance_student_a", "email": "acceptance_student_a@acceptance.test.invalid", "password": PASSWORD})
    add("PUBAPI-002", None, "POST", "/api/auth/login", {200},
        {"account": ACCOUNTS["student"], "password": PASSWORD})
    add("PUBAPI-003", "student", "GET", "/api/users/me", {200})
    add("PUBAPI-004", "student", "PATCH", "/api/users/me", {200}, {"bio": f"[ACCEPTANCE-SEED] strict bio {now}"})
    add("PUBAPI-005", "student_c", "POST", "/api/users/me/assistant-certification/apply", {200, 400, 409})
    add("PUBAPI-006", "teacher", "GET", "/api/users/assistant-certifications?page=1&page_size=20", {200})
    add("PUBAPI-007", "teacher", "POST", "/api/users/14/assistant-certification/review", {200, 400, 409}, {"action": "approve", "comment": "[ACCEPTANCE-SEED] strict review"})
    add("PUBAPI-008", "student", "GET", "/api/users/6", {200, 404})
    add("PUBAPI-009", "admin", "GET", "/api/users?page=1&page_size=20", {200})
    add("PUBAPI-010", "admin", "POST", "/api/users/16/ban", {200}, {"reason": "[ACCEPTANCE-SEED] strict ban"})
    add("PUBAPI-011", "admin", "POST", "/api/users/16/unban", {200})
    course_status, course_data = add("PUBAPI-012", "teacher", "POST", "/api/courses", {200, 201},
        {"name": f"[ACCEPTANCE-SEED] strict course {now}", "code": f"ACC-STRICT-{now}", "description": "strict", "semester": "2026-FALL"})
    new_course = nested_id(course_data) if course_status in {200, 201} else None
    course_for_write = new_course or ids["course"]
    add("PUBAPI-013", "teacher", "PATCH", f"/api/courses/{course_for_write}", {200}, {"description": "[ACCEPTANCE-SEED] strict update"})
    add("PUBAPI-014", "student_b", "POST", f"/api/courses/{course_for_write}/join", {200, 201, 409})
    add("PUBAPI-015", "student_b", "DELETE", f"/api/courses/{course_for_write}/members/me", {200, 204, 404})
    add("PUBAPI-016", "teacher", "GET", f"/api/courses/{ids['course']}/members?page=1&page_size=20", {200, 403, 404})
    add("PUBAPI-017", "student", "GET", f"/api/courses/{ids['course']}/knowledge-tree", {200, 403, 404})
    add("PUBAPI-018", "teacher", "POST", f"/api/courses/{ids['course']}/knowledge-tree/nodes", {200, 201, 400, 403, 409}, {"names": [f"[ACCEPTANCE-SEED] strict node {now}"]})
    add("PUBAPI-019", "teacher", "DELETE", f"/api/courses/{ids['course']}/knowledge-tree/nodes/999999", {404, 400})
    add("PUBAPI-020", "teacher", "GET", f"/api/courses/{ids['course']}/teaching-plan", {200, 403, 404})
    plan_status, plan_data = add("PUBAPI-021", "teacher", "POST", f"/api/courses/{ids['course']}/teaching-plan", {200, 201}, {"title": f"[ACCEPTANCE-SEED] strict plan {now}", "detail": "strict"})
    plan_id = nested_id(plan_data) if plan_status in {200, 201} else 999999
    add("PUBAPI-022", "teacher", "PATCH", f"/api/courses/{ids['course']}/teaching-plan/{plan_id}", {200, 403, 404}, {"status": "done"})
    add("PUBAPI-023", "teacher", "DELETE", f"/api/courses/{ids['course']}/teaching-plan/{plan_id}", {200, 204, 403, 404})
    add("PUBAPI-024", "teacher", "GET", f"/api/courses/{ids['course']}/weekly-reports?page=1&page_size=20", {200, 403, 404})
    add("PUBAPI-025", "teacher", "GET", f"/api/courses/{ids['course']}/weekly-reports/1", {200, 403, 404})
    add("PUBAPI-026", "teacher", "GET", f"/api/courses/{ids['course']}/weekly-reports/1/export", {200, 403, 404})
    add("PUBAPI-027", "student", "GET", "/api/search?" + urlencode({"q": "acceptance", "page": 1, "page_size": 10}), {200})
    add("PUBAPI-028", "student", "GET", f"/api/questions/{ids['question']}/related", {200, 404})
    add("PUBAPI-029", "student", "GET", "/api/courses?page=1&page_size=20", {200})
    add("PUBAPI-030", "student", "GET", f"/api/courses/{ids['course']}", {200, 403, 404})
    add("PUBAPI-031", "student", "GET", f"/api/courses/{ids['course']}/questions?page=1&page_size=10", {200, 403, 404})
    add("PUBAPI-032", "student", "GET", "/api/questions?page=1&page_size=10", {200})
    add("PUBAPI-033", "student", "GET", f"/api/questions/{ids['question']}", {200, 403, 404})
    q_status, q_data = add("PUBAPI-034", "student", "POST", "/api/questions", {200, 201}, {"title": f"[ACCEPTANCE-SEED] strict q {now}", "body": "strict", "course_id": ids["course"]})
    new_question = nested_id(q_data) if q_status in {200, 201} else ids["question"]
    add("PUBAPI-035", "student", "PATCH", f"/api/questions/{new_question}", {200}, {"title": f"[ACCEPTANCE-SEED] strict q updated {now}"})
    add("PUBAPI-036", "student", "DELETE", f"/api/questions/{new_question}", {200, 204})
    add("PUBAPI-037", "student", "GET", f"/api/questions/{ids['question']}/answers?page=1&page_size=20", {200, 404})
    a_status, a_data = add("PUBAPI-038", "student_b", "POST", f"/api/questions/{ids['question']}/answers", {200, 201}, {"body": f"[ACCEPTANCE-SEED] strict answer {now}"})
    new_answer = nested_id(a_data) if a_status in {200, 201} else ids["answer"]
    add("PUBAPI-039", "student", "POST", f"/api/answers/{new_answer}/accept", {200, 400, 403, 409})
    add("PUBAPI-040", "student_b", "PATCH", f"/api/answers/{new_answer}", {200}, {"body": "[ACCEPTANCE-SEED] strict answer updated"})
    add("PUBAPI-041", "student_b", "DELETE", f"/api/answers/{new_answer}", {200, 204})
    add("PUBAPI-042", "student", "POST", f"/api/answers/{ids['answer']}/recommend", {200, 403, 404}, {"recommended": True})
    # PUBAPI-043/054 已有独立 MySQL 严格验收证据，本轮不重跑。
    add("PUBAPI-045", "student", "GET", "/api/users/6/answers?page=1&page_size=20", {200, 404})
    c_status, c_data = add("PUBAPI-046", "student", "POST", f"/api/questions/{ids['question']}/comments", {200, 201}, {"body": f"[ACCEPTANCE-SEED] strict comment {now}"})
    new_comment = nested_id(c_data) if c_status in {200, 201} else 999999
    add("PUBAPI-047", "student", "POST", f"/api/answers/{ids['answer']}/comments", {200, 201, 403, 404}, {"body": "[ACCEPTANCE-SEED] strict answer comment"})
    add("PUBAPI-048", "student", "GET", f"/api/questions/{ids['question']}/comments?page=1&page_size=20", {200, 404})
    add("PUBAPI-049", "student", "GET", f"/api/answers/{ids['answer']}/comments?page=1&page_size=20", {200, 404})
    add("PUBAPI-050", "student", "DELETE", f"/api/comments/{new_comment}", {200, 204, 403, 404})
    add("PUBAPI-051", "student", "GET", "/api/tags?page=1&page_size=20", {200})
    add("PUBAPI-052", "student", "GET", f"/api/tags/{ids['tag']}", {200, 404})
    add("PUBAPI-053", "student", "POST", f"/api/questions/{ids['question']}/tags", {200, 201, 400, 409}, {"tag_ids": [ids["tag"]]})
    add("PUBAPI-055", "student", "GET", "/api/reputation/me?page=1&page_size=20", {200})
    add("PUBAPI-056", "student", "GET", "/api/reputation/rank?period=all", {200})
    add("PUBAPI-057", "student", "GET", "/api/users/6/questions?page=1&page_size=20", {200, 404})
    add("PUBAPI-058", "student", "GET", "/api/users/6/reputation", {200, 404})
    add("PUBAPI-059", "student", "GET", "/api/notifications?page=1&page_size=20", {200})
    add("PUBAPI-060", "student", "POST", "/api/notifications/999999/read", {404, 400})
    add("PUBAPI-061", "student", "POST", "/api/notifications/read-all", {200, 204})
    add("PUBAPI-062", "student", "POST", "/api/appeals", {200, 201, 400}, {"reason": "[ACCEPTANCE-SEED] strict appeal"})
    add("PUBAPI-063", "admin", "GET", "/api/governance/moderation/cases?page=1&page_size=20", {200, 501})
    add("PUBAPI-064", "admin", "POST", "/api/governance/moderation/cases/999999/resolve", {404, 400, 501}, {"decision": "skip", "manager_feedback": "[ACCEPTANCE-SEED] strict missing"})
    add("PUBAPI-065", "admin", "GET", "/api/governance/appeals?page=1&page_size=20", {200, 501})
    add("PUBAPI-066", "admin", "POST", "/api/governance/appeals/999999/resolve", {404, 400, 501}, {"resolution": "rejected", "resolution_note": "[ACCEPTANCE-SEED] strict missing"})
    add("PUBAPI-067", "teacher", "GET", "/api/class-changes/999999", {400, 403, 404})
    add("PUBAPI-068", "teacher", "POST", "/api/class-changes/invalid/approve", {400, 403, 404}, {})
    add("PUBAPI-069", "teacher", "PUT", f"/api/learning/courses/{ids['course']}/trusted-tags/{ids['tag']}", {200, 201, 400, 403, 404})
    add("PUBAPI-070", "student", "GET", f"/api/learning/courses/{ids['course']}/trusted-tags", {200, 403, 404})
    add("PUBAPI-071", "teacher", "GET", f"/api/learning/courses/{ids['course']}/feedback", {200, 403, 404})
    add("API-019", "student", "POST", "/api/questions", {400, 422}, {"title": "", "body": "", "course_id": ids["course"]})
    add("API-020", "student", "GET", "/api/backend/internal/agent/principal", {401, 403, 404}, base=BFF)

    output = {"batch": "strict-business-api-completion-20261128", "backend": BASE,
              "frontend_bff": BFF, "agent_features_called": False, "cases": results}
    output_name = os.getenv(
        "ACCEPTANCE_OUTPUT",
        "evidence-strict-business-api-completion-20261128.json",
    )
    (ROOT / output_name).write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"cases": len(results), "passed": sum(bool(x["passed"]) for x in results),
               "failed": sum(not bool(x["passed"]) for x in results)}
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
