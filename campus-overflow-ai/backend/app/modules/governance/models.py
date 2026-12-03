# 治理模型：审核工单（ModerationCase）、申诉（Appeal）与 Agent 观测/记忆三表（T-12）
# agent_runs / tool_call_logs / agent_memory 服务于 /internal/agent/* 白名单接口：
# 观测字段只存摘要（禁止原始密钥/密码/隐私原文，宪法 C-07/C-08）。
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.modules.governance.domain import SLOT_RETRY_BUDGET


class ModerationCase(Base):
    """审核工单：由 Agent 或管理员创建，记录目标内容快照与处置状态。

    约束（宪法 C-06）：Agent 无法直接隐藏/删除/封号，只能创建工单，
    全部处置动作由管理员在本表留痕。

    双环工作流（T-16 扩展）：
    - manager_feedback: 管理员对 Agent 的判断解释
    - agent_decision: Agent 基于管理员反馈的最终决策摘要
    - decision_source: agent_proposed / manager_directed
    """

    __tablename__ = "moderation_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 目标内容：question / answer / comment / user
    target_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # 风险分级：low（仅打标）/ mid / high（建工单）
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="low")
    # 创建来源：agent / admin
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="admin", index=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    # 目标内容快照（JSON 文本），保证处置时内容可追溯（E-10）
    snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 状态：新增 agent_proposed / manager_directed / executed / rejected
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)

    # 对外暴露的处置动作：ignore / edit / hide / delete / warn / ban_temp / ban_perm
    resolution: Mapped[str | None] = mapped_column(String(20), nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # 双环工作流字段
    manager_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)  # 管理员反馈
    agent_decision: Mapped[str | None] = mapped_column(Text, nullable=True)    # Agent 最终决策
    decision_source: Mapped[str | None] = mapped_column(
        String(20), nullable=True
)  # agent_proposed / manager_directed

    # 追加式决策轨迹（2026-10-12 修复）：每行 [UTC 时间戳] actor 迁移 decision | 摘要；
    # 建单首行，每次决策追加，旧值字段覆盖语义下仍可完整追溯
    decision_trace: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 追踪字段（二期 Agent 接入后启用）
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ApprovalWait(Base):
    """审批续接检查点；不存私聊与可执行脚本，工单是处置真值源。"""

    __tablename__ = "approval_waits"
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[int] = mapped_column(Integer, ForeignKey("moderation_cases.id"), unique=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(20), default="waiting", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Appeal(Base):
    """申诉：被封禁/被处置用户对工单结果发起复核（US-16）。"""

    __tablename__ = "appeals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("moderation_cases.id"), nullable=False, index=True
    )
    # 申诉人（即被处置用户）
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False, index=True
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    # 状态：pending / accepted（撤销处置）/ rejected（维持处置）
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AgentRun(Base):
    """Agent 运行记录（US-18/C-08）：一次 Agent Loop 执行的可追踪单元。

    agent_run_id 为跨服务引用键（Agent 服务生成，缺省由后端兜底生成），
    与 tool_call_logs / moderation_cases.agent_run_id 关联；按 trace_id 可检索调用链。
    """

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 归属快照：历史服务运行无用户；不设外键，保留用户删除后的审计标识。
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # 运行来源（SA-03）：main / governance / qa；旧记录保持 null
    actor_kind: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    # 子 Agent 关联的主运行；不设外键，运行标识只作审计关联
    parent_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # 槽位归属：governance / qa 与槽位标识，供管理端运行池视图关联
    slot_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    slot_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 任务类型：suggest_tags / similar_questions / moderation_scan / doc_draft（plan §4）
    task_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # 跨服务追踪 id（x-trace-id 透传）
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Agent 运行唯一标识（字符串，全链路互相关联的键）
    agent_run_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    # 运行输入/输出/失败摘要（只存摘要，不落原始密钥与隐私原文，C-07/C-08）
    input_summary: Mapped[str] = mapped_column(Text, nullable=False)
    output_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 状态机：running → succeeded / failed（governance/domain 校验迁移）
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="running", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AgentRunEvent(Base):
    """追加式运行事件，仅保存计划元数据与步骤状态。"""

    __tablename__ = "agent_run_events"
    __table_args__ = (
        UniqueConstraint("agent_run_id", "sequence_no", name="uq_run_event_sequence"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("agent_runs.agent_run_id"), nullable=False, index=True,
    )
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    plan_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    steps: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)
    step_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False,
    )


