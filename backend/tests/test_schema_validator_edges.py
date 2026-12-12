"""用户/JWT/分页 schema 校验边缘。"""

from __future__ import annotations

import pytest

from app.core.base_schema import JWTPayloadSchema, PaginationQueryParam


def test_user_schema_validators() -> None:
    from app.modules.system.user.schema import UserCreateSchema, UserForgetPasswordSchema, UserRegisterSchema, UserUpdateSchema
    with pytest.raises(Exception):
        UserCreateSchema(username="abc", password="Abc123!x", name="n", avatar="ftp://x")
    with pytest.raises(Exception):
        UserCreateSchema(username="abc", password="Abc123!x", name="x" * 33)
    with pytest.raises(Exception):
        UserForgetPasswordSchema(username=" ")
    with pytest.raises(Exception):
        UserForgetPasswordSchema(username="1bad")
    with pytest.raises(Exception):
        UserRegisterSchema(username="1bad", password="Abc123!x")
    assert UserUpdateSchema(username=None, password=None, name=None) is not None
    with pytest.raises(Exception):
        UserUpdateSchema(username="1bad")


def test_base_schema_validators() -> None:
    with pytest.raises(Exception):
        JWTPayloadSchema(sub=" ", exp=1)
    assert PaginationQueryParam(order_by='[{"id":"asc"}]').order_by
    assert PaginationQueryParam(order_by=[{"id": "asc"}]).order_by
    with pytest.raises(Exception):
        PaginationQueryParam(order_by="bad")
    with pytest.raises(Exception):
        PaginationQueryParam(order_by="{}")
    with pytest.raises(Exception):
        PaginationQueryParam(order_by=1)
