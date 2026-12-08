# Agent 内部白名单路由（T-12，C-05）：/internal/agent/* 服务间接口
# 鉴权：通用接口用服务 token；身份解析须同时有用户 JWT；决策接口支持管理员 JWT。
# 追踪：X-Trace-Id 透传，缺省服务端生成并回写响应头；白名单之外不提供任何能力。
# 分层基线：本层只收参调 service_internal，不 import models。
import secrets
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)
from sqlalchemy.orm import Session

from app.core.logging import action_logger
from app.core.permissions import (
    FreshCurrentUser,
    UserPrincipal,
    get_current_user_fresh,
    get_optional_current_user,
)
from app.core.response import ok
from app.db.session import get_db
from app.modules.courses import service as courses_service
from app.modules.governance import (
    service_approvals,
    service_control,
    service_external,
    service_internal,
    service_scan,
    service_settings,
    service_skill,
    service_waits,
)
from app.modules.governance.schemas import (
    AgentPrincipalOut,
    AgentPrincipalResponse,
    AgentRunResponse,
    ApprovalCreateRequest,
    ChatStreamCreateRequest,
    ChatStreamEventCreateRequest,
    DecisionUpdateRequest,
    GovernanceDryRunCreate,
    GovernanceRequestCreate,
    GovernanceTargetStateResponse,
    McpCallCreateRequest,
    ModerationTargetResponse,
    PatrolCaseCreateRequest,
    PatrolMarkCreateRequest,
    PatrolNoteCreateRequest,
    ReportSaveRequest,
    RunCreateRequest,
    RunEventCreateRequest,
    RunEventResponse,
    RunUpdateRequest,
    SandboxEventCreateRequest,
    SlotLeaseClaimRequest,
    SlotLeaseRenewRequest,
    SlotLeaseTokenRequest,
    SlotWaitRequest,
    ToolCallCreateRequest,
    ToolCallResponse,
)
from app.modules.governance.schemas_control import RunControlAckRequest
from app.modules.governance.schemas_scan import (
    PatrolScanClaimRequest,
    PatrolScanCreateRequest,
    PatrolScanHeartbeatRequest,
    PatrolScanProgressRequest,
)
from app.modules.governance.schemas_skill import SkillProposalCreateRequest
from app.modules.qa import service as qa_service

router = APIRouter(prefix="/internal/agent", tags=["Agent 内部接口"])

DbSession = Annotated[Session, Depends(get_db)]

# 服务间鉴权依赖别名：所有 /internal/agent/* 接口必须经过（C-05 白名单入口）
# 实现放在 core，其他模块可复用，避免跨模块依赖。
from app.core.service_auth import (  # noqa: E402
    ServiceAuth,
    effective_service_tokens,
    require_service_token,
)


def get_agent_actor(request: Request, _service: ServiceAuth, db: DbSession) -> UserPrincipal:
    key = request.headers.get("x-external-agent-key")
    if key is not None:
        principal = service_external.resolve_external_admin(db, key)
        if principal is None:
            raise HTTPException(401, "外部凭证无效或已撤销")
    else:
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else None
        principal = get_current_user_fresh(token, db)
    return principal


AgentActor = Annotated[UserPrincipal, Depends(get_agent_actor)]


def get_agent_admin(principal: AgentActor) -> UserPrincipal:
    if principal.role != "admin":
        raise HTTPException(403, "仅管理员可操作")
    return principal


AgentAdmin = Annotated[UserPrincipal, Depends(get_agent_admin)]


@router.get("/external/principal", response_model=AgentPrincipalResponse)
def external_principal(admin: AgentAdmin, db: DbSession) -> dict:
    return ok(AgentPrincipalOut(user_id=admin.id, role=admin.role, status=admin.status,
                               identity_type=admin.identity_type,
                               assistant_course_ids=courses_service.approved_assistant_course_ids(
                                   db, admin.id)).model_dump())


@router.get(
    "/user/governance-targets/{target_type}/{target_id}/state",
    response_model=GovernanceTargetStateResponse,
    response_model_exclude_none=True,
    summary="管理员读取治理目标当前状态（不执行处置）",
)
def get_governance_target_state(
    _service: ServiceAuth,
    _admin: AgentAdmin,
    db: DbSession,
    target_type: Literal["question", "answer", "comment", "user"],
    target_id: Annotated[int, Path(ge=1)],
    include_version: bool = False,
) -> dict:
    result = service_approvals.get_target_state(
        db, target_type, target_id, include_version=include_version,
    )
    return ok(result.model_dump())


