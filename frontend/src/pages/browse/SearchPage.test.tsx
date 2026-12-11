import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { renderWithProviders, makeQueryClient } from "@/test/utils";
import { AppRoutes } from "@/router/AppRoutes";
import { SearchPage } from "@/pages/browse/SearchPage";
import { AuthProvider } from "@/auth/auth-context";
import { makeMe, resetAuthMock } from "@mocks/domains/auth";
import { resetHealthMock } from "@mocks/domains/health";
import {
  getSkillsSearchRequests,
  makeFindHit,
  makeGlobHit,
  makeGrepHit,
  resetSkillsSearchMock,
  setFindError,
  setFindPayload,
  setGlobPayload,
  setGrepPayload,
} from "@mocks/domains/browse";
import { resetUsersMock } from "@mocks/domains/users";

function renderAt(role: "admin" | "user") {
  localStorage.setItem("ov-dashboard-token", `jwt-${role}`);
  resetAuthMock(
    role === "admin"
      ? makeMe({ role: "admin" })
      : makeMe({ id: 10, username: "alice", role: "user", tenant_id: 1 }),
  );
  resetHealthMock();
  resetUsersMock();
  return renderWithProviders(<AppRoutes />, { route: "/browse/search" });
}

function lastCaptured(): { url: string; body: unknown } | undefined {
  return getSkillsSearchRequests("POST").at(-1);
}

