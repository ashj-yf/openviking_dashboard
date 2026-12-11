import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { http, HttpResponse } from "msw";
import { server } from "@mocks/server";
import type { ReactNode } from "react";
import { renderWithProviders } from "@/test/utils";
import { AsUserBar } from "@/pages/browse/components/AsUserBar";

function captureUsersList(): Promise<string> {
  return new Promise((resolve) => {
    server.use(
      http.get("*/api/v1/users", ({ request }) => {
        resolve(request.url);
        return HttpResponse.json([
          // ov_user_id 缺省 → 选项标签退化为纯 username（与组件 userOptionLabel 回退一致）。
          { id: 1, username: "root", ov_user_id: null },
          { id: 7, username: "alice", ov_user_id: null },
        ]);
      }),
    );
  });
}

/** AsUserBar 内部 useQuery 需要 QueryClientProvider；本文件 Select 交互用的最小 provider 包装。 */
function BareProviders({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return (
    <ConfigProvider locale={zhCN} button={{ autoInsertSpace: false }}>
      <AntApp>
        <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  );
}

describe("AsUserBar 代看视角切换", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("user 角色不渲染（自助看板无代看入口）", () => {
    renderWithProviders(
      <AsUserBar value={null} onChange={() => {}} view={{ role: "user" }} />,
    );
    expect(screen.queryByTestId("as-user-bar")).toBeNull();
  });

  it("admin 渲染代看条与用户选择器；未选择时无代看 Alert", async () => {
    const usersUrlPromise = captureUsersList();
    renderWithProviders(
      <AsUserBar value={null} onChange={() => {}} view={{ role: "admin" }} />,
    );
    expect(screen.getByTestId("as-user-bar")).toBeInTheDocument();
    // 拉取用户列表填充选择器（usersApi 只 import 不改）。
    const usersUrl = await usersUrlPromise;
    await waitFor(() =>
      expect(new URL(usersUrl).pathname).toBe("/api/v1/users"),
    );
    expect(screen.queryByText(/代看模式/)).toBeNull();
  });

  it("team_admin 同样渲染选择器（后端兜底本团队校验）", async () => {
    const usersUrlPromise = captureUsersList();
    renderWithProviders(
      <AsUserBar value={null} onChange={() => {}} view={{ role: "team_admin" }} />,
    );
    expect(screen.getByTestId("as-user-bar")).toBeInTheDocument();
    const usersUrl = await usersUrlPromise;
    await waitFor(() =>
      expect(new URL(usersUrl).pathname).toBe("/api/v1/users"),
    );
  });

  it("选中用户后 onChange(7) 回传 id；受控回填 value=7 后展示代看警示（id 回显）", async () => {
    const usersUrlPromise = captureUsersList();
    const onChange = vi.fn();
    const view = { role: "admin" as const };
    render(
      <BareProviders>
        <AsUserBar value={null} onChange={onChange} view={view} />
      </BareProviders>,
    );
    const usersUrl = await usersUrlPromise;
    await waitFor(() =>
      expect(new URL(usersUrl).pathname).toBe("/api/v1/users"),
    );

    // jsdom 下 antd Select 不响应点击开合（同 AuditListPage canonical）：mouseDown 打开；
    // 选项内容随 users 查询落地异步出现，等待可见后再点击。
    fireEvent.mouseDown(screen.getAllByRole("combobox")[0]!);
    await waitFor(() =>
      expect(document.querySelectorAll(".ant-select-item-option-content").length).toBeGreaterThan(0),
    );
    // 选项标签随 ov_user_id 有无在 "username" 与 "username (ov_user_id)" 间回退；
    // 夹具 ov_user_id: null → 纯 username。用 title 属性（组件 label 传给 antd title）定位最稳。
    const aliceOption = Array.from(
      document.querySelectorAll<HTMLElement>(".ant-select-item-option"),
    ).find((el) => el.getAttribute("title") === "alice");
    expect(aliceOption).toBeDefined();
    fireEvent.click(aliceOption!.querySelector(".ant-select-item-option-content")!);

    await waitFor(() => expect(onChange).toHaveBeenCalledWith(7));

    // 父组件受控回填 value 后，代看 Alert 展示目标 id。
    renderWithProviders(<AsUserBar value={7} onChange={onChange} view={view} />);
    expect(screen.getByText(/代看模式/)).toBeInTheDocument();
    expect(screen.getByText(/正在查看用户 7 的数据/)).toBeInTheDocument();
  });

  it("清空选择回传 null（退出代看）", async () => {
    const usersUrlPromise = captureUsersList();
    const onChange = vi.fn();
    renderWithProviders(
      <AsUserBar value={7} onChange={onChange} view={{ role: "admin" }} />,
    );
    const usersUrl = await usersUrlPromise;
    await waitFor(() =>
      expect(new URL(usersUrl).pathname).toBe("/api/v1/users"),
    );
    expect(screen.getByText(/正在查看用户 7 的数据/)).toBeInTheDocument();

    // antd Select allowClear：清除控件在 hover 后可交互；rc-select 在 mousedown 上处理清除。
    const combobox = screen.getAllByRole("combobox")[0]!;
    fireEvent.mouseEnter(combobox);
    const clear = document.querySelector(".ant-select-clear");
    expect(clear).not.toBeNull();
    fireEvent.mouseDown(clear!);
    fireEvent.click(clear!);

    await waitFor(() => expect(onChange).toHaveBeenCalledWith(null));
  });
});