@router.post("/user/governance-dry-run")
def dry_run_governance_action(
    req: GovernanceDryRunCreate,
    _service: ServiceAuth,
    _admin: AgentAdmin,
    db: DbSession,
) -> dict:
    result = service_approvals.dry_run_action(
        db,
        target_type=req.target_type,
        target_id=req.target_id,
        action=req.action,
        expected_version=req.expected_version,
        duration_days=req.duration_days,
    )
    return ok(result.model_dump(), "预演结果仅供参考，不构成执行")


@router.post("/user/governance-requests")
def create_governance_request(
    req: GovernanceRequestCreate,
    trace_id: ServiceAuth,
    admin: AgentAdmin,
    db: DbSession,
) -> dict:
    result = service_approvals.create_request(
        db, admin.id, str(req.request_id), req.expected_version, req.target_type,
        req.target_id, req.action, req.reason, req.duration_days, trace_id,
    )
    return ok(result.model_dump(), "申请已保存；请管理员核查后确认，不执行处置")


@router.get("/user/governance-requests/{request_id}")
def read_governance_wait(
    request_id: uuid.UUID, _service: ServiceAuth,
    admin: AgentAdmin, db: DbSession,
) -> dict:
    return ok(service_waits.read_or_resume(db, admin.id, str(request_id), "read"))


@router.post("/user/governance-requests/{request_id}/{operation}")
def resume_governance_wait(
    request_id: uuid.UUID, operation: Literal["resume", "cancel"], _service: ServiceAuth,
    admin: AgentAdmin, db: DbSession,
) -> dict:
    return ok(service_waits.read_or_resume(db, admin.id, str(request_id), operation))


@router.get(
    "/principal",
    response_model=AgentPrincipalResponse,
    summary="解析当前身份（不授予数据访问权限）",
    dependencies=[Depends(require_service_token)],
)
def resolve_principal(current_user: FreshCurrentUser, db: DbSession) -> AgentPrincipalResponse:
    """同时校验服务和用户凭证，返回数据库当前身份；不授予数据访问权限。"""
    # 显式映射对外字段，避免身份对象扩展后意外暴露个人资料或凭证。
    principal = AgentPrincipalOut(
        user_id=current_user.id,
        role=current_user.role,
        status=current_user.status,
        identity_type=current_user.identity_type,
        assistant_course_ids=courses_service.approved_assistant_course_ids(db, current_user.id),
    )
    return AgentPrincipalResponse(data=principal, message="身份已验证")


# ---------- 决策接口混合认证（JWT + 服务 token）----------

def get_admin_or_service_principal(
    request: Request,
    response: Response,
    principal: Annotated[UserPrincipal | None, Depends(get_optional_current_user)],
) -> tuple[UserPrincipal | None, str]:
    """决策接口混合认证：管理员 JWT 通道 或 Agent 服务 token 通道。

    - get_optional_current_user 已保证：携带 Bearer JWT 时完成用户解析，
      非法 token / 用户不存在 / 被封禁直接 401/403，不静默回退。
    - principal 为 None 表示未携带 JWT，此时校验 X-Service-Token，
      通过视为 Agent 服务调用；两种凭证都缺失 → 401。
    - trace id 两种通道统一从 X-Trace-Id 读取，缺省生成并回写响应头（C-08）。

    返回 (principal, trace_id)：JWT 通道 principal 为登录用户；服务 token 通道为 None。
    """
    trace_id = (request.headers.get("x-trace-id") or "").strip() or uuid.uuid4().hex
    response.headers["X-Trace-Id"] = trace_id

    if principal is not None:
        return principal, trace_id

    x_service_token = request.headers.get("x-service-token")
    # 审查 P0-1：决策接口是写操作，只接受写 token（读 token 不足以推进工单）
    _, write_token = effective_service_tokens()
    if not x_service_token or not secrets.compare_digest(
        x_service_token.encode("utf-8"), write_token.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="认证失败：需要管理员登录或有效服务间凭证",
        )
    action_logger.info(
        "internal_agent_call path=%s auth=service_token trace_id=%s",
        request.url.path, trace_id,
    )
    return None, trace_id


# 决策接口认证依赖别名：返回 (UserPrincipal | None, trace_id)
DecisionAuth = Annotated[
    tuple[UserPrincipal | None, str], Depends(get_admin_or_service_principal)
]


@router.get("/runtime-config")
def get_runtime_config(db: DbSession, trace_id: ServiceAuth) -> dict:
    """Agent 只读运行配置（SA-07C / ADR-010）：当前仅计划内并行开关。"""
    return ok(service_settings.get_plan_parallel(db).model_dump(mode="json"))


