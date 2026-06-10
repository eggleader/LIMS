from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import create_access_token, get_current_user, verify_password
from app.db import get_db
from app.models import User, UserProjectGrant
from app.schemas.auth_schemas import ChangePasswordRequest, RegisterRequest
from app.services.auth_account_service import change_password, register_user
from app.services.permission_service import list_accessible_project_ids, user_profile_dict
from sqlalchemy.orm import selectinload

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(User).where(User.username == body.username))
    user = r.scalar_one_or_none()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "用户名或密码错误")
    token = create_access_token({"sub": user.id, "role": user.role})
    return LoginResponse(
        access_token=token,
        user=await _user_response(db, user),
    )


async def _user_response(db, user: User) -> dict:
    from sqlalchemy import select

    profile = user_profile_dict(user)
    grants_r = await db.execute(
        select(UserProjectGrant)
        .where(UserProjectGrant.user_id == user.id)
        .options(selectinload(UserProjectGrant.project))
    )
    grants = [
        {
            "project_id": g.project_id,
            "project_name": g.project.name if g.project else None,
            "can_view": g.can_view,
            "can_import": g.can_import,
            "can_edit": g.can_edit,
            "can_delete": g.can_delete,
        }
        for g in grants_r.scalars().all()
    ]
    profile["grants"] = grants
    profile["accessible_project_ids"] = await list_accessible_project_ids(db, user)
    return profile


@router.get("/me")
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _user_response(db, user)


@router.post("/register", response_model=LoginResponse)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """自助注册（默认角色 user，注册后自动登录）。"""
    u = await register_user(
        db,
        username=body.username,
        password=body.password,
        full_name=body.full_name,
        email=body.email,
    )
    await db.commit()
    await db.refresh(u)
    token = create_access_token({"sub": u.id, "role": u.role})
    return LoginResponse(
        access_token=token,
        user=await _user_response(db, u),
    )


@router.post("/change-password")
async def change_password_api(
    body: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """登录用户修改自己的密码。"""
    await change_password(
        db,
        user,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    await db.commit()
    return {"ok": True, "message": "密码已更新，请使用新密码登录"}
