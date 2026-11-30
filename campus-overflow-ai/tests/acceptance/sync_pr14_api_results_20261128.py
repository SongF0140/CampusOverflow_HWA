from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
EVIDENCE = "evidence-api-side-effects-pr14-20261128.json"


RESULTS = {
    "API-013": (
        "阻塞",
        "本次补测只验证 BFF 连接失败->502、超时->504，响应脱敏；用例还要求上游 5xx/非 JSON 与前端恢复，当前自动化证据未覆盖。证据 evidence-pr14-targeted-20261128.json。",
        "BUG-003",
    ),
    "PUBAPI-043": (
        "失败",
        "本次补测：HTTP 200 且响应 certified_by_teacher=true，但隔离 MySQL answers.certified_by_teacher=0；响应与持久化状态不一致。证据 " + EVIDENCE,
        "BUG-CERT",
    ),
    "PUBAPI-054": (
        "失败",
        "本次补测：POST /api/votes 返回 HTTP 200/vote_score=1，但 question_votes 无记录、问题得分未落库；同值重复投票 PUBAPI-054-DUP 又返回 200/vote_score=0，记录数仍为 0。证据 " + EVIDENCE,
        "BUG-VOTE",
    ),
    "PUBAPI-062": (
        "阻塞",
        "本次补测未能判定新申诉流程：接口返回 400“同一工单已有待处理申诉”，现存合成账号/工单已有 pending 申诉；需使用无待处理记录的动态目标重测。证据 " + EVIDENCE,
        "",
    ),
}

DEPLOY_RESULTS = {
    "DEPLOY-001": (
        "通过",
        "本次补测：PR 14 后端镜像构建成功，隔离 MySQL 健康，后端健康检查 200，Nginx 启动并健康检查 200。证据 evidence-pr14-targeted-20261128.json。",
        "",
    ),
    "DEPLOY-003": (
        "通过",
        "本次补测：隔离 acceptance-pr14 Compose 使用 18002/18080 启动成功；后端回环绑定，Nginx /health=200，Nginx 对 /internal/agent/runtime-config 返回 403。证据 evidence-pr14-targeted-20261128.json。",
        "",
    ),
    "DEPLOY-006": (
        "通过",
        "本次补测：生产配置在缺少敏感变量时由 Compose 必填门禁拒绝；注入合成强 MYSQL_ROOT_PASSWORD/BACKEND_JWT_SECRET 后配置解析和隔离启动通过，后端生产 Settings 门禁定向测试 4/4 通过。证据 evidence-pr14-targeted-20261128.json。",
        "",
    ),
    "FLOW-006": (
        "失败",
        "已验证错误密码/403/会话失效既有浏览器步骤，且本次 BFF 定向测试确认断连/超时映射为 502/504；未完成用户级重试/返回行为和重复写入断言。PR 后真实页面登录被拒且应用与隔离库的连接关系无法确认，未继续写操作。证据 evidence-pr14-targeted-20261128.json。",
        "",
    ),
}


def update_sheet(ws, status_header: str, actual_header: str, defect_header: str) -> None:
    headers = {
        ws.cell(2, col).value: col
        for col in range(1, ws.max_column + 1)
        if ws.cell(2, col).value
    }
    for row in range(3, ws.max_row + 1):
        case_id = ws.cell(row, 1).value
        if case_id not in RESULTS:
            continue
        status, actual, defect = RESULTS[case_id]
        ws.cell(row, headers[status_header]).value = status
        ws.cell(row, headers[actual_header]).value = actual
        if defect_header in headers:
            ws.cell(row, headers[defect_header]).value = defect or None


def main() -> None:
    workbook = load_workbook(BOOK)
    update_sheet(workbook["接口测试"], "执行状态", "实际结果", "缺陷编号")
    update_sheet(workbook["用例总览"], "执行状态", "实际结果", "缺陷编号")
    for sheet_name in ("部署验收", "功能流程"):
        sheet = workbook[sheet_name]
        headers = {
            sheet.cell(2, col).value: col
            for col in range(1, sheet.max_column + 1)
            if sheet.cell(2, col).value
        }
        results = DEPLOY_RESULTS
        for row in range(3, sheet.max_row + 1):
            case_id = sheet.cell(row, 1).value
            if case_id not in results:
                continue
            status, actual, defect = results[case_id]
            sheet.cell(row, headers["执行状态"]).value = status
            sheet.cell(row, headers["实际结果"]).value = actual
            sheet.cell(row, headers["缺陷编号"]).value = defect or None
    overview = workbook["用例总览"]
    overview_headers = {
        overview.cell(2, col).value: col
        for col in range(1, overview.max_column + 1)
        if overview.cell(2, col).value
    }
    for row in range(3, overview.max_row + 1):
        case_id = overview.cell(row, 1).value
        result = RESULTS.get(case_id) or DEPLOY_RESULTS.get(case_id)
        if result is None:
            continue
        status, actual, defect = result
        overview.cell(row, overview_headers["执行状态"]).value = status
        overview.cell(row, overview_headers["实际结果"]).value = actual
        overview.cell(row, overview_headers["缺陷编号"]).value = defect or None
    workbook.save(BOOK)


if __name__ == "__main__":
    main()
