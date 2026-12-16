/**
 * FA 用户页 OV 相关纯函数（D-02）
 *
 * 集中处理请求体清理、行操作禁用判定与 OV 字段展示映射，便于单测覆盖，
 * 避免页面模板内散落角色判断。
 */
import type { UserForm, UserInfo } from "@/api/module_system/user";

/** 提交表单可能携带的响应只读字段（用于判断是否编辑已开通用户） */
type UserFormWithOv = UserForm & { ov_provisioned?: boolean };

function isBlank(value: string | null | undefined): boolean {
  return value == null || value.trim() === "";
}

function normalizeTenantId(value: UserForm["tenant_id"]): number | null {
  if (value === null || value === undefined || (value as unknown) === "") return null;
  return value;
}

/**
 * 按操作者角色清理用户新增/编辑请求体：
 * - admin：保留团队/OV 字段；未选团队时强制普通用户并清理 OV 专属字段；编辑已开通用户不发 tenant_id；
 * - team_admin：不允许提交团队/OV 角色/OV 身份/seed/角色/岗位字段（后端按会话强制本团队）。
 */
export function buildUserPayload(
  form: UserForm,
  actorRole: "admin" | "team_admin" | "user" | undefined
): UserForm {
  const payload: UserForm = { ...form };

  if (actorRole !== "admin") {
    delete payload.tenant_id;
    delete payload.ov_role;
    delete payload.ov_user_id;
    delete payload.seed;
    delete payload.role_ids;
    delete payload.position_ids;
    return payload;
  }

  const provisioned = (form as UserFormWithOv).ov_provisioned === true;
  if (provisioned) {
    delete payload.tenant_id;
  } else {
    const tenantId = normalizeTenantId(form.tenant_id);
    payload.tenant_id = tenantId;
    if (tenantId == null) {
      payload.ov_role = "user";
      delete payload.ov_user_id;
      delete payload.seed;
    }
  }

  if (isBlank(payload.seed)) {
    delete payload.seed;
  }
  if (isBlank(payload.ov_user_id)) {
    delete payload.ov_user_id;
  }
  if (payload.ov_role !== "team_admin" && payload.ov_role !== "user") {
    payload.ov_role = "user";
  }
  return payload;
}

/** 超管 / .env 超管行禁止编辑、删除、重置密码、重签密钥 */
export function isUserActionDisabled(row: UserInfo, _actorRole?: string): boolean {
  return row.is_superuser === true || row.is_env_admin === true;
}

/** 团队展示：tenant_name 优先，其次 account_id，均为空显示 — */
export function formatTeam(row: UserInfo): string {
  return row.tenant_name || row.account_id || "—";
}

/** OV 角色展示：平台管理员优先，其次 OV 角色（admin/team_admin → 团队管理员，user → 普通用户） */
export function formatOvRole(row: UserInfo): string {
  if (row.dashboard_role === "admin" || row.is_superuser === true) return "平台管理员";
  if (row.ov_role === "admin" || row.ov_role === "team_admin") return "团队管理员";
  if (row.ov_role === "user") return "普通用户";
  if (row.dashboard_role === "team_admin") return "团队管理员";
  return "—";
}

/** 开通/密钥状态展示 */
export function formatKeyState(row: UserInfo): string {
  if (!row.ov_provisioned) return "未开通";
  if (row.key_state === "current") return "已开通·正常";
  return "已开通·待签发";
}
