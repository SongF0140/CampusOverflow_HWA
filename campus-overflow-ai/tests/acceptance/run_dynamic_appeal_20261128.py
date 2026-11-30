"""Create a fresh isolated moderation target and verify the appeal write path."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import httpx
import pymysql
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8002"
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
MARKER = f"[ACCEPTANCE-SEED] PUBAPI-062-{int(time.time())}"


def main() -> None:
    client = httpx.Client(base_url=BASE, timeout=15)
    login = client.post("/api/auth/login", json={"account": "acceptance_student_a", "password": PASSWORD})
    login.raise_for_status()
    client.headers["Authorization"] = f"Bearer {login.json()['data']['access_token']}"
    created = client.post("/api/questions", json={
        "title": MARKER[:100], "body": f"{MARKER} appeal target", "course_id": 2,
    })
    created.raise_for_status()
    question_id = created.json()["data"]["id"]
    db_url = make_url(os.environ["TEST_DATABASE_URL"])
    db = pymysql.connect(
        host=db_url.host, port=db_url.port or 3306, user=db_url.username,
        password=db_url.password, database=db_url.database, charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        with db.cursor() as cur:
            cur.execute(
                "INSERT INTO moderation_cases "
                "(target_type,target_id,risk_level,source,reason,snapshot,status,resolution,resolved_by,resolved_at,trace_id,decision_source,decision_trace) "
                "VALUES ('question',%s,'mid','admin',%s,%s,'executed','hide',3,NOW(),%s,'manager_directed',%s)",
                (question_id, MARKER, json.dumps({"title": MARKER}, ensure_ascii=False),
                 f"appeal-{int(time.time())}", f"{MARKER} inserted executed case"),
            )
            case_id = cur.lastrowid
            cur.execute("UPDATE questions SET is_hidden=1 WHERE id=%s", (question_id,))
            db.commit()
            cur.execute("SELECT COUNT(*) AS n FROM notifications WHERE recipient_id=2")
            before_notifications = cur.fetchone()["n"]
        db.commit()
        response = client.post("/api/appeals", json={
            "reason": f"{MARKER} 这是满足最小长度的隔离申诉理由，用于完整副作用验收。",
        })
        body = response.json()
        appeal_id = body.get("data", {}).get("id") if isinstance(body.get("data"), dict) else None
        with db.cursor() as cur:
            cur.execute("SELECT id,case_id,user_id,reason,status FROM appeals WHERE id=%s", (appeal_id,))
            appeal = cur.fetchone()
            cur.execute("SELECT COUNT(*) AS n FROM notifications WHERE recipient_id=2")
            after_notifications = cur.fetchone()["n"]
        result = {
            "case_id": "PUBAPI-062", "head": __import__("subprocess").check_output(
                ["git", "rev-parse", "HEAD"], text=True,
            ).strip(), "marker": MARKER, "question_id": question_id, "moderation_case_id": case_id,
            "status": response.status_code, "response": body, "database": {
                "appeal": appeal, "admin_notifications_before": before_notifications,
                "admin_notifications_after": after_notifications,
            }, "passed": response.status_code in {200, 201}
            and isinstance(appeal, dict) and appeal["case_id"] == case_id
            and appeal["user_id"] == 6 and appeal["status"] == "pending"
            and after_notifications > before_notifications,
        }
    finally:
        db.close()
        client.close()
    (ROOT / "evidence-appeal-dynamic-20261128.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
