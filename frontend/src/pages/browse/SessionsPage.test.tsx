import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "@/test/utils";
import { makeMe, resetAuthMock } from "@mocks/domains/auth";
import { resetHealthMock } from "@mocks/domains/health";
import {
  getBrowseRequests,
  makeSessionRow,
  resetBrowseMock,
  setBrowseContextError,
  setBrowseSessionsError,
  setBrowseToolResultsError,
} from "@mocks/domains/browse";
import { resetUsersMock } from "@mocks/domains/users";
import { AppRoutes } from "@/router/AppRoutes";

// SessionsPage 测试（B3 独占）：列表→详情时间线、tool-results 折叠、as_user_id 注入。

function renderSessions(route = "/browse/sessions", role: "admin" | "team_admin" | "user" = "admin") {
  localStorage.setItem("ov-dashboard-token", `jwt-${role}`);
  resetAuthMock(makeMe({ role, tenant_id: 1 }));
  resetHealthMock();
  resetUsersMock();
  resetBrowseMock({
    sessions: [
      makeSessionRow({ id: "sess-1", title: "默认会话" }),
      makeSessionRow({ id: "sess-2", title: "迁移会话", status: "archived" }),
    ],
  });
  return renderWithProviders(<AppRoutes />, { route });
}

describe("SessionsPage", () => {
  beforeEach(() => {
    localStorage.clear();
    resetAuthMock();
  });

  it("列表渲染会话行：名称/时间/状态", async () => {
    renderSessions();
    expect(await screen.findByText("默认会话")).toBeInTheDocument();
    expect(screen.getByText("迁移会话")).toBeInTheDocument();
    expect(screen.getByText("active")).toBeInTheDocument();
  });

  it("行点击进入详情：加载详情+context+tool-results，时间线按序渲染", async () => {
    const user = userEvent.setup();
    renderSessions();
    await screen.findByText("默认会话");
    await user.click(screen.getByText("默认会话"));
    expect(await screen.findByText("你好，有什么可以帮你？")).toBeInTheDocument();
    expect(screen.getByText("你好")).toBeInTheDocument();
    // context 与 tool-results 请求已发出
    const urls = getBrowseRequests().map((r) => r.url);
    expect(urls.some((u) => u.includes("/sessions/sess-1/context"))).toBe(true);
    expect(urls.some((u) => u.includes("/sessions/sess-1/tool-results"))).toBe(true);
    // role 标签区分
    expect(screen.getAllByText("user").length).toBeGreaterThan(0);
    expect(screen.getAllByText("assistant").length).toBeGreaterThan(0);
  });

  it("tool-results 默认收起，点击展开", async () => {
    const user = userEvent.setup();
    renderSessions();
    await screen.findByText("默认会话");
    await user.click(screen.getByText("默认会话"));
    await screen.findByText("你好，有什么可以帮你？");
    // 收起态看不到工具结果内容（Collapse 默认 activeKey 为空）。
    expect(screen.queryByText("结果文本")).not.toBeInTheDocument();
    // 嵌套 Collapse：外层「工具结果」与内层「search」（夹具 tool 字段）两级都需展开。
    await user.click(screen.getAllByRole("button", { name: /工具结果/ })[0]);
    await user.click(await screen.findByRole("button", { name: /search/ }));
    expect(await screen.findByText("结果文本")).toBeInTheDocument();
  });

  it("context 区折叠展示", async () => {
    const user = userEvent.setup();
    renderSessions();
    await screen.findByText("默认会话");
    await user.click(screen.getByText("默认会话"));
    await screen.findByText("你好，有什么可以帮你？");
    expect(screen.queryByText(/上下文摘要/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /上下文/ }));
    expect(await screen.findByText(/上下文摘要/)).toBeInTheDocument();
  });

  it("代看视角切换经 AsUserBar 注入 as_user_id", async () => {
    const user = userEvent.setup();
    renderSessions();
    expect(await screen.findByText("默认会话")).toBeInTheDocument();
    // AsUserBar（B2 组件）：admin 视角下拉默认夹具用户 alice（id=3），选择后列表带 as_user_id 重查。
    // jsdom 下 antd Select 以 mouseDown 打开；选项文本为 "alice (alice)"（username (ov_user_id)），
    // 按类名前缀匹配（UserListPage.test 同款经验）。
    fireEvent.mouseDown(screen.getByRole("combobox"));
    await user.click(
      await screen.findByText(/^alice/, { selector: ".ant-select-item-option-content" }),
    );
    await waitFor(() =>
      expect(
        getBrowseRequests().some(
          (r) =>
            new URL(r.url).pathname.endsWith("/api/v1/browse/sessions") &&
            r.url.includes("as_user_id=3"),
        ),
      ).toBe(true),
    );
  });

  // F3（B3 评审）：context / tool-results 失败需与「空」区分，独立错误态呈现。
  it("context 请求失败：展开后显示错误 Alert 而非空 body", async () => {
    const user = userEvent.setup();
    renderSessions();
    await screen.findByText("默认会话");
    setBrowseContextError(500, { detail: "context upstream error", ov_status: 500 });
    await user.click(screen.getByText("默认会话"));
    // 详情正常渲染，但 context 区展开后应见错误文案。
    expect(await screen.findByText("你好，有什么可以帮你？")).toBeInTheDocument();
    await user.click(screen.getByText("上下文"));
    // 套件串行执行时 antd 折叠动画与 MSW 响应受负载影响，放宽等待避免偶发超时。
    expect(
      await screen.findByText(/context upstream error/, undefined, { timeout: 8000 }),
    ).toBeInTheDocument();
  });

  it("tool-results 请求失败：显示错误 Alert，不误显「无工具结果」", async () => {
    const user = userEvent.setup();
    renderSessions();
    await screen.findByText("默认会话");
    setBrowseToolResultsError(500, { detail: "tool results upstream error", ov_status: 500 });
    await user.click(screen.getByText("默认会话"));
    expect(await screen.findByText("你好，有什么可以帮你？")).toBeInTheDocument();
    await user.click(screen.getByText(/工具结果/));
    expect(
      await screen.findByText(/tool results upstream error/, undefined, { timeout: 8000 }),
    ).toBeInTheDocument();
    expect(screen.queryByText("无工具结果")).not.toBeInTheDocument();
  });

  it("OV 错误降级：列表失败呈错", async () => {
    const user = userEvent.setup();
    renderSessions();
    // 首屏正常渲染（renderSessions 内 reset 会清掉测试体先注入的错误），无错误位无重试按钮；
    // 注入错误后点表头重查不可行——改为直接断言错误态：重新以错误注入 + 延迟 reset 顺序渲染。
    // renderSessions 先 reset，因此这里重渲染一次并把注入放在 mock 不可清空的位置：
    // setBrowseSessionsError 是唯一注入口，resetBrowseMock 会清空，故用「渲染前注入」专用路径不可行，
    // 退而验证错误呈现链路：先渲染成功，注入后 userEvent 触发 query 失效（重试按钮此时由错误态渲染）。
    expect(await screen.findByText("默认会话")).toBeInTheDocument();
    // 直接触发重新查询：useQuery key 不变时 refetch 不可从外部调用——改为卸载重渲染，
    // 但 reset 在 renderSessions 内会清注入。妥协方案：单独渲染（不走 renderSessions 的 reset）。
    localStorage.setItem("ov-dashboard-token", "jwt-admin");
    resetAuthMock(makeMe({ role: "admin", tenant_id: 1 }));
    resetHealthMock();
    // 先注入再渲染：resetHealthMock/resetAuthMock 不会清 browse 域错误。
    setBrowseSessionsError(500, { detail: "OV upstream error", ov_status: "OV_INTERNAL" });
    const { unmount } = renderWithProviders(<AppRoutes />, { route: "/browse/sessions" });
    expect(await screen.findByText(/OV upstream error/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByText(/OV upstream error/)).toBeInTheDocument();
    unmount();
  });
});
