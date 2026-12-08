# governance 领域规则：Agent 运行状态机、记忆类型、审批动作白名单与敏感信息过滤
# 铁律：零框架依赖——本文件不得 import fastapi / sqlalchemy / pydantic，可直接单测。
# 依据：T-12 / US-17 / US-18 / C-06 / C-07 / X-06、specs/plan.md §4/§5/§6。
import json
import re

from app.core.domain_error import DomainError


class GovernanceExecutorDisabledError(DomainError):
    """新治理执行通道尚未启用"""
    http_status = 503


class SlotCapacityDisabledError(DomainError):
    """跨实例槽位容量未在服务端配置（审查 P0-2：容量只认服务端配置）"""

    http_status = 409
    reason_code = "slot_capacity_disabled"


class LeaseInvalidError(DomainError):
    """请求携带的槽位租约已失效、已过期或已被其他实例接管（审查 P0-2）"""

    http_status = 409
    reason_code = "lease_invalid"


def parse_external_admin_mappings(raw: str) -> list[dict] | None:
    """凭证映射必须完整有效且无重复；只解析配置，不校验任何用户权限。"""
    try:
        mappings = json.loads(raw)
        if not isinstance(mappings, list):
            return None
        hashes = set()
        for item in mappings:
            if (not isinstance(item, dict)
                    or set(item) not in ({"key_hash", "user_id", "enabled"},
                                         {"key_hash", "user_id", "enabled", "client_id"})
                    or not isinstance(item.get("key_hash"), str)
                    or len(item["key_hash"]) != 64
                    or any(ch not in "0123456789abcdef" for ch in item["key_hash"])
                    or type(item.get("user_id")) is not int or item["user_id"] <= 0
                    or type(item.get("enabled")) is not bool or item["key_hash"] in hashes):
                return None
            hashes.add(item["key_hash"])
            if "client_id" in item:
                from uuid import UUID
                if str(UUID(item["client_id"])) != item["client_id"]:
                    return None
        return mappings
    except (ValueError, TypeError, AttributeError):
        return None

# ---------- Agent 运行（agent_runs / US-18） ----------

RUN_STATUS_RUNNING = "running"
RUN_STATUS_SUCCEEDED = "succeeded"
RUN_STATUS_FAILED = "failed"

# 状态机：running → succeeded / failed；终态不可再迁移（失败重跑 = 新建 run）
ALLOWED_RUN_TRANSITIONS: dict[str, set[str]] = {
    RUN_STATUS_RUNNING: {RUN_STATUS_SUCCEEDED, RUN_STATUS_FAILED},
    RUN_STATUS_SUCCEEDED: set(),
    RUN_STATUS_FAILED: set(),
}


# ---------- 工单处置状态机（T-16 扩展） ----------

# 新增状态
CASE_STATUS_PENDING = "pending"         # 待管理员处理
CASE_STATUS_AGENT_PROPOSED = "agent_proposed"  # Agent 已基于反馈提出决策
CASE_STATUS_MANAGER_DIRECTED = "manager_directed"  # 管理员直接执行
CASE_STATUS_EXECUTED = "executed"      # 已执行处置
CASE_STATUS_REJECTED = "rejected"      # 决策被拒绝（Agent 不执行）

# 完整状态机
# 注：pending → rejected 为 skip 专属单边（安全自终止一次结案，2026-10-12 修复）；
# hide/delete/ban 在 pending 下只能先进中间态，不得直达终态。
ALLOWED_CASE_TRANSITIONS = {
    CASE_STATUS_PENDING: {
        CASE_STATUS_AGENT_PROPOSED, CASE_STATUS_MANAGER_DIRECTED, CASE_STATUS_REJECTED,
    },
    CASE_STATUS_AGENT_PROPOSED: {CASE_STATUS_EXECUTED, CASE_STATUS_REJECTED},
    CASE_STATUS_MANAGER_DIRECTED: {CASE_STATUS_EXECUTED, CASE_STATUS_REJECTED},
    CASE_STATUS_EXECUTED: set(),  # 终态
    CASE_STATUS_REJECTED: set(),  # 终态
}

