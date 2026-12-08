"""governance 模块 Pydantic Schema：/internal/agent/* 内部接口的请求与出参（蛇形字段）。

内部 API 契约依据 specs/plan.md §5（8 个白名单接口）；服务间调用，
通用接口鉴权走 X-Service-Token；身份解析同时验证用户 JWT，决策接口另有混合认证。
摘要字段只存摘要，不落敏感原文。
"""
from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.modules.courses.schemas import HeatmapItem, UncoveredTopicItem
from app.modules.governance.plan_tools import PLAN_TOOL_NAMES
from app.modules.qa.schemas import ModerationContentData


class AgentPrincipalOut(BaseModel):
    """Agent 使用的最小身份上下文，不含个人资料或认证凭证。

    助教能力按课程授予（R-005）：只给出 approved 的课程 id 列表，
    不再提供账号级 assistant_cert_status。
    """

    user_id: int
    role: str
    status: str
    identity_type: str
    assistant_course_ids: list[int]


class AgentPrincipalResponse(BaseModel):
    """身份解析成功信封，固定现有 code/data/message 契约。"""

    code: Literal[200] = 200
    data: AgentPrincipalOut
    message: str


class ModerationTargetResponse(BaseModel):
    """只读正文接口成功信封。"""

    code: Literal[200] = 200
    data: ModerationContentData
    message: str = "success"


class GovernanceTargetStateOut(BaseModel):
    """管理员治理前读取的最小状态；不代表后续处置已获授权。"""

    target_type: Literal["question", "answer", "comment", "user"]
    target_id: int = Field(ge=1)
    current_state: Literal["ready", "missing", "deleted", "hidden", "active", "banned"]
    state_version: str | None = None


class GovernanceTargetStateResponse(BaseModel):
    code: Literal[200] = 200
    data: GovernanceTargetStateOut
    message: str = "success"


