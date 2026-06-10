"""Root 后台：用户、项目、授权。"""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import hash_password
from app.models import AuditLog, Project, User, UserProjectGrant
from app.services.bootstrap_grants import ensure_view_grants_for_user
from app.services.permission_service import (
    ROLE_ADMIN,
    ROLE_ROOT,
    ROLE_USER,
    ROLE_VIEWER,
    is_root,
    normalize_role,
)
from app.services.project_service import PROJECT_COLORS, _project_dict, create_project


def _user_dict(u: User, grant_count: int = 0) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "full_name": u.full_name,
        "email": u.email,
        "role": normalize_role(u.role),
        "is_active": u.is_active,
        "grant_count": grant_count,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "updated_at": u.updated_at.isoformat() if u.updated_at else None,
    }


def _grant_dict(g: UserProjectGrant) -> dict:
    return {
        "id": g.id,
        "user_id": g.user_id,
        "project_id": g.project_id,
        "project_name": g.project.name if g.project else None,
        "can_view": g.can_view,
        "can_import": g.can_import,
        "can_edit": g.can_edit,
        "can_delete": g.can_delete,
    }


def _normalize_email(email: str | None) -> str | None:
    if email is None:
        return None
    s = str(email).strip()
    return s if s else None


async def log_audit(
    db: AsyncSession,
    actor_id: str | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    detail: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=detail,
        )
    )


async def list_users(db: AsyncSession) -> list[dict]:
    r = await db.execute(
        select(User, func.count(UserProjectGrant.id))
        .outerjoin(UserProjectGrant, UserProjectGrant.user_id == User.id)
        .group_by(User.id)
        .order_by(User.username)
    )
    return [_user_dict(u, cnt) for u, cnt in r.all()]


async def create_user(db: AsyncSession, data: dict, actor_id: str) -> User:
    role = normalize_role(data.get("role", ROLE_USER))
    if role == ROLE_ROOT:
        raise HTTPException(400, "不能通过界面创建 root，请使用初始化账号")
    username = data["username"].strip()
    existing = await db.execute(select(User).where(User.username == username))
    if existing.scalar_one_or_none():
        raise HTTPException(409, f"用户名已存在: {username}")
    email = _normalize_email(data.get("email"))
    if email:
        dup_email = await db.execute(select(User).where(User.email == email))
        if dup_email.scalar_one_or_none():
            raise HTTPException(409, f"邮箱已被使用: {email}")
    u = User(
        username=username,
        password_hash=hash_password(data["password"]),
        full_name=data.get("full_name") or username,
        email=email,
        role=role,
        is_active=data.get("is_active", True),
    )
    db.add(u)
    await db.flush()
    await ensure_view_grants_for_user(db, u.id, u.role)
    await log_audit(db, actor_id, "user.create", "user", u.id, {"username": u.username, "role": role})
    return u


async def update_user(db: AsyncSession, user_id: str, data: dict, actor_id: str) -> User:
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "用户不存在")
    if is_root(u) and data.get("role") and normalize_role(data["role"]) != ROLE_ROOT:
        raise HTTPException(400, "不能修改 root 用户角色")
    if data.get("username") and data["username"].strip() != u.username:
        new_name = data["username"].strip()
        dup = await db.execute(select(User).where(User.username == new_name, User.id != user_id))
        if dup.scalar_one_or_none():
            raise HTTPException(409, f"用户名已存在: {new_name}")
        u.username = new_name
    if "full_name" in data:
        u.full_name = data["full_name"]
    if "email" in data:
        email = _normalize_email(data["email"])
        if email:
            dup_email = await db.execute(
                select(User).where(User.email == email, User.id != user_id)
            )
            if dup_email.scalar_one_or_none():
                raise HTTPException(409, f"邮箱已被使用: {email}")
        u.email = email
    if "role" in data and data["role"]:
        new_role = normalize_role(data["role"])
        if new_role == ROLE_ROOT and not is_root(u):
            raise HTTPException(400, "不能提升为 root")
        u.role = new_role
    if "is_active" in data:
        u.is_active = bool(data["is_active"])
    if data.get("password"):
        u.password_hash = hash_password(data["password"])
    u.updated_at = datetime.utcnow()
    await log_audit(db, actor_id, "user.update", "user", u.id, data)
    return u