# 决策值白名单（2026-10-12 校正到 US-14 词汇；2026-10-24 T-15-D 开放 warn/ban_temp；
# 2026-11-24 T-15-E 开放 edit）：
# skip 为放弃/安全自终止（不执行处置）；hide/delete 作用于内容；ban/ban_temp 作用于人；
# warn 为警告（仅通知与审计，不改内容与账号状态）；
# edit 为要求修改（仅问题/回答，置 needs_revision 并通知作者，作者编辑后清除）。
# resolve（与 qa"采纳解决"语义冲突的假处置值）保持移除。
CASE_DECISION_HIDE = "hide"
CASE_DECISION_DELETE = "delete"
CASE_DECISION_BAN = "ban"
CASE_DECISION_BAN_TEMP = "ban_temp"
CASE_DECISION_WARN = "warn"
CASE_DECISION_EDIT = "edit"
CASE_DECISION_SKIP = "skip"
CASE_EXECUTION_DECISIONS = {
    CASE_DECISION_HIDE, CASE_DECISION_DELETE, CASE_DECISION_BAN,
    CASE_DECISION_BAN_TEMP, CASE_DECISION_WARN, CASE_DECISION_EDIT,
}
CASE_ALLOWED_DECISIONS = CASE_EXECUTION_DECISIONS | {CASE_DECISION_SKIP}

# 限时封禁默认天数（US-14"临时封禁"的保守缺省；期限参数随工单处置请求可调）
BAN_TEMP_DEFAULT_DAYS = 7
BAN_TEMP_MAX_DAYS = 30

# 槽位租约重试预算（P0-6）：同一 job 的顶替/重试各消耗 1，归零后不可再用
SLOT_RETRY_BUDGET = 5

# 工单目标类型：内容三类 + 用户
CASE_TARGET_QUESTION = "question"
CASE_TARGET_ANSWER = "answer"
CASE_TARGET_COMMENT = "comment"
CASE_TARGET_USER = "user"
CASE_CONTENT_TARGETS = {CASE_TARGET_QUESTION, CASE_TARGET_ANSWER, CASE_TARGET_COMMENT}
CASE_ALLOWED_TARGETS = CASE_CONTENT_TARGETS | {CASE_TARGET_USER}

# ---------- 审批工单（moderation_cases / US-13/US-14，C-06） ----------

# Agent 可申请的高风险动作白名单（plan §4 ApprovalRequest.actionType）
APPROVAL_ACTION_TYPES = {
    "hide_content", "delete_content", "ban_user", "write_file", "call_mcp_tool",
}
# 风险等级白名单（plan §4）
APPROVAL_RISK_LEVELS = {"low", "medium", "high", "critical"}
CASE_SOURCE_AGENT = "agent"
CASE_STATUS_PENDING = "pending"

# ---------- 敏感信息过滤（X-06 / C-07：记忆内容不落密钥类原文） ----------

# 关键词黑名单（小写匹配；保守拦截，宁可误拒不放过）
SENSITIVE_KEYWORDS: tuple[str, ...] = (
    "password", "passwd", "pwd", "token", "secret", "api_key", "apikey",
    "access_key", "cookie", "authorization", "credential", "private_key",
    "密码", "口令", "密钥", "凭证",
)

# ---------- 领域异常（http_status 由 core/errors.py 统一映射） ----------


class RunNotFoundError(DomainError):
    """Agent 运行记录不存在。"""

    http_status = 404


class RunStateError(DomainError):
    """Agent 运行状态不允许该迁移（终态不可变更）。"""

    http_status = 400


class RunConflictError(DomainError):
    """Agent 运行标识已存在，不能覆盖原有记录。"""

    http_status = 409


class ChatStreamNotFoundError(DomainError):
    """聊天流不存在、不属于当前用户或已过期。"""

    http_status = 404