class GovernanceRequestCreate(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    request_id: UUID
    expected_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_type: Literal["question", "answer", "comment", "user"]
    target_id: int = Field(gt=0, strict=True)
    action: Literal["hide", "delete", "edit", "ban", "ban_temp", "warn"]
    reason: str = Field(min_length=1, max_length=500)
    duration_days: int | None = Field(None, ge=1, le=30, strict=True)

    @model_validator(mode="after")
    def check_action(self) -> Self:
        if (self.action in {"hide", "delete", "edit"}) == (self.target_type == "user"):
            raise ValueError("动作与目标类型不匹配")
        if self.action == "edit" and self.target_type == "comment":
            raise ValueError("评论不支持要求修改")
        if self.action != "ban_temp" and self.duration_days is not None:
            raise ValueError("只有限时封禁可以指定期限")
        if self.action == "ban_temp" and self.duration_days is None:
            self.duration_days = 7
        return self


class FrozenApprovalSnapshot(GovernanceRequestCreate):
    contract: Literal["approval-v1"]
    requester_id: int = Field(gt=0)


class GovernanceDryRunCreate(BaseModel):
    """治理动作只读预演：不建单、不写审计、不修改目标。"""

    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    expected_version: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_type: Literal["question", "answer", "comment", "user"]
    target_id: int = Field(gt=0, strict=True)
    action: Literal["hide", "delete", "edit", "ban", "ban_temp", "warn"]
    duration_days: int | None = Field(None, ge=1, le=30, strict=True)

    @model_validator(mode="after")
    def check_action(self) -> Self:
        if (self.action in {"hide", "delete", "edit"}) == (self.target_type == "user"):
            raise ValueError("动作与目标类型不匹配")
        if self.action == "edit" and self.target_type == "comment":
            raise ValueError("评论不支持要求修改")
        if self.action != "ban_temp" and self.duration_days is not None:
            raise ValueError("只有限时封禁可以指定期限")
        if self.action == "ban_temp" and self.duration_days is None:
            self.duration_days = 7
        return self


class GovernanceDryRunOut(BaseModel):
    target_type: str
    target_id: int
    action: str
    duration_days: int | None
    current_state: str
    state_version: str
    would_change: bool
    impact: dict[str, int]
    warnings: list[str]


class ApprovalWaitOut(BaseModel):
    request_id: str
    case_id: int
    user_id: int
    state: str
    expires_at: datetime | None
    result: dict | None
    trace_id: str
    model_config = {"from_attributes": True}


class GovernanceRequestOut(BaseModel):
    request_id: str
    case_id: int
    agent_run_id: str
    target_type: str
    target_id: int
    action: str
    duration_days: int | None = None
    status: str
    repeat: bool


# ---------- Agent 运行（US-18 / C-08） ----------


class RunCreateRequest(BaseModel):
    """创建运行记录请求（plan §5：taskType / traceId / inputSummary）。

    agent_run_id 可由 Agent 服务传入（T-11 生成）；缺省由后端兜底生成。
    trace_id 缺省回落到 X-Trace-Id 请求头。
    """

    task_type: str = Field(..., min_length=1, max_length=50, description="任务类型")
    agent_run_id: str | None = Field(
        None, max_length=64, description="Agent 生成的运行标识（可选）"
    )
    trace_id: str | None = Field(None, max_length=64, description="追踪 id（可选，缺省取请求头）")
    input_summary: str = Field(..., min_length=1, description="输入摘要（不落敏感原文）")
    actor_kind: Literal["main", "governance", "qa"] | None = Field(
        None, description="运行来源：主 Agent / 治理子 Agent / 问答子 Agent"
    )
    parent_run_id: str | None = Field(
        None, max_length=64, description="子 Agent 关联的主运行标识"
    )
    slot_kind: Literal["governance", "qa"] | None = Field(
        None, description="槽位类型（子 Agent 运行必填）"
    )
    slot_id: str | None = Field(
        None, min_length=1, max_length=32, description="槽位标识（如 gov-1 / qa-3）"
    )

    @model_validator(mode="after")
    def _check_slot_scope(self) -> Self:
        """主 Agent 不占槽位；子 Agent 必须与所报槽位一致，避免管理端串位。"""
        if self.actor_kind == "main":
            if self.slot_kind is not None or self.slot_id is not None:
                raise ValueError("主 Agent 运行不应携带槽位信息")
        elif self.actor_kind in ("governance", "qa"):
            if self.slot_kind != self.actor_kind:
                raise ValueError("actor_kind 与 slot_kind 不一致")
            if not self.slot_id:
                raise ValueError("子 Agent 运行必须携带 slot_id")
        return self


class RunUpdateRequest(BaseModel):
    """更新运行结果请求（plan §5：status / outputSummary? / errorSummary?）。"""

    status: str = Field(
        ..., min_length=1, max_length=20, description="running / succeeded / failed"
    )
    output_summary: str | None = Field(None, description="输出摘要")
    error_summary: str | None = Field(None, description="失败原因摘要")


class AgentRunOut(BaseModel):
    """运行记录出参。"""

    id: int
    user_id: int | None = None
    actor_kind: str | None = None
    parent_run_id: str | None = None
    slot_kind: str | None = None
    slot_id: str | None = None
    task_type: str
    trace_id: str
    agent_run_id: str
    input_summary: str
    output_summary: str | None = None
    error_summary: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- 工具调用日志（US-18 / C-08） ----------


class ToolCallCreateRequest(BaseModel):
    """记录工具调用摘要请求（plan §5：agentRunId / toolName / 摘要与状态）。"""

    agent_run_id: str = Field(..., min_length=1, max_length=64, description="关联运行标识")
    tool_name: str = Field(
        ..., min_length=1, max_length=100, description="工具名（须在 Agent 白名单注册）"
    )
    args_summary: str | None = Field(None, description="参数摘要（不落原始密钥）")
    result_summary: str | None = Field(None, description="结果摘要（不落隐私原文）")
    status: str = Field(..., min_length=1, max_length=20, description="单次调用状态")
    duration_ms: int | None = Field(None, ge=0, description="耗时毫秒")


class ToolCallOut(BaseModel):
    """工具调用日志出参。"""

    id: int
    agent_run_id: str
    tool_name: str
    args_summary: str | None = None
    result_summary: str | None = None
    status: str
    duration_ms: int | None = None
    trace_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AgentRunResponse(BaseModel):
    code: Literal[200] = 200
    data: AgentRunOut
    message: str


class ToolCallResponse(BaseModel):
    code: Literal[200] = 200
    data: ToolCallOut
    message: str


def _validate_plan_tool(value: str) -> str:
    if value not in PLAN_TOOL_NAMES:
        raise ValueError(f"tool_name 不在计划工具清单内：{value}")
    return value


PlanToolName = Annotated[
    str, Field(min_length=1, max_length=50), AfterValidator(_validate_plan_tool)
]


class AuditPlanStep(BaseModel):
    model_config = {"extra": "forbid"}
    step_id: str = Field(..., pattern=r"^s\d+$", max_length=20)
    tool_name: PlanToolName


class RunEventCreateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    event_type: Literal[
        "plan", "step_started", "step_succeeded", "step_failed",
        "control_pause", "control_resume", "control_cancel", "control_guidance",
    ]
    # 控制事件发生在计划之前时用 0；其余事件仍要求 1..2，由 domain 校验
    plan_revision: int = Field(..., ge=0, le=2)
    steps: list[AuditPlanStep] | None = Field(None, max_length=8)
    step_id: str | None = Field(None, pattern=r"^s\d+$", max_length=20)
    tool_name: PlanToolName | None = None
    duration_ms: int | None = Field(None, ge=0)


class RunEventOut(RunEventCreateRequest):
    model_config = {"from_attributes": True, "extra": "ignore"}
    id: int
    agent_run_id: str
    sequence_no: int
    trace_id: str
    created_at: datetime


class RunEventResponse(BaseModel):
    code: Literal[200] = 200
    data: RunEventOut
    message: str = "运行事件已记录"


# ---------- 聊天可恢复流（P0-3） ----------


class ChatStreamCreateRequest(BaseModel):
    """幂等创建聊天流：运行标识与 trace 由 Agent 提供，缺省不覆盖已有值。"""

    model_config = {"extra": "forbid"}

    agent_run_id: str | None = Field(None, max_length=64)
    trace_id: str | None = Field(None, max_length=64)


class ChatStreamEventCreateRequest(BaseModel):
    """按序追加一条聊天事件；data 为原始 SSE data JSON 字符串。"""

    model_config = {"extra": "forbid"}

    seq: int = Field(..., ge=1, le=100_000)
    event_type: Literal["meta", "delta", "notice", "done", "error"]
    data: str = Field(..., min_length=1, max_length=200_000)


class ChatStreamOut(BaseModel):
    """聊天流快照；created 仅在 PUT 新建时为 true。"""

    request_id: str
    status: str
    cancel_requested: bool
    agent_run_id: str | None = None
    trace_id: str | None = None
    expires_at: datetime
    created: bool = False

    model_config = {"from_attributes": True}


class ChatStreamEventItem(BaseModel):
    seq: int
    event_type: str
    data: str

    model_config = {"from_attributes": True}


class ChatStreamReadOut(ChatStreamOut):
    """续接读取：快照 + after 之后的事件（按 seq 升序）。"""

    events: list[ChatStreamEventItem] = Field(default_factory=list)


class ChatStreamEventAck(BaseModel):
    """追加结果；duplicate=true 表示同一序号与内容已存在，未重复写入。"""

    seq: int
    status: str
    duplicate: bool = False


# ---------- 沙箱执行审计（P0-4） ----------

# 与 Agent sandbox/contracts.ts 的 SandboxReasonCode 保持一致；新增必须先改契约。
SandboxReasonCode = Literal[
    "executable_denied",
    "executable_not_allowed",
    "argument_rejected",
    "workspace_escape",
    "network_denied",
    "approval_required",
    "output_limit_exceeded",
    "timeout",
    "cancelled",
    "exec_failed",
]


class SandboxEventCreateRequest(BaseModel):
    """单条沙箱审计事件：系统级，不接受用户身份字段。"""

    model_config = {"extra": "forbid"}

    event: Literal["sandbox_exec"] = "sandbox_exec"
    outcome: Literal["denied", "completed", "failed"]
    tool: str = Field(..., min_length=1, max_length=50)
    executable: str = Field(..., min_length=1, max_length=128)
    command_digest: str = Field(..., pattern=r"^[a-f0-9]{16}$")
    arg_count: int = Field(..., ge=0, le=1000)
    action_class: Literal["read", "write", "network"]
    network_mode: Literal["none", "loopback", "allowlist"]
    trace_id: str | None = Field(None, min_length=1, max_length=64)
    duration_ms: int = Field(..., ge=0, le=600_000)
    output_bytes: int = Field(..., ge=0, le=10_485_760)
    reason_code: SandboxReasonCode | None = None

    @model_validator(mode="after")
    def _check_reason_and_name(self) -> Self:
        # 可执行文件只留文件名：出现路径分隔符说明调用方把绝对路径带出来了
        if "/" in self.executable or "\\" in self.executable:
            raise ValueError("executable 只能记录文件名")
        if self.outcome == "completed":
            if self.reason_code is not None:
                raise ValueError("completed 不得携带原因码")
        elif self.reason_code is None:
            raise ValueError("denied/failed 必须携带原因码")
        return self


class SandboxEventOut(BaseModel):
    """沙箱审计回执：只回写主键，供 Agent 侧确认已落库。"""

    id: int

    model_config = {"from_attributes": True}


# ---------- 审批工单（US-13 / US-14 / C-06） ----------


class ApprovalCreateRequest(BaseModel):
    """创建审批工单请求（plan §5：actionType / riskLevel / payloadSnapshot / traceId）。

    只落 moderation_cases 工单（status=pending），绝不执行处置动作（C-06）；
    target_type / target_id / reason / agent_run_id 为落表必需的补充可选字段。
    """

    action_type: str = Field(
        ..., min_length=1, max_length=30, description="高风险动作类型（白名单校验）"
    )
    risk_level: str = Field(
        ..., min_length=1, max_length=20, description="风险等级 low/medium/high/critical"
    )
    payload_snapshot: str = Field(..., min_length=1, description="目标对象快照摘要")
    trace_id: str | None = Field(None, max_length=64, description="追踪 id（可选，缺省取请求头）")
    agent_run_id: str | None = Field(None, max_length=64, description="来源运行标识")
    target_type: str | None = Field(
        None, max_length=20, description="目标类型（缺省 agent_action）"
    )
    target_id: int = Field(0, description="目标 id（目标详情在快照内）")
    reason: str | None = Field(None, max_length=500, description="申请理由（缺省按动作类型生成）")


class ModerationCaseOut(BaseModel):
    """审批工单出参（只读视图，处置字段不开放给 Agent）。"""

    id: int
    target_type: str
    target_id: int
    risk_level: str
    source: str
    reason: str
    snapshot: str | None = None
    status: str
    manager_feedback: str | None = None  # 管理员反馈
    agent_decision: str | None = None    # Agent 最终决策
    decision_source: str | None = None   # agent_proposed / manager_directed
    decision_trace: str | None = None    # 追加式决策轨迹（建单首行 + 每次推进）
    resolution: str | None = None        # 对外暴露的处置动作
    resolved_by: int | None = None
    resolved_at: datetime | None = None
    trace_id: str | None = None
    agent_run_id: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ModerationCaseListItem(BaseModel):
    """工单队列条目：不含快照与决策正文，详情走 GET /moderation/cases/{id}。"""

    id: int
    target_type: str
    target_id: int
    risk_level: str
    source: str
    reason: str
    status: str
    decision_source: str | None = None
    resolution: str | None = None
    resolved_by: int | None = None
    resolved_at: datetime | None = None
    trace_id: str | None = None
    agent_run_id: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- 决策更新（T-16 扩展） ----------

class DecisionUpdateRequest(BaseModel):
    """Agent 决策更新请求（plan T-16 双环）。"""

    manager_feedback: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="管理员对 Agent 的判断解释",
    )
    decision: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="处置决策：skip / hide / delete / edit / ban / ban_temp / warn（US-14）",
    )
    decision_source: str | None = Field(
        None,
        max_length=20,
        description="决策来源：agent_proposed / manager_directed",
    )
    skip_reason: str | None = Field(
        None, max_length=500, description="决策跳过原因（仅审计日志，不落库）"
    )


