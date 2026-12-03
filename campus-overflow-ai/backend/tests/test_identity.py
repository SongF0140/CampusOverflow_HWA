# identity 模块测试：资料编辑、角色权限、封禁解禁、信息脱敏
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.identity import repository
from app.modules.identity.models import User

# 测试用户密码：进程内随机生成（避免源码硬编码凭据；创建与登录共用同一值）
TEST_PASSWORD = secrets.token_urlsafe(12)


def _create_user(
    db: Session,
    username: str,
    role: str = "student",
    status: str = "active",
    identity_type: str = "undergraduate",
) -> User:
    """测试辅助：直接在数据库创建用户。"""
    user = User(
        username=username,
        email=f"{username}@example.com",
        password_hash=hash_password(TEST_PASSWORD),
        role=role,
        status=status,
        identity_type=identity_type,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login(client: TestClient, username: str) -> str:
    """测试辅助：登录并返回 token。"""
    resp = client.post(
        "/api/auth/login",
        json={"account": username, "password": TEST_PASSWORD},
    )
    return resp.json()["data"]["access_token"]


def test_update_profile_success(client: TestClient, db_session: Session) -> None:
    """用户可以更新自己的 bio 和 avatar。"""
    _create_user(db_session, "ivan")
    token = _login(client, "ivan")
    resp = client.patch(
        "/api/users/me",
        json={"bio": "我是一名学生", "avatar_url": "https://example.com/avatar.png"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["bio"] == "我是一名学生"
    assert resp.json()["data"]["avatar_url"] == "https://example.com/avatar.png"


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"username": "profile_owner"},
        {"username": None},
        {"bio": "新的简介"},
        {"avatar_url": "https://example.com/new.png"},
        {"bio": None},
        {"avatar_url": None},
        {"bio": None, "avatar_url": None},
    ],
    ids=["empty", "username", "null-username", "bio", "avatar", "clear-bio",
         "clear-avatar", "clear-both"],
)
def test_update_profile_preserves_omitted_and_clears_explicit_null(
    client: TestClient, db_session: Session, patch: dict,
) -> None:
    user = _create_user(db_session, "profile_owner")
    headers = {"Authorization": f"Bearer {_login(client, 'profile_owner')}"}
    original = {"bio": "原有简介", "avatar_url": "https://example.com/original.png"}
    seeded = client.patch("/api/users/me", json=original, headers=headers)
    assert seeded.status_code == 200
    expected = original | {key: value for key, value in patch.items() if key in original}

    resp = client.patch("/api/users/me", json=patch, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["code"] == 200
    current = client.get("/api/users/me", headers=headers)
    public = client.get(f"/api/users/{user.id}")
    assert current.status_code == 200
    assert public.status_code == 200
    for response in (resp, current, public):
        data = response.json()["data"]
        assert data["username"] == "profile_owner"
        for field, value in expected.items():
            assert data[field] == value


@pytest.mark.parametrize("username", ["new", "n" * 50])
def test_update_username_persists_and_login_uses_new_account(
    client: TestClient, db_session: Session, username: str,
) -> None:
    user = _create_user(db_session, "old_account")
    headers = {"Authorization": f"Bearer {_login(client, 'old_account')}"}
    resp = client.patch("/api/users/me", json={"username": username}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["username"] == username
    assert resp.json()["data"]["id"] == user.id
    assert client.get("/api/users/me", headers=headers).json()["data"]["username"] == username
    assert client.get(f"/api/users/{user.id}").json()["data"]["username"] == username
    for account in (username, "old_account@example.com"):
        login = client.post(
            "/api/auth/login", json={"account": account, "password": TEST_PASSWORD},
        )
        assert login.status_code == 200
        assert login.json()["data"]["user"]["id"] == user.id
    assert client.post(
        "/api/auth/login", json={"account": "old_account", "password": TEST_PASSWORD},
    ).status_code == 401


def test_update_username_duplicate_rejects_entire_patch(
    client: TestClient, db_session: Session,
) -> None:
    _create_user(db_session, "owner")
    _create_user(db_session, "occupied")
    headers = {"Authorization": f"Bearer {_login(client, 'owner')}"}
    resp = client.patch(
        "/api/users/me", json={"username": "occupied", "bio": "must not persist"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 400
    current = client.get("/api/users/me", headers=headers).json()["data"]
    assert current["username"] == "owner"
    assert current["bio"] is None
    assert _login(client, "owner")
    assert _login(client, "occupied")


def test_update_username_unique_constraint_rolls_back(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _create_user(db_session, "owner")
    _create_user(db_session, "occupied")
    headers = {"Authorization": f"Bearer {_login(client, 'owner')}"}
    monkeypatch.setattr(repository, "username_or_email_exists", lambda *args: False)
    resp = client.patch(
        "/api/users/me", json={"username": "occupied", "bio": "must not persist"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 400
    current = client.get("/api/users/me", headers=headers).json()["data"]
    assert current["username"] == "owner"
    assert current["bio"] is None


@pytest.mark.parametrize("username", ["", "ab", "n" * 51])
def test_update_username_invalid_length_rejected(
    client: TestClient, db_session: Session, username: str,
) -> None:
    _create_user(db_session, "owner")
    headers = {"Authorization": f"Bearer {_login(client, 'owner')}"}
    resp = client.patch("/api/users/me", json={"username": username}, headers=headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == 400
    assert client.get("/api/users/me", headers=headers).json()["data"]["username"] == "owner"


@pytest.mark.parametrize("patch", [{"username": "owner"}, {"bio": "new bio"}, {}])
def test_update_username_same_or_omitted_keeps_account(
    client: TestClient, db_session: Session, patch: dict,
) -> None:
    _create_user(db_session, "owner")
    headers = {"Authorization": f"Bearer {_login(client, 'owner')}"}
    resp = client.patch("/api/users/me", json=patch, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["username"] == "owner"
    current = client.get("/api/users/me", headers=headers).json()["data"]
    assert current["username"] == "owner"
    assert current["bio"] == patch.get("bio")


def test_update_profile_without_token(client: TestClient) -> None:
    """未登录不能更新资料。"""
    resp = client.patch("/api/users/me", json={"bio": "test"})
    assert resp.status_code == 401


def test_get_user_public_without_login(client: TestClient, db_session: Session) -> None:
    """未登录可查看用户公开信息，但不含邮箱。"""
    user = _create_user(db_session, "judy")
    resp = client.get(f"/api/users/{user.id}")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["username"] == "judy"
    assert "email" not in data  # 公开接口不返回邮箱
    assert "ban_reason" not in data  # 公开接口不返回封禁原因


def test_get_me_contains_email(client: TestClient, db_session: Session) -> None:
    """本人查看自己的信息包含邮箱。"""
    _create_user(db_session, "heidi")
    token = _login(client, "heidi")
    resp = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["data"]["email"] == "heidi@example.com"


def test_admin_list_users(client: TestClient, db_session: Session) -> None:
    """管理员可以查看用户列表。"""
    _create_user(db_session, "admin1", role="admin")
    _create_user(db_session, "user1")
    _create_user(db_session, "user2")
    token = _login(client, "admin1")
    resp = client.get("/api/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["data"]["total"] == 3
    assert len(resp.json()["data"]["items"]) == 3


def test_student_cannot_list_users(client: TestClient, db_session: Session) -> None:
    """学生不能访问管理员用户列表接口（RBAC边界）。"""
    _create_user(db_session, "student1")
    token = _login(client, "student1")
    resp = client.get("/api/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_admin_list_users_filters(client: TestClient, db_session: Session) -> None:
    """管理员列表支持 keyword/role/status 服务端筛选（管理端契约适配）。"""
    _create_user(db_session, "adminf", role="admin")
    _create_user(db_session, "alice_wang")
    _create_user(db_session, "bob_li", role="teacher")
    _create_user(db_session, "alice_zhou", status="banned")
    token = _login(client, "adminf")
    headers = {"Authorization": f"Bearer {token}"}

    def _usernames(params: dict) -> list[str]:
        resp = client.get("/api/users", params=params, headers=headers)
        assert resp.status_code == 200
        return [u["username"] for u in resp.json()["data"]["items"]]

    # keyword：用户名模糊，大小写敏感按库实现（SQLite LIKE 不区分大小写）
    assert _usernames({"keyword": "alice"}) == ["alice_wang", "alice_zhou"]
    assert _usernames({"keyword": "不存在的人"}) == []
    # role / status：精确筛选
    assert _usernames({"role": "teacher"}) == ["bob_li"]
    assert _usernames({"status": "banned"}) == ["alice_zhou"]
    # 组合筛选：条件取交集
    assert _usernames({"keyword": "alice", "status": "banned"}) == ["alice_zhou"]
    # 非法枚举 → 422 归一为 400
    assert client.get(
        "/api/users", params={"role": "hacker"}, headers=headers
    ).status_code == 400


def test_admin_list_users_filter_beyond_first_page(
    client: TestClient, db_session: Session
) -> None:
    """筛选在服务端生效：目标用户不在第一页也能被筛出（PR 审查指出的本地过滤 bug 回归）。"""
    _create_user(db_session, "adminp", role="admin")
    for i in range(25):
        _create_user(db_session, f"bulk_user_{i:02d}")
    # id 排第 27，page_size=20 时不在第一页
    target = _create_user(db_session, "zoe_hidden", role="teacher")
    token = _login(client, "adminp")
    headers = {"Authorization": f"Bearer {token}"}

    def _usernames(params: dict) -> list[str]:
        resp = client.get("/api/users", params=params, headers=headers)
        assert resp.status_code == 200
        return [u["username"] for u in resp.json()["data"]["items"]]

    # 不筛选时第一页（20 条）确实不含目标用户，证明本地过滤无法命中
    first_page = _usernames({"page": 1, "page_size": 20})
    assert target.username not in first_page
    # keyword 跨页命中
    assert _usernames({"keyword": "zoe", "page_size": 20}) == ["zoe_hidden"]
    # role 跨页命中：25 个学生 + 1 个教师，教师按 id 排最后
    assert _usernames({"role": "teacher", "page_size": 20}) == ["zoe_hidden"]


def test_admin_ban_user_with_reason(client: TestClient, db_session: Session) -> None:
    """管理员封禁用户，封禁原因落库。"""
    _create_user(db_session, "admin2", role="admin")
    target = _create_user(db_session, "baduser")
    token = _login(client, "admin2")
    resp = client.post(
        f"/api/users/{target.id}/ban",
        json={"reason": "违规发言，多次警告无效"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "banned"
    assert data["ban_reason"] == "违规发言，多次警告无效"


def test_banned_user_cannot_login(client: TestClient, db_session: Session) -> None:
    """被封禁用户登录应返回 403。"""
    _create_user(db_session, "banneduser", status="banned")
    resp = client.post(
        "/api/auth/login",
        json={"account": "banneduser", "password": TEST_PASSWORD},
    )
    assert resp.status_code == 403


def test_admin_unban_user_clears_reason(client: TestClient, db_session: Session) -> None:
    """管理员解禁用户，封禁原因被清空。"""
    _create_user(db_session, "admin3", role="admin")
    target = _create_user(db_session, "banned2", status="banned")
    target.ban_reason = "测试封禁原因"
    db_session.commit()
    token = _login(client, "admin3")
    resp = client.post(
        f"/api/users/{target.id}/unban",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "active"
    assert data["ban_reason"] is None


def test_student_cannot_ban(client: TestClient, db_session: Session) -> None:
    """学生不能封禁他人（RBAC核心边界）。"""
    _create_user(db_session, "student2")
    target = _create_user(db_session, "otheruser")
    token = _login(client, "student2")
    resp = client.post(
        f"/api/users/{target.id}/ban",
        json={"reason": "test"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_student_cannot_unban(client: TestClient, db_session: Session) -> None:
    """学生不能解禁他人（RBAC核心边界）。"""
    _create_user(db_session, "student3")
    target = _create_user(db_session, "banned3", status="banned")
    token = _login(client, "student3")
    resp = client.post(
        f"/api/users/{target.id}/unban",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_admin_cannot_ban_another_admin(client: TestClient, db_session: Session) -> None:
    """管理员不能封禁另一个管理员。"""
    _create_user(db_session, "admin4", role="admin")
    target = _create_user(db_session, "admin5", role="admin")
    token = _login(client, "admin4")
    resp = client.post(
        f"/api/users/{target.id}/ban",
        json={"reason": "test"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