class ChatStreamStateError(DomainError):
    """聊天流已结束或事件序号不连续，不能继续追加。"""

    http_status = 409


class ChatStreamEventConflictError(ChatStreamStateError):
    """同一序号已存在不同内容的事件。"""

    http_status = 409


class RunControlStateError(DomainError):
    """运行状态或任务类型不允许该控制动作（RC-R01/R05）。"""

    http_status = 400


class RunControlConflictError(DomainError):
    """控制命令 revision 冲突：并发命令只能有一个生效（RC-R02）。"""

    http_status = 409

    def __init__(self, current_revision: int) -> None:
        self.current_revision = current_revision
        super().__init__(f"控制命令版本冲突，当前版本为 {current_revision}")


class RunControlTransitionError(DomainError):
    """当前控制状态不允许该动作：取消是终态，暂停/继续不可重复（T-21 修复）。"""

    http_status = 409

    def __init__(self, current_state: str, action: str) -> None:
        self.current_state = current_state
        self.action = action
        if current_state == "cancelled":
            message = "运行已取消，不能再次暂停、继续或追加引导"
        elif current_state == "paused" and action == "pause":
            message = "运行已处于暂停状态，不能重复暂停"
        elif current_state == "running" and action == "resume":
            message = "运行未暂停，无需继续"
        else:
            message = f"当前运行状态 {current_state} 不允许执行 {action}"
        super().__init__(message)


class RunControlDisabledError(DomainError):
    """运行控制功能未启用（默认关闭，T-21F）。"""

    http_status = 409


class SkillNotFoundError(DomainError):
    """工作流 skill 或其版本不存在（SK-R04）。"""

    http_status = 404


class SkillStateError(DomainError):
    """skill 当前状态不允许该操作（归档后编辑、未发布启用、非法发布版本）。"""

    http_status = 400


class ReportSensitiveError(DomainError):
    """周报内容包含敏感信息（密钥/口令类原文），写入被拒绝（KN-R02 / C-07 精神）。"""

    http_status = 400


class InvalidApprovalRequestError(DomainError):
    """审批请求不合法（动作类型或风险等级不在白名单内）。"""

    http_status = 400


class SearchKeywordError(DomainError):
    """搜索关键词不能为空。"""

    http_status = 400


class CaseTransitionError(DomainError):
    """工单状态迁移不合法。"""

    http_status = 400


class CaseDecisionError(DomainError):
    """决策值或决策来源不在白名单内。"""

    http_status = 400


class CaseActionForbiddenError(DomainError):
    """调用方无权推进该状态（C-06：处置执行必须经管理员人工确认）。"""

    http_status = 403


class CaseTargetNotReadyError(DomainError):
    """处置探针未通过：目标不存在 / 已软删 / 已隐藏 / 已封禁，禁止写 executed。"""

    http_status = 409


class PatrolTargetUnavailableError(CaseTargetNotReadyError):
    """巡检内容明确不存在、已隐藏或已软删除。"""

    reason_code = "patrol_target_unavailable"


class PatrolScanNotFoundError(DomainError):
    """全量扫描任务不存在。"""

    http_status = 404


class PatrolScanConflictError(DomainError):
    """已有排队中或运行中的全量扫描任务。"""

    http_status = 409


class PatrolScanStateError(DomainError):
    """全量扫描任务状态不允许当前操作。"""

    http_status = 409


class PatrolScanLeaseLostError(PatrolScanStateError):
    """任务租约已过期或被其他 worker 接管，旧 worker 不得继续读写。"""

    http_status = 409


class DecisionNotFoundError(DomainError):
    """Agent 决策未找到。"""

    http_status = 404


# ---------- 申诉（US-16，T-15-A） ----------

APPEAL_REASON_MIN_LEN = 30
APPEAL_REASON_MAX_LEN = 500
APPEAL_STATUSES = ("pending", "accepted", "rejected")
APPEAL_RESOLUTIONS = ("accepted", "rejected")