# ---------- 周报与知识树（KN-R01/R02，K-02） ----------


class ReportSaveRequest(BaseModel):
    """周报保存请求（系统调度运行提交，服务级接口）。"""

    course_id: int = Field(..., description="课程 ID")
    week_start: date = Field(..., description="周起始日期")
    week_end: date = Field(..., description="周结束日期")
    content: str = Field(..., min_length=1, max_length=20000, description="周报正文")
    uncovered_topics: list[UncoveredTopicItem] = Field(
        ..., max_length=50, description="提问集中但知识树未覆盖的主题"
    )
    heatmap: list[HeatmapItem] = Field(
        ..., max_length=200, description="各知识点提问热力分布"
    )
    question_count: int = Field(..., ge=0, description="本周问题总数")
    agent_run_id: str = Field(..., min_length=1, max_length=64, description="溯源运行 ID")


# ---------- 审批中心与申诉（T-15-A，对外管理接口） ----------


class CaseResolveRequest(BaseModel):
    """管理员处置审核工单请求（双环决策白名单 hide/delete/edit/ban/ban_temp/warn/skip）。"""

    decision: str = Field(
        ..., description="处置动作：hide / delete / edit / ban / ban_temp / warn / skip"
    )
    manager_feedback: str = Field(
        ..., min_length=1, max_length=2000, description="管理员处置说明（留痕）"
    )
    # 仅 ban_temp 使用；缺省 7 天，1~30 天
    duration_days: int | None = Field(
        None, ge=1, le=30, description="限时封禁天数（仅 ban_temp）"
    )


