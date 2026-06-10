from __future__ import annotations

from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str | None = None
    email: str | None = None
    role: str = "user"
    is_active: bool = True


class UserUpdate(BaseModel):
    username: str | None = Field(None, min_length=2, max_length=64)
    full_name: str | None = None
    email: str | None = None
    role: str | None = None
    is_active: bool | None = None
    password: str | None = Field(None, min_length=6, max_length=128)


class ProjectGrantItem(BaseModel):
    project_id: str
    can_view: bool = True
    can_import: bool = False
    can_edit: bool = False
    can_delete: bool = False


class UserGrantsSet(BaseModel):
    grants: list[ProjectGrantItem]


class ProjectAdminUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=128)
    description: str | None = None
    color: str | None = None
