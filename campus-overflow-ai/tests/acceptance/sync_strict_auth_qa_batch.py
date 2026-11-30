"""把严格认证/问答批次结果同步到验收工作簿。"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
EVIDENCE = ROOT / "evidence-strict-auth-qa.json"
FILL = PatternFill("solid", fgColor="FFF2CC")


def set_row(ws, case_id: str, status: str, actual: str, defect: str = "") -> bool:
    for row in ws.iter_rows(min_row=3):
        if row[0].value != case_id:
            continue
        if ws.title == "接口测试":
            row[10].value, row[11].value, row[12].value = status, actual, defect or None
        elif ws.title == "用例总览":
            row[5].value, row[6].value, row[7].value = status, actual, defect or None
            row[8].value, row[9].value = "Codex", date.today().isoformat()
        for cell in row:
            cell.fill = FILL
        return True
    return False


def main() -> None:
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    workbook = load_workbook(BOOK)
    api = workbook["接口测试"]
    overview = workbook["用例总览"]
    grouped: dict[str, list[dict]] = {}
    for item in evidence["cases"]:
        base_id = item["case_id"].split("-", 2)
        key = "-".join(base_id[:2]) if len(base_id) >= 2 and base_id[1].isalpha() else item["case_id"]
        # API-014-A 等扩展场景归入对应主用例；DB-008 用于补充 API-008 证据。
        if item["case_id"].startswith("API-014"):
            key = "API-014"
        elif item["case_id"].startswith("API-006"):
            key = "API-006"
        elif item["case_id"].startswith("API-007"):
            key = "API-007"
        elif item["case_id"].startswith("API-008") or item["case_id"] == "DB-008":
            key = "API-008"
        elif item["case_id"].startswith("API-017"):
            key = "API-017"
        grouped.setdefault(key, []).append(item)

    for case_id, items in grouped.items():
        passed = sum(bool(item["passed"]) for item in items)
        status = "通过" if passed == len(items) and case_id in {"API-003", "API-004", "API-007", "API-008"} else "部分验证"
        lines = [
            f"严格批次共 {len(items)} 个场景，{passed} 个通过。"
        ]
        for item in items:
            lines.append(
                f"{item['case_id']}: {item['method']} {item['path']} -> HTTP {item['status']}，"
                f"预期 {item['expected']}，通过={item['passed']}。{item.get('note', '')}"
            )
        if case_id == "API-008":
            lines.append("已额外核对隔离 MySQL：新问题行保留且 deleted_at 非空，确认软删除副作用。")
        actual = " ".join(lines)
        set_row(api, case_id, status, actual)
        set_row(overview, case_id, status, actual)

    workbook.save(BOOK)
    print(json.dumps({"updated_cases": sorted(grouped), "book": str(BOOK)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