class AppealCreateRequest(BaseModel):
    """学生提交申诉请求（与前端 AppealFormView 契约一致：仅理由字段）。"""

    reason: str = Field(..., min_length=1, max_length=500, description="申诉理由，30~500 字")


class AppealResolveRequest(BaseModel):
    """管理员复核申诉请求。"""

    resolution: str = Field(..., description="accepted（撤销处置）/ rejected（维持处置）")
    resolution_note: str = Field(
        ..., min_length=1, max_length=500, description="复核说明（通知当事人）"
    )


class AppealOut(BaseModel):
    """申诉出参。"""

    id: int
    case_id: int
    user_id: int
    reason: str
    status: str
    resolution_note: str | None = None
    resolved_by: int | None = None
    resolved_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- 观测与审计（T-16-A，US-18/C-08） ----------


class RunEventOut(BaseModel):
    """运行事件出参（观测详情用）。"""

    id: int
    agent_run_id: str
    sequence_no: int
    event_type: str
    plan_revision: int
    steps: list[dict] | None = None
    step_id: str | None = None
    tool_name: str | None = None
    duration_ms: int | None = None
    trace_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RunTraceDetail(BaseModel):
    """按运行聚合的完整调用链（US-18 完成判定：trace 可检索、失败可定位）。

    trace_id 贯穿运行/事件/工具调用/关联工单，四段同响应返回。
    """

    run: AgentRunOut
    events: list[RunEventOut]
    tool_calls: list[ToolCallOut]
    related_cases: list[ModerationCaseOut]