class AppealInvalidError(DomainError):
    """申诉理由长度不合法（前端约定 ≥30 字）或复核结论非法。"""

    http_status = 400


class NoAppealableCaseError(DomainError):
    """当前用户没有已执行（executed）且与其相关的处置工单，无可申诉对象。"""

    http_status = 400


class AppealDuplicateError(DomainError):
    """同一工单已有待处理申诉。"""

    http_status = 400


class AppealNotFoundError(DomainError):
    """申诉不存在。"""

    http_status = 404


class AppealAlreadyResolvedError(DomainError):
    """申诉已复核，不可重复处理。"""

    http_status = 400


def ensure_appeal_reason(reason: str) -> None:
    """不变量：申诉理由 30~500 字（与前端 AppealFormView 校验一致）。"""
    if not (APPEAL_REASON_MIN_LEN <= len(reason.strip()) <= APPEAL_REASON_MAX_LEN):
        raise AppealInvalidError()


def ensure_appeal_resolution(resolution: str) -> None:
    """不变量：复核结论只能是 accepted（撤销处置）/ rejected（维持处置）。"""
    if resolution not in APPEAL_RESOLUTIONS:
        raise AppealInvalidError()


# ---------- 不变量与规则 ----------


AUDIT_SUMMARY_LIMIT = 200
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S,
)
_BEARER = re.compile(r"\bBearer\s+[^\s\"',;]+", re.I)
_AUDIT_SECRET = re.compile(
    r'''(["']?(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|'''
    r'''authorization|cookie|session[_-]?id|密码|口令|密钥|凭证)["']?\s*[=:：]\s*)'''
    r'''(?:"[^"]*"|'[^']*'|[^\s,;&]+)''', re.I,
)


def redact_workflow_text(value: str) -> str:
    masked = _PRIVATE_KEY.sub("[REDACTED_PRIVATE_KEY]", value)
    masked = _BEARER.sub("Bearer [REDACTED]", masked)
    masked = _AUDIT_SECRET.sub(r"\1[REDACTED]", masked)
    masked = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "[REDACTED_PHONE]", masked)
    masked = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]", masked)
    return masked


def audit_summary(value: str | None) -> str | None:
    """先移除完整敏感块再压平/截断，不能把半截私钥保存为摘要。"""
    if value is None:
        return None
    masked = _PRIVATE_KEY.sub("[REDACTED_PRIVATE_KEY]", value)
    masked = _BEARER.sub("Bearer [REDACTED]", masked)
    masked = _AUDIT_SECRET.sub(r"\1[REDACTED]", masked)
    return " ".join(masked.split())[:AUDIT_SUMMARY_LIMIT]


def ensure_run_owner(owner_id: int | None, caller_id: int | None) -> None:
    """用户运行与旧服务运行相互隔离，未授权调用不暴露记录存在性。"""
    if owner_id != caller_id:
        raise RunNotFoundError()


def pending_audit_steps(events: list[dict]) -> set[tuple[int, str]]:
    pending = set()
    for event in events:
        key = (event["plan_revision"], event["step_id"])
        if event["event_type"] == "step_started":
            pending.add(key)
        elif event["event_type"] in ("step_succeeded", "step_failed"):
            pending.discard(key)
    return pending


