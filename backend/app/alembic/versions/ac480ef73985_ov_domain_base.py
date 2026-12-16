"""OV 领域基座：tenants / ov_user_profile / key_records / audit_logs

Revision ID: ac480ef73985
Revises: a1b2c3d4e5f6
Create Date: 2026-12-12 18:16:05.790367

OV 域的首条随库迁移（M5 / DEC-029）：只创建 4 张 OV 域表及其索引与约束，
两条上游迁移原样保留（DEC-042a）。双方言注意点：

- ``must_change_password`` 的 ``server_default`` 用 ``sa.false()``——它按方言渲染
  （SQLite → ``DEFAULT 0``，PostgreSQL → ``DEFAULT false``）；写成 ``text('0')`` 会被
  PostgreSQL 拒绝（boolean 列不接受整型默认表达式）；
- ``uq_key_record_current`` 是双方言部分唯一索引（DEC-010）：
  ``sqlite_where`` / ``postgresql_where`` 同时声明 ``is_current`` 谓词；
- 不使用 ``batch_alter_table``（本迁移只有建表建索引，无需重建表；
  SQLite 方言的整链离线渲染也会被 batch 需要反射这一点挡住）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ac480ef73985"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("ov_account_id", sa.String(length=128), nullable=False, comment="OpenViking 账户ID"),
        sa.Column("admin_user_id", sa.String(length=128), nullable=False, comment="账户初始管理员的 OV user_id"),
        sa.Column("display_name", sa.String(length=128), nullable=True, comment="展示名"),
        sa.Column("remark", sa.Text(), nullable=True, comment="备注"),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True, comment="最近一次与 OV 对账的时间"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenants")),
    )
    op.create_index(op.f("ix_tenants_ov_account_id"), "tenants", ["ov_account_id"], unique=True)

    op.create_table(
        "audit_logs",
        sa.Column("tenant_id", sa.Integer(), nullable=True, comment="操作者所属团队（冗余列，DEC-033）"),
        sa.Column("actor_user_id", sa.Integer(), nullable=True, comment="操作人（sys_user.id）"),
        sa.Column("actor_name", sa.String(length=64), nullable=False, comment="操作人姓名快照"),
        sa.Column("action", sa.String(length=64), nullable=False, comment="动作（tenant.create / user.key ...）"),
        sa.Column("target_type", sa.String(length=32), nullable=True, comment="目标类型"),
        sa.Column("target_id", sa.String(length=128), nullable=True, comment="目标标识"),
        sa.Column("detail_json", sa.Text(), nullable=True, comment="业务上下文（脱敏后的 JSON）"),
        sa.Column("ip", sa.String(length=64), nullable=True, comment="操作来源 IP"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["sys_user.id"], name=op.f("fk_audit_logs_actor_user_id_sys_user"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_audit_logs_tenant_id_tenants"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
        comment="OV 操作审计日志表",
    )
    op.create_index(op.f("ix_audit_logs_action"), "audit_logs", ["action"], unique=False)
    op.create_index(op.f("ix_audit_logs_actor_user_id"), "audit_logs", ["actor_user_id"], unique=False)
    op.create_index(op.f("ix_audit_logs_tenant_id"), "audit_logs", ["tenant_id"], unique=False)

    op.create_table(
        "key_records",
        sa.Column("tenant_id", sa.Integer(), nullable=False, comment="所属团队ID"),
        sa.Column("user_id", sa.Integer(), nullable=False, comment="签发给哪个看板用户"),
        sa.Column("ov_user_id", sa.String(length=128), nullable=False, comment="OV 侧用户ID"),
        sa.Column("key_kind", sa.String(length=16), nullable=False, comment="key 类型（admin=团队管理员留存 / user）"),
        sa.Column("key_hint", sa.String(length=32), nullable=False, comment="key 前缀提示（绝不含完整明文）"),
        sa.Column("seed_used", sa.Boolean(), nullable=False, comment="key 是否由显式 seed 派生"),
        sa.Column("is_current", sa.Boolean(), nullable=False, comment="是否当前生效"),
        sa.Column("note", sa.Text(), nullable=True, comment="备注"),
        sa.Column("issued_by", sa.Integer(), nullable=True, comment="签发人（sys_user.id）"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["issued_by"], ["sys_user.id"], name=op.f("fk_key_records_issued_by_sys_user"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_key_records_tenant_id_tenants"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["sys_user.id"], name=op.f("fk_key_records_user_id_sys_user"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_key_records")),
        comment="OV 用户 key 签发历史表",
    )
    op.create_index(op.f("ix_key_records_is_current"), "key_records", ["is_current"], unique=False)
    op.create_index(op.f("ix_key_records_tenant_id"), "key_records", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_key_records_user_id"), "key_records", ["user_id"], unique=False)
    # 双方言部分唯一索引（DEC-010）：同一用户至多一条当前生效 key
    op.create_index(
        "uq_key_record_current",
        "key_records",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("is_current"),
        postgresql_where=sa.text("is_current"),
    )

    op.create_table(
        "ov_user_profile",
        sa.Column("user_id", sa.Integer(), nullable=False, comment="看板用户ID（sys_user.id，一对一）"),
        sa.Column("tenant_id", sa.Integer(), nullable=True, comment="所属团队ID"),
        sa.Column("ov_user_id", sa.String(length=128), nullable=True, comment="OV 侧用户ID"),
        sa.Column("ov_role", sa.String(length=32), nullable=True, comment="OV 侧角色（admin/user）"),
        sa.Column("ov_user_key_encrypted", sa.Text(), nullable=True, comment="OV 用户 key 密文（OV_CRYPTO_SECRET 加密留存，绝不落明文）"),
        sa.Column("key_synced_at", sa.DateTime(timezone=True), nullable=True, comment="key 最近一次签发/同步时间"),
        # sa.false() 按方言渲染：SQLite → DEFAULT 0，PostgreSQL → DEFAULT false（跨方言一致）
        sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False, comment="是否须先修改初始密码（跨方言一致：Python 默认值与 server_default 都有）"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_ov_user_profile_tenant_id_tenants"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["sys_user.id"], name=op.f("fk_ov_user_profile_user_id_sys_user"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ov_user_profile")),
        sa.UniqueConstraint("user_id"),
        sa.UniqueConstraint("tenant_id", "ov_user_id", name="uq_tenant_ov_user"),
        comment="OV 用户档案表",
    )
    op.create_index(op.f("ix_ov_user_profile_tenant_id"), "ov_user_profile", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_ov_user_profile_tenant_id"), table_name="ov_user_profile")
    op.drop_table("ov_user_profile")
    op.drop_index("uq_key_record_current", table_name="key_records")
    op.drop_index(op.f("ix_key_records_user_id"), table_name="key_records")
    op.drop_index(op.f("ix_key_records_tenant_id"), table_name="key_records")
    op.drop_index(op.f("ix_key_records_is_current"), table_name="key_records")
    op.drop_table("key_records")
    op.drop_index(op.f("ix_audit_logs_tenant_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_actor_user_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_action"), table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index(op.f("ix_tenants_ov_account_id"), table_name="tenants")
    op.drop_table("tenants")
