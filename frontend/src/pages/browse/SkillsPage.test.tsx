import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithProviders } from "@/test/utils";
import { AppRoutes } from "@/router/AppRoutes";
import { makeMe, resetAuthMock } from "@mocks/domains/auth";
import { resetHealthMock } from "@mocks/domains/health";
import {
  makeBrowseSkill,
  makeBrowseSkillDetail,
  resetSkillsSearchMock,
  getSkillsSearchRequests,
  setSkillDetailError,
  setSkillDetailPayload,
  setSkillsError,
  setSkillsPayload,
} from "@mocks/domains/browse";
import { resetUsersMock } from "@mocks/domains/users";

// AppLayout 头部渲染当前登录用户名；行内技能名避免同名多匹配。
function renderAt(role: "admin" | "user") {
  localStorage.setItem("ov-dashboard-token", `jwt-${role}`);
  resetAuthMock(role === "admin" ? makeMe({ role: "admin" }) : makeMe({ id: 10, username: "alice", role: "user", tenant_id: 1 }));
  resetHealthMock();
  resetUsersMock();
  return renderWithProviders(<AppRoutes />, { route: "/browse/skills" });
}

describe("SkillsPage", () => {
  beforeEach(() => {
    localStorage.clear();
    resetSkillsSearchMock();
  });

  it("user 角色渲染技能列表：name/description/更新时间容错展示，缺失列显 —", async () => {
    resetSkillsSearchMock([
      makeBrowseSkill({ name: "openviking-memory", description: "读写记忆", updated_at: "2026-11-20T08:00:00Z" }),
      // 容错样本：无 name 有 title、无 description、updated_at 缺失。
      makeBrowseSkill({ name: undefined, title: "经验记忆", description: undefined, updated_at: undefined }),
    ]);
    renderAt("user");

    expect(await screen.findByText("openviking-memory")).toBeInTheDocument();
    expect(screen.getByText("读写记忆")).toBeInTheDocument();
    expect(screen.getByText("2026-11-20 08:00")).toBeInTheDocument();
    // title 回退作为展示名；description 缺失列显示 —。
    expect(screen.getByText("经验记忆")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1);
  });

  it("admin 视角含代看条（user 视角不含）", async () => {
    renderAt("admin");
    expect(await screen.findByTestId("as-user-bar")).toBeInTheDocument();
  });

  it("行详情按钮打开 Drawer：调 skillDetail(include_content&include_source) 并渲染 SKILL.md 内容", async () => {
    resetSkillsSearchMock([makeBrowseSkill({ name: "openviking-memory" })]);
    renderAt("user");
    expect(await screen.findByText("openviking-memory")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "详情" })[0]!);

    const drawer = await screen.findByRole("dialog");
    const detailUrl = new URL(
      getSkillsSearchRequests("GET").find((r) => r.url.includes("/skills/"))?.url ?? "",
    );
    expect(detailUrl.pathname).toBe("/api/v1/browse/skills/openviking-memory");
    expect(detailUrl.searchParams.get("include_content")).toBe("true");
    expect(detailUrl.searchParams.get("include_source")).toBe("true");
    expect(await within(drawer).findByText(/按 SKILL.md 指引使用本技能/)).toBeInTheDocument();
  });

  // F1（B2 评审）：代看视角须随详情请求透传，且切换视角后详情重查。
  it("代看视角切换后打开详情：skillDetail 携带 as_user_id 且视角入 key 重查", async () => {
    resetSkillsSearchMock([makeBrowseSkill({ name: "openviking-memory" })]);
    renderAt("admin");
    expect(await screen.findByText("openviking-memory")).toBeInTheDocument();

    // AsUserBar 选择代看用户：mock users 域默认 alice(id=3, ov_user_id=alice)。
    fireEvent.mouseDown(screen.getByRole("combobox"));
    fireEvent.click(await screen.findByText("alice (alice)"));

    await waitFor(() =>
      expect(
        getSkillsSearchRequests("GET").some((r) => r.url.includes("as_user_id=3")),
      ).toBe(true),
    );

    fireEvent.click(screen.getAllByRole("button", { name: "详情" })[0]!);
    await screen.findByRole("dialog");

    const detailReq = getSkillsSearchRequests("GET")
      .map((r) => new URL(r.url))
      .filter((u) => u.pathname.includes("/skills/openviking-memory"))
      .at(-1)!;
    expect(detailReq.searchParams.get("as_user_id")).toBe("3");
    expect(detailReq.searchParams.get("include_content")).toBe("true");
  });

  // 终审 low（R1）：切回「本人视角」后列表重查且不再携带 as_user_id。
  it("切回本人视角：列表重查且请求不含 as_user_id", async () => {
    resetSkillsSearchMock([makeBrowseSkill({ name: "openviking-memory" })]);
    const view = renderAt("admin");
    expect(await screen.findByText("openviking-memory")).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByRole("combobox"));
    fireEvent.click(await screen.findByText("alice (alice)"));
    await waitFor(() =>
      expect(getSkillsSearchRequests("GET").some((r) => r.url.includes("as_user_id=3"))).toBe(true),
    );

    const listCountWithPerspective = getSkillsSearchRequests("GET").filter(
      (r) => new URL(r.url).pathname === "/api/v1/browse/skills",
    ).length;
    // 清空代看选择 → 回到本人视角（antd Select allowClear 的清除图标在 DOM 中为 .ant-select-clear）。
    const clearIcon = view.container.querySelector(".ant-select-clear") as HTMLElement | null;
    expect(clearIcon).not.toBeNull();
    // rc-select 清除图标以 mousedown 阻止失焦、click 触发 onClear。
    fireEvent.mouseDown(clearIcon!);
    fireEvent.click(clearIcon!);
    // 本人视角缓存命中：代看警示条消失，且不再发出携带旧 as_user_id 的列表请求。
    await waitFor(() => expect(screen.queryByText(/代看模式/)).toBeNull());
    const listReqs = getSkillsSearchRequests("GET").filter(
      (r) => new URL(r.url).pathname === "/api/v1/browse/skills",
    );
    // 切回本人后确实重新查询（视角入 key），且最后一次请求不再携带 as_user_id。
    expect(listReqs.length).toBeGreaterThan(listCountWithPerspective);
    expect(listReqs.at(-1)!.url).not.toContain("as_user_id");
    expect(listReqs.filter((r) => r.url.includes("as_user_id"))).toHaveLength(1);
  });

  it("详情请求失败（OV 409 OV_KEY_MISSING）时 Drawer 内错误降级展示 detail 文案", async () => {
    resetSkillsSearchMock([makeBrowseSkill({ name: "openviking-memory" })]);
    setSkillDetailError(409, {
      detail: "该账号尚未托管 OpenViking key，请联系管理员重签",
      ov_status: 409,
    });
    renderAt("user");
    expect(await screen.findByText("openviking-memory")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "详情" })[0]!);

    const drawer = await screen.findByRole("dialog");
    expect(
      await within(drawer).findByText("该账号尚未托管 OpenViking key，请联系管理员重签"),
    ).toBeInTheDocument();
  });

  it("列表请求失败（OV 403）时页面 Alert 展示错误原文与重试，而非空表假成功", async () => {
    setSkillsError(403, { detail: "普通用户仅可查看本人数据", ov_status: 403 });
    renderAt("user");

    expect(await screen.findByText("普通用户仅可查看本人数据")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重试" })).toBeInTheDocument();
    expect(screen.queryByText("openviking-memory")).toBeNull();
  });

  it("重试成功后列表恢复渲染", async () => {
    setSkillsError(500, { detail: "OV 暂不可用", ov_status: 500 });
    renderAt("user");
    expect(await screen.findByText("OV 暂不可用")).toBeInTheDocument();

    resetSkillsSearchMock([makeBrowseSkill({ name: "openviking-memory" })]);
    fireEvent.click(screen.getByRole("button", { name: "重试" }));

    await waitFor(() => expect(screen.getByText("openviking-memory")).toBeInTheDocument());
  });

  // 真机 v0.5.5 形状（2026-12-11 抓包）：{root_uris, skills:[...], total} 包装需解包渲染。
  it("真机形状 {skills:[...]} 包装：列表正常解包渲染", async () => {
    setSkillsPayload({
      root_uris: ["viking://user/alice/skills", "viking://agent/skills"],
      skills: [makeBrowseSkill({ name: "real-skill", description: "真机技能" })],
      total: 1,
    });
    renderAt("user");
    expect(await screen.findByText("real-skill")).toBeInTheDocument();
    expect(screen.getByText("真机技能")).toBeInTheDocument();
  });

  it("空列表渲染空态占位", async () => {
    resetSkillsSearchMock([]);
    renderAt("user");
    // antd Table 空态本地化文案。
    await waitFor(() =>
      expect(document.querySelector(".ant-empty")).not.toBeNull(),
    );
    expect(screen.queryByRole("button", { name: "详情" })).toBeNull();
  });

  it("详情 Drawer 内容以纯文本预渲染（pre 容器），无 markdown 依赖", async () => {
    resetSkillsSearchMock([makeBrowseSkill({ name: "openviking-memory" })]);
    // F3（B2 评审）：原用例第二次 reset 把注入冲掉；改用 setSkillDetailPayload 注入自定义正文。
    setSkillDetailPayload(
      makeBrowseSkillDetail({
        name: "openviking-memory",
        content: "# 标题\n\n正文 **加粗** 不解析",
      }),
    );
    renderAt("user");
    expect(await screen.findByText("openviking-memory")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "详情" })[0]!);

    const drawer = await screen.findByRole("dialog");
    const pre = await within(drawer).findByText(/# 标题/);
    expect(pre.textContent).toContain("**加粗**");
    expect(pre.tagName).toBe("PRE");
  });

  // F7（B2 评审）：缺少 name 的条目无法定位详情端点，按钮禁用不发请求。
  it("条目缺 name 时详情按钮禁用、不发起详情请求", async () => {
    resetSkillsSearchMock([makeBrowseSkill({ name: undefined, title: "经验记忆" })]);
    renderAt("user");
    expect(await screen.findByText("经验记忆")).toBeInTheDocument();
    const detailButton = screen.getByRole("button", { name: "详情" });
    expect(detailButton).toBeDisabled();
    fireEvent.click(detailButton);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
