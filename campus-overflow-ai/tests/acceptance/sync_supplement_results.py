"""将本次补测结果同步至验收工作簿，不覆盖其他用例。"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
FILL = PatternFill("solid", fgColor="FFF2CC")
TODAY = date.today().isoformat()


UPDATES = {
    "FLOW-001": (
        "部分验证",
        "本次补测：学生在真实浏览器登录、浏览问题、创建问题 1021、发布回答 47、评论 10、问题赞同票 25；隔离 MySQL 的作者/课程/外键与页面成功反馈一致。自答未生成 answered 通知；未验证通知读取、撤销投票及逐请求 BFF/FastAPI 证据。回答成功后 SuggestTagsCard 自动触发 Agent suggest_tags 请求（本轮执行偏差）；未点击建议或确认写标签，未继续操作 Agent 功能。详见 evidence-supplement-20261127-2158.json。",
        "",
    ),
    "FLOW-002": (
        "部分验证",
        "本次补测：教师 4 在浏览器创建课程 18、知识树节点 4、教学计划 7；隔离库 teacher_id/created_by/course_id 均匹配。教师 5 直达课程 18 页面显示 403 且不渲染课程内容。成员管理和助教认证未覆盖，不能标完整通过。详见 evidence-supplement-20261127-2158.json。",
        "",
    ),
    "FLOW-004": (
        "部分验证",
        "本次补测：管理员 3 在浏览器复核合成申诉 1 并选择维持处置；页面提示已通知当事人，隔离库 appeals.status=rejected/resolved_by=3，notifications 新增 id=10 发给用户 6。完整审批矩阵及独立审计摘要未覆盖。详见 evidence-supplement-20261127-2158.json。",
        "",
    ),
    "FLOW-005": (
        "部分验证",
        "本次补测：学生退出后导航显示登录；直接打开私有问题详情未渲染内容并显示加载失败。多标签同步、过期令牌及浏览器后退组合未完成。详见 evidence-supplement-20261127-2158.json。",
        "",
    ),
    "DEPLOY-003": (
        "失败",
        "本次补测：生产 Compose 直接映射 BACKEND_PORT:8000；生产样公开端口访问该 Agent 内部路径为 404，但隔离后端同路径未带服务令牌返回 401。生产形态未证明内部接口网络不可达，且没有反向代理边界。见 evidence-supplement-20261127-2158.json。",
        "BUG-002",
    ),
    "DEPLOY-004": (
        "部分验证",
        "本次补测：从隔离库 campus_overflow_test 生成备份 tests/acceptance/backups/campus_overflow_test-20261127-214853.sql（SHA256 496a4689af8d7716714284245ed4b7234cd323bb209720115e8ee94e277f2f17），恢复至全新隔离库 campus_overflow_acceptance_restore_20261127-214853。恢复库 45 张表；用户 17、问题 1012、回答 29 与备份时源库一致。课程数相差 1 是备份后新建课程导致；本轮新建问题/课程不属于该备份快照。未把应用切换到恢复库执行读写，故未满足全部断言；未清空或覆盖源库。",
        "",
    ),
}


def update_sheet(sheet, case_id: str, status: str, actual: str, defect: str) -> bool:
    for row in sheet.iter_rows(min_row=3):
        if row[0].value != case_id:
            continue
        if sheet.title == "用例总览":
            row[5].value = status
            row[6].value = actual
            row[7].value = defect or None
            row[8].value = "Codex"
            row[9].value = TODAY
        elif sheet.title == "功能流程":
            row[7].value = status
            row[8].value = actual
            row[9].value = defect or None
        elif sheet.title == "部署验收":
            row[6].value = status
            row[7].value = actual
            row[8].value = defect or None
        for cell in row:
            cell.fill = FILL
        return True
    return False


def main() -> None:
    workbook = load_workbook(BOOK)
    updated: list[str] = []
    for case_id, (status, actual, defect) in UPDATES.items():
        overview = update_sheet(workbook["用例总览"], case_id, status, actual, defect)
        sheet_name = "功能流程" if case_id.startswith("FLOW-") else "部署验收"
        detail = update_sheet(workbook[sheet_name], case_id, status, actual, defect)
        if detail or overview:
            updated.append(case_id)
    workbook.save(BOOK)
    print(f"Updated: {', '.join(updated)}")


if __name__ == "__main__":
    main()
