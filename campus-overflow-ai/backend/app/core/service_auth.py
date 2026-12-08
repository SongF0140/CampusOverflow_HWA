# 服务间鉴权：/internal/agent/* 统一入口（C-05 白名单），token + trace id 透传。
#
# 读写分权（审查 P0-1）：配置了 agent_read_token / agent_write_token 后，
# - 安全方法（GET/HEAD/OPTIONS）接受读 token 或写 token；
# - 其余方法（POST/PATCH/PUT/DELETE）只接受写 token。
# 因此泄露读 token 不足以建单、写运行记录或推进工单；未配置时回退单一
# agent_service_token（仅本地开发，生产态由 config 门禁强制配置两把）。
import secrets
import uuid
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, Response, status

from app.core.config import settings
from app.core.logging import action_logger

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _matches(provided: str | None, expected: str) -> bool:
    return bool(
        provided
        and expected
        and secrets.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
    )


def effective_service_tokens() -> tuple[str, str]:
    """返回 (读 token, 写 token)；未配置分权时两者都回退到旧服务 token。"""
    read = settings.agent_read_token or settings.agent_service_token
    write = settings.agent_write_token or settings.agent_service_token
    return read, write


def require_service_token(
    request: Request,
    response: Response,
    x_service_token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
    x_trace_id: Annotated[str | None, Header(alias="X-Trace-Id")] = None,
) -> str:
    """服务间鉴权 + trace id 透传：token 缺失/越权 401；缺 trace id 时生成并回写响应头。"""
    read_token, write_token = effective_service_tokens()
    is_safe = request.method in SAFE_METHODS
    allowed = _matches(x_service_token, write_token) or (
        is_safe and _matches(x_service_token, read_token)
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="服务间凭证缺失或无效"
        )
    trace_id = (x_trace_id or "").strip() or uuid.uuid4().hex
    response.headers["X-Trace-Id"] = trace_id
    action_logger.info(
        "internal_agent_call path=%s method=%s trace_id=%s",
        request.url.path, request.method, trace_id,
    )
    return trace_id


ServiceAuth = Annotated[str, Depends(require_service_token)]
