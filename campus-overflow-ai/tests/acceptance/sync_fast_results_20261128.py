from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"

RESULTS = {
    "API-013": (
        "失败",
        "本次复核复用真实 BFF 故障注入：上游 503 JSON 原样透传内部地址；上游 500 HTML 原样透传堆栈/内部主机信息，未满足脱敏与错误格式契约。证据 evidence-bff-upstream-contract-20261128.json。",
        "BUG-003",
    ),
    "PUBAPI-062": (
        "通过",
        "本次补测：动态创建隔离问题 ID=1075 与处置工单 ID=5；POST /api/appeals 返回 200、申诉 ID=6/pending/user_id=6；隔离 MySQL 行与响应一致，管理员 recipient_id=2 通知数由 4 增至 5。第一次核验脚本误用管理员 ID=3 且未结束只读事务，已修正后重测通过。证据 evidence-appeal-dynamic-20261128.json。",
        None,
    ),
    "LOAD-006": (
        "失败",
        "本次 100 并发混合稳态 300 秒：25853 请求，25781 成功，错误 72（403=61、网络错误=11），成功率 99.7215%；p95=1913.49ms、p99=2947.66ms，超过 800ms/2s 门槛；39 条合成写入均带 [ACCEPTANCE-SEED]。失败后未继续相关突发项。证据 evidence-load-100-mixed-steady-20261128.json。",
        "BUG-001",
    ),
    "LOAD-007": (
        "阻塞",
        "依照失败停止条件未执行：强关联的 LOAD-006 在 100 并发混合稳态中 p95/p99 超门槛且出现 403/网络错误，停止后续突发阶段以免继续放大故障。证据 evidence-load-100-mixed-steady-20261128.json。",
        "BUG-001",
    ),
}


def update_case_rows(sheet, status_col: int, actual_col: int, defect_col: int | None) -> None:
    for row in range(3, sheet.max_row + 1):
        case_id = sheet.cell(row, 1).value
        if case_id not in RESULTS:
            continue
        status, actual, defect = RESULTS[case_id]
        sheet.cell(row, status_col).value = status
        sheet.cell(row, actual_col).value = actual
        if defect_col:
            sheet.cell(row, defect_col).value = defect


def update_by_headers(sheet) -> None:
    headers = {sheet.cell(2, col).value: col for col in range(1, sheet.max_column + 1)}
    update_case_rows(
        sheet,
        headers["执行状态"],
        headers["实际结果"],
        headers.get("缺陷编号"),
    )


def main() -> None:
    workbook = load_workbook(BOOK)
    for name in ("用例总览", "接口测试", "并发测试"):
        update_by_headers(workbook[name])
    defects = workbook["缺陷记录"]
    defect_headers = {defects.cell(2, col).value: col for col in range(1, defects.max_column + 1)}
    row = next(r for r in range(3, defects.max_row + 1) if defects.cell(r, 1).value == "BUG-001")
    defects.cell(row, defect_headers["状态"]).value = "复测失败"
    defects.cell(row, defect_headers["实际"]).value = RESULTS["LOAD-006"][1]
    row = next(r for r in range(3, defects.max_row + 1) if defects.cell(r, 1).value == "BUG-003")
    defects.cell(row, defect_headers["状态"]).value = "未修复"
    defects.cell(row, defect_headers["实际"]).value = RESULTS["API-013"][1]
    workbook.save(BOOK)


if __name__ == "__main__":
    main()
