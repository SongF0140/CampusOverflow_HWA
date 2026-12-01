"""Validate dynamic strict API writes against the isolated MySQL database."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pymysql
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parent
RESULT = ROOT / "evidence-strict-business-api-retest-final-20261129.json"
OUT = ROOT / "evidence-strict-business-api-db-20261129.json"


def main() -> None:
    response = json.loads(RESULT.read_text(encoding="utf-8"))
    response_checks = [
        {"case_id": item["case_id"], "passed": bool(item["passed"])}
        for item in response["cases"]
    ]
    db_url = make_url(os.environ["TEST_DATABASE_URL"])
    db = pymysql.connect(
        host=db_url.host,
        port=db_url.port or 3306,
        user=db_url.username,
        password=db_url.password,
        database=db_url.database,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
    checks: list[dict[str, object]] = []

    def check(case_id: str, description: str, sql: str, params: tuple = (), predicate=None):
        with db.cursor() as cur:
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)
            row = cur.fetchone()
        passed = bool(predicate(row) if predicate else row)
        checks.append({"case_id": case_id, "description": description,
                       "passed": passed, "row": row})

    check("API-002", "注册用户落库", "SELECT id, username, email, status FROM users WHERE username LIKE 'acceptance_complete_%' ORDER BY id DESC LIMIT 1",
          predicate=lambda row: row and row["email"].endswith("@example.com") and row["status"] == "active")
    check("API-007", "动态问题创建落库", "SELECT id, author_id, status, deleted_at FROM questions WHERE title LIKE '[ACCEPTANCE-SEED] strict question %' ORDER BY id DESC LIMIT 1",
          predicate=lambda row: row and row["author_id"] == 6 and row["status"] == "published" and row["deleted_at"] is None)
    check("PUBAPI-004", "用户资料更新落库", "SELECT bio FROM users WHERE id=6",
          predicate=lambda row: row and "strict bio" in (row["bio"] or ""))
    check("PUBAPI-010/011", "封禁后解封最终状态", "SELECT status, ban_reason FROM users WHERE id=16",
          predicate=lambda row: row and row["status"] == "active" and row["ban_reason"] is None)
    check("PUBAPI-012/013", "课程创建及更新落库", "SELECT id, description, teacher_id FROM courses WHERE code LIKE 'ACC-STRICT-%' ORDER BY id DESC LIMIT 1",
          predicate=lambda row: row and row["description"] == "[ACCEPTANCE-SEED] strict update" and row["teacher_id"] == 4)
    check("PUBAPI-014/015", "课程加入后退出最终无成员关系", "SELECT COUNT(*) AS n FROM course_members cm JOIN courses c ON c.id=cm.course_id WHERE c.code LIKE 'ACC-STRICT-%' AND cm.user_id=7",
          predicate=lambda row: row and row["n"] == 0)
    check("PUBAPI-018", "知识树节点写入", "SELECT COUNT(*) AS n FROM course_knowledge_nodes WHERE name LIKE '[ACCEPTANCE-SEED] strict node %'",
          predicate=lambda row: row and row["n"] > 0)
    check("PUBAPI-021/022/023", "教学计划更新后删除", "SELECT COUNT(*) AS n FROM teaching_plan_items WHERE title LIKE '[ACCEPTANCE-SEED] strict plan %'",
          predicate=lambda row: row and row["n"] == 0)
    check("PUBAPI-034/035/036", "问题创建更新后软删除", "SELECT deleted_at, author_id, title FROM questions WHERE title LIKE '[ACCEPTANCE-SEED] strict q updated %' ORDER BY id DESC LIMIT 1",
          predicate=lambda row: row and row["author_id"] == 6 and row["deleted_at"] is not None)
    check("PUBAPI-038/039/040/041", "回答创建、采纳、更新后软删除", "SELECT deleted_at, author_id FROM answers WHERE id=(SELECT MAX(id) FROM answers)",
          predicate=lambda row: row and row["author_id"] == 7 and row["deleted_at"] is not None)
    check("PUBAPI-046/050", "评论创建后软删除", "SELECT deleted_at, author_id FROM comments WHERE id=(SELECT MAX(id) FROM comments)",
          predicate=lambda row: row and row["author_id"] == 6 and row["deleted_at"] is not None)
    check("PUBAPI-061", "通知全部已读", "SELECT COUNT(*) AS n FROM notifications WHERE recipient_id=6 AND is_read=0",
          predicate=lambda row: row and row["n"] == 0)
    db.close()
    output = {
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "database": "campus_overflow_test@127.0.0.1:3307",
        "response_checks": response_checks,
        "reused_evidence": {
            "API-009": "evidence-pr14-cert-vote-20261129.json; vote persistence and ledger assertions",
            "PUBAPI-043": "evidence-pr14-cert-vote-20261129.json; certification and revocation assertions",
            "PUBAPI-054": "evidence-pr14-cert-vote-20261129.json; vote, score, reputation and ledger assertions",
        },
        "db_checks": checks,
        "summary": {
            "response_total": len(response_checks),
            "response_passed": sum(x["passed"] for x in response_checks),
            "db_total": len(checks),
            "db_passed": sum(x["passed"] for x in checks),
            "db_failed": sum(not x["passed"] for x in checks),
        },
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(output["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