class ToolCallLog(Base):
    """Agent 工具调用摘要日志（US-18/C-08）：只存工具名与参数/结果摘要。

    红线（plan §6）：禁止保存 API Key、Cookie、密码、完整隐私原文——字段即摘要。
    """

    __tablename__ = "tool_call_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 关联 AgentRun.agent_run_id（字符串引用键，唯一索引可作 FK 目标）
    agent_run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("agent_runs.agent_run_id"), nullable=False, index=True
    )
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    args_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 单次调用状态：success / failed 等（由 Agent 上报）
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class CourseTagSource(Base):
    """教师/教材显式维护的课程词表，不自动信任旧 custom 标签。"""

    __tablename__ = "course_tag_sources"
    __table_args__ = (UniqueConstraint("course_id", "tag_id", name="uq_course_tag_source"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.id"), index=True)
    tag_id: Mapped[int] = mapped_column(Integer, ForeignKey("tags.id"))
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source_ref: Mapped[str | None] = mapped_column(String(500), nullable=True)
    maintained_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))


class AnonymousLearningEvent(Base):
    """最小学习事件，无用户、会话、原文或个人记忆字段。"""

    __tablename__ = "anonymous_learning_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.id"), index=True)
    tag_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False)
    knowledge_node_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False)
    question_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class ClassChangeRequest(Base):
    """教师确认的班级名单变更，不与管理员治理混用。"""

    __tablename__ = "class_change_requests"
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    teacher_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), index=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.id"), index=True)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class PatrolWorkflowScan(Base):
    """业务发现进度及待确认页；不保存Workflow轮次或运行状态。"""

    __tablename__ = "patrol_workflow_scans"
    scan_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[dict] = mapped_column(JSON, nullable=False)


class PatrolScanJob(Base):
    """管理员发起的全量扫描任务：只记录进度与计数，不承载内容与处置。"""

    __tablename__ = "patrol_scan_jobs"
    __table_args__ = (
        # 活动任务占用唯一槽位；终态置 NULL，利用唯一索引允许多个 NULL 实现原子互斥。
        Index(
            "uq_patrol_scan_jobs_active_slot",
            "active_slot",
            unique=True,
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # queued / running / succeeded / failed / cancelled
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="queued", index=True
    )
    # 活动任务固定为 patrol_scan，终态为 NULL；数据库唯一索引保证同刻仅一个活动任务。
    active_slot: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 扫描范围：question / answer / comment 的子集
    target_types: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    cursor_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    cursor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    escalated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    error_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # 跨 Agent 实例的 worker 认领与租约；终态或取消后清空。
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    worker_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)



class PatrolWorkflowTask(Base):
    """系统巡检根任务；固定范围与审计，不代表获批执行授权。"""

    __tablename__ = "patrol_workflow_tasks"
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    workflow_run_id: Mapped[str | None] = mapped_column(String(100), nullable=True, unique=True)
    stop_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    task_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    source_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False)
    initial_version: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("agent_runs.agent_run_id"), nullable=False, unique=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GovernanceApprovalRequest(Base):
    """v2批准记录；与旧工单状态分离，不保存用户JWT。"""
    __tablename__ = "governance_approval_requests"
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[int] = mapped_column(Integer, ForeignKey("moderation_cases.id"), unique=True)
    contract_version: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    requester_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    source_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    source_key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    frozen_call: Mapped[dict] = mapped_column(JSON, nullable=False)
    args_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    approved_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_run_id: Mapped[str] = mapped_column(String(64), ForeignKey("agent_runs.agent_run_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GovernanceExecutionJob(Base):
    """后续执行器领取的任务；本批仅在人工批准后入队，不执行。"""
    __tablename__ = "governance_execution_jobs"
    execution_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("governance_approval_requests.request_id"), unique=True,
    )
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="queued", index=True)
    lease_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    continuation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AgentExperience(Base):
    """回答经验建议；只有负责教师发布后才可进入课程上下文。"""

    __tablename__ = "agent_experiences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.id"), index=True)
    proposed_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(String(1000), nullable=False)
    steps: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False,
    )


