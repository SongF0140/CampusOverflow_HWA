# 应用入口（装配角色）：CORS、全局异常处理、按模块逐步挂载路由（见 specs/tasks.md）
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from anyio import to_thread
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.maintenance import ReadOnlyMaintenanceMiddleware
from app.core.otel import OtelTraceMiddleware
from app.core.response import ok
from app.modules.courses.router import courses_router
from app.modules.discovery.router import router as discovery_router
from app.modules.governance.cleanup_control import run_control_cleanup_loop
from app.modules.governance.lease_guard import lease_guard
from app.modules.governance.router import appeals_router
from app.modules.governance.router import router as governance_router
from app.modules.governance.router_contexts import internal_router as internal_contexts_router
from app.modules.governance.router_contexts import router as contexts_router
from app.modules.governance.router_executions import router as executions_router
from app.modules.governance.router_experiences import router as experiences_router
from app.modules.governance.router_internal import router as agent_internal_router
from app.modules.governance.router_learning import router as learning_router
from app.modules.governance.router_roles import router as roles_router
from app.modules.governance.router_workflow import router as workflow_router
from app.modules.identity.router import auth_router, users_router
from app.modules.interaction.router import (
    notifications_router,
    public_reputation_router,
    reputation_router,
    votes_router,
)
from app.modules.qa.router import answers_router, comments_router, qa_router, tags_router
from app.modules.qa.router_internal import router as qa_internal_router
from app.modules.qa.router_internal import user_router as qa_internal_user_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """启动期设置 anyio 同步线程配额，再按需启动暂停超时定时清理（T-21D）。"""
    # 同步 SQLAlchemy 依赖走 anyio 默认线程池；仅在事件循环内设置，避免 worker 间互相覆盖
    to_thread.current_default_thread_limiter().total_tokens = settings.threadpool_tokens
    cleanup_task: asyncio.Task[None] | None = None
    if settings.run_control_enabled and settings.run_control_cleanup_interval_seconds > 0:
        cleanup_task = asyncio.create_task(run_control_cleanup_loop())
    try:
        yield
    finally:
        if cleanup_task is not None:
            cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task


# 应用实例化（FastAPI 核心）
app = FastAPI(title=settings.app_name, version="0.2.0", debug=settings.debug, lifespan=lifespan)

# CORS 白名单
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 维护读模式（S2）：夜间快照构建期间拦截业务写请求，只读问答与浏览保持可用
app.add_middleware(ReadOnlyMaintenanceMiddleware)

# 追踪导出（T-16-C）：仅当设置 OTEL_EXPORTER_OTLP_ENDPOINT 时启用，默认零开销
app.add_middleware(OtelTraceMiddleware)

# 全局异常处理：统一 { code, data, message }，422 归一 400
register_exception_handlers(app)

# 业务路由注册（已实现：identity、courses、qa、interaction 域；discovery 随 T-09 挂载）
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(discovery_router)
app.include_router(courses_router)
app.include_router(qa_router)
app.include_router(answers_router)
app.include_router(comments_router)
app.include_router(tags_router)
app.include_router(votes_router)
app.include_router(reputation_router)
app.include_router(notifications_router)
app.include_router(public_reputation_router)
app.include_router(governance_router)
# 学生申诉提交（T-15-A，US-16）：与前端 AppealFormView 契约一致（POST /api/appeals）
app.include_router(appeals_router)

# /internal/agent/* 白名单接口（T-12）：服务间 token 鉴权 + x-trace-id 透传，
# 仅 Agent 服务可调，Agent 不得直连数据库（AGENTS.md 硬性约束 1）
# 审查 P0-2：所有内部接口附加租约守卫——携带 X-Lease-* 时校验其仍然有效，
# 租约过期/被接管后旧执行者的读写都会被拒，不再只有申请/续租/释放三个时刻校验。
INTERNAL_LEASE = [Depends(lease_guard)]
app.include_router(agent_internal_router, dependencies=INTERNAL_LEASE)
app.include_router(qa_internal_router, dependencies=INTERNAL_LEASE)
app.include_router(qa_internal_user_router, dependencies=INTERNAL_LEASE)
app.include_router(learning_router, dependencies=INTERNAL_LEASE)
app.include_router(experiences_router, dependencies=INTERNAL_LEASE)
app.include_router(roles_router, dependencies=INTERNAL_LEASE)
app.include_router(executions_router, dependencies=INTERNAL_LEASE)
app.include_router(workflow_router, dependencies=INTERNAL_LEASE)
app.include_router(contexts_router, dependencies=INTERNAL_LEASE)
app.include_router(internal_contexts_router, dependencies=INTERNAL_LEASE)

# TODO(agent): 事件钩子占位——qa/interaction service 中的发布点：
#   QuestionPosted / AnswerPosted / ContentFlagged（治理订阅，见 docs/后端架构说明.md 4.C）


@app.get("/health")
@app.get("/api/health")
def health() -> dict:
    """健康检查：/health 供运维探针，/api/health 供前端 BFF 代理。"""
    return ok({"status": "up", "service": "backend"})
