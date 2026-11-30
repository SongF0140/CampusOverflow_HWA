"""把一批真实 HTTP API 结果同步到验收工作簿。"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
EVIDENCE = ROOT / "evidence-full-business-api.json"
FILL = PatternFill("solid", fgColor="FFF2CC")


def update_row(ws, case_id: str, status: str, actual: str, defect: str = "") -> bool:
    for row in ws.iter_rows(min_row=3):
        if row[0].value != case_id:
            continue
        if ws.title == "接口测试":
            row[10].value = status
            row[11].value = actual
            row[12].value = defect or None
        elif ws.title == "用例总览":
            row[5].value = status
            row[6].value = actual
            row[7].value = defect or None
            row[8].value = "Codex"
            row[9].value = date.today().isoformat()
        for cell in row:
            cell.fill = FILL
        return True
    return False


def main() -> None:
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    workbook = load_workbook(BOOK)
    api_sheet = workbook["接口测试"]
    overview = workbook["用例总览"]
    updated = 0
    for item in evidence["cases"]:
        case_id = str(item["case_id"])
        expected = ", ".join(str(value) for value in item["expected"])
        actual = (
            f"真实 HTTP {item['method']} {item['path']} 返回 {item['status']}；"
            f"脚本预期集合为 [{expected}]，脚本判定={item['passed']}，"
            "本批仅完成接口状态码/响应结构探测，未完成完整数据库副作用、归属、重复提交和边界矩阵。"
        )
        status = "部分验证" if item["passed"] else "失败"
        defect = "BUG-003" if case_id == "API-013" else ""
        updated += int(update_row(api_sheet, case_id, status, actual, defect))
        update_row(overview, case_id, status, actual, defect)

    workbook.save(BOOK)
    print(json.dumps({"updated": updated, "evidence_cases": len(evidence["cases"]), "book": str(BOOK)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