class PatrolMarkCreateRequest(BaseModel):
    """低风险内容打标（T-15-F）：同目标只保留最新一条，不改变内容状态。"""

    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    target_type: Literal["question", "answer", "comment"] = Field(
        ..., description="目标内容类型"
    )
    target_id: int = Field(..., ge=1, description="目标内容 ID")
    risk_level: Literal["low"] = Field("low", description="低风险标记")
    reason: str = Field("", max_length=200, description="简短理由（不复述正文）")
    agent_run_id: str = Field(..., min_length=1, max_length=64, description="巡检运行标识")


class PatrolMarkOut(BaseModel):
    """低风险打标出参。"""

    id: int
    target_type: str
    target_id: int
    risk_level: str
    reason: str
    agent_run_id: str
    trace_id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class McpCallCreateRequest(BaseModel):
    """MCP 调用审计写入（T-17 N-04）：只接受脱敏摘要，凭证与原文不得入库。"""

    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    client_name: str = Field(..., min_length=1, max_length=80, description="外部客户端名")
    tool_name: str = Field(..., min_length=1, max_length=120, description="工具名")
    status: Literal["succeeded", "failed", "denied", "unregistered", "rejected"] = Field(
        ..., description="调用结果分类"
    )
    args_summary: str = Field("", max_length=200, description="参数脱敏摘要")
    result_summary: str | None = Field(None, max_length=200, description="结果脱敏摘要")
    error_summary: str | None = Field(None, max_length=200, description="失败脱敏摘要")
    duration_ms: int = Field(0, ge=0, le=600_000, description="耗时毫秒")
    trace_id: str = Field("", max_length=64, description="调用 trace")


class McpCallOut(BaseModel):
    """MCP 调用审计出参（管理员只读）。"""

    id: int
    client_name: str
    tool_name: str
    status: str
    args_summary: str
    result_summary: str | None
    error_summary: str | None
    duration_ms: int
    trace_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PatrolCaseCreateRequest(BaseModel):
    """静默巡检建单请求（Agent 调度器提交评估结果，US-13 / T-15-B）。"""

    target_type: Literal["question", "answer", "comment"] = Field(
        ..., description="目标内容类型"
    )
    target_id: int = Field(..., ge=1, description="目标内容 ID")
    risk_level: Literal["low", "medium", "high"] = Field(
        ..., description="模型评估风险等级"
    )
    reason: str = Field(
        ..., min_length=1, max_length=500, description="风险原因（不含正文原文）"
    )
    snapshot: str = Field(
        ..., min_length=1, max_length=2000, description="目标内容快照（截断摘要）"
    )
    agent_run_id: str = Field(..., min_length=1, max_length=64, description="巡检运行标识")


