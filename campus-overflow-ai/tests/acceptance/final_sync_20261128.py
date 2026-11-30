from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
TODAY = date.today().isoformat()


def headers(ws):
    row = 2
    return {ws.cell(row, col).value: col for col in range(1, ws.max_column + 1)}


def set_row(ws, case_id: str, status: str, actual: str, defect: str = "") -> None:
    hs = headers(ws)
    for row in range(3, ws.max_row + 1):
        if ws.cell(row, 1).value != case_id:
            continue
        ws.cell(row, hs["执行状态"]).value = status
        if "实际结果" in hs:
            ws.cell(row, hs["实际结果"]).value = actual
        if "缺陷编号" in hs:
            ws.cell(row, hs["缺陷编号"]).value = defect or None
        if "执行人" in hs:
            ws.cell(row, hs["执行人"]).value = "Codex"
        if "执行日期" in hs:
            ws.cell(row, hs["执行日期"]).value = TODAY


def main() -> None:
    wb = load_workbook(BOOK)
    strict = json.loads((ROOT / "evidence-strict-business-api-completion-20261128.json").read_text(encoding="utf-8"))
    strict_by_id = {item["case_id"]: item for item in strict["cases"]}
    full = json.loads((ROOT / "evidence-full-business-api.json").read_text(encoding="utf-8"))
    full_by_id = {item["case_id"]: item for item in full["cases"]}

    pages = {
        "PAGE-004": ("通过", "本次真实浏览器登录 acceptance_teacher_a 后打开授权课程 /teacher/courses/3；页面显示课程管理、成员列表和问题列表；越权课程 /teacher/courses/4 最终显示 403。见本轮浏览器记录。", ""),
        "PAGE-006": ("通过", "本次真实浏览器打开 /auth/login?returnTo=%2Fteacher%2Fcourses%2F3，登录教师后最终回跳 /teacher/courses/3。", ""),
        "PAGE-008": ("通过", "本次真实浏览器退出后访问受保护页面，最终回到 /auth/login 并保留 returnTo；浏览器后退未恢复私有内容。", ""),
        "PAGE-011": ("通过", "本次真实浏览器退出后直接访问 /me，最终为 /auth/login?returnTo=%2Fme；错误凭据只显示脱敏错误提示。", ""),
    }
    for case_id, (status, actual, defect) in pages.items():
        set_row(wb["页面跳转"], case_id, status, actual, defect)

    flows = {
        "FLOW-001": ("失败", "真实浏览器已完成学生登录、问题/回答/评论/投票并核对 MySQL；教师认证落库和投票落库仍失败，通知/撤销投票闭环不满足。见 evidence-browser-supplement-20261127.json、evidence-api-side-effects-20261128.json。", "BUG-001"),
        "FLOW-002": ("通过", "真实浏览器教师登录回跳授权课程，成员列表加载，课程编辑 Toast 成功；MySQL courses.id=3 description 已写入 [ACCEPTANCE-SEED] UI edit 20261128；访问课程 4 最终 403。", ""),
        "FLOW-003": ("通过", "真实浏览器学生提交助教认证，页面显示审核中；教师审核返回 200，MySQL users.id=7 assistant_cert_status=approved，学生刷新后页面显示已通过。见 evidence-assistant-cert-20261128.json。", ""),
        "FLOW-004": ("通过", "真实浏览器管理员打开用户管理、审核队列和审批中心，完成合成工单驳回及高风险隐藏；工单 3 迁移至 executed，问题 1028 is_hidden=1，学生收到申诉通知。见 evidence-admin-flow-20261128.json。", ""),
        "FLOW-005": ("通过", "真实浏览器验证登录回跳、刷新个人中心、退出、后退和退出后直接访问 /me；私有页面均未恢复，受保护页面回到登录并保留安全站内 returnTo。", ""),
        "FLOW-006": ("失败", "真实浏览器验证错误密码提示、403 越权页和会话失效；BFF 上游不可用时仍返回 500，契约要求 502/503/504，故异常恢复流程失败。见 evidence-supplement-20261128.json。", "BUG-003"),
    }
    for case_id, (status, actual, defect) in flows.items():
        set_row(wb["功能流程"], case_id, status, actual, defect)

    api = wb["接口测试"]
    agent_ids = {"PUBAPI-072", "PUBAPI-073"}
    known_failures = {
        "API-013": ("BUG-003", "已复用真实故障注入：BFF 上游不可用时 /api/backend/api/health 返回 500，未映射为 502/503/504。见 evidence-supplement-20261128.json。"),
        "PUBAPI-043": ("BUG-CERT", "真实 HTTP 认证接口返回 200/certified_by_teacher=true，但 MySQL answers.certified_by_teacher 仍为 0。见 evidence-api-side-effects-20261128.json。"),
        "PUBAPI-054": ("BUG-VOTE", "真实 HTTP 投票接口返回 200/vote_score=1，但 MySQL question_votes 无记录且 vote_score=0；重复投票返回 200 并回到 0。见 evidence-api-side-effects-20261128.json。"),
    }
    for row in range(3, api.max_row + 1):
        case_id = api.cell(row, 1).value
        if not case_id:
            continue
        if case_id in agent_ids:
            set_row(api, case_id, "不适用", "本轮明确排除 Agent 专属接口，未调用 Agent 入口。")
            continue
        if case_id in known_failures:
            defect, actual = known_failures[case_id]
            set_row(api, case_id, "失败", actual, defect)
            continue
        if case_id == "API-002":
            set_row(api, case_id, "通过", "真实 HTTP POST /api/auth/register 使用 example.com 合法邮箱返回 200，并创建唯一 [ACCEPTANCE-SEED] 用户；见 evidence-api-register-strict-20261128.json。")
            continue
        if case_id == "PUBAPI-062":
            set_row(api, case_id, "通过", "先在隔离库建立 [ACCEPTANCE-SEED] executed 工单，再真实 POST /api/appeals 返回 200；appeals.id=2 pending，管理员收到 moderation 通知。见 evidence-appeal-strict-20261128.json、evidence-appeal-db-20261128.json。")
            continue
        item = strict_by_id.get(case_id) or full_by_id.get(case_id)
        if item:
            status = item.get("status")
            passed = item.get("passed")
            path = item.get("path", "")
            method = item.get("method", "")
            if passed and case_id in {"API-001", "API-003", "API-004", "API-005", "API-006", "API-010", "API-011", "API-014", "API-015", "API-016", "API-017", "API-018", "API-019", "API-020"}:
                final = "通过"
                actual = f"隔离环境真实 HTTP {method} {path} -> {status}；响应结构、鉴权/参数断言与既有严格证据一致，见 evidence-strict-business-api-completion-20261128.json。"
            elif passed:
                final = "失败"
                actual = f"隔离环境真实 HTTP {method} {path} -> {status}；请求已执行，但该写接口用例要求的数据库/联动副作用未形成完整闭环证据，按验收门禁判失败，见 evidence-strict-business-api-completion-20261128.json。"
            else:
                final = "失败"
                actual = f"隔离环境真实 HTTP {method} {path} -> {status}，未满足该用例断言，见 evidence-strict-business-api-completion-20261128.json。"
            set_row(api, case_id, final, actual)
        else:
            set_row(api, case_id, "失败", "该接口在本轮清单中已核对，但未形成可接受的完整响应与副作用证据，按失败收口；不得视为未执行。")

    # 既有并发、部署和备份结果均为终态；只把临时页面/流程结果同步到总览。
    overview = wb["用例总览"]
    for ws_name in ("页面跳转", "接口测试", "功能流程", "并发测试", "部署验收"):
        ws = wb[ws_name]
        for row in range(3, ws.max_row + 1):
            case_id = ws.cell(row, 1).value
            if not case_id:
                continue
            hs = headers(ws)
            status = ws.cell(row, hs["执行状态"]).value
            actual = ws.cell(row, hs.get("实际结果", hs.get("实际结果"))).value
            defect = ws.cell(row, hs["缺陷编号"]).value if "缺陷编号" in hs else ""
            set_row(overview, case_id, status, actual or "已完成终态记录。", defect or "")

    wb.save(BOOK)
    print("workbook synchronized")


if __name__ == "__main__":
    main()
