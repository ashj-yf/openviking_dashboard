"""sys_user.name 容量放宽 varchar(32) → varchar(64)（DEC-058 ②A，M5 修复轮 1）

现网 ``dashboard_users`` 没有 name 列、显示名即 username；团队管理员的初始登录名
（最长 64，见 ``TenantCreateRequest.admin_username``）会以同值写入 ``sys_user.name``，
M19 搬迁现网数据时同样要写入此列——32 宽度在 PostgreSQL 上会触发
``StringDataRightTruncation``（控制器冻结区豁免：一行容量适配，不构成对冻结原则的放松）。

双方言：
- PostgreSQL：``ALTER COLUMN name TYPE varchar(64)``；
- SQLite：不强制 varchar 长度，且对被多表外键引用的 sys_user 做 batch 重建得不偿失，
  本分支保持链路一致（revision 正常推进）而不改写 DDL；真实 SQLite 库由 bootstrap
  按当前模型 create_all，无历史 32 宽度需要迁移。

downgrade 在 PostgreSQL 上按 32 收窄：若已存在超长 name 数据会因截断失败——
属于刻意保守（宁fail不静默丢数据）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7c3e9f2a8d1"
down_revision: str | None = "ac480ef73985"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column(
            "sys_user",
            "name",
            existing_type=sa.String(length=32),
            type_=sa.String(length=64),
            existing_nullable=False,
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column(
            "sys_user",
            "name",
            existing_type=sa.String(length=64),
            type_=sa.String(length=32),
            existing_nullable=False,
        )