class PatrolNote(Base):
    """夜间离线整理产出的巡检笔记（N-1/N-2，系统级治理审计）。

    只存脱敏摘要与来源引用，不存内容原文、凭证或用户隐私（C-07）；
    与个人记忆表分开，不作为个人记忆读取或数据授权依据。
    note_key 为幂等键：同一键重复提交返回既有记录，不重复写入。
    """

    __tablename__ = "patrol_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_key: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    # 类型：false_positive / missed_case / rule_degradation
    note_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    source_case_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("moderation_cases.id"), nullable=True, index=True
    )
    target_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    model_version: Mapped[str] = mapped_column(String(60), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    # 置信度使用 0~100 整数，避免浮点比较歧义
    confidence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # 支撑该结论的独立证据数；≥2 才允许提升为可注入规则（N-3）
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    valid_until: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    # 状态：active / expired / retracted；过期后只作参考，不单独作为建单依据
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", index=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AgentChatStream(Base):
    """聊天可恢复流（P0-3）：按用户 + 请求 id 幂等登记，30 分钟过期。

    只保存运行状态与事件游标，不保存凭证；内容事件由子表按序追加。
    cancel_requested 供跨实例运行轮询，运行本身仍由 Agent 实例持有。
    """

    __tablename__ = "agent_chat_streams"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id", name="uq_chat_stream_user_request"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    request_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    agent_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # running / succeeded / failed / cancelled
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="running", index=True
    )
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AgentChatStreamEvent(Base):
    """聊天事件追加表：payload 存原始 SSE data JSON，按 (stream_id, seq) 唯一。"""

    __tablename__ = "agent_chat_stream_events"
    __table_args__ = (
        UniqueConstraint("stream_id", "seq", name="uq_chat_stream_event_seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stream_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent_chat_streams.id"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    # meta / delta / notice / done / error
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AgentSandboxEvent(Base):
    """沙箱执行审计（P0-4）：系统级事件，不归属具体用户。

    只保存命令摘要、参数个数、耗时与输出字节，不落参数正文、URL、
    stderr 或凭据（C-07/C-08）；denied/failed 必须带固定原因码。
    """

    __tablename__ = "agent_sandbox_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event: Mapped[str] = mapped_column(String(30), nullable=False, default="sandbox_exec")
    # denied / completed / failed
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    tool: Mapped[str] = mapped_column(String(50), nullable=False)
    # 只记录可执行文件名，不记录绝对路径
    executable: Mapped[str] = mapped_column(String(128), nullable=False)
    # 16 位 sha256 前缀，不可逆还原参数
    command_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    arg_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    action_class: Mapped[str] = mapped_column(String(16), nullable=False)
    network_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reason_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # 审计保留策略由运维控制；本批不做自动删除，避免静默丢失证据
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False, index=True
    )


class AgentSlotLease(Base):
    """跨实例槽位租约（P0-1）：同类任务全局容量由调用方 capacity 控制。

    槽位按 kind 各自编号；释放即删除，过期行在下次 claim 时被原子复用。
    fencing_token 由后端生成，续租与释放必须匹配，防止旧 worker 在租约
    失效或被他实例抢占后继续写入。
    """

    __tablename__ = "agent_slot_leases"

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    slot_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_instance: Mapped[str] = mapped_column(String(64), nullable=False)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False)
    fencing_token: Mapped[str] = mapped_column(String(64), nullable=False)
    lease_expires_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, index=True
    )
    # 同一 job 的重试预算：顶替/重试各 -1，归零后不可再占用该槽位
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=SLOT_RETRY_BUDGET,
        server_default=str(SLOT_RETRY_BUDGET),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AgentSlotWaiter(Base):
    """全局问答排队票据（P0-5）：超限任务按入队顺序等待，而不是立即繁忙。

    票据只保存排队与授予状态，真正并发仍由 agent_slot_leases 控制。
    授予后由 Agent 轮询取走租约并删除票据，同一票据不可重复使用；
    等待到期由 expires_at 判定，过期的队首直接作废，不阻塞后续排队。
    """

    __tablename__ = "agent_slot_waiters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    # waiting / granted
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="waiting")
    slot_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fencing_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enqueued_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    granted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SystemSetting(Base):
    """系统运行开关（SA-07C / ADR-010）：当前只有计划内并行开关。

    值为字符串化布尔（"true"/"false"），缺省行不存在表示关闭；
    仅管理员可写，Agent 通过 /internal/agent/runtime-config 只读获取。
    """

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ModerationMark(Base):
    """低风险内容打标（T-15-F / US-13）：巡检评估为低风险时按内容留痕。

    同目标只保留最新一条（唯一约束），不改变内容可见性与编辑时间；
    Agent 经 /internal/agent/patrol/marks 写入，管理员列表只读。
    """

    __tablename__ = "moderation_marks"
    __table_args__ = (
        UniqueConstraint("target_type", "target_id", name="uq_moderation_mark_target"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[str] = mapped_column(
        String(8), nullable=False, default="low", server_default="low"
    )
    reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    agent_run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class McpCallLog(Base):
    """MCP 外部调用审计（T-17 N-04 / US-18）：只存脱敏摘要，不存参数与结果原文。

    服务 token 写入，管理员只读检索；客户端凭证不落库。
    """

    __tablename__ = "mcp_call_logs"
    __table_args__ = (
        Index("ix_mcp_call_logs_created_at", "created_at"),
        Index("ix_mcp_call_logs_trace_id", "trace_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_name: Mapped[str] = mapped_column(String(80), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    args_summary: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    result_summary: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(String(200), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class AgentRunControl(Base):
    """运行控制状态（T-21A / RC-R01）：每个运行一行，revision 单调递增用于跨实例 fencing。

    不设外键：运行归档删除后控制行保留短期审计价值，由清理任务单独收敛。
    """

    __tablename__ = "agent_run_controls"

    agent_run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # running / paused / cancelling / cancelled
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pause_deadline: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AgentRunCommand(Base):
    """运行控制命令（T-21A / RC-R01～R03）：追加式，消费后清空引导正文只留摘要。"""

    __tablename__ = "agent_run_commands"
    __table_args__ = (
        Index("ix_agent_run_commands_run_status", "agent_run_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    # pause / resume / cancel / guidance
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    guidance_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    guidance_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # pending / applied / expired
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    # 空表示系统自动命令（暂停超时），非空为管理员 id
    requested_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class WorkflowSkill(Base):
    """工作流 skill 定义（T-22A / SK-R01～R04）：团队共享知识，不构成授权依据。

    发布通过 current_version 指向已发布版本；归档只改 status，不删除版本行，
    保证历史运行对旧版本的引用仍可读（SK-R04）。
    """

    __tablename__ = "workflow_skills"
    __table_args__ = (
        Index("ix_workflow_skills_task_status", "task_type", "status"),
        Index("ix_workflow_skills_course_id", "course_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # 任务类型：与 Agent 任务分类一致（如 moderation_scan / patrol_scan / chat）
    task_type: Mapped[str] = mapped_column(String(40), nullable=False)
    # 课程限定；为空表示全局 skill
    course_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("courses.id"), nullable=True
    )
    # draft / active / disabled / archived
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="draft", index=True
    )
    # 当前注入版本；草稿阶段为空，发布后指向 workflow_skill_versions.version
    current_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    updated_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class WorkflowSkillVersion(Base):
    """skill 版本内容（T-22A / SK-R02）：(skill_id, version) 唯一，运行读取固定版本。

    content 只存适用条件、步骤、提示要点、检查清单与阈值；AI 提案为 draft，
    管理员发布后置 published，历史 published 版本保留以支持回滚。
    """

    __tablename__ = "workflow_skill_versions"
    __table_args__ = (
        Index(
            "uq_workflow_skill_versions_source_run_id",
            "source_run_id",
            unique=True,
        ),
    )

    skill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflow_skills.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    # conditions / steps / tips / checks / max_tokens
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    # 提案来源运行；管理员手工新增为空
    source_run_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    # draft / published
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    published_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
