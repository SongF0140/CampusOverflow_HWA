from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
RESULTS = {
    "PUBAPI-043": (
        "通过",
        "PR #14 最新提交 ee7502f 定向 MySQL 复测 3/3 通过：认证成功后独立连接读取 certified_by_teacher=1；重复认证幂等；撤销后读取 0。使用 UUID 合成数据，夹具仅清理本次数据。证据 evidence-pr14-cert-vote-20261129.json。",
        None,
    ),
    "PUBAPI-054": (
        "通过",
        "PR #14 最新提交 ee7502f 定向 MySQL 复测 7/7 通过：问题/回答并发 toggle、首次投票、同值取消、异值改票；独立 session 核验投票行、目标分数、作者声誉与流水，响应一致。使用 UUID 合成数据，夹具仅清理本次数据。证据 evidence-pr14-cert-vote-20261129.json。",
        None,
    ),
}


def update(sheet) -> None:
    headers = {sheet.cell(2, col).value: col for col in range(1, sheet.max_column + 1)}
    for row in range(3, sheet.max_row + 1):
        case_id = sheet.cell(row, 1).value
        if case_id not in RESULTS:
            continue
        status, actual, defect = RESULTS[case_id]
        sheet.cell(row, headers["执行状态"]).value = status
        sheet.cell(row, headers["实际结果"]).value = actual
        if "缺陷编号" in headers:
            sheet.cell(row, headers["缺陷编号"]).value = defect


def main() -> None:
    workbook = load_workbook(BOOK)
    update(workbook["用例总览"])
    update(workbook["接口测试"])
    workbook.save(BOOK)


if __name__ == "__main__":
    main()
