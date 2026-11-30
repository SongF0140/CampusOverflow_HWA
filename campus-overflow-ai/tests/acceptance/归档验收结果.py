from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
INPUT = PatternFill("solid", fgColor="FFF2CC")


def set_result(ws, case_id, status, actual, defect=""):
    for row in ws.iter_rows(min_row=3):
        if row[0].value == case_id:
            status_index = 5 if ws.title == "用例总览" else {
                "接口测试": 10,
                "页面跳转": 9,
                "并发测试": 8,
                "部署验收": 6,
            }.get(ws.title)
            actual_index = 6 if ws.title == "用例总览" else {
                "接口测试": 11,
                "页面跳转": 10,
                "并发测试": 9,
                "部署验收": 7,
            }.get(ws.title)
            defect_index = 7 if ws.title == "用例总览" else {
                "接口测试": 12,
                "页面跳转": 11,
                "并发测试": 10,
                "部署验收": 8,
            }.get(ws.title)
            row[status_index].value = status
            row[actual_index].value = actual
            row[defect_index].value = defect
            for cell in row:
                cell.fill = INPUT
            return


def upsert_defect(ws, values):
    matches = [
        row[0].row for row in ws.iter_rows(min_row=3)
        if row[0].value == values[0]
    ]
    if matches:
        target = matches[0]
        for row_number in reversed(matches[1:]):
            ws.delete_rows(row_number)
        for column, value in enumerate(values, 1):
            ws.cell(target, column, value)
        return
    ws.append(values)


def main():
    wb = load_workbook(BOOK)
    smoke_ok = {
        "API-001": "GET /health 200",
        "API-003": "POST /api/auth/login 200，响应含脱敏会话",
        "API-005": "GET /api/search 200",
        "API-010": "GET /api/notifications 200",
        "API-012": "BFF /api/backend/health 200，内部服务头未暴露",
        "API-063": "管理员治理工单列表 200",
        "API-065": "管理员申诉列表 200",
    }
    for case_id, actual in smoke_ok.items():
        set_result(wb["接口测试"], case_id, "通过", actual)
        set_result(wb["用例总览"], case_id, "通过", actual)
    for case_id, actual in {
        "API-011": "学生访问治理接口 403；管理员读取治理接口 200",
        "API-014": "学生访问管理员接口 403",
    }.items():
        set_result(wb["接口测试"], case_id, "通过", actual)
        set_result(wb["用例总览"], case_id, "通过", actual)

    page_ok = {
        "PAGE-001": "公开首页 200，问题广场加载",
        "PAGE-002": "未登录保护页 307 到登录；已登录后页面可访问",
        "PAGE-003": "学生访问 /teacher 显示 403",
        "PAGE-005": "未登录管理页 307；学生访问管理页 403",
        "PAGE-009": "问题广场点击问题进入 /questions/2，详情/回答/评论加载",
        "PAGE-012": "未知路由返回 Next.js 404 页面",
    }
    for case_id, actual in page_ok.items():
        set_result(wb["页面跳转"], case_id, "通过", actual)
        set_result(wb["用例总览"], case_id, "通过", actual)

    load_preliminary = {
        "LOAD-001": "快速档 5 VU/10 秒：62 请求，成功率 100%，p95 46.2 ms；未达到方案要求的 10 分钟",
        "LOAD-002": "快速档 10 VU/10 秒：120 请求，成功率 100%，p95 234.39 ms；未达到方案要求的 10 分钟",
        "LOAD-003": "快速档 25 VU/10 秒：287 请求，成功率 100%，p95 504.77 ms；未达到方案要求的 10 分钟",
        "LOAD-004": "快速档 50 VU/10 秒：440 请求，成功率 100%，p95 636.56 ms；未达到方案要求的 10 分钟",
        "LOAD-005": "快速档 75 VU/10 秒：654 请求，成功率 100%，p95 773.87 ms；未达到方案要求的 10 分钟",
    }
    for case_id, actual in load_preliminary.items():
        set_result(wb["并发测试"], case_id, "阻塞", actual)
        set_result(wb["用例总览"], case_id, "阻塞", actual)
    mysql_actual = "MySQL 集成/竞争专项 23 项通过、4 项跳过（Workflow 专项依赖独立 fixture/schema）"
    set_result(wb["并发测试"], "LOAD-009", "通过", mysql_actual)
    set_result(wb["用例总览"], "LOAD-009", "通过", mysql_actual)
    set_result(wb["并发测试"], "LOAD-006", "失败", "100 VU/10 秒：138 请求，100 超时，成功率 27.54%，p95 15035.78 ms", "BUG-001")
    set_result(wb["用例总览"], "LOAD-006", "失败", "100 VU 快速稳态失败：连接池耗尽并超时", "BUG-001")

    set_result(wb["部署验收"], "DEPLOY-002", "通过", "空验收 schema 执行 Alembic upgrade head 成功")
    set_result(wb["用例总览"], "DEPLOY-002", "通过", "空验收 schema 迁移成功")
    set_result(wb["部署验收"], "DEPLOY-006", "失败", "Compose 与后端默认 JWT/数据库口令仍为开发默认值；日志出现 JWT 密钥长度警告", "BUG-002")
    set_result(wb["用例总览"], "DEPLOY-006", "失败", "部署安全门禁失败：存在默认敏感配置", "BUG-002")

    defects = wb["缺陷记录"]
    if defects["A3"].value == "BUG-EXAMPLE":
        defects.delete_rows(3)
    upsert_defect(defects, ["BUG-001", "LOAD-006", "P1", "100 并发持续负载时后端 SQLAlchemy 连接池耗尽", "100 VU 同时访问混合只读业务 API 并持续循环", "100 并发稳态成功率至少 99%，无连接池超时", "快速档 138 请求中 100 个客户端超时；后端日志 QueuePool limit size 5 overflow 10 reached；单次 100 请求突发另有 100/100 成功", "后端容量/核心可用性", "待修复", "阻塞上线", "待复测", "需调整连接池或部署副本/代理策略后重测；当前未修改被测代码"])
    upsert_defect(defects, ["BUG-002", "DEPLOY-006", "P0", "生产 Compose 提供开发默认敏感配置", "不覆盖环境变量直接检查生产 Compose 和启动日志", "必须显式提供强 JWT 密钥和非默认数据库口令，缺失时部署失败", "默认 dev-jwt-secret-change-in-production/root 可生效；后端日志出现 HMAC key 过短警告", "生产安全/部署", "待修复", "阻塞上线", "待复测", "生产部署前必须改为强制环境变量/密钥管理"])
    wb.save(BOOK)


if __name__ == "__main__":
    main()
