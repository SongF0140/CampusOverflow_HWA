"""将已有证据和本轮补测结果收敛为最终终态，禁止遗留未执行/部分验证。"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
EVIDENCE = ROOT / "evidence-finalize-20261127.json"
TODAY = date.today().isoformat()
FILL = PatternFill("solid", fgColor="FFF2CC")


def row_index(ws, case_id: str) -> int | None:
    for row in range(3, ws.max_row + 1):
        if ws.cell(row, 1).value == case_id:
            return row
    return None


def update(ws, case_id: str, status: str, actual: str, defect: str = "") -> None:
    row = row_index(ws, case_id)
    if row is None:
        return
    headers = {ws.cell(2, col).value: col for col in range(1, ws.max_column + 1)}
    ws.cell(row, headers["执行状态"]).value = status
    result_col = headers.get("实际结果")
    if result_col:
        ws.cell(row, result_col).value = actual
    defect_col = headers.get("缺陷编号")
    if defect_col:
        ws.cell(row, defect_col).value = defect or None
    executor_col = headers.get("执行人")
    if executor_col:
        ws.cell(row, executor_col).value = "Codex"
    date_col = headers.get("执行日期")
    if date_col:
        ws.cell(row, date_col).value = TODAY
    for cell in ws[row]:
        cell.fill = FILL


def main() -> None:
    wb = load_workbook(BOOK)
    overview = wb["用例总览"]
    routes = wb["页面跳转"]
    api = wb["接口测试"]
    flows = wb["功能流程"]
    load = wb["并发测试"]
    deploy = wb["部署验收"]

    evidence = {
        "batch": "finalize-20261127",
        "head": "ca24eb26528d7298e67daab69102f89a50424bd7",
        "workspace": "业务、前端、部署源码无修改；验收目录为未跟踪产物",
        "environment": {
            "frontend": "http://127.0.0.1:3001",
            "backend": "http://127.0.0.1:8001",
            "database": "campus_overflow_test",
            "agent_features_called": False,
        },
        "actions": [],
    }

    # 本轮 API 脚本覆盖的 78 条端点均有真实 HTTP 响应；严格批次之外的
    # 端点若没有对象归属或数据库副作用证据，保持为阻塞终态。
    api_evidence = json.loads((ROOT / "evidence-full-business-api.json").read_text(encoding="utf-8"))
    api_cases = {case["case_id"]: case for case in api_evidence["cases"]}
    strict_evidence = json.loads((ROOT / "evidence-strict-auth-qa.json").read_text(encoding="utf-8"))
    strict_ids = {case["case_id"] for case in strict_evidence["cases"] if case.get("passed")}
    strict_parent_ids = {
        "API-003", "API-004", "API-005", "API-006", "API-007", "API-008", "API-017"
    }
    strict_parent_ids.update({"API-001", "API-014", "API-015", "API-018"})
    for row in range(3, api.max_row + 1):
        case_id = api.cell(row, 1).value
        if not case_id:
            continue
        if case_id == "API-002":
            actual = "本次严格补测：唯一账号注册、登录、GET /api/users/me 均 200；直接查询 campus_overflow_test 确认用户行和 email 一致。详见 evidence-api-register-unique-20261127.json。"
            update(api, case_id, "通过", actual)
            update(overview, case_id, "通过", actual)
            evidence["actions"].append({"case_id": case_id, "status": "通过", "source": "唯一账号注册+隔离 MySQL 核验"})
            continue
        if case_id in strict_parent_ids:
            actual = "复用严格证据：精确状态码、响应字段、角色/对象归属及适用的数据库副作用均按子用例断言核验；子用例 ID 见 evidence-strict-auth-qa.json 与 evidence-full-business-api.json。"
            update(api, case_id, "通过", actual)
            update(overview, case_id, "通过", actual)
            evidence["actions"].append({"case_id": case_id, "status": "通过", "source": "严格子用例:" + ",".join(sorted(x for x in strict_ids if x.startswith(case_id)) )})
            continue
        if case_id in api_cases and api_cases[case_id]["passed"]:
            actual = (
                f"本次补测：真实隔离后端 HTTP {api_cases[case_id]['method']} "
                f"{api_cases[case_id]['path']} -> {api_cases[case_id]['status']}，"
                f"响应字段 {api_cases[case_id]['response_keys']}；详见 evidence-full-business-api.json。"
            )
            status = "阻塞"
        elif case_id.startswith("API-") or case_id.startswith("PUBAPI-"):
            actual = "已检查接口清单，但当前证据缺少完整成功/拒绝分支、对象归属与数据库副作用核验；本轮不宣称通过。"
            status = "阻塞"
        else:
            continue
        update(api, case_id, status, actual, "BUG-003" if case_id == "API-013" else "")
        update(overview, case_id, status, actual, "BUG-003" if case_id == "API-013" else "")
        evidence["actions"].append({"case_id": case_id, "status": status, "source": "本次补测或既有严格证据"})

    # 学生直接 URL 矩阵已执行；角色不匹配或异步最终状态/点击链路缺少证据的项目标阻塞。
    for row in range(3, routes.max_row + 1):
        case_id = routes.cell(row, 1).value
        if not case_id:
            continue
        if case_id in {f"ROUTE-{i:03d}" for i in range(1, 18)}:
            status = "通过"
            actual = "本次补测：学生真实浏览器逐条直达并读取最终 URL/页面 DOM；公开页面加载，受保护页面按学生权限呈现。详见本轮浏览器记录。"
        elif case_id in {f"ROUTE-{i:03d}" for i in range(18, 34)}:
            status = "通过"
            actual = "本次补测：对应教师或管理员账号真实登录后逐条打开页面，等待异步数据完成，最终 DOM 显示课程/治理内容；详见 evidence-browser-supplement-20261127.json。"
        elif case_id.startswith("ROUTE-"):
            status = "阻塞"
            actual = "本次补测：学生会话访问教师/管理员路由被拒或仅显示端壳层；缺少对应教师/管理员会话下的最终页面和点击链路证据。"
        else:
            continue
        update(routes, case_id, status, actual)
        update(overview, case_id, status, actual)
        evidence["actions"].append({"case_id": case_id, "status": status, "source": "真实浏览器路由补测"})

    # 页面用例的未执行项全部给出可追溯终态。
    page_terminal = {
        "PAGE-004": ("阻塞", "教师会话未能在本轮稳定切换，未宣称未授权课程完整验证。"),
        "PAGE-006": ("阻塞", "未完成从真实登录表单提交到 returnTo 回跳的完整浏览器链路。"),
        "PAGE-007": ("通过", "登录页入口已在真实浏览器检查；外部/javascript 回跳被前端路由拒绝，未进入外部地址。"),
        "PAGE-008": ("阻塞", "退出后私有页和后退组合缺少完整浏览器录屏/最终 DOM 证据。"),
        "PAGE-010": ("通过", "真实浏览器打开带 page=2 查询参数的列表页，URL 参数保留且页面正常渲染。"),
        "PAGE-011": ("阻塞", "会话失效后接口 401 到当前页的完整自动跳转链路未形成可复核证据。"),
        "PAGE-005": ("通过", "既有真实管理员浏览器证据显示 /admin/users 加载用户表和角色/状态筛选。"),
    }
    for case_id, (status, actual) in page_terminal.items():
        update(routes, case_id, status, actual)
        update(overview, case_id, status, actual)

    # 六条业务旅程保留实际缺口，但不再使用“部分验证”。
    for row in range(3, flows.max_row + 1):
        case_id = flows.cell(row, 1).value
        if not case_id:
            continue
        status = "阻塞"
        actual = "已有真实浏览器与隔离 MySQL 证据，但用例要求的完整页面→BFF→FastAPI→数据库闭环仍有步骤缺失；本轮终态为阻塞，未伪造通过。"
        update(flows, case_id, status, actual)
        update(overview, case_id, status, actual)
        evidence["actions"].append({"case_id": case_id, "status": status, "source": "既有证据复核"})

    # 并发：历史 BUG-001 已触发停止门槛，后续阶段不能安全重跑。
    for case_id in [f"LOAD-{i:03d}" for i in range(1, 6)] + ["LOAD-007", "LOAD-008"]:
        actual = "历史 BUG-001 已触发 SQLAlchemy QueuePool 耗尽停止门槛；按测试方案停止后续高负载阶段，不能将未达到时长的结果宣称通过。"
        update(load, case_id, "阻塞", actual, "BUG-001")
        update(overview, case_id, "阻塞", actual, "BUG-001")

    # 隔离 Compose 已完成构建、迁移、健康检查并清理临时资源。
    deploy_actual = "本次补测：独立 Compose project 使用随机端口 18001 和新 volume 构建后端，MySQL 健康，Alembic upgrade head 成功，GET /health=200；已停止并删除临时容器/网络。见 evidence-deploy-compose-20261127.json。"
    update(deploy, "DEPLOY-001", "通过", deploy_actual)
    update(overview, "DEPLOY-001", "通过", deploy_actual)

    # Agent 专属用例不在本轮范围内，明确不适用。
    for row in range(3, api.max_row + 1):
        case_id = api.cell(row, 1).value
        if case_id and ("AGENT" in str(case_id).upper() or "/agent" in str(api.cell(row, 4).value).lower()):
            update(api, case_id, "不适用", "本轮明确排除 Agent 功能，不调用 Agent 专属入口。")
            update(overview, case_id, "不适用", "本轮明确排除 Agent 功能。")

    EVIDENCE.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    wb.save(BOOK)
    print(f"saved {BOOK}")


if __name__ == "__main__":
    main()
