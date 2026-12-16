"""Admin API 封装：账户、用户、角色、密钥。路径依据 v0.4.13/14 与 v0.5.4 OpenAPI。"""

from typing import Any

from app.plugin.module_ov_openviking.client import OVClient


class OVAdminAPI:
    """OpenViking 管理面 API 薄封装（需使用 root key 客户端）。"""

    def __init__(self, client: OVClient) -> None:
        self.c = client

    # ---------- accounts ----------
    async def list_accounts(self) -> Any:
        """列出全部账户（GET /api/v1/admin/accounts）。"""
        return await self.c.request("GET", "/api/v1/admin/accounts")

    async def create_account(
        self,
        account_id: str,
        admin_user_id: str,
        *,
        seed: str | None = None,
        user_config: dict[str, Any] | None = None,
        settings: dict[str, Any] | None = None,
    ) -> Any:
        """创建账户并初始化管理员用户（POST /api/v1/admin/accounts）。"""
        body: dict[str, Any] = {
            "account_id": account_id,
            "admin_user_id": admin_user_id,
        }
        if seed is not None:
            body["seed"] = seed
        if user_config is not None:
            body["user_config"] = user_config
        if settings is not None:
            body["settings"] = settings
        return await self.c.request("POST", "/api/v1/admin/accounts", json=body)

    async def get_account(self, account_id: str) -> Any:
        """查询单个账户详情（GET /api/v1/admin/accounts/{account_id}）。"""
        return await self.c.request("GET", f"/api/v1/admin/accounts/{account_id}")

    async def delete_account(self, account_id: str) -> Any:
        """删除账户（DELETE /api/v1/admin/accounts/{account_id}）。"""
        return await self.c.request("DELETE", f"/api/v1/admin/accounts/{account_id}")

    async def get_configuration(self, account_id: str) -> Any:
        """查询账户运行配置（GET /api/v1/admin/accounts/{account_id}/configuration）。"""
        return await self.c.request(
            "GET", f"/api/v1/admin/accounts/{account_id}/configuration"
        )

    async def get_settings(self, account_id: str) -> Any:
        """查询账户设置（GET /api/v1/admin/accounts/{account_id}/settings）。"""
        return await self.c.request(
            "GET", f"/api/v1/admin/accounts/{account_id}/settings"
        )

    # ---------- users ----------
    async def list_users(self, account_id: str) -> Any:
        """列出账户下全部用户（GET /api/v1/admin/accounts/{account_id}/users）。"""
        return await self.c.request("GET", f"/api/v1/admin/accounts/{account_id}/users")

    async def register_user(
        self,
        account_id: str,
        user_id: str,
        *,
        role: str = "user",
        seed: str | None = None,
        user_config: dict[str, Any] | None = None,
    ) -> Any:
        """在账户下注册新用户并签发密钥（POST /api/v1/admin/accounts/{account_id}/users）。"""
        body: dict[str, Any] = {"user_id": user_id, "role": role}
        if seed is not None:
            body["seed"] = seed
        if user_config is not None:
            body["user_config"] = user_config
        return await self.c.request(
            "POST", f"/api/v1/admin/accounts/{account_id}/users", json=body
        )

    async def delete_user(self, account_id: str, user_id: str) -> Any:
        """删除账户下用户（DELETE /api/v1/admin/accounts/{account_id}/users/{user_id}）。"""
        return await self.c.request(
            "DELETE", f"/api/v1/admin/accounts/{account_id}/users/{user_id}"
        )

    async def set_role(self, account_id: str, user_id: str, role: str) -> Any:
        """变更账户下用户角色（PUT /api/v1/admin/accounts/{account_id}/users/{user_id}/role）。"""
        return await self.c.request(
            "PUT",
            f"/api/v1/admin/accounts/{account_id}/users/{user_id}/role",
            json={"role": role},
        )

    async def regenerate_key(
        self, account_id: str, user_id: str, *, seed: str | None = None
    ) -> Any:
        """重签用户 API Key（POST /api/v1/admin/accounts/{account_id}/users/{user_id}/key）。"""
        body = {"seed": seed} if seed is not None else None
        return await self.c.request(
            "POST",
            f"/api/v1/admin/accounts/{account_id}/users/{user_id}/key",
            json=body,
        )
