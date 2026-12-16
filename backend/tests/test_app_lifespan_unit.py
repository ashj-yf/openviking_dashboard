"""应用 lifespan 启停分支（依赖全部 mock）。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app import lifespan


async def test_lifespan_start_stop() -> None:
    app = SimpleNamespace(state=SimpleNamespace(redis=object()))
    with patch("app.validate_settings"), \
         patch("app.scripts.initialize.InitializeData.init_db", new=AsyncMock()), \
         patch("app.scripts.ov_bootstrap.sync_env_admin", new=AsyncMock()), \
         patch("app.scripts.ov_bootstrap.sync_ov_rbac_on_startup", new=AsyncMock()), \
         patch("app.core.redis_crud.redis_connect", new=AsyncMock()), \
         patch("app.modules.system.params.service.ParamsService.init_cache", new=AsyncMock()), \
         patch("app.modules.system.dict.service.DictDataService.init_cache", new=AsyncMock()), \
         patch("app.core.database.async_engine") as eng, \
         patch("app.console_start", new=MagicMock()) as cs, \
         patch("app.console_end", new=MagicMock()) as ce:
        eng.dispose = AsyncMock()
        async with lifespan(app):
            pass
    assert cs.called and ce.called and eng.dispose.await_count == 1
    # 定时任务模块已裁剪：调度器不再启动，面板须如实展示为未就绪
    assert cs.call_args.kwargs["scheduler_ready"] is False
