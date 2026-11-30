from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


OUT = Path(__file__).with_name("测试用例-前后端验收.xlsx")
FONT = "Arial"
HEADER_FILL = "1F4E78"
SECTION_FILL = "D9EAF7"
INPUT_FILL = "FFF2CC"
THIN = Side(style="thin", color="B7C9D6")


def setup_sheet(ws, headers, widths):
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{get_column_letter(len(headers))}2"
    for idx, (header, width) in enumerate(zip(headers, widths), 1):
        cell = ws.cell(2, idx, header)
        cell.font = Font(name=FONT, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=THIN)
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[2].height = 32
    ws.sheet_view.showGridLines = False


def add_rows(ws, rows):
    for row in rows:
        ws.append(row)
        for cell in ws[ws.max_row]:
            cell.font = Font(name=FONT, size=10)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=THIN)
        ws.row_dimensions[ws.max_row].height = 58


def add_intro(ws, text, count):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=count)
    cell = ws.cell(1, 1, text)
    cell.font = Font(name=FONT, bold=True, color="1F1F1F")
    cell.fill = PatternFill("solid", fgColor=SECTION_FILL)
    cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[1].height = 38


def main():
    wb = Workbook()
    overview = wb.active
    overview.title = "用例总览"
    overview_headers = ["用例编号", "测试层级", "模块/范围", "优先级", "是否阻断上线", "执行状态", "实际结果", "缺陷编号", "执行人", "执行日期", "备注"]
    setup_sheet(overview, overview_headers, [16, 16, 24, 10, 14, 14, 28, 14, 12, 14, 28])
    add_intro(overview, "填写说明：黄色单元格为执行阶段填写项。示例行仅说明格式，不包含真实账号、密码、业务数据或数据库标识。执行状态填写：未执行/通过/失败/阻塞/不适用。", len(overview_headers))

    page_headers = ["用例编号", "来源页面/状态", "操作", "目标路由或结果", "角色/前置条件", "步骤", "预期页面结果", "预期接口/状态", "优先级", "执行状态", "实际结果", "缺陷编号"]
    page_rows = [
        ["PAGE-001", "未登录", "打开公开首页", "/", "匿名", "直接打开 URL", "首页正常展示", "页面 200", "P0", "未执行", "", ""],
        ["PAGE-002", "未登录", "打开受保护页面", "/me", "匿名", "直接打开 URL", "跳转登录页并保留安全回跳地址", "鉴权接口返回 401 或页面按设计处理", "P0", "未执行", "", ""],
        ["PAGE-003", "学生已登录", "进入教师端", "/teacher", "学生账号", "点击导航或直接访问", "拒绝访问，不短暂显示受限内容", "403 或前端守卫结果", "P0", "未执行", "", ""],
        ["PAGE-004", "教师已登录", "进入未授权课程", "/teacher/courses/{id}", "无该课程权限", "直接打开 URL", "拒绝访问", "403", "P0", "未执行", "", ""],
        ["PAGE-005", "管理员已登录", "打开用户管理", "/admin/users", "管理员账号", "点击管理导航", "用户管理页展示", "接口返回 200", "P0", "未执行", "", ""],
        ["PAGE-006", "登录页", "登录成功回跳", "原目标站内 URL", "有效测试账号", "提交登录表单", "回到原站内页面", "登录 200，后续请求带会话", "P0", "未执行", "", ""],
        ["PAGE-007", "登录页", "非法回跳地址", "外部域名或 javascript 地址", "有效测试账号", "构造 redirect 参数后登录", "拒绝开放重定向", "只允许站内路径", "P1", "未执行", "", ""],
        ["PAGE-008", "已登录", "退出后浏览器后退", "上一私有页面", "任一角色", "退出，点击后退并刷新", "不得恢复私有数据", "请求返回 401/跳转登录", "P0", "未执行", "", ""],
        ["PAGE-009", "学生端", "课程到问题详情", "/courses/{id} -> /questions/{id}", "有权限课程", "点击课程问题链接", "目标详情与查询状态正确", "详情接口 200", "P1", "未执行", "", ""],
        ["PAGE-010", "问题详情", "分页与查询参数", "?page=2 或游标", "有数据", "翻页、复制 URL、刷新", "页码/游标保持且无重复/遗漏", "接口参数合法", "P1", "未执行", "", ""],
        ["PAGE-011", "会话失效", "接口返回 401", "当前页面", "已登录后使会话失效", "触发读取或写入", "统一提示并跳转登录", "401 处理一致", "P0", "未执行", "", ""],
        ["PAGE-012", "未知路径", "打开不存在路由", "/not-found-test", "匿名", "直接打开", "展示 404 页面", "HTTP 404", "P1", "未执行", "", ""],
    ]
    route_specs = [
        ("/", "学生首页/问题列表"), ("/search", "搜索页"), ("/courses", "课程列表"),
        ("/courses/{id}", "课程详情"), ("/questions/new", "新建问题"),
        ("/questions/{id}", "问题详情"), ("/questions/{id}/edit", "编辑问题"),
        ("/tags/{id}", "标签详情"), ("/users/{id}", "用户公开资料"),
        ("/me", "个人中心"), ("/notifications", "通知列表"),
        ("/rankings", "排行榜"), ("/appeals/new", "新建申诉"),
        ("/action-result", "操作结果页"), ("/auth/login", "登录页"),
        ("/auth/register", "注册页"), ("/403", "无权访问页"),
        ("/teacher", "教师工作台"), ("/teacher/courses", "教师课程列表"),
        ("/teacher/courses/{id}", "教师课程管理"),
        ("/teacher/courses/{id}/trusted-tags", "课程可信标签"),
        ("/teacher/courses/{id}/knowledge", "课程知识页"),
        ("/teacher/courses/{id}/experiences", "课程经验审核"),
        ("/teacher/courses/{id}/class-changes", "班级变更"),
        ("/teacher/certify", "回答认证审核"), ("/teacher/assistant", "助教认证审核"),
        ("/teacher/moderation", "教师内容管理"),
        ("/admin", "管理员首页"), ("/admin/users", "用户管理"),
        ("/admin/courses", "课程管理"),
        ("/admin/moderation/cases", "治理工单"),
        ("/admin/moderation/approvals", "审批中心"),
        ("/admin/moderation/appeals", "申诉管理"),
    ]
    for index, (route, label) in enumerate(route_specs, 1):
        page_rows.append([
            f"ROUTE-{index:03d}", "按路由权限矩阵的有效角色", f"打开{label}", route,
            "使用本轮隔离环境内已准备的相应角色和权限", "从导航进入、直接 URL 打开、刷新后再打开",
            "页面与角色权限符合路由设计；无白屏、错误重定向或未授权内容闪现",
            "对应页面实际调用的业务 API 返回符合权限预期的状态码", "P1", "未执行", "", "",
        ])
    pages = wb.create_sheet("页面跳转")
    setup_sheet(pages, page_headers, [16, 20, 22, 30, 24, 34, 34, 28, 10, 14, 32, 14])
    add_intro(pages, "页面跳转用例覆盖学生端、教师端、管理员端、鉴权守卫、前进后退、刷新、直达 URL、分页参数和错误页。{id}、账号等均为执行时替换的占位符。", len(page_headers))
    add_rows(pages, page_rows)

    api_headers = ["用例编号", "模块", "HTTP 方法", "接口路径", "认证/角色", "请求场景", "请求数据要求", "预期状态码", "预期响应/副作用", "优先级", "执行状态", "实际结果", "缺陷编号"]
    api_rows = [
        ["API-001", "健康检查", "GET", "/health", "匿名", "服务可用", "无", "200", "状态及依赖信息符合设计", "P0", "未执行", "", ""],
        ["API-002", "认证", "POST", "/api/auth/register", "匿名", "合法注册", "合成唯一账号占位符", "201/200", "创建成功且密码不明文返回", "P0", "未执行", "", ""],
        ["API-003", "认证", "POST", "/api/auth/login", "匿名", "合法登录", "测试账号占位符", "200", "会话/JWT 按设计生成，响应脱敏", "P0", "未执行", "", ""],
        ["API-004", "认证", "POST", "/api/auth/login", "匿名", "错误密码/缺字段/超长输入", "无真实凭据", "400/401/422/429", "错误格式稳定、限流生效、无堆栈", "P0", "未执行", "", ""],
        ["API-005", "发现", "GET", "/api/search", "匿名或学生", "关键词、空词、分页边界", "合成查询占位符", "200/400", "分页稳定、无越权数据", "P1", "未执行", "", ""],
        ["API-006", "课程", "GET", "/api/courses/{course_id}", "学生/教师", "有权与无权课程", "占位 course_id", "200/403/404", "课程范围正确", "P0", "未执行", "", ""],
        ["API-007", "问答", "POST", "/api/questions", "学生", "合法创建/字段非法", "合成标题正文", "201/400/422", "只创建一次，返回字段符合契约", "P0", "未执行", "", ""],
        ["API-008", "问答", "PATCH/DELETE", "/api/questions/{question_id}", "作者/其他学生", "本人、他人、已删除对象", "占位 question_id", "200/204/403/404", "归属校验、状态一致", "P0", "未执行", "", ""],
        ["API-009", "互动", "POST", "/api/votes", "学生", "投票/撤销/重复提交", "占位目标 ID", "200/201/409/400", "声誉与流水不重复，事务原子", "P0", "未执行", "", ""],
        ["API-010", "通知", "GET", "/api/notifications", "登录用户", "空列表、分页、他人数据", "无", "200/403", "仅返回当前用户通知", "P1", "未执行", "", ""],
        ["API-011", "治理", "GET/POST", "/api/governance/*", "管理员/教师", "合法与越权治理操作", "占位资源 ID", "200/201/403/404/409", "审批/审计/状态一致", "P0", "未执行", "", ""],
        ["API-012", "BFF", "任意", "/api/backend/{path}", "浏览器会话", "Cookie、授权、trace 转发", "不携带内部服务凭证", "与上游一致", "不泄漏凭证，不信任伪造角色头", "P0", "未执行", "", ""],
        ["API-013", "接口错误", "任意", "公开业务接口", "登录用户", "上游超时/断连/5xx/非 JSON", "隔离故障注入", "502/504/503", "错误脱敏、前端可恢复", "P1", "未执行", "", ""],
        ["API-014", "边界", "任意", "公开业务接口", "不同角色", "非法 JSON、类型、枚举、长度、分页", "构造边界请求", "400/422", "字段级错误，不产生副作用", "P1", "未执行", "", ""],
    ]
    public_api_specs = [
        ("身份", "POST", "/api/auth/register", "匿名", "合法及重复注册；重复账号应拒绝且不泄漏密码"),
        ("身份", "POST", "/api/auth/login", "匿名", "用户名/邮箱登录、错误密码及限速"),
        ("用户", "GET", "/api/users/me", "登录用户", "仅返回当前用户资料"),
        ("用户", "PATCH", "/api/users/me", "登录用户", "更新资料及字段校验"),
        ("助教认证", "POST", "/api/users/me/assistant-certification/apply", "学生", "提交申请及重复申请状态"),
        ("助教认证", "GET", "/api/users/assistant-certifications", "教师", "按状态分页筛选"),
        ("助教认证", "POST", "/api/users/{user_id}/assistant-certification/review", "教师", "批准/拒绝及非教师拒绝"),
        ("用户", "GET", "/api/users/{user_id}", "匿名", "公开资料不返回邮箱等私密字段"),
        ("用户管理", "GET", "/api/users", "管理员", "筛选和分页，非管理员拒绝"),
        ("用户管理", "POST", "/api/users/{user_id}/ban", "管理员", "封禁原因、审计及已封禁状态"),
        ("用户管理", "POST", "/api/users/{user_id}/unban", "管理员", "解禁和审计"),
        ("课程", "POST", "/api/courses", "教师", "创建课程并绑定负责教师"),
        ("课程", "PATCH", "/api/courses/{course_id}", "负责教师/管理员", "授权更新及其他教师拒绝"),
        ("课程", "POST", "/api/courses/{course_id}/join", "学生", "加入、重复加入及不存在课程"),
        ("课程", "DELETE", "/api/courses/{course_id}/members/me", "学生", "退出课程及未加入状态"),
        ("课程", "GET", "/api/courses/{course_id}/members", "负责教师/管理员", "成员分页和越权拒绝"),
        ("课程", "GET", "/api/courses/{course_id}/knowledge-tree", "登录用户", "按课程范围读取知识树"),
        ("课程", "POST", "/api/courses/{course_id}/knowledge-tree/nodes", "负责教师/管理员", "新增节点及重复节点拒绝"),
        ("课程", "DELETE", "/api/courses/{course_id}/knowledge-tree/nodes/{node_id}", "负责教师/管理员", "叶子删除、非叶子拒绝"),
        ("课程", "GET", "/api/courses/{course_id}/teaching-plan", "负责教师/管理员", "仅授权人员读取"),
        ("课程", "POST", "/api/courses/{course_id}/teaching-plan", "负责教师/管理员", "创建计划条目"),
        ("课程", "PATCH", "/api/courses/{course_id}/teaching-plan/{item_id}", "负责教师/管理员", "部分更新及非法状态"),
        ("课程", "DELETE", "/api/courses/{course_id}/teaching-plan/{item_id}", "负责教师/管理员", "删除并验证结果"),
        ("课程", "GET", "/api/courses/{course_id}/weekly-reports", "负责教师/管理员", "周报列表范围权限"),
        ("课程", "GET", "/api/courses/{course_id}/weekly-reports/{report_id}", "负责教师/管理员", "周报详情范围权限"),
        ("课程", "GET", "/api/courses/{course_id}/weekly-reports/{report_id}/export", "负责教师/管理员", "CSV 导出字段脱敏及权限"),
        ("发现", "GET", "/api/search", "登录用户", "关键词、筛选、排序、日期和分页"),
        ("发现", "GET", "/api/questions/{question_id}/related", "登录用户", "相关问题课程权限"),
        ("发现", "GET", "/api/courses", "登录用户", "课程筛选、mine 和分页"),
        ("发现", "GET", "/api/courses/{course_id}", "登录用户", "课程详情授权"),
        ("发现", "GET", "/api/courses/{course_id}/questions", "登录用户", "课程问题筛选/排序/分页"),
        ("问答", "GET", "/api/questions", "登录用户", "问题列表筛选、排序和分页"),
        ("问答", "GET", "/api/questions/{question_id}", "登录用户", "问题详情与课程范围"),
        ("问答", "POST", "/api/questions", "登录用户", "创建问题、课程成员权限及长度处理"),
        ("问答", "PATCH", "/api/questions/{question_id}", "问题作者", "本人修改、他人拒绝"),
        ("问答", "DELETE", "/api/questions/{question_id}", "作者/管理员", "软删除与重复删除状态"),
        ("回答", "GET", "/api/questions/{question_id}/answers", "登录用户", "排序、分页和采纳状态"),
        ("回答", "POST", "/api/questions/{question_id}/answers", "登录用户", "发布回答、空内容拒绝、通知同事务"),
        ("回答", "POST", "/api/answers/{answer_id}/accept", "问题作者", "采纳、非作者拒绝、重复操作"),
        ("回答", "PATCH", "/api/answers/{answer_id}", "回答作者", "本人修改、他人拒绝"),
        ("回答", "DELETE", "/api/answers/{answer_id}", "回答作者/管理员", "软删除及采纳级联撤销"),
        ("回答", "POST", "/api/answers/{answer_id}/recommend", "有效助教", "推荐标记权限和撤销"),
        ("回答", "POST", "/api/answers/{answer_id}/certify", "负责教师/有效助教", "认证资格和审计状态"),
        ("回答", "DELETE", "/api/answers/{answer_id}/certify", "负责教师/有效助教", "取消认证资格"),
        ("回答", "GET", "/api/users/{user_id}/answers", "登录用户", "公开回答分页"),
        ("评论", "POST", "/api/questions/{question_id}/comments", "登录用户", "问题评论、父评论归属、通知同事务"),
        ("评论", "POST", "/api/answers/{answer_id}/comments", "登录用户", "回答评论和通知同事务"),
        ("评论", "GET", "/api/questions/{question_id}/comments", "登录用户", "问题评论读取和分页"),
        ("评论", "GET", "/api/answers/{answer_id}/comments", "登录用户", "回答评论读取和分页"),
        ("评论", "DELETE", "/api/comments/{comment_id}", "评论作者/授权管理员", "删除权限和状态"),
        ("标签", "GET", "/api/tags", "匿名或登录按实现", "标签列表/搜索"),
        ("标签", "GET", "/api/tags/{tag_id}", "匿名或登录按实现", "标签详情及不存在"),
        ("标签", "POST", "/api/questions/{question_id}/tags", "问题作者/授权角色", "绑定有效/重复标签"),
        ("互动", "POST", "/api/votes", "登录用户", "投票切换、撤销、目标权限及声誉流水"),
        ("声誉", "GET", "/api/reputation/me", "登录用户", "本人流水分页，不可查看他人"),
        ("声誉", "GET", "/api/reputation/rank", "登录用户", "周期/课程筛选和参数约束"),
        ("问题", "GET", "/api/users/{user_id}/questions", "登录用户", "用户问题分页和可见性"),
        ("声誉", "GET", "/api/users/{user_id}/reputation", "登录用户", "公开统计不包含流水"),
        ("通知", "GET", "/api/notifications", "登录用户", "本人列表、未读过滤和分页"),
        ("通知", "POST", "/api/notifications/{notification_id}/read", "通知所属用户", "本人已读、他人/不存在不泄漏且幂等"),
        ("通知", "POST", "/api/notifications/read-all", "登录用户", "全部已读及重复调用幂等"),
        ("申诉", "POST", "/api/appeals", "登录/允许申诉的封禁用户", "提交本人申诉及重复状态"),
        ("治理", "GET", "/api/governance/moderation/cases", "管理员", "工单筛选和分页"),
        ("治理", "POST", "/api/governance/moderation/cases/{case_id}/resolve", "管理员", "处置动作、版本核验和审计同事务"),
        ("治理", "GET", "/api/governance/appeals", "管理员", "申诉筛选和分页"),
        ("治理", "POST", "/api/governance/appeals/{appeal_id}/resolve", "管理员", "接受/拒绝申诉及回退审计"),
        ("班级变更", "GET", "/api/class-changes/{request_id}", "申请人/授权教师", "归属权限和状态"),
        ("班级变更", "POST", "/api/class-changes/{request_id}/{operation}", "负责教师", "允许操作、非法操作及重复提交"),
        ("学习", "PUT", "/api/learning/courses/{course_id}/trusted-tags/{tag_id}", "负责教师/授权管理员", "可信标签设置和课程权限"),
        ("学习", "GET", "/api/learning/courses/{course_id}/trusted-tags", "登录用户/按实现权限", "可信标签课程范围"),
        ("学习", "GET", "/api/learning/courses/{course_id}/feedback", "负责教师/管理员", "反馈数据脱敏与课程范围"),
        ("经验审核", "GET", "/api/agent-experiences/courses/{course_id}/proposals", "负责教师/管理员", "课程范围与状态筛选"),
        ("经验审核", "POST", "/api/agent-experiences/{experience_id}/{action}", "负责教师/管理员", "批准/拒绝及非法 action"),
    ]
    for index, (module, method, path, role, scenario) in enumerate(public_api_specs, 1):
        api_rows.append([
            f"PUBAPI-{index:03d}", module, method, path, role, scenario,
            "按 OpenAPI schema 提供合成请求；使用隔离环境数据 ID", "按 OpenAPI 与业务约定核实",
            "响应结构、数据库副作用、审计/通知和归属权限均符合约定", "P0" if module in {"身份", "用户", "课程", "问答", "回答", "互动", "治理", "申诉"} else "P1",
            "未执行", "", "",
        ])
    api_rows.extend([
        ["API-015", "统一权限", "GET/POST/PATCH/DELETE", "每个需认证端点", "匿名", "缺少认证凭据", "不带 Cookie/Authorization", "401", "不泄漏资源内容且无写副作用", "P0", "未执行", "", ""],
        ["API-016", "统一权限", "GET/POST/PATCH/DELETE", "每个角色受限端点", "错误角色", "学生/教师/管理员互相越权矩阵", "使用不匹配角色的隔离账号", "403/404", "不泄漏资源存在性或内容", "P0", "未执行", "", ""],
        ["API-017", "对象归属", "GET/POST/PATCH/DELETE", "每个用户/课程/问题对象端点", "已认证但非资源所有者", "替换路径对象 ID", "使用另一个合成对象 ID", "403/404", "跨用户和跨课程数据隔离", "P0", "未执行", "", ""],
        ["API-018", "参数边界", "GET/POST/PATCH", "每个业务端点", "有效角色", "字段缺失/错误类型/长度边界/非法枚举/分页上下界", "按 schema 边界构造请求", "400/422", "错误字段清晰且未产生半写", "P1", "未执行", "", ""],
        ["API-019", "重试幂等", "POST/PUT/PATCH/DELETE", "所有有副作用端点", "有效角色", "相同请求重复提交及并发重试", "相同业务请求标识/请求体", "按接口契约", "无重复计数、通知、审计或重复业务对象", "P0", "未执行", "", ""],
        ["API-020", "BFF 安全", "任意", "/api/backend/{path}", "浏览器会话", "伪造角色/课程头并尝试访问 internal 路径", "不提供真实内部凭证", "拒绝或按安全契约响应", "不能绕过后端权限或暴露内部凭证", "P0", "未执行", "", ""],
    ])
    apis = wb.create_sheet("接口测试")
    setup_sheet(apis, api_headers, [16, 14, 14, 34, 20, 28, 28, 18, 38, 10, 14, 32, 14])
    add_intro(apis, "接口测试使用 OpenAPI、前端 BFF 路由和实际前端调用清单补全路径。占位符必须在隔离环境执行前替换；不得填写生产 token、密码或真实个人信息。", len(api_headers))
    add_rows(apis, api_rows)

    flow_headers = ["用例编号", "用户旅程", "角色", "步骤", "预期业务结果", "数据库/审计核验", "优先级", "执行状态", "实际结果", "缺陷编号"]
    flow_rows = [
        ["FLOW-001", "学生完整问答", "学生", "登录→浏览课程→查看问题→创建问题→回答→评论→投票→通知", "页面和接口链路完成", "问题/回答/评论/投票/声誉/通知一致", "P0", "未执行", "", ""],
        ["FLOW-002", "教师课程管理", "教师", "登录→查看授权课程→课程内容管理→成员/认证操作", "仅能操作授权课程", "权限及审计一致", "P0", "未执行", "", ""],
        ["FLOW-003", "助教能力位", "学生/教师", "满足认证→访问助教板块→撤销认证→再次访问", "能力位随认证状态变化", "身份状态与权限即时一致", "P0", "未执行", "", ""],
        ["FLOW-004", "管理员治理", "管理员", "进入管理页→查看对象→审批/申诉处理→查看结果", "高风险操作有人审计且状态可追踪", "目标版本、审计、回执一致", "P0", "未执行", "", ""],
        ["FLOW-005", "会话恢复", "任一角色", "登录→刷新→多标签页→会话失效→重新登录", "不会泄漏或恢复旧私有内容", "会话状态符合设计", "P0", "未执行", "", ""],
        ["FLOW-006", "异常恢复", "任一角色", "触发 401/403/409/422/429/5xx→重试或返回", "提示稳定且不重复写入", "无半写状态", "P1", "未执行", "", ""],
    ]
    flows = wb.create_sheet("功能流程")
    setup_sheet(flows, flow_headers, [16, 22, 14, 52, 34, 38, 10, 14, 32, 14])
    add_intro(flows, "功能流程用例同时核对 UI、HTTP 响应和隔离数据库状态；不得只凭页面显示判定通过。", len(flow_headers))
    add_rows(flows, flow_rows)

    load_headers = ["用例编号", "负载阶段", "并发用户数", "持续时间", "流量场景", "关键指标", "通过门槛", "监控项", "执行状态", "实际结果", "缺陷编号"]
    load_rows = [
        ["LOAD-001", "基线", "1–5", "10 分钟", "读多写少混合旅程", "p50/p95/p99、RPS、错误率", "记录基线", "CPU/内存/连接/慢查询", "未执行", "", ""],
        ["LOAD-002", "阶梯", "10", "至少 10 分钟", "混合业务旅程", "同上", "错误率 < 1%，记录拐点", "同上", "未执行", "", ""],
        ["LOAD-003", "阶梯", "25", "至少 10 分钟", "混合业务旅程", "同上", "错误率 < 1%，记录拐点", "同上", "未执行", "", ""],
        ["LOAD-004", "阶梯", "50", "至少 10 分钟", "混合业务旅程", "同上", "错误率 < 1%，记录拐点", "同上", "未执行", "", ""],
        ["LOAD-005", "阶梯", "75", "至少 10 分钟", "混合业务旅程", "同上", "错误率 < 1%，记录拐点", "同上", "未执行", "", ""],
        ["LOAD-006", "最高并发稳态", "100", "至少 30 分钟", "浏览/搜索/读取/登录后写入混合", "p95/p99、RPS、错误率、在途数", "API p95 ≤ 800ms、p99 ≤ 2s；错误率 < 1%；资源无持续增长", "CPU < 80%、内存余量、连接池、慢查询", "未执行", "", ""],
        ["LOAD-007", "最高并发突发", "升至 100", "2–5 分钟，重复 3 次", "混合业务旅程", "错误率、恢复时间", "5 分钟内恢复到基线附近", "同上", "未执行", "", ""],
        ["LOAD-008", "耐久", "按已批准常态负载，最高不超过 100", "至少 2 小时", "混合业务旅程", "资源曲线、错误率、吞吐", "无资源单调增长/连接耗尽", "磁盘/日志/连接/慢查询", "未执行", "", ""],
        ["LOAD-009", "竞争写入", "并发请求组", "每组至少 3 轮", "同一对象投票/编辑/重复提交", "最终计数、版本、幂等", "无重复记账、无半写状态", "锁等待/死锁/回滚", "未执行", "", ""],
    ]
    loads = wb.create_sheet("并发测试")
    setup_sheet(loads, load_headers, [16, 20, 18, 18, 38, 34, 48, 34, 14, 34, 14])
    add_intro(loads, "并发上限固定为 100 个同时并发用户/虚拟用户，不等同于 100 RPS。执行前冻结读写比例、思考时间、测试数据规模和停止条件。", len(load_headers))
    add_rows(loads, load_rows)

    deploy_headers = ["用例编号", "部署项目", "操作", "预期结果", "证据", "优先级", "执行状态", "实际结果", "缺陷编号"]
    deploy_rows = [
        ["DEPLOY-001", "空环境部署", "使用最终镜像/Compose 部署", "可重复启动，健康检查通过", "镜像 digest、compose 日志", "P0", "未执行", "", ""],
        ["DEPLOY-002", "迁移", "空库执行 Alembic upgrade", "结构正确且可重复", "迁移日志、schema 摘要", "P0", "未执行", "", ""],
        ["DEPLOY-003", "网络边界", "检查公网端口和内网服务", "仅批准端口公开，MySQL/内部接口不可公网访问", "端口扫描结果、配置", "P0", "未执行", "", ""],
        ["DEPLOY-004", "备份恢复", "备份并在隔离目标恢复", "关键摘要与应用读写校验一致", "备份文件摘要、恢复日志", "P0", "未执行", "", ""],
        ["DEPLOY-005", "升级回滚", "执行版本升级并回滚应用", "按兼容策略恢复服务", "版本、迁移、回滚日志", "P0", "未执行", "", ""],
        ["DEPLOY-006", "密钥安全", "检查环境变量/密钥/默认密码", "无默认生产口令，日志无敏感信息", "脱敏配置检查", "P0", "未执行", "", ""],
        ["DEPLOY-007", "重启恢复", "重启后端/MySQL 容器", "健康检查、数据一致性和请求恢复", "监控与日志", "P1", "未执行", "", ""],
    ]
    deploy = wb.create_sheet("部署验收")
    setup_sheet(deploy, deploy_headers, [16, 18, 36, 42, 34, 10, 14, 34, 14])
    add_intro(deploy, "仅在专用验收环境执行。部署件、Nginx、前端生产镜像和备份恢复准备好后再填写。", len(deploy_headers))
    add_rows(deploy, deploy_rows)

    defect_headers = ["缺陷编号", "发现用例", "严重级别", "标题", "复现步骤", "预期", "实际", "影响范围", "负责人", "状态", "复测结果", "备注"]
    defects = wb.create_sheet("缺陷记录")
    setup_sheet(defects, defect_headers, [16, 16, 14, 30, 44, 30, 34, 24, 14, 14, 26, 28])
    add_intro(defects, "严重级别：P0/P1/P2/P3。不得在此表填写密码、token、真实个人信息或生产数据库连接信息。", len(defect_headers))
    add_rows(defects, [["BUG-EXAMPLE", "PAGE-001", "P3", "示例标题", "执行时填写", "执行时填写", "执行时填写", "执行时填写", "", "待处理", "", "示例行，可删除"]])
    for cell in defects[3]:
        cell.fill = PatternFill("solid", fgColor=INPUT_FILL)

    # 总览索引必须覆盖所有明细用例，执行状态仅作为待填写占位，不代表已执行。
    overview_rows = []
    source_sheets = [
        (pages, "页面", 2, 9),
        (apis, "接口", 2, 10),
        (flows, "功能流程", 2, 7),
        (loads, "并发", 2, None),
        (deploy, "部署", 2, 6),
    ]
    for source, level, module_column, priority_column in source_sheets:
        for values in source.iter_rows(min_row=3, values_only=True):
            case_id = values[0]
            if not case_id or str(case_id).startswith("EXAMPLE-"):
                continue
            module = values[module_column - 1] or source.title
            priority = values[priority_column - 1] if priority_column else "P1"
            priority = priority or "P1"
            overview_rows.append([
                case_id, level, module, priority, "是" if priority == "P0" else "否",
                "未执行", "", "", "", "", f"详见“{source.title}”工作表",
            ])
    add_rows(overview, overview_rows)
    for row in overview.iter_rows(min_row=3):
        for cell in row:
            cell.fill = PatternFill("solid", fgColor=INPUT_FILL)

    for ws in wb.worksheets:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.outlinePr.summaryBelow = True
    wb.save(OUT)


if __name__ == "__main__":
    main()
