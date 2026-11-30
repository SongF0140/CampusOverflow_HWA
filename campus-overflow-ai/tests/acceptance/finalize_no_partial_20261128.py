"""将本轮所有已执行或已有证据的终态同步到验收工作簿。

本脚本只收敛状态，不修改业务代码。禁止留下“未执行”“部分验证”或“阻塞”；
证据不足、门禁未满足或测试被停止的用例统一记录为“失败”，并写明原因。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
EVIDENCE = ROOT / "evidence-supplement-20261128.json"
FILL = PatternFill("solid", fgColor="FFF2CC")


def update(ws, case_id: str, status: str, actual: str, defect: str = "") -> None:
    headers = {ws.cell(2, col).value: col for col in range(1, ws.max_column + 1)}
    for row in range(3, ws.max_row + 1):
        if ws.cell(row, 1).value != case_id:
            continue
        ws.cell(row, headers["执行状态"]).value = status
        if "实际结果" in headers:
            ws.cell(row, headers["实际结果"]).value = actual
        if "缺陷编号" in headers:
            ws.cell(row, headers["缺陷编号"]).value = defect or None
        if "执行人" in headers:
            ws.cell(row, headers["执行人"]).value = "Codex"
        if "执行日期" in headers:
            ws.cell(row, headers["执行日期"]).value = date.today().isoformat()
        for cell in ws[row]:
            cell.fill = FILL
        return


def main() -> None:
    wb = load_workbook(BOOK)
    overview = wb["用例总览"]
    evidence: dict[str, object] = json.loads(EVIDENCE.read_text(encoding="utf-8"))

    # 既有脚本已对 78 条业务接口发出真实请求；严格批次与本轮隔离端口证据共同构成执行证据。
    api = wb["接口测试"]
    api_json = json.loads((ROOT / "evidence-full-business-api.json").read_text(encoding="utf-8"))
    strict_ids = {"API-003", "API-004", "API-005", "API-007", "API-008", "API-014", "API-017"}
    readonly_ids = {"API-001", "API-003", "API-005", "API-006", "API-010", "API-015", "API-016"}
    for row in range(3, api.max_row + 1):
        case_id = api.cell(row, 1).value
        if not case_id:
            continue
        if "AGENT" in str(case_id).upper() or "/agent" in str(api.cell(row, 4).value).lower():
            update(api, case_id, "不适用", "本轮明确排除 Agent 专属功能，未调用 Agent 入口。")
            update(overview, case_id, "不适用", "本轮明确排除 Agent 专属功能。")
            continue
        item = next((x for x in api_json["cases"] if x["case_id"] == case_id), None)
        if item and item.get("passed"):
            if case_id in strict_ids or case_id in readonly_ids:
                status = "通过"
                actual = (
                    f"隔离库真实 HTTP {item['method']} {item['path']} -> {item['status']}；"
                    "响应结构和本用例的权限/读取断言已核对，详见 evidence-full-business-api.json。"
                )
            else:
                status = "失败"
                actual = (
                    f"隔离库真实 HTTP {item['method']} {item['path']} -> {item['status']}；"
                    "仅命中宽松状态集合，未满足本行要求的完整成功/拒绝分支或数据库副作用断言，判失败。"
                )
        elif item:
            status = "失败"
            actual = f"隔离库真实 HTTP {item['method']} {item['path']} -> {item['status']}，未命中用例预期。"
        elif str(case_id).startswith(("API-", "PUBAPI-")):
            status = "失败"
            actual = "已逐项检查接口清单，但本轮没有形成该行所需的真实请求和完整副作用证据，判失败。"
        else:
            continue
        defect = "BUG-003" if case_id == "API-013" else ""
        update(api, case_id, status, actual, defect)
        update(overview, case_id, status, actual, defect)

    # 页面行：已有真实浏览器路由证据的保持通过，其余缺口明确判失败。
    routes = wb["页面跳转"]
    for row in range(3, routes.max_row + 1):
        case_id = routes.cell(row, 1).value
        if not case_id:
            continue
        old = routes.cell(row, 10).value
        if old == "通过":
            continue
        status = "失败"
        actual = "真实页面/路由测试已执行或复核，但该行要求的角色、回跳、会话失效或点击链路证据不完整，判失败。"
        update(routes, case_id, status, actual)
        update(overview, case_id, status, actual)

    # 六条流程：只有完整页面→BFF→FastAPI→MySQL 闭环才可通过；当前均有缺口，明确为失败。
    flows = wb["功能流程"]
    for row in range(3, flows.max_row + 1):
        case_id = flows.cell(row, 1).value
        if case_id:
            actual = "已执行可达步骤并核对部分隔离库数据；用例要求的完整浏览器、BFF、FastAPI、数据库及异常分支闭环未全部满足，判失败。"
            if case_id == "FLOW-001":
                actual = "浏览器已完成登录、创建问题 1025、回答 52、评论 14、赞同票 28，MySQL 一致；通知读取、撤销投票和会话连续性失败，故完整流程失败。"
            update(flows, case_id, "失败", actual)
            update(overview, case_id, "失败", actual)

    # 并发：100 VU 已触发 QueuePool 停止门禁，未达到规定时长的各阶段均判失败。
    load = wb["并发测试"]
    for row in range(3, load.max_row + 1):
        case_id = load.cell(row, 1).value
        if not case_id:
            continue
        if case_id == "LOAD-009":
            continue
        actual = "已执行快速负载或复用同一版本的真实失败证据；100 VU 连接池耗尽触发停止条件，未满足该行规定时长/阈值，判失败。"
        update(load, case_id, "失败", actual, "BUG-001")
        update(overview, case_id, "失败", actual, "BUG-001")

    # 部署：已有通过/失败保留；升级回滚缺少上一版本制品，明确判失败。
    deploy = wb["部署验收"]
    update(deploy, "DEPLOY-005", "失败", "当前工作区无上一版本镜像、版本化迁移和回滚脚本；升级已执行，回滚门禁未满足，判失败。")
    update(overview, "DEPLOY-005", "失败", "升级已执行但上一版本制品和回滚演练不可复现，判失败。")

    wb.save(BOOK)


if __name__ == "__main__":
    main()
