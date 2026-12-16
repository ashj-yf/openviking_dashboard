"""控制台与可观测性端点：全局总览、审计、Observer 组件状态。"""

from typing import Any

from app.plugin.module_ov_openviking.client import OVClient

OBSERVER_COMPONENTS = (
    "queue",
    "models",
    "retrieval",
    "system",
    "vikingdb",
    "filesystem",
    "lock",
)


class OVSystemAPI:
    """OpenViking 系统探活、控制台统计与 Observer 可观测性封装。"""

    def __init__(self, client: OVClient) -> None:
        self.c = client

    async def health(self) -> Any:
        """系统健康检查（GET /api/v1/debug/health）。"""
        return await self.c.request("GET", "/api/v1/debug/health")

    async def dashboard_summary(self) -> Any:
        """控制台全局总览（GET /api/v1/console/dashboard/summary）。"""
        return await self.c.request("GET", "/api/v1/console/dashboard/summary")

    async def console_audit(self, params: dict[str, Any] | None = None) -> Any:
        """控制台审计记录（GET /api/v1/console/audit）。"""
        return await self.c.request("GET", "/api/v1/console/audit", params=params)

    async def console_tokens(self, params: dict[str, Any] | None = None) -> Any:
        """Token 用量趋势。

        必填 query 参数 ``start_date``/``end_date``（``YYYY-MM-DD``）经 ``params``
        透传，裸调服务端 400 INVALID_ARGUMENT；可选 ``bucket``（默认 ``day``）与
        ``timezone``（IANA 名，缺省服务端时区）。当前无产品调用方，不在此封装默认日期。
        """
        return await self.c.request("GET", "/api/v1/console/tokens", params=params)

    async def context_commits(self, params: dict[str, Any] | None = None) -> Any:
        """上下文写入热力图。

        必填 query 参数 ``start_date``/``end_date``（``YYYY-MM-DD``）经 ``params``
        透传，裸调服务端 400 INVALID_ARGUMENT；可选 ``bucket``（``hour``/``4h``，
        默认 ``hour``）与 ``timezone``。当前无产品调用方，不在此封装默认日期。
        """
        return await self.c.request(
            "GET", "/api/v1/console/context-commits", params=params
        )

    async def observer(self, component: str) -> Any:
        """查询单个 Observer 组件状态（GET /api/v1/observer/{component}）。

        Args:
            component: 组件名，必须位于 ``OBSERVER_COMPONENTS`` 白名单内。

        Raises:
            ValueError: ``component`` 不在白名单内时抛出。
        """
        if component not in OBSERVER_COMPONENTS:
            raise ValueError(f"未知 observer 组件: {component}")
        return await self.c.request("GET", f"/api/v1/observer/{component}")