async def delete_user(db: AsyncSession, user_id: str, actor_id: str) -> None:
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "用户不存在")
    if is_root(u):
        raise HTTPException(400, "不能删除 root 用户")
    await db.delete(u)
    await log_audit(db, actor_id, "user.delete", "user", user_id, {"username": u.username})


async def list_user_grants(db: AsyncSession, user_id: str) -> list[dict]:
    r = await db.execute(
        select(UserProjectGrant)
        .where(UserProjectGrant.user_id == user_id)
        .options(selectinload(UserProjectGrant.project))
    )
    return [_grant_dict(g) for g in r.scalars().all()]


async def set_user_grants(
    db: AsyncSession, user_id: str, grants: list[dict], actor_id: str
) -> list[dict]:
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "用户不存在")
    if is_root(u) or normalize_role(u.role) == ROLE_ADMIN:
        raise HTTPException(400, "全局管理员无需项目授权（已拥有全部项目权限）")
    await db.execute(delete(UserProjectGrant).where(UserProjectGrant.user_id == user_id))
    out: list[UserProjectGrant] = []
    for item in grants:
        pid = item.get("project_id")
        if not pid:
            continue
        p = await db.get(Project, pid)
        if not p:
            continue
        g = UserProjectGrant(
            user_id=user_id,
            project_id=pid,
            can_view=bool(item.get("can_view", True)),
            can_import=bool(item.get("can_import", False)),
            can_edit=bool(item.get("can_edit", False)),
            can_delete=bool(item.get("can_delete", False)),
        )
        db.add(g)
        out.append(g)
    await db.flush()
    for g in out:
        await db.refresh(g, ["project"])
    await log_audit(db, actor_id, "user.grants.set", "user", user_id, {"count": len(out)})
    return [_grant_dict(g) for g in out]


async def list_all_grants_matrix(db: AsyncSession) -> dict:
    users_r = await db.execute(select(User).order_by(User.username))
    users = users_r.scalars().all()
    projects_r = await db.execute(select(Project).order_by(Project.name))
    projects = [_project_dict(p) for p in projects_r.scalars().all()]
    grants_r = await db.execute(select(UserProjectGrant))
    grants = {f"{g.user_id}:{g.project_id}": _grant_dict(g) for g in grants_r.scalars().all()}
    return {
        "users": [_user_dict(u, 0) for u in users if not is_root(u) and normalize_role(u.role) != ROLE_ADMIN],
        "projects": projects,
        "grants": grants,
    }


async def admin_list_projects(db: AsyncSession) -> list[dict]:
    r = await db.execute(select(Project).order_by(Project.name))
    return [_project_dict(p) for p in r.scalars().all()]


async def admin_update_project(db: AsyncSession, project_id: str, data: dict, actor_id: str) -> Project:
    p = await db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "项目不存在")
    if data.get("name"):
        p.name = str(data["name"]).strip()
    if "description" in data:
        p.description = data["description"]
    if data.get("color"):
        p.color = data["color"]
    await log_audit(db, actor_id, "project.update", "project", p.id, data)
    return p


async def admin_delete_project(db: AsyncSession, project_id: str, actor_id: str) -> None:
    p = await db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "项目不存在")
    await db.delete(p)
    await log_audit(db, actor_id, "project.delete", "project", project_id, {"name": p.name})


async def list_audit_logs(db: AsyncSession, limit: int = 100) -> list[dict]:
    r = await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return [
        {
            "id": a.id,
            "user_id": a.user_id,
            "action": a.action,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "detail": a.detail,
            "created_at": a.created_at.isoformat(),
        }
        for a in r.scalars().all()
    ]
