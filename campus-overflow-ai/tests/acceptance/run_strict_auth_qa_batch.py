"""严格验收批次：认证、搜索、问题写入和对象归属。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import create_engine, text


ROOT = Path(__file__).resolve().parent
BASE = os.getenv("ACCEPTANCE_BACKEND", "http://127.0.0.1:8001")
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = {
    "student": "acceptance_student_a",
    "student_b": "acceptance_student_b",
    "teacher_b": "acceptance_teacher_b",
}


def request(method: str, path: str, token: str | None = None, body: object | None = None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = None
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    req = Request(f"{BASE}{path}", method=method, headers=headers, data=payload)
    started = time.perf_counter()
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
        data = {"raw": raw[:80].decode("utf-8", "replace")}
    return status, data, round((time.perf_counter() - started) * 1000, 2)


def login(account: str) -> str:
    status, data, _ = request("POST", "/api/auth/login", body={"account": account, "password": PASSWORD})
    if status != 200 or not isinstance(data, dict):
        raise RuntimeError(f"login failed: {account} {status} {data}")
    return data["data"]["access_token"]


def main() -> None:
    tokens = {role: login(account) for role, account in ACCOUNTS.items()}
    rows: list[dict[str, object]] = []

    def case(case_id: str, role: str | None, method: str, path: str, expected: set[int], body=None, note=""):
        status, data, elapsed = request(method, path, tokens.get(role) if role else None, body)
        passed = status in expected
        rows.append({
            "case_id": case_id,
            "role": role or "anonymous",
            "method": method,
            "path": path,
            "status": status,
            "expected": sorted(expected),
            "passed": passed,
            "elapsed_ms": elapsed,
            "note": note,
            "data_keys": sorted(data.keys()) if isinstance(data, dict) else type(data).__name__,
        })
        return status, data

    unique = f"acceptance_strict_{int(time.time())}"
    status, data = case(
        "API-003", None, "POST", "/api/auth/login", {200},
        {"account": ACCOUNTS["student"], "password": PASSWORD},
        "合法测试账号登录必须返回 200 和 access_token。",
    )
    token = data.get("data", {}).get("access_token") if isinstance(data, dict) else None
    rows[-1]["token_present"] = bool(token)
    rows[-1]["passed"] = status == 200 and bool(token)
    case("API-004", None, "POST", "/api/auth/login", {401}, {"account": ACCOUNTS["student"], "password": "wrong-password"}, "错误密码必须拒绝。")
    case("API-005", "student", "GET", "/api/search?q=acceptance&page=1&page_size=5", {200}, note="合法搜索返回稳定分页结构。")
    case("API-014-A", "student", "GET", "/api/search?q=&page=1&page_size=5", {200, 400}, note="空关键词按接口契约返回可解释结果。")

    status, data = case(
        "API-007", "student", "POST", "/api/questions", {200, 201},
        {"title": f"{unique} question", "body": f"{unique} body", "course_id": 2},
        "成功创建问题并返回资源 id。",
    )
    question_id = None
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        question_id = data["data"].get("id")
    rows[-1]["resource_id"] = question_id
    rows[-1]["passed"] = status in {200, 201} and isinstance(question_id, int)

    if question_id:
        case("API-008-A", "student", "PATCH", f"/api/questions/{question_id}", {200}, {"title": f"{unique} updated"}, "作者可以修改本人问题。")
        case("API-017-A", "student_b", "PATCH", f"/api/questions/{question_id}", {403}, {"title": f"{unique} forbidden"}, "其他用户不能修改该问题。")
        case("API-008-B", "student", "DELETE", f"/api/questions/{question_id}", {200, 204}, note="作者删除本人问题。")
        status, _ = case("API-008-C", "student", "GET", f"/api/questions/{question_id}", {404}, note="软删除问题对普通详情不可见。")
        rows[-1]["passed"] = status == 404

    case("API-006-A", "student", "GET", "/api/courses/2", {200}, note="课程成员可读课程详情。")
    case("API-017-B", "teacher_b", "GET", "/api/courses/2/members?page=1&page_size=5", {403, 404}, note="非负责人教师不能读取其他课程成员。")

    database_url = os.getenv("TEST_DATABASE_URL", "")
    db_checks = []
    if database_url and question_id:
        engine = create_engine(database_url)
        with engine.connect() as conn:
            row = conn.execute(text("SELECT deleted_at, title FROM questions WHERE id=:id"), {"id": question_id}).mappings().one_or_none()
            db_checks.append({"question_id": question_id, "exists": row is not None, "soft_deleted": bool(row and row["deleted_at"]), "title": row["title"] if row else None})
        rows.append({"case_id": "DB-008", "role": "database", "method": "SELECT", "path": f"questions/{question_id}", "status": 1 if db_checks[-1]["soft_deleted"] else 0, "expected": [1], "passed": bool(db_checks[-1]["soft_deleted"]), "note": "核对删除接口的 MySQL 软删除副作用。", "db": db_checks[-1]})
    else:
        rows.append({"case_id": "DB-008", "role": "database", "method": "SELECT", "path": "questions/{created_id}", "status": 0, "expected": [1], "passed": False, "note": "未提供 TEST_DATABASE_URL，无法核对数据库副作用。"})

    output = {"backend": BASE, "batch": "strict-auth-qa", "database_checks": db_checks, "cases": rows}
    (ROOT / "evidence-strict-auth-qa.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(bool(item["passed"]) for item in rows)
    print(json.dumps({"cases": len(rows), "passed": passed, "failed": len(rows) - passed}, ensure_ascii=False))
    if passed != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