# ---------- 夜间离线整理（N-1/N-2） ----------


class PatrolFeedbackItem(BaseModel):
    """反馈闭环输入：工单判定与最终处置摘要。

    不返回内容快照、管理员自由文本或隐私原文（C-07），只保留分析所需字段。
    """

    case_id: int
    target_type: str
    target_id: int
    risk_level: str
    source: str
    status: str
    resolution: str | None = None
    decision_source: str | None = None
    reason: str
    agent_run_id: str | None = None
    trace_id: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class PatrolNoteCreateItem(BaseModel):
    """单条巡检笔记：脱敏摘要 + 来源 + 版本 + 有效期。"""

    note_key: str = Field(..., min_length=1, max_length=160)
    note_type: Literal[
        "false_positive", "missed_case", "rule_degradation", "gap", "focus",
    ]
    source_case_id: int | None = Field(None, ge=1)
    target_type: str | None = Field(None, max_length=20)
    target_id: int | None = Field(None, ge=1)
    rule_version: str = Field(..., min_length=1, max_length=40)
    model_version: str = Field(..., min_length=1, max_length=60)
    summary: str = Field(..., min_length=1, max_length=500)
    confidence: int = Field(..., ge=0, le=100)
    evidence_count: int = Field(1, ge=1, le=10000)
    valid_until: datetime


class PatrolNoteCreateRequest(BaseModel):
    """一次整理最多提交 5 条笔记（N-1 预算上限，避免记忆膨胀）。"""

    notes: list[PatrolNoteCreateItem] = Field(..., min_length=1, max_length=5)


class PatrolNoteOut(PatrolNoteCreateItem):
    """巡检笔记出参（含入库状态与追踪字段）。"""

    model_config = {"from_attributes": True}
    id: int
    status: str
    trace_id: str
    agent_run_id: str | None = None
    created_at: datetime


class SlotLeaseClaimRequest(BaseModel):
    """跨实例槽位申请（审查 P0-2：capacity 只作兼容字段，服务端不再采信）。

    全局容量以服务端配置 `agent_lease_capacity_<kind>` 为唯一事实源；
    请求里的 capacity 保留只为兼容旧版 Agent，不参与任何容量计算。
    """

    kind: Literal["qa", "governance", "maintenance"]
    capacity: int = Field(..., ge=1, le=64, description="已废弃：容量只认服务端配置")
    job_id: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9:_-]+$")
    instance_id: str = Field(
        ..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9:_.-]+$",
    )
    ttl_seconds: int = Field(120, ge=10, le=3600)


class SlotLeaseOut(BaseModel):
    """租约出参：fencing_token 仅返回给持有者，用于续租与释放。"""

    kind: str
    slot_no: int
    job_id: str
    fencing_token: str
    lease_expires_at: datetime


class SlotLeaseTokenRequest(BaseModel):
    fencing_token: str = Field(..., min_length=1, max_length=64)


class SlotLeaseRenewRequest(SlotLeaseTokenRequest):
    ttl_seconds: int = Field(120, ge=10, le=3600)


class SlotWaitRequest(SlotLeaseClaimRequest):
    """排队申请（P0-5）：wait_seconds 为本次排队最长等待，超时票据作废。"""

    wait_seconds: int = Field(120, ge=10, le=3600)


class SlotWaitOut(BaseModel):
    """排队出参：waiting 带位置，granted 带租约，expired 表示等待已失效。"""

    ticket_id: int
    job_id: str
    status: Literal["waiting", "granted", "expired"]
    position: int | None = None
    lease: SlotLeaseOut | None = None


# ---------- 系统运行开关（SA-07C / ADR-010） ----------


class SystemSettingOut(BaseModel):
    """设置表条目（仓储层出参；value 为字符串化值）。"""

    key: str
    value: str
    updated_at: datetime

    model_config = {"from_attributes": True}


class PlanParallelSettingUpdate(BaseModel):
    """管理员切换计划内并行；缺省与关闭时保持串行。"""

    model_config = {"extra": "forbid"}

    plan_parallel_enabled: bool


class PlanParallelSettingOut(BaseModel):
    """计划内并行开关出参；updated_at 为空表示从未写入、按默认关闭处理。"""

    plan_parallel_enabled: bool
    updated_at: datetime | None = None
