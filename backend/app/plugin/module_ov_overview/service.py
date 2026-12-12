"""总览看板聚合：本地 KPI + OV 分节透传（分节失败降级 None + 错误消息）。

移植自现网 ``app/services/overview_service.py``：响应字段、降级规则与文案一律沿用；
本地 KPI 的表换成 FA 基座的三张表（``tenants``、``ov_user_profile``、``sys_user``），
团队范围的取值经 M3 的 :func:`tenant_scope` 单点口径。
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.core.ov_identity import tenant_scope
from app.modules.system.user.model import UserModel
from app.plugin.module_ov_openviking.client import OpenVikingError
from app.plugin.module_ov_openviking.system import OBSERVER_COMPONENTS, OVSystemAPI
from app.plugin.module_ov_overview.schema import (
    ObserverAggregateOut,
    ObserverComponentOut,
    OverviewSummaryOut,
)
from app.plugin.module_ov_tenant.model import Tenant
from app.plugin.module_ov_user.model import OVUserProfile

logger = logging.getLogger("app.overview")


async def _ov_section(section: str, call: Callable[[], Awaitable[Any]]) -> tuple[Any | None, str | None]:
    """OV 分节调用失败降级为 (None, 错误消息)。

    现网 ``overview_service._ov_section`` 的移植件——刻意不跨模块 import 私有函数，
    保持各服务自包含（降级模式约定：凡需降级必须显式 try/except，不依赖全局 handler）。
    日志只记分节名、路径与状态码。
    """
    try:
        return await call(), None
    except OpenVikingError as exc:
        logger.warning("OV 总览分节降级 section=%s path=%s status=%s", section, exc.path, exc.status_code)
        return None, exc.message


async def build_summary(db: AsyncSession, auth: AuthSchema, ov: OVSystemAPI) -> OverviewSummaryOut:
    """本地 KPI + OV 分节聚合。

    - ``users_*`` 恒为有团队的 OV 用户计数（``ov_user_profile.tenant_id`` 非空；平台管理员
      与无档案用户天然不计入），团队管理员再收窄到本团队；没有所属团队的非超管三个计数
      都是 0（现网语义：scope 的「tenant_id 非空」与「tenant_id == NULL」恒假相与），不是 403；
    - ``tenant_count``/``ov_summary`` 仅平台管理员；团队管理员直接跳过 dashboard_summary
      网络调用（根本不请求，而非请求后丢弃）；
    - ``ov_health`` 全员可见（OVR-2 顶栏全局健康灯）。
    """
    is_admin = auth.user.is_superuser

    tenant_count: int | None = None
    if is_admin:
        tenant_count = await db.scalar(select(func.count()).select_from(Tenant)) or 0

    users_total = users_active = users_disabled = 0
    if is_admin or auth.ov_tenant_id is not None:
        # 团队范围的取值经 M3 的 tenant_scope 单点口径：超管 None（不过滤）、团队管理员本团队。
        # 无团队的非超管不进本分支（见 docstring：计数为 0 而非 tenant_scope 的 403）。
        scope = tenant_scope(auth)
        stmt = (
            select(UserModel.status, UserModel.is_deleted, func.count())
            .select_from(OVUserProfile)
            .join(UserModel, UserModel.id == OVUserProfile.user_id)
            .where(OVUserProfile.tenant_id.isnot(None))
            .group_by(UserModel.status, UserModel.is_deleted)
        )
        if scope is not None:
            stmt = stmt.where(OVUserProfile.tenant_id == scope)
        rows = (await db.execute(stmt)).all()
        for status_value, is_deleted, count in rows:
            users_total += count
            if status_value == 0 and not is_deleted:
                users_active += count
        users_disabled = users_total - users_active

    errors: list[str] = []
    ov_summary: dict[str, Any] | None = None
    if is_admin:
        ov_summary, e1 = await _ov_section("dashboard_summary", ov.dashboard_summary)
        if e1:
            errors.append(e1)
    ov_health, e2 = await _ov_section("health", ov.health)
    if e2:
        errors.append(e2)

    return OverviewSummaryOut(
        tenant_count=tenant_count,
        users_total=users_total,
        users_active=users_active,
        users_disabled=users_disabled,
        ov_summary=ov_summary,
        ov_health=ov_health,
        ov_error="；".join(errors) if errors else None,
    )


async def _observer_component(ov: OVSystemAPI, component: str) -> ObserverComponentOut:
    try:
        data = await ov.observer(component)
    except OpenVikingError as exc:
        # 单组件失败只降级本组件（error 非空 + data None），不影响其余组件
        logger.warning("observer 组件降级 component=%s status=%s", component, exc.status_code)
        return ObserverComponentOut(data=None, error=exc.message)
    return ObserverComponentOut(data=data, error=None)


async def observer_aggregate(ov: OVSystemAPI) -> ObserverAggregateOut:
    """七组件并发聚合（asyncio.gather）。

    单组件超时依赖 OVClient 的全局超时，不另做 per-component timeout（沿用现网判断：
    OV 侧已兜底，Dashboard 侧再设一层只会增加配置面）。
    """
    results = await asyncio.gather(
        *(_observer_component(ov, c) for c in OBSERVER_COMPONENTS)
    )
    return ObserverAggregateOut(components=dict(zip(OBSERVER_COMPONENTS, results, strict=True)))
