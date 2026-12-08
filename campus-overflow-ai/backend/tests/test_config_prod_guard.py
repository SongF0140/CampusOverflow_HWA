import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_JWT_SECRET, Settings

VALID_DB = "mysql+pymysql://root:strong-db-password-123@db:3306/campus_overflow?charset=utf8mb4"
VALID_SECRET = "k" * 48
VALID_AGENT_TOKEN = "a" * 48
VALID_READ_TOKEN = "r" * 48
VALID_WRITE_TOKEN = "w" * 48


def _prod(**overrides):
    values = {
        "_env_file": None,
        "debug": False,
        "database_url": VALID_DB,
        "jwt_secret": VALID_SECRET,
        "agent_service_token": VALID_AGENT_TOKEN,
        # 读写分权（审查 P0-1）：生产态必须显式配置两把独立凭证
        "agent_read_token": VALID_READ_TOKEN,
        "agent_write_token": VALID_WRITE_TOKEN,
    }
    values.update(overrides)
    return Settings(**values)


def test_debug_allows_development_defaults():
    settings = Settings(_env_file=None, debug=True)
    assert settings.jwt_secret == DEFAULT_JWT_SECRET


def test_production_rejects_default_or_short_jwt_secret():
    with pytest.raises(ValidationError, match="JWT"):
        _prod(jwt_secret=DEFAULT_JWT_SECRET)
    with pytest.raises(ValidationError, match="JWT"):
        _prod(jwt_secret="k" * 31)


def test_production_rejects_default_or_weak_database_password():
    with pytest.raises(ValidationError, match="BACKEND_DATABASE_URL"):
        _prod(database_url="mysql+pymysql://root:root@db:3306/campus_overflow")
    with pytest.raises(ValidationError, match="BACKEND_DATABASE_URL"):
        _prod(database_url="mysql+pymysql://root:short@db:3306/campus_overflow")


def test_production_accepts_strong_secrets():
    settings = _prod()
    assert settings.jwt_secret == VALID_SECRET


def test_production_rejects_default_or_weak_agent_service_token():
    with pytest.raises(ValidationError, match="BACKEND_AGENT_SERVICE_TOKEN"):
        _prod(agent_service_token="dev-agent-token")
    with pytest.raises(ValidationError, match="BACKEND_AGENT_SERVICE_TOKEN"):
        _prod(agent_service_token="")
    with pytest.raises(ValidationError, match="BACKEND_AGENT_SERVICE_TOKEN"):
        _prod(agent_service_token="short")


def test_production_rejects_governance_without_independent_executor_token():
    with pytest.raises(ValidationError, match="BACKEND_GOVERNANCE_EXECUTOR_TOKEN"):
        _prod(governance_executor_enabled=True)
    with pytest.raises(ValidationError, match="BACKEND_GOVERNANCE_EXECUTOR_TOKEN"):
        _prod(governance_workflow_enabled=True)
    with pytest.raises(ValidationError, match="BACKEND_GOVERNANCE_EXECUTOR_TOKEN"):
        _prod(governance_executor_enabled=True, governance_executor_token=VALID_AGENT_TOKEN)


def test_production_accepts_enabled_governance_with_independent_executor_token():
    settings = _prod(
        governance_executor_enabled=True,
        governance_executor_token="e" * 48,
    )
    assert settings.governance_executor_token == "e" * 48


def test_governance_executor_token_not_required_when_disabled():
    settings = _prod()
    assert settings.governance_executor_token == ""


def test_production_requires_read_write_tokens():
    """审查 P0-1：生产态必须显式配置读写分权凭证，缺一即启动失败。"""
    with pytest.raises(ValidationError, match="BACKEND_AGENT_READ_TOKEN"):
        _prod(agent_read_token="")
    with pytest.raises(ValidationError, match="BACKEND_AGENT_WRITE_TOKEN"):
        _prod(agent_write_token="")
    with pytest.raises(ValidationError, match="BACKEND_AGENT_READ_TOKEN"):
        _prod(agent_read_token="short")


def test_production_read_write_tokens_must_differ():
    """审查 P0-1：读写凭证相同等于没有分权；与旧服务 token 相同同样拒绝。"""
    with pytest.raises(ValidationError, match="必须不同"):
        _prod(agent_read_token=VALID_WRITE_TOKEN)
    with pytest.raises(ValidationError, match="不得与 BACKEND_AGENT_SERVICE_TOKEN 相同"):
        _prod(agent_read_token=VALID_AGENT_TOKEN)
