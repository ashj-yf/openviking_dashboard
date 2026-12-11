import { Alert, Select, Space, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { qk } from "@/api/query-keys";
import { userApi, type UserListItem } from "@/api/users";

/**
 * 代看视角切换条（B2 独占创建，B3 按同一约定复用 import，勿复制重写）。
 *
 * - admin/team_admin 可见；user 不渲染（自助看板无代看入口）；
 * - admin 可选任意用户；team_admin 选项同为全量用户列表，越权由后端 403 兜底
 *   （BROWSE_FORBIDDEN 语义文案，页面错误位直接展示）；
 * - 受控组件：value = 被看用户 id（null = 本人视角），onChange 交由页面写入
 *   TanStack Query key，key 变化自动失效重查（页面无需手动 invalidate）；
 * - 代看激活时顶部黄色警示：逐条审计（browse.impersonate）。
 */

export interface AsUserView {
  role: string | undefined;
}

interface AsUserBarProps {
  /** 当前代看目标用户 id；null 表示本人视角。 */
  value: number | null;
  onChange: (id: number | null) => void;
  /** 当前登录者角色（useAuth().me?.role 由页面传入，保持组件无路由依赖）。 */
  view: AsUserView;
}

/** 兼容历史会话快照缺 username 的防御分支；无 username 不参与下拉选项。 */
function userOptionLabel(user: UserListItem): string {
  const username = typeof user.username === "string" ? user.username : "";
  const ovUserId = typeof user.ov_user_id === "string" ? user.ov_user_id : "";
  return ovUserId ? `${username} (${ovUserId})` : username;
}

export function AsUserBar({ value, onChange, view }: AsUserBarProps) {
  const isManager = view.role === "admin" || view.role === "team_admin";
  const usersQuery = useQuery({
    queryKey: qk.users({ tenant_id: null, keyword: null }),
    queryFn: () => userApi.list(),
    enabled: isManager,
  });

  if (!isManager) return null;

  const options = (usersQuery.data ?? []).map((user) => ({
    value: user.id,
    label: userOptionLabel(user),
  }));

  return (
    <Space data-testid="as-user-bar" style={{ marginBottom: 16 }} wrap>
      <Typography.Text type="secondary">视角</Typography.Text>
      <Select
        style={{ minWidth: 220 }}
        placeholder="本人视角"
        allowClear
        value={value ?? undefined}
        options={options}
        loading={usersQuery.isLoading}
        onChange={(next) => onChange(typeof next === "number" ? next : null)}
        notFoundContent="暂无可代看用户"
      />
      {value !== null && (
        <Alert
          type="warning"
          showIcon
          message={`代看模式：正在查看用户 ${value} 的数据，操作将逐条审计`}
        />
      )}
    </Space>
  );
}