@router.get("/skills")
def list_workflow_skills(
    db: DbSession,
    trace_id: ServiceAuth,
    task_type: str = Query(..., min_length=1, max_length=40, description="任务类型"),
    course_id: int | None = Query(None, ge=1, description="课程 id；为空仅返回全局 skill"),
) -> dict:
    """Agent 只读：active 且已发布固定版本的 skill 元数据与摘要（T-22C / SK-R03）。"""
    items = service_skill.list_injectable_skills(
        db, task_type=task_type, course_id=course_id
    )
    return ok({"items": items})


@router.post("/skills/proposals")
def create_skill_proposal(
    req: SkillProposalCreateRequest, db: DbSession, trace_id: ServiceAuth,
) -> dict:
    """成功运行生成待发布 skill 草稿；服务级入口，AI 不能发布。"""
    skill = service_skill.create_skill_proposal(db, req, trace_id)
    return ok(skill.model_dump(mode="json"), "skill 草稿提案已创建")


@router.get("/skills/{skill_id}/versions/{version}")
def get_workflow_skill_version(
    skill_id: int,
    version: int,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """Agent 只读：当前注入版本的步骤详情；停用或版本已切换返回 404。"""
    detail = service_skill.get_injectable_version(db, skill_id, version)
    if detail is None:
        raise HTTPException(status_code=404, detail="skill 版本不可用")
    return ok(detail)


@router.post("/mcp/calls")
def record_mcp_call(req: McpCallCreateRequest, db: DbSession, trace_id: ServiceAuth) -> dict:
    """MCP 外部调用审计写入（T-17 N-04）：只接受脱敏摘要。"""
    record = service_internal.record_mcp_call(db, req, trace_id)
    return ok(record.model_dump(mode="json"), "MCP 调用已记录")


@router.get("/sync/questions")
def sync_questions(
    db: DbSession,
    trace_id: ServiceAuth,
    updated_after: datetime = Query(..., description="只返回该时间后更新的问题"),
    cursor: int = Query(0, ge=0, description="上次返回的 next_cursor"),
    limit: int = Query(100, ge=1, le=200),
) -> dict:
    """增量同步可见问题（T-17 N-05）：id 升序游标，排除软删与隐藏。"""
    items = qa_service.list_questions_for_sync(db, updated_after, cursor, limit)
    next_cursor = items[-1].id if items else cursor
    return ok({
        "items": [item.model_dump(mode="json") for item in items],
        "next_cursor": next_cursor,
        "has_more": len(items) == limit,
    })


@router.post("/approvals")
def create_approval(req: ApprovalCreateRequest, db: DbSession, trace_id: ServiceAuth) -> dict:
    """高风险动作生成待确认工单（C-06）：只落 moderation_cases，绝不执行处置。"""
    case = service_internal.create_approval(
        db, req.action_type, req.risk_level, req.payload_snapshot,
        req.trace_id or trace_id, req.agent_run_id,
        req.target_type, req.target_id, req.reason,
    )
    return ok(case.model_dump(), "审批工单已创建，等待人工处理")


@router.get(
    "/user/courses/search",
    dependencies=[Depends(require_service_token), Depends(get_current_user_fresh)],
)
@router.get("/courses/search")
def search_courses(
    db: DbSession,
    trace_id: ServiceAuth,
    keyword: Annotated[str, Query(min_length=1, max_length=50)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    """站内课程检索（plan §5 / US-10 / US-12）：只读复用 courses 查询。"""
    items, total = service_internal.search_courses(db, keyword, limit)
    return ok({"items": [i.model_dump() for i in items], "total": total})


@router.get(
    "/user/questions/search",
    dependencies=[Depends(require_service_token), Depends(get_current_user_fresh)],
)
@router.get("/questions/search")
def search_questions(
    db: DbSession,
    trace_id: ServiceAuth,
    keyword: Annotated[str, Query(min_length=1, max_length=100)],
    course_id: Annotated[int | None, Query()] = None,
    tags: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    """相似问题候选检索（plan §5 / US-09 / US-12）：tags 为逗号分隔标签名。"""
    items, total = service_internal.search_questions(db, keyword, course_id, tags, limit)
    return ok({"items": [i.model_dump() for i in items], "total": total})


@router.get(
    "/user/tags",
    dependencies=[Depends(require_service_token), Depends(get_current_user_fresh)],
)
@router.get("/tags")
def list_tags(
    db: DbSession,
    trace_id: ServiceAuth,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    """站内标签词表（plan §5 / US-11 / E-09）：标签推荐候选集，只读。"""
    items = service_internal.list_tags(db, limit)
    return ok({"items": [i.model_dump() for i in items], "total": len(items)})


@router.get(
    "/user/moderation-targets/{target_type}/{target_id}",
    dependencies=[Depends(require_service_token), Depends(get_current_user_fresh)],
    response_model=ModerationTargetResponse,
)
@router.get(
    "/moderation-targets/{target_type}/{target_id}", response_model=ModerationTargetResponse,
)
def get_moderation_target(
    db: DbSession,
    trace_id: ServiceAuth,
    target_type: Literal["question", "answer", "comment"],
    target_id: Annotated[int, Path(ge=1)],
) -> ModerationTargetResponse:
    """治理目标正文（US-13 / G-03 补充）：Agent 扫描前读原文，只读；不可见目标 404。"""
    content = service_internal.get_moderation_content(db, target_type, target_id)
    return ModerationTargetResponse(data=content)


# ---------- 知识树与周报（KN-R01/R02，K-02） ----------


@router.get("/knowledge-tree/courses")
def list_knowledge_tree_courses(db: DbSession, trace_id: ServiceAuth) -> dict:
    """有知识树的课程清单（周报调度扫描；E-19 无树课程不进清单）。"""
    items = service_internal.list_knowledge_tree_courses(db)
    return ok({"items": [i.model_dump() for i in items], "total": len(items)})


@router.get("/courses/{course_id}/knowledge-tree")
def get_course_knowledge_tree(
    db: DbSession,
    trace_id: ServiceAuth,
    course_id: Annotated[int, Path(ge=1)],
) -> dict:
    """课程知识树读取（周报分析依据；服务级只读，课程不存在 404）。"""
    tree = service_internal.get_course_knowledge_tree(db, course_id)
    return ok(tree.model_dump())


@router.get("/courses/{course_id}/questions/recent")
def list_recent_questions(
    db: DbSession,
    trace_id: ServiceAuth,
    course_id: Annotated[int, Path(ge=1)],
    days: Annotated[int, Query(ge=1, le=31)] = 7,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> dict:
    """课程近期可见问题正文（周报分析依据）：只读，软删/隐藏排除。"""
    items = service_internal.list_recent_questions(db, course_id, days, limit)
    return ok({"items": [i.model_dump() for i in items], "total": len(items)})


@router.post("/reports")
def save_weekly_report(
    req: ReportSaveRequest, db: DbSession, trace_id: ServiceAuth
) -> dict:
    """保存教师周报（系统调度运行）：敏感词拦截；同课程同周唯一（E-18，冲突 409）。"""
    report = service_internal.save_weekly_report(db, req, trace_id)
    return ok(report.model_dump(), "周报已保存")


@router.get(
    "/user/courses/{course_id}/knowledge-tree",
    dependencies=[Depends(require_service_token), Depends(get_current_user_fresh)],
)
def get_user_course_knowledge_tree(
    db: DbSession,
    trace_id: ServiceAuth,
    course_id: Annotated[int, Path(ge=1)],
) -> dict:
    """用户级课程知识树读取（大纲分析任务依据）：树随课程读取权限对登录用户开放。"""
    tree = service_internal.get_course_knowledge_tree(db, course_id)
    return ok(tree.model_dump())


# ---------- 静默巡检（US-13，T-15-B） ----------


@router.get("/patrol/contents")
def list_patrol_contents(
    db: DbSession,
    trace_id: ServiceAuth,
    hours: Annotated[int, Query(ge=1, le=168)] = 1,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict:
    """全站时间窗内新内容清单（静默巡检扫描依据）：只读，软删/隐藏排除。"""
    items = service_internal.list_patrol_contents(db, hours, limit)
    return ok({"items": [i.model_dump() for i in items], "total": len(items)})


# ---------- 管理员全量扫描（P2）：只推进进度，不产生处置 ----------


@router.post("/patrol/scans")
def create_patrol_scan(
    req: PatrolScanCreateRequest, db: DbSession, trace_id: ServiceAuth
) -> dict:
    """创建管理员全量扫描任务；同刻仅允许一个排队中/运行中任务。"""
    job = service_scan.create_scan(db, req, trace_id)
    return ok(job.model_dump(mode="json"), "扫描任务已创建")


@router.get("/patrol/scans/{job_id}")
def get_patrol_scan(
    job_id: Annotated[int, Path(ge=1)], db: DbSession, trace_id: ServiceAuth
) -> dict:
    """读取扫描任务进度与终态。"""
    return ok(service_scan.get_scan(db, job_id).model_dump(mode="json"))


@router.post("/patrol/scans/{job_id}/cancel")
def cancel_patrol_scan(
    job_id: Annotated[int, Path(ge=1)], db: DbSession, trace_id: ServiceAuth
) -> dict:
    """取消扫描任务；已终态任务保持原状，可重复调用。"""
    job = service_scan.cancel_scan(db, job_id)
    return ok(job.model_dump(mode="json"), "扫描任务已取消")


@router.post("/patrol/scans/{job_id}/claim")
def claim_patrol_scan(
    job_id: Annotated[int, Path(ge=1)],
    req: PatrolScanClaimRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """原子认领扫描任务：并发实例只有一个拿到 token，其余返回 409。"""
    claim = service_scan.claim_scan(db, job_id, req)
    return ok(claim.model_dump(mode="json"), "扫描任务已认领")


@router.post("/patrol/scans/{job_id}/heartbeat")
def heartbeat_patrol_scan(
    job_id: Annotated[int, Path(ge=1)],
    req: PatrolScanHeartbeatRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """续租：租约过期或已被接管后旧 worker 无法延长。"""
    lease = service_scan.renew_scan(db, job_id, req)
    return ok(lease.model_dump(mode="json"), "扫描任务租约已延长")


@router.patch("/patrol/scans/{job_id}/progress")
def update_patrol_scan_progress(
    job_id: Annotated[int, Path(ge=1)],
    req: PatrolScanProgressRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """按批回写增量进度；校验 fencing token 与租约，取消或终态不被覆盖。"""
    job = service_scan.update_progress(db, job_id, req)
    return ok(job.model_dump(mode="json"), "扫描进度已更新")


@router.get("/patrol/scans/{job_id}/page")
def read_patrol_scan_page(
    job_id: Annotated[int, Path(ge=1)],
    db: DbSession,
    trace_id: ServiceAuth,
    worker_token: Annotated[str, Query(min_length=32, max_length=64)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    """按任务游标读取下一页内容；只有持有有效租约的 worker 才能读取。"""
    job, items, has_more = service_scan.read_page(db, job_id, limit, worker_token)
    return ok({
        "job": job.model_dump(mode="json"),
        "items": [item.model_dump() for item in items],
        "has_more": has_more,
    })


@router.post("/patrol/cases")
def create_patrol_case(
    req: PatrolCaseCreateRequest, db: DbSession, trace_id: ServiceAuth
) -> dict:
    """巡检建单（Agent 提交评估结果）：判重幂等，pending 工单交管理员处置（C-06）。"""
    case = service_internal.create_patrol_case(
        db, req.target_type, req.target_id, req.risk_level,
        req.reason, req.snapshot, trace_id, req.agent_run_id,
    )
    if case is None:
        # 同目标已有未结案工单：幂等跳过（201 语义由 data.repeat 表达）
        return ok({"repeat": True}, "该目标已有未结案工单，跳过")
    data = case.model_dump()
    data["repeat"] = False
    return ok(data, "工单已创建，等待人工处理")


# ---------- 夜间离线整理（N-1/N-2，只读反馈 + 笔记入库） ----------


@router.get("/patrol/feedback")
def list_patrol_feedback(
    db: DbSession,
    trace_id: ServiceAuth,
    days: Annotated[int, Query(ge=1, le=90)] = 14,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> dict:
    """时间窗内工单判定与最终处置（反馈闭环输入）：只读，不含快照原文。"""
    items = service_internal.list_moderation_feedback(db, days, limit)
    return ok({
        "items": [item.model_dump(mode="json") for item in items],
        "total": len(items),
        "days": days,
    })


@router.post("/patrol/marks")
def create_patrol_mark(
    req: PatrolMarkCreateRequest, db: DbSession, trace_id: ServiceAuth
) -> dict:
    """低风险内容打标（T-15-F）：按目标覆盖最新评估，不改变内容状态。"""
    mark = service_internal.mark_patrol_content(db, req, trace_id)
    return ok(mark.model_dump(mode="json"), "已记录低风险标记")


@router.post("/patrol/notes")
def create_patrol_notes(
    req: PatrolNoteCreateRequest,
    db: DbSession,
    trace_id: ServiceAuth,
    agent_run_id: Annotated[str | None, Query(max_length=64)] = None,
) -> dict:
    """写入离线整理笔记：按 note_key 幂等，单批最多 5 条（N-1 预算）。"""
    notes, repeated = service_internal.create_patrol_notes(
        db, req.notes, trace_id, agent_run_id,
    )
    return ok({
        "items": [note.model_dump(mode="json") for note in notes],
        "total": len(notes),
        "repeated": repeated,
        "repeat": repeated == len(notes),
    }, "巡检笔记已记录")


@router.post("/patrol/notes/expire")
def expire_patrol_notes(db: DbSession, trace_id: ServiceAuth) -> dict:
    """过期降级：把超过 valid_until 的 active 笔记置为 expired。"""
    expired = service_internal.expire_patrol_notes(db, trace_id)
    return ok({"expired": expired}, "过期笔记已降级")


@router.get("/patrol/notes/injected")
def list_injected_patrol_notes(
    db: DbSession,
    trace_id: ServiceAuth,
    min_confidence: Annotated[int, Query(ge=0, le=100)] = 80,
    max_chars: Annotated[int, Query(ge=200, le=4000)] = 2000,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict:
    """N-3 只读注入候选：active、未过期、置信度达标，按字符预算裁剪。"""
    items, truncated = service_internal.list_injectable_patrol_context(
        db, min_confidence, max_chars, limit,
    )
    return ok({
        "items": [item.model_dump(mode="json") for item in items],
        "total": len(items),
        "truncated": truncated,
        "max_chars": max_chars,
    })


@router.post("/patrol/notes/{note_id}/retract")
def retract_patrol_note(note_id: int, db: DbSession, trace_id: ServiceAuth) -> dict:
    """撤回笔记：撤回后立即不再出现在注入候选中。"""
    note = service_internal.retract_patrol_note(db, note_id, trace_id)
    return ok(note.model_dump(mode="json"), "巡检笔记已撤回")


@router.get("/runs/{agent_run_id}/control")
def read_run_control(
    agent_run_id: str,
    db: DbSession,
    trace_id: ServiceAuth,
    since_revision: int = Query(0, ge=0),
) -> dict:
    """Agent 拉取控制状态与未消费命令（RC-R04）：关闭时返回空命令。"""
    control = service_control.read_internal_control(db, agent_run_id, since_revision)
    return ok(control.model_dump(mode="json"))


@router.post("/runs/{agent_run_id}/control/ack")
def ack_run_control(
    agent_run_id: str,
    req: RunControlAckRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """Agent 标记控制命令已消费（RC-R02）：重复 ack 幂等。"""
    applied = service_control.ack_internal_control(db, agent_run_id, req.command_ids)
    return ok({"applied": applied}, "控制命令已确认")


@router.post("/runs")
def create_run(req: RunCreateRequest, db: DbSession, trace_id: ServiceAuth) -> dict:
    """创建 Agent 运行记录（plan §5 / US-18）：agent_run_id 缺省后端兜底生成。"""
    run = service_internal.create_run(
        db, req.task_type, req.trace_id or trace_id, req.input_summary, req.agent_run_id,
        actor_kind=req.actor_kind, parent_run_id=req.parent_run_id,
        slot_kind=req.slot_kind, slot_id=req.slot_id,
    )
    return ok(run.model_dump(), "运行记录已创建")


@router.patch("/runs/{agent_run_id}")
def update_run(
    agent_run_id: str,
    req: RunUpdateRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """更新运行结果（plan §5 / US-18）：状态机校验，终态不可变更。"""
    run = service_internal.update_run(
        db, agent_run_id, req.status, req.output_summary, req.error_summary
    )
    return ok(run.model_dump(), "运行记录已更新")


@router.post("/tool-calls")
def record_tool_call(req: ToolCallCreateRequest, db: DbSession, trace_id: ServiceAuth) -> dict:
    """记录工具调用摘要（plan §5 / US-18）：不落原始密钥和隐私原文。"""
    log = service_internal.record_tool_call(
        db, req.agent_run_id, req.tool_name, req.args_summary,
        req.result_summary, req.status, req.duration_ms, trace_id,
    )
    return ok(log.model_dump(), "工具调用已记录")


@router.post("/user/runs", response_model=AgentRunResponse)
def create_user_run(
    req: RunCreateRequest, db: DbSession, trace_id: ServiceAuth, current_user: FreshCurrentUser,
) -> AgentRunResponse:
    """创建当前用户的运行；用户与 trace 不接受请求体自报。"""
    run = service_internal.create_run(
        db, req.task_type, trace_id, req.input_summary, req.agent_run_id,
        user_id=current_user.id,
        actor_kind=req.actor_kind, parent_run_id=req.parent_run_id,
        slot_kind=req.slot_kind, slot_id=req.slot_id,
    )
    return AgentRunResponse(data=run, message="运行记录已创建")


@router.patch("/user/runs/{agent_run_id}", response_model=AgentRunResponse)
def update_user_run(
    agent_run_id: str, req: RunUpdateRequest, db: DbSession,
    _service: ServiceAuth, current_user: FreshCurrentUser,
) -> AgentRunResponse:
    """仅更新当前用户的运行，终态不可再次迁移。"""
    run = service_internal.update_run(
        db, agent_run_id, req.status, req.output_summary, req.error_summary,
        user_id=current_user.id,
    )
    return AgentRunResponse(data=run, message="运行记录已更新")


@router.post("/user/tool-calls", response_model=ToolCallResponse)
def record_user_tool_call(
    req: ToolCallCreateRequest, db: DbSession, trace_id: ServiceAuth,
    current_user: FreshCurrentUser,
) -> ToolCallResponse:
    """仅向当前用户仍运行中的记录追加工具摘要。"""
    log = service_internal.record_tool_call(
        db, req.agent_run_id, req.tool_name, req.args_summary,
        req.result_summary, req.status, req.duration_ms, trace_id, user_id=current_user.id,
    )
    return ToolCallResponse(data=log, message="工具调用已记录")


@router.post("/user/runs/{agent_run_id}/events", response_model=RunEventResponse)
def record_user_run_event(
    agent_run_id: str, req: RunEventCreateRequest, db: DbSession,
    _service: ServiceAuth, current_user: FreshCurrentUser,
) -> RunEventResponse:
    event = service_internal.record_run_event(
        db, agent_run_id, current_user.id, req.event_type, req.plan_revision,
        [step.model_dump() for step in req.steps] if req.steps is not None else None,
        req.step_id, req.tool_name, req.duration_ms,
    )
    return RunEventResponse(data=event)


# ---------- 聊天可恢复流（P0-3） ----------


@router.put("/user/chat-streams/{request_id}")
def ensure_user_chat_stream(
    request_id: uuid.UUID,
    req: ChatStreamCreateRequest,
    db: DbSession,
    trace_id: ServiceAuth,
    current_user: FreshCurrentUser,
) -> dict:
    """幂等登记当前用户的聊天流；已存在时原样返回，不覆盖原运行标识。"""
    stream = service_internal.ensure_chat_stream(
        db, current_user.id, str(request_id), req.agent_run_id, req.trace_id or trace_id,
    )
    return ok(stream.model_dump(mode="json"), "聊天流已就绪")


@router.post("/user/chat-streams/{request_id}/events")
def append_user_chat_stream_event(
    request_id: uuid.UUID,
    req: ChatStreamEventCreateRequest,
    db: DbSession,
    _service: ServiceAuth,
    current_user: FreshCurrentUser,
) -> dict:
    """按序追加事件；done/error 置终态，重复序号同内容幂等。"""
    ack = service_internal.append_chat_stream_event(
        db, current_user.id, str(request_id), req,
    )
    return ok(ack.model_dump(), "事件已记录")


@router.get("/user/chat-streams/{request_id}")
def read_user_chat_stream(
    request_id: uuid.UUID,
    db: DbSession,
    _service: ServiceAuth,
    current_user: FreshCurrentUser,
    after: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    """续接读取：返回快照与 after 之后的事件；他人的或过期的流一律 404。"""
    data = service_internal.read_chat_stream(
        db, current_user.id, str(request_id), after,
    )
    return ok(data.model_dump(mode="json"), "success")


@router.post("/user/chat-streams/{request_id}/cancel")
def cancel_user_chat_stream(
    request_id: uuid.UUID,
    db: DbSession,
    _service: ServiceAuth,
    current_user: FreshCurrentUser,
) -> dict:
    """仅 owner 可请求取消；已终止的流保持终态，重复调用幂等。"""
    stream = service_internal.cancel_chat_stream(db, current_user.id, str(request_id))
    return ok(stream.model_dump(mode="json"), "取消请求已记录")


# ---------- 工单决策（T-16 双环工作流） ----------

@router.patch("/moderation-cases/{case_id}/decision")
def update_case_decision(
    case_id: int,
    req: DecisionUpdateRequest,
    db: DbSession,
    principal_trace: DecisionAuth,
    agent_run_id: Annotated[str | None, Query(description="来源运行标识")] = None,
) -> dict:
    """工单决策推进（T-16 双环工作流 / C-06）。

    认证通道：
      - 管理员 JWT（Authorization: Bearer）：可开启 manager_directed、确认执行处置；
        非管理员 JWT 一律 403。
      - Agent 服务 token（X-Service-Token）：只能 agent_proposed 提议，
        或将自己的提议以 skip 安全终止为 rejected；处置执行必须等管理员确认。
    """
    principal, trace_id = principal_trace
    if principal is not None and principal.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限"
        )

    case = service_internal.update_case_agent_decision(
        db,
        case_id,
        req.manager_feedback,
        req.decision,
        caller_is_admin=principal is not None,
        principal_id=principal.id if principal is not None else None,
        trace_id=trace_id,
        decision_source=req.decision_source,
        skip_reason=req.skip_reason,
        agent_run_id=agent_run_id,
    )
    return ok(case.model_dump(), "决策已更新")


# ---------- 沙箱执行审计（P0-4） ----------


@router.post("/sandbox/events")
def record_sandbox_event(
    req: SandboxEventCreateRequest, db: DbSession, trace_id: ServiceAuth,
) -> dict:
    """记录沙箱执行审计（系统级）：只收摘要与原因码，不接受用户身份。"""
    event = service_internal.record_sandbox_event(db, req, trace_id)
    return ok(event.model_dump(), "沙箱审计已记录")


@router.post("/slot-leases/claim")
def claim_slot_lease(
    req: SlotLeaseClaimRequest, db: DbSession, trace_id: ServiceAuth,
) -> dict:
    """跨实例槽位申请（P0-1）：容量满返回 409，供 Agent 明确繁忙而非排队丢失。"""
    lease = service_internal.claim_slot_lease(db, req)
    if lease is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="全局槽位已满",
        )
    return ok(lease.model_dump(mode="json"), "槽位已占用")


@router.post("/slot-leases/{kind}/{slot_no}/renew")
def renew_slot_lease(
    kind: Literal["qa", "governance", "maintenance"],
    slot_no: Annotated[int, Path(ge=1, le=64)],
    req: SlotLeaseRenewRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """续租：token 不匹配或租约已过期返回 409，旧执行者必须停止写入。"""
    if not service_internal.renew_slot_lease(
        db, kind, slot_no, req.fencing_token, req.ttl_seconds,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="租约已失效",
        )
    return ok({"renewed": True}, "租约已续期")


@router.post("/slot-leases/{kind}/{slot_no}/release")
def release_slot_lease(
    kind: Literal["qa", "governance", "maintenance"],
    slot_no: Annotated[int, Path(ge=1, le=64)],
    req: SlotLeaseTokenRequest,
    db: DbSession,
    trace_id: ServiceAuth,
) -> dict:
    """释放槽位：仅持有匹配 token 的执行者可释放。"""
    if not service_internal.release_slot_lease(
        db, kind, slot_no, req.fencing_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="租约不匹配或已释放",
        )
    return ok({"released": True}, "槽位已释放")


@router.post("/slot-leases/wait")
def enqueue_slot_wait(
    req: SlotWaitRequest, db: DbSession, trace_id: ServiceAuth,
) -> dict:
    """全局问答排队（P0-5）：容量已满时入队等待，不立即返回繁忙。"""
    result = service_internal.enqueue_slot_wait(db, req)
    message = "已获得槽位" if result.status == "granted" else "已进入排队"
    if result.status == "expired":
        message = "排队已过期"
    return ok(result.model_dump(mode="json", exclude_none=True), message)


@router.post("/slot-leases/wait/{ticket_id}/poll")
def poll_slot_wait(
    ticket_id: Annotated[int, Path(ge=1)], db: DbSession, trace_id: ServiceAuth,
) -> dict:
    """轮询排队结果：授予后返回租约并消费票据，超时返回 expired。"""
    result = service_internal.poll_slot_wait(db, ticket_id)
    message = "已获得槽位" if result.status == "granted" else "排队等待中"
    if result.status == "expired":
        message = "排队已过期"
    return ok(result.model_dump(mode="json", exclude_none=True), message)


@router.post("/slot-leases/wait/{ticket_id}/cancel")
def cancel_slot_wait(
    ticket_id: Annotated[int, Path(ge=1)], db: DbSession, trace_id: ServiceAuth,
) -> dict:
    """放弃排队：已授予但未取走的票据同时回收槽位。"""
    service_internal.cancel_slot_wait(db, ticket_id)
    return ok({"cancelled": True}, "已退出排队")