describe("SearchPage", () => {
  beforeEach(() => {
    localStorage.clear();
    resetSkillsSearchMock();
  });

  it("语义 find 模式：输入 query 提交 → POST /search/find 携带 body {query}", async () => {
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "看板计划" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    await waitFor(() => {
      const captured = lastCaptured();
      expect(captured).toBeDefined();
      expect(new URL(captured!.url).pathname).toBe("/api/v1/browse/search/find");
      expect(captured!.body).toEqual({ query: "看板计划" });
    });
    // 结果渲染：默认夹具 results 容器。
    expect(await screen.findByText("BRW 看板计划")).toBeInTheDocument();
    expect(screen.getByText("viking://resources/docs/plan.md")).toBeInTheDocument();
  });

  it("三模式切换：grep/glob 模式显示必填 uri 输入（默认 viking://resources）", async () => {
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });
    expect(screen.queryByPlaceholderText("检索范围 uri")).toBeNull();

    fireEvent.click(screen.getByRole("radio", { name: /内容 grep/ }));
    // F3（B2 评审）：用例名声明「默认 viking://resources」，此处补实断言。
    expect(screen.getByPlaceholderText("检索范围 uri")).toHaveValue("viking://resources");
    expect(screen.getByPlaceholderText("内容 grep 关键词")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("radio", { name: /文件名 glob/ }));
    expect(screen.getByPlaceholderText("文件名 glob 模式")).toBeInTheDocument();
  });

  it("grep/glob 模式 uri 缺 viking:// 前缀：内联错误且不发请求", async () => {
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.click(screen.getByRole("radio", { name: /文件名 glob/ }));
    fireEvent.change(screen.getByPlaceholderText("检索范围 uri"), {
      target: { value: "resources/docs" },
    });
    fireEvent.change(screen.getByPlaceholderText("文件名 glob 模式"), {
      target: { value: "**/*.md" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    expect(await screen.findByText("uri 须以 viking:// 开头")).toBeInTheDocument();
    expect(getSkillsSearchRequests("POST")).toHaveLength(0);
  });

  it("glob 模式合法 uri 提交：POST /search/glob body {pattern, uri}", async () => {
    setGlobPayload({ files: [makeGlobHit({ uri: "viking://resources/a/b.md" })] });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.click(screen.getByRole("radio", { name: /文件名 glob/ }));
    fireEvent.change(screen.getByPlaceholderText("检索范围 uri"), {
      target: { value: "viking://resources" },
    });
    fireEvent.change(screen.getByPlaceholderText("文件名 glob 模式"), {
      target: { value: "**/*.md" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    await waitFor(() => {
      const captured = lastCaptured();
      expect(captured).toBeDefined();
      expect(new URL(captured!.url).pathname).toBe("/api/v1/browse/search/glob");
      expect(captured!.body).toEqual({ pattern: "**/*.md", uri: "viking://resources" });
    });
    // title 回退取 uri，与路径列同文本 → 至少出现一次即可（getAllByText）。
    await waitFor(() =>
      expect(screen.getAllByText("viking://resources/a/b.md").length).toBeGreaterThanOrEqual(1),
    );
  });

  it("grep 模式提交：POST /search/grep，命中列表渲染行号与片段", async () => {
    setGrepPayload({ matches: [makeGrepHit({ uri: "viking://resources/x.md", line: 3, content: "目标行" })] });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.click(screen.getByRole("radio", { name: /内容 grep/ }));
    fireEvent.change(screen.getByPlaceholderText("检索范围 uri"), {
      target: { value: "viking://resources" },
    });
    fireEvent.change(screen.getByPlaceholderText("内容 grep 关键词"), {
      target: { value: "目标" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    await waitFor(() => {
      const captured = lastCaptured();
      expect(captured).toBeDefined();
      expect(new URL(captured!.url).pathname).toBe("/api/v1/browse/search/grep");
      expect(captured!.body).toEqual({ pattern: "目标", uri: "viking://resources" });
    });
    expect(await screen.findByText("目标行")).toBeInTheDocument();
  });

  it("结果条目点击跳转 /browse/resources?uri=<path>（B4 收口联通；跳转参数被测试锁定）", async () => {
    // 不走 AppRoutes（B3 页面收口未定）：用探针路由锁定跳转目标与 query 拼接。
    const probe = vi.fn();
    function ProbeWithCapture() {
      const location = useLocation();
      probe(location.pathname + location.search);
      return <span data-testid="probe">PROBE</span>;
    }
    render(
      <MemoryRouter initialEntries={["/browse/search"]}>
        <QueryClientProvider client={makeQueryClient()}>
          <AuthProvider>
            <Routes>
              <Route path="/browse/search" element={<SearchPage />} />
              <Route path="/browse/resources" element={<ProbeWithCapture />} />
            </Routes>
          </AuthProvider>
        </QueryClientProvider>
      </MemoryRouter>,
    );
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "看板" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    const hit = await screen.findByText("viking://resources/docs/plan.md");
    fireEvent.click(hit);

    await waitFor(() =>
      expect(probe).toHaveBeenCalledWith(
        "/browse/resources?uri=viking%3A%2F%2Fresources%2Fdocs%2Fplan.md",
      ),
    );
  });

  it("as_user_id 注入：admin 选择代看后提交 find，query 携带被选用户 id", async () => {
    renderAt("admin");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    // AsUserBar：mouseDown 打开选择器；选项内容随 users 查询落地异步出现（同 AsUserBar.test canonical）。
    // 走默认 userHandlers 夹具（resetUsersMock → makeUser id=3 alice），断言与其 id 对齐。
    fireEvent.mouseDown(screen.getAllByRole("combobox")[0]!);
    await waitFor(() =>
      expect(
        document.querySelectorAll(".ant-select-item-option-content").length,
      ).toBeGreaterThan(0),
    );
    // 选项定位：antd option 的 title 属性 = label 全文。默认夹具 makeUser 带 ov_user_id "alice"
    // → userOptionLabel 产出 "alice (alice)"；按 title 前缀匹配，与后缀形态解耦。
    const aliceOption = document
      Array.from(document.querySelectorAll<HTMLElement>(".ant-select-item-option"))
      .find((el) => (el.getAttribute("title") ?? "").startsWith("alice"));
    expect(aliceOption).toBeDefined();
    fireEvent.click(aliceOption!.querySelector(".ant-select-item-option-content")!);

    await waitFor(() => expect(screen.getByText(/代看模式/)).toBeInTheDocument());

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "看板" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    await waitFor(() => {
      const captured = lastCaptured();
      expect(captured).toBeDefined();
      expect(new URL(captured!.url).searchParams.get("as_user_id")).toBe("3");
    });
  });

  // 真机 v0.5.5 find 形状（2026-12-11 抓包）：按 context_type 分组 {resources, skills, memories}。
  it("真机形状 find 分组响应：resources/skills 命中平铺渲染并标注个人空间", async () => {
    setFindPayload({
      memories: [],
      resources: [
        {
          context_type: "resource",
          uri: "viking://user/brwadmin/.abstract.md",
          level: 0,
          score: 0.7029963731765747,
          abstract: "User scope. Stores user's long-term memory.",
          tags: [],
        },
      ],
      skills: [
        {
          context_type: "skill",
          uri: "viking://user/brwadmin/skills/.overview.md",
          level: 1,
          score: 0.6981397867202759,
          abstract: "User skill registry.",
          tags: [],
        },
      ],
    });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });
    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "memory" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    // 无 title 命中以 uri 兼作标题与路径，故同一 uri 出现 ≥1 次即可（不断言唯一）。
    expect(
      (await screen.findAllByText("viking://user/brwadmin/.abstract.md")).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText("viking://user/brwadmin/skills/.overview.md").length,
    ).toBeGreaterThan(0);
    // 两条命中均属个人空间 → 两个「个人空间」Tag。
    expect(screen.getAllByText("个人空间")).toHaveLength(2);
    // 分数渲染（真机浮点保留 4 位）。
    expect(screen.getByText("0.7030")).toBeInTheDocument();
  });

  // F3（B2 评审）：高级参数须真正进入请求 body。
  it("find 高级参数：limit/score_threshold 进入 body", async () => {
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });
    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "记忆" },
    });
    fireEvent.click(screen.getByRole("button", { name: /高级选项/ }));
    fireEvent.change(screen.getByPlaceholderText("limit"), { target: { value: "5" } });
    fireEvent.change(screen.getByPlaceholderText("score_threshold"), {
      target: { value: "0.5" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    await waitFor(() => {
      const call = getSkillsSearchRequests("POST").find((r) => r.url.includes("/search/find"));
      expect(call).toBeDefined();
      expect(call!.body).toMatchObject({ query: "记忆", limit: 5, score_threshold: 0.5 });
    });
  });

  it("grep 高级参数：node_limit 进入 body；非数字内联报错且不发请求", async () => {
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });
    fireEvent.click(screen.getByRole("radio", { name: /内容 grep/ }));
    fireEvent.change(screen.getByPlaceholderText("内容 grep 关键词"), {
      target: { value: "TODO" },
    });
    fireEvent.click(screen.getByRole("button", { name: /高级选项/ }));
    fireEvent.change(screen.getByPlaceholderText("node_limit"), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));
    expect(await screen.findByText(/高级参数须为数字/)).toBeInTheDocument();
    expect(getSkillsSearchRequests("POST")).toHaveLength(0);

    fireEvent.change(screen.getByPlaceholderText("node_limit"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));
    await waitFor(() => {
      const call = getSkillsSearchRequests("POST").find((r) => r.url.includes("/search/grep"));
      expect(call).toBeDefined();
      expect(call!.body).toMatchObject({ pattern: "TODO", node_limit: 10 });
    });
  });

  // 终审 low（R2）：提交后切换代看视角，检索自动以新视角重发（queryFn 读当前 asUserId）。
  it("提交后切换代看视角：检索自动重发并携带新 as_user_id", async () => {
    renderAt("admin");
    await screen.findByRole("button", { name: /^检\s*索$/ });
    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "记忆" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));
    await waitFor(() => {
      const first = getSkillsSearchRequests("POST").find((r) => r.url.includes("/search/find"));
      expect(first).toBeDefined();
      expect(first!.url).not.toContain("as_user_id");
    });

    fireEvent.mouseDown(screen.getByRole("combobox"));
    fireEvent.click(await screen.findByText("alice (alice)"));

    await waitFor(() => {
      const calls = getSkillsSearchRequests("POST").filter((r) => r.url.includes("/search/find"));
      expect(calls.length).toBeGreaterThanOrEqual(2);
      expect(calls.at(-1)!.url).toContain("as_user_id=3");
    });
  });

  it("检索失败（OV 403）时 Alert 展示错误原文而非空结果假成功", async () => {
    setFindError(403, { detail: "普通用户仅可查看本人数据", ov_status: 403 });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), {
      target: { value: "看板" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    expect(await screen.findByText("普通用户仅可查看本人数据")).toBeInTheDocument();
    expect(screen.queryByText("BRW 看板计划")).toBeNull();
  });

  // 需求变更（lead 2026-12-01）：「admin 看板展示除 viking://user/ 外全部资源」。
  // SearchPage 口径：结果不隐藏个人空间命中，仅对 viking://user 精确值/前缀标注 Tag，
  // 判定与 B3 shouldHideUri 同源（user 后必须紧跟 / 或整段相等，viking://users 不误标）。
  it("个人空间标注：viking://user/ 前缀命中渲染「个人空间」Tag，且结果不被隐藏", async () => {
    setFindPayload({
      results: [makeFindHit({ uri: "viking://user/default/memories/profile.md", title: "个人档案" })],
    });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), { target: { value: "档案" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    expect(await screen.findByText("个人空间")).toBeInTheDocument();
    // 不隐藏：命中条目与路径仍完整渲染。
    expect(screen.getByText("个人档案")).toBeInTheDocument();
    expect(screen.getByText("viking://user/default/memories/profile.md")).toBeInTheDocument();
  });

  it("个人空间标注：viking://user 精确值同样标注 Tag", async () => {
    setFindPayload({ results: [makeFindHit({ uri: "viking://user", title: "用户根" })] });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), { target: { value: "用户" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    expect(await screen.findByText("个人空间")).toBeInTheDocument();
    // title 回退取 uri，与路径列同文本 → 至少出现一次即可。
    expect(screen.getAllByText("viking://user").length).toBeGreaterThanOrEqual(1);
  });

  it("个人空间标注：全局空间命中不渲染 Tag", async () => {
    // 默认夹具即 viking://resources/docs/plan.md 全局命中。
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), { target: { value: "看板" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    expect(await screen.findByText("BRW 看板计划")).toBeInTheDocument();
    expect(screen.queryByText("个人空间")).toBeNull();
  });

  it("个人空间标注：viking://users 相似前缀不误标", async () => {
    setFindPayload({
      results: [makeFindHit({ uri: "viking://users/team/a.md", title: "团队资源" })],
    });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), { target: { value: "团队" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    expect(await screen.findByText("团队资源")).toBeInTheDocument();
    expect(screen.getByText("viking://users/team/a.md")).toBeInTheDocument();
    expect(screen.queryByText("个人空间")).toBeNull();
  });

  it("find 结果字段容错：未知形态条目不崩溃，缺字段列显 —", async () => {
    // 故意给非标准条目：无 title、无 score、content 为数字（类型漂移容忍）。
    setFindPayload({ items: [{ uri: "viking://resources/odd.md", content: 42 }, "纯字符串条目"] });
    renderAt("user");
    await screen.findByRole("button", { name: /^检\s*索$/ });

    fireEvent.change(screen.getByPlaceholderText("输入检索内容"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: /^检\s*索$/ }));

    // title 回退与路径列同文本 → 至少出现一次即可（getAllByText）；同步断言前先等 POST 落地渲染。
    await waitFor(() =>
      expect(getSkillsSearchRequests("POST")).toHaveLength(1),
    );
    await screen.findByText("纯字符串条目");
    expect(screen.getAllByText("viking://resources/odd.md").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1);
  });
});
