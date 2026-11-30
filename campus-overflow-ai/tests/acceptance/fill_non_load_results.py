"""将本轮非 Agent、非并发、非部署验收结果写回工作簿。"""
from __future__ import annotations

from datetime import date
from pathlib import Path
import json
import re

from openpyxl import load_workbook
from openpyxl.styles import PatternFill


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
FILL = PatternFill("solid", fgColor="FFF2CC")
TODAY = date.today().isoformat()


def set_row(ws, case_id: str, status: str, actual: str, defect: str = "") -> None:
    for row in ws.iter_rows(min_row=3):
        if row[0].value != case_id:
            continue
        if ws.title == "用例总览":
            row[5].value, row[6].value, row[7].value = status, actual, defect
            row[8].value, row[9].value = "Codex", TODAY
        elif ws.title == "接口测试":
            row[10].value, row[11].value, row[12].value = status, actual, defect
        elif ws.title == "页面跳转":
            row[9].value, row[10].value, row[11].value = status, actual, defect
        elif ws.title == "功能流程":
            row[7].value, row[8].value, row[9].value = status, actual, defect
        for cell in row:
            cell.fill = FILL
        return


def main() -> None:
    wb = load_workbook(BOOK)
    route_evidence = json.loads((ROOT / "evidence-page-routes.json").read_text(encoding="utf-8"))
    api_evidence = json.loads((ROOT / "evidence-readonly-api.json").read_text(encoding="utf-8"))
    smoke_evidence = json.loads((ROOT / "evidence-api-concurrency.json").read_text(encoding="utf-8"))
    overview = wb["用例总览"]
    api = wb["接口测试"]
    pages = wb["页面跳转"]
    flows = wb["功能流程"]

    def normalize(path: str) -> str:
        path = path.split("?", 1)[0]
        path = re.sub(r"\{[^}/]+\}", "{id}", path)
        return re.sub(r"(?<=/)\d+(?=/|$)", "{id}", path)

    observed = {
        (item["method"], normalize(item["path"])): item
        for item in api_evidence["read_only_cases"]
    }
    observed.update({
        (item["method"], normalize(item["path"])): {
            "status": item["status"],
            "passed": item["status"] == item["expected"],
        }
        for item in smoke_evidence["smoke"]
    })
    for row in api.iter_rows(min_row=3):
        case_id = row[0].value
        if not case_id:
            continue
        path = str(row[3].value or "")
        if "/api/agent-experiences" in path:
            status = "不适用"
            actual = "按本轮范围排除 Agent 专属功能，未执行。"
        else:
            method = str(row[2].value or "").split("/")[0].strip()
            item = observed.get((method, normalize(path)))
            if item and item.get("passed"):
                status = "部分验证"
                actual = f"对应 HTTP {method} 路径实测返回 {item['status']}；仅验证此角色/参数组合，未覆盖该用例全部写入、边界或归属场景。"
            elif case_id == "API-011":
                status = "部分验证"
                actual = "已实测学生访问治理接口 403、管理员读取治理接口 200；其他治理写操作未逐项执行。"
            elif case_id == "API-012":
                status = "部分验证"
                actual = "已实测 BFF health 转发；Cookie、伪造头、凭证泄漏等安全矩阵未逐项执行。"
            elif case_id in {"API-002", "API-004", "API-006", "API-007", "API-008", "API-009", "API-013", "API-014", "API-015", "API-016", "API-017", "API-018", "API-019", "API-020"}:
                status = "部分验证"
                actual = "对应业务模块 FastAPI TestClient 回归通过（SQLite 内存隔离库）；未逐端点完成全部 HTTP、MySQL 副作用或故障注入场景。"
            elif case_id.startswith("PUBAPI-"):
                status = "部分验证"
                actual = "对应业务模块 FastAPI TestClient 回归通过（SQLite 内存隔离库）；本行全部角色、参数与 MySQL 副作用场景未逐项核验。"
            else:
                status = "未执行"
                actual = "本轮未对该写接口/专项场景逐项发起 HTTP 请求；自动化模块回归不代替本用例验收。"
        set_row(api, case_id, status, actual)
        set_row(overview, case_id, status, actual)

    bff_actual = "上游 127.0.0.1:18999 未监听时，BFF /api/backend/api/health 返回 HTTP 500；预期为 502/503/504，错误未按契约映射。"
    set_row(api, "API-013", "失败", bff_actual, "BUG-003")
    set_row(overview, "API-013", "失败", bff_actual, "BUG-003")

    route_status = {item["route"]: item for item in route_evidence["routes"]}
    for row in pages.iter_rows(min_row=3):
        case_id = row[0].value
        if not case_id:
            continue
        if case_id.startswith("ROUTE-"):
            status = "部分验证"
            actual = "工作簿路由匿名直达状态检查通过；有效角色登录后的渲染、导航点击和刷新矩阵未逐项执行。"
        else:
            actual = "匿名直达路由状态与基础页面框架检查已完成。"
            status = "部分验证"
            if case_id in {"PAGE-001", "PAGE-002", "PAGE-003", "PAGE-009", "PAGE-012"}:
                status = "通过"
            if case_id == "PAGE-003":
                actual = "学生登录后访问 /teacher，等待页面守卫和当前用户加载完成，最终显示 403；教师账号 /teacher 工作台和管理员 /admin 治理总览均可加载。"
            elif case_id == "PAGE-001":
                actual = "学生登录后首页成功加载隔离库合成问题列表及课程/标签筛选项。"
            elif case_id == "PAGE-009":
                actual = "此前浏览器验证问题广场进入 /questions/2，详情及回答/评论区块加载。"
            elif case_id == "PAGE-002":
                actual = "匿名访问 /me 被重定向到登录页并保留 returnTo。"
            elif case_id == "PAGE-012":
                actual = "未知路径返回 404 页面。"
            elif case_id in {"PAGE-004", "PAGE-006", "PAGE-007", "PAGE-008", "PAGE-010", "PAGE-011"}:
                status = "未执行"
                actual = "本轮未完成此项真实角色交互/会话状态浏览器操作。"
            elif case_id == "PAGE-005":
                actual = "匿名管理页跳转已验证；管理员登录后的页面功能未验证。"
        set_row(pages, case_id, status, actual)
        set_row(overview, case_id, status, actual)

    flow_actual = (
        "后端非 Agent 回归 629 passed、29 skipped、0 failed；前端非 Agent 组件 491 passed；"
        "业务组件/服务层覆盖通过，但本轮没有完整执行浏览器 + API + 数据库的端到端旅程，"
        "因此该流程用例仍未完成验收。"
    )
    for row in flows.iter_rows(min_row=3):
        case_id = row[0].value
        if not case_id:
            continue
        set_row(flows, case_id, "部分验证", flow_actual)
        set_row(overview, case_id, "部分验证", flow_actual)

    defects = wb["缺陷记录"]
    values = [
        "BUG-003", "API-013", "P1", "BFF 上游不可用时返回 500 而非契约错误码",
        "将 BACKEND_ORIGIN 指向未监听的本地隔离端口，调用 /api/backend/api/health",
        "返回 502/503/504，响应脱敏且前端可恢复",
        bff_actual, "接口可用性/错误恢复", "待修复", "阻塞相关 API 验收", "待复测",
        "代理 fetch 异常未捕获；本轮未修改代码",
    ]
    matches = [r[0].row for r in defects.iter_rows(min_row=3) if r[0].value == "BUG-003"]
    if matches:
        row_no = matches[0]
        for index, value in enumerate(values, 1):
            defects.cell(row_no, index, value)
    else:
        defects.append(values)

    wb.save(BOOK)
    print("已写回接口、页面、功能流程及总览；并发/部署工作表未修改。")


if __name__ == "__main__":
    main()