def ensure_run_event(history: list[dict], event: dict) -> None:
    """审计事件按计划/开始/完成追加，不能通过新计划重置调用预算。"""
    plans = [item for item in history if item["event_type"] == "plan"]
    revision = event["plan_revision"]
    if event["event_type"] in (
        "control_pause", "control_resume", "control_cancel", "control_guidance",
    ):
        # 控制事件不携带步骤信息，只标记发生时的计划版本（计划前为 0）
        expected = plans[-1]["plan_revision"] if plans else 0
        if (revision != expected or event["steps"] is not None
                or event["step_id"] is not None or event["tool_name"] is not None
                or event["duration_ms"] is not None):
            raise RunStateError("控制事件字段不合法")
        return
    pending = pending_audit_steps(history)
    if event["event_type"] == "plan":
        steps = event["steps"]
        if (pending or revision != len(plans) + 1 or revision > 2 or steps is None
                or event["step_id"] is not None or event["tool_name"] is not None
                or event["duration_ms"] is not None):
            raise RunStateError("计划版本或事件字段不合法")
        ids = [step["step_id"] for step in steps]
        if len(ids) > 8 or len(set(ids)) != len(ids):
            raise RunStateError("计划步骤数或步骤标识不合法")
        return
    if not plans or revision != plans[-1]["plan_revision"] or event["steps"] is not None:
        raise RunStateError("步骤必须关联当前计划")
    declared = {step["step_id"]: step["tool_name"] for step in plans[-1]["steps"]}
    step_id = event["step_id"]
    if not step_id or declared.get(step_id) != event["tool_name"]:
        raise RunStateError("步骤或工具与计划不匹配")
    if event["event_type"] == "step_started":
        starts = [item for item in history if item["event_type"] == "step_started"]
        current_starts = [item for item in starts if item["plan_revision"] == revision]
        if (pending or len(starts) >= 12 or len(current_starts) >= len(declared)
                or list(declared)[len(current_starts)] != step_id
                or event["duration_ms"] is not None):
            raise RunStateError("步骤开始顺序或累计调用预算不合法")
    elif (revision, step_id) not in pending:
        raise RunStateError("步骤完成必须对应尚未结束的调用")


def is_sensitive_content(content: str) -> bool:
    """敏感信息判定：内容（小写化后）命中任一黑名单关键词即拒绝写入。"""
    lowered = content.lower()
    return any(keyword in lowered for keyword in SENSITIVE_KEYWORDS)


def ensure_run_transition(current: str, target: str) -> None:
    """不变量：运行状态只能沿状态机迁移，终态（succeeded/failed）不可再变更。"""
    if target not in ALLOWED_RUN_TRANSITIONS.get(current, set()):
        raise RunStateError()


def ensure_valid_approval(action_type: str, risk_level: str) -> None:
    """不变量：审批动作类型与风险等级必须在白名单内（拒绝 Agent 侧任意枚举）。"""
    if action_type not in APPROVAL_ACTION_TYPES or risk_level not in APPROVAL_RISK_LEVELS:
        raise InvalidApprovalRequestError()


# ---------- 工单状态机规则 ----------

def ensure_case_transition(current: str, target: str) -> None:
    """不变量：工单状态只能沿状态机迁移。"""
    if target not in ALLOWED_CASE_TRANSITIONS.get(current, set()):
        raise CaseTransitionError()


def ensure_decision_allowed(decision: str) -> None:
    """不变量：决策值必须在白名单内（resolve 等假处置值一律 400）。"""
    if decision not in CASE_ALLOWED_DECISIONS:
        raise CaseDecisionError()


def ensure_decision_matches_target(decision: str, target_type: str) -> None:
    """不变量：处置动作与目标类型必须匹配——ban/ban_temp/warn 仅对人，hide/delete/edit 仅对内容。

    edit 额外只支持问题/回答（评论没有作者编辑流程）；skip 不参与匹配。
    """
    if decision == CASE_DECISION_SKIP:
        return
    if decision in (CASE_DECISION_BAN, CASE_DECISION_BAN_TEMP, CASE_DECISION_WARN):
        if target_type != CASE_TARGET_USER:
            raise CaseDecisionError("封禁与警告动作只能作用于用户类工单")
    elif target_type not in CASE_CONTENT_TARGETS:
        raise CaseDecisionError("内容处置动作只能作用于问题 / 回答 / 评论类工单")
    elif decision == CASE_DECISION_EDIT and target_type == CASE_TARGET_COMMENT:
        raise CaseDecisionError("评论不支持要求修改，请改用隐藏或删除")
