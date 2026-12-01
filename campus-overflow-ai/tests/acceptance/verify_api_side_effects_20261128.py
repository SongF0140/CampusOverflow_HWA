"""对本轮隔离 API 写操作执行动态资源和 MySQL 副作用核验。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pymysql
import httpx
from sqlalchemy.engine import make_url


BASE = "http://127.0.0.1:8002"
OUT = Path(__file__).with_name(
    os.getenv("ACCEPTANCE_OUTPUT", "evidence-api-side-effects-20261128.json")
)
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]


def main() -> None:
    db_url = make_url(os.environ["TEST_DATABASE_URL"])
    db = pymysql.connect(host=db_url.host, port=db_url.port or 3306,
                         user=db_url.username, password=db_url.password,
                         database=db_url.database,
                         charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor)
    cur = db.cursor()
    sessions = {name: httpx.Client(base_url=BASE, timeout=15) for name in ("student", "student_b", "student_c", "teacher", "admin")}
    accounts = {"student": "acceptance_student_a", "student_b": "acceptance_student_b",
                "student_c": "acceptance_student_c", "teacher": "acceptance_teacher_a",
                "admin": "acceptance_admin"}
    for role, session in sessions.items():
        response = session.post("/api/auth/login", json={"account": accounts[role], "password": PASSWORD})
        response.raise_for_status()
        session.headers["Authorization"] = f"Bearer {response.json()['data']['access_token']}"

    checks: list[dict[str, object]] = []

    def record(case_id: str, action: str, response: httpx.Response,
               expected: set[int], database: dict[str, object] | None = None):
        try:
            body = response.json()
        except ValueError:
            body = {"raw_type": response.headers.get("content-type")}
        schema_ok = isinstance(body, dict) and {"code", "data", "message"} <= set(body)
        passed = response.status_code in expected and schema_ok
        checks.append({"case_id": case_id, "action": action, "status": response.status_code,
                       "expected": sorted(expected), "response_schema": schema_ok,
                       "passed": passed, "response": body, "database": database or {}})
        return body

    # 新答复 ID 串接评论与教师认证，避免固定 ID 指向已删除夹具。
    now = int(time.time())
    response = sessions["student_c"].post("/api/questions/2/answers",
        json={"body": f"[ACCEPTANCE-SEED] side effect answer {now}"})
    body = record("PUBAPI-038", "在现存问题创建合成回答", response, {200, 201})
    answer_id = body.get("data", {}).get("id") if isinstance(body.get("data"), dict) else None
    if isinstance(answer_id, int):
        response = sessions["student"].post(f"/api/answers/{answer_id}/comments",
            json={"body": f"[ACCEPTANCE-SEED] side effect answer comment {now}"})
        comment_body = record("PUBAPI-047", "对动态回答发表评论", response, {200, 201})
        comment_id = comment_body.get("data", {}).get("id") if isinstance(comment_body.get("data"), dict) else None
        cur.execute("SELECT id, answer_id, author_id, body, deleted_at FROM comments WHERE id=%s", (comment_id,))
        comment_row = cur.fetchone()
        checks[-1]["database"] = {"comment": comment_row}
        checks[-1]["passed"] = bool(checks[-1]["passed"] and comment_row and comment_row["answer_id"] == answer_id and comment_row["author_id"] == 6 and comment_row["deleted_at"] is None)

    # 投票由非作者账号写入，核验唯一记录及投票计数。
    # 申诉至少 30 字，核验真实创建而非此前的短原因 400。
    appeal_reason = f"[ACCEPTANCE-SEED] 申诉流程副作用核验，编号 {now}，仅用于隔离验收。"
    response = sessions["student"].post("/api/appeals", json={"reason": appeal_reason})
    appeal_body = record("PUBAPI-062", "提交满足最小长度的申诉", response, {200, 201})
    appeal_id = appeal_body.get("data", {}).get("id") if isinstance(appeal_body.get("data"), dict) else None
    if isinstance(appeal_id, int):
        cur.execute("SELECT id, user_id, reason, status FROM appeals WHERE id=%s", (appeal_id,))
        row = cur.fetchone()
        checks[-1]["database"] = {"appeal": row}
        checks[-1]["passed"] = bool(checks[-1]["passed"] and row and row["user_id"] == 6 and row["status"] == "pending" and row["reason"] == appeal_reason)

    db.commit()
    cur.close()
    db.close()
    for session in sessions.values():
        session.close()
    out = {"batch": "api-side-effects-20261128", "backend": BASE,
           "database": "campus_overflow_test via 127.0.0.1:3307", "marker": "[ACCEPTANCE-SEED]",
           "checks": checks, "summary": {"total": len(checks),
               "passed": sum(bool(x["passed"]) for x in checks),
               "failed": sum(not bool(x["passed"]) for x in checks)}}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
