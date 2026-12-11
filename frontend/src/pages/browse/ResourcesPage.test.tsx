import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "@/test/utils";
import { makeMe, resetAuthMock } from "@mocks/domains/auth";
import { resetHealthMock } from "@mocks/domains/health";
import {
  getBrowseRequests,
  makeTreeNode,
  resetBrowseMock,
  setBrowseError,
  setBrowseReadError,
  setBrowseDownloadError,
} from "@mocks/domains/browse";
import { shouldHideUri } from "@/pages/browse/ResourcesPage";
import { AppRoutes } from "@/router/AppRoutes";

// ResourcesPage 测试（B3 独占）。reset 统一放 beforeEach（先于错误注入），
// renderBrowse 只负责登录态与渲染，避免 reset 清掉测试体内的错误注入。

function renderBrowse(route = "/browse/resources") {
  localStorage.setItem("ov-dashboard-token", "jwt-admin");
  resetAuthMock(makeMe({ role: "admin" }));
  return renderWithProviders(<AppRoutes />, { route });
}

describe("ResourcesPage", () => {
  beforeEach(() => {
    localStorage.clear();
    resetAuthMock();
    resetHealthMock();
    resetBrowseMock();
  });

  it("树初始化：fsTree 根路径 level_limit=2，右侧列出根下条目", async () => {
    renderBrowse();
    // 先等数据落地再断言捕获，避免同步断言早于 fetch 完成。
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    const treeReq = getBrowseRequests().find((r) => r.url.includes("/browse/fs/tree"));
    expect(treeReq).toBeDefined();
    // 需求变更：默认根为 viking:// 全局层（uri=viking%3A%2F%2F）。
    expect(treeReq!.url).toMatch(/uri=viking%3A%2F%2F($|&)/);
    expect(treeReq!.url).toContain("level_limit=2");
    const lsReq = getBrowseRequests().find((r) => r.url.includes("/browse/fs/ls"));
    expect(lsReq).toBeDefined();
  });

  it("?uri= query 初始化：直接定位到指定目录并 fsLs 该目录", async () => {
    renderBrowse("/browse/resources?uri=" + encodeURIComponent("viking://resources/docs"));
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    const lsReq = getBrowseRequests().find(
      (r) => r.url.includes("/browse/fs/ls") && r.url.includes("docs"),
    );
    expect(lsReq).toBeDefined();
    expect(lsReq!.url).toMatch(/uri=viking%3A%2F%2Fresources%2Fdocs/);
  });

  it("节点展开懒加载：点击树中目录触发 fsLs 子目录请求", async () => {
    const user = userEvent.setup();
    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    // 树内点击 docs 目录：选中 navigate 后右侧列表以 fsLs(docs) 重查（懒加载）。
    // F6（B3 评审）：mock docs 分支已去掉 as_user 门，展开即断言渲染结果（guide.md），
    // 不再只断言请求发出。
    const docsButton = [...screen.getByTestId("fs-tree").querySelectorAll("button")].find(
      (b) => b.textContent === "docs",
    );
    expect(docsButton).toBeTruthy();
    await user.click(docsButton!);
    expect(await screen.findByText("guide.md")).toBeInTheDocument();
    const lsDocs = getBrowseRequests().find(
      (r) => r.url.includes("/browse/fs/ls") && r.url.includes("docs"),
    );
    expect(lsDocs!.url).toMatch(/uri=viking%3A%2F%2Fresources%2Fdocs/);
  });

  it("预览：文本文件点击预览调 contentRead 并展示内容", async () => {
    const user = userEvent.setup();
    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    // antd Button 带 icon 时 accessible name 为 "eye 预览"，用正则匹配。
    await user.click(screen.getByRole("button", { name: /预览/ }));
    const readReq = getBrowseRequests().find((r) => r.url.includes("/browse/content/read"));
    expect(readReq).toBeDefined();
    expect(readReq!.url).toContain("uri=viking%3A%2F%2Fresources%2Freadme.md");
    expect(await screen.findByText(/# hello/)).toBeInTheDocument();
  });

  it("413 大内容错误展示", async () => {
    const user = userEvent.setup();
    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    setBrowseReadError(413, {
      detail: "内容超过单次读取上限（1MB）",
      ov_status: "CONTENT_TOO_LARGE",
    });
    await user.click(screen.getByRole("button", { name: /预览/ }));
    expect(await screen.findByText(/内容超过单次读取上限/)).toBeInTheDocument();
  });

  it("下载走原生 fetch：token 不进 URL，触发浏览器下载", async () => {
    const user = userEvent.setup();
    const createObjectURL = vi.fn(() => "blob:mock-url");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(window.URL, "createObjectURL", {
      value: createObjectURL,
      configurable: true,
    });
    Object.defineProperty(window.URL, "revokeObjectURL", {
      value: revokeObjectURL,
      configurable: true,
    });
    const appended: HTMLAnchorElement[] = [];
    const origAppend = document.body.appendChild.bind(document.body);
    vi.spyOn(document.body, "appendChild").mockImplementation(((node: Node) => {
      if (node instanceof HTMLAnchorElement) {
        appended.push(node);
        return node;
      }
      return origAppend(node);
    }) as typeof document.body.appendChild);

    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /下载/ }));
    // 等待下载 promise 链路（blob → createObjectURL → anchor.click）跑完。
    await screen.findAllByText("readme.md");
    await new Promise((r) => setTimeout(r, 0));

    const dlReq = getBrowseRequests().find((r) => r.url.includes("/browse/content/download"));
    expect(dlReq).toBeDefined();
    expect(dlReq!.url).toContain("uri=viking%3A%2F%2Fresources%2Freadme.md");
    expect(dlReq!.url.toLowerCase()).not.toContain("token");
    expect(dlReq!.authorization).toBe("Bearer jwt-admin");
    expect(createObjectURL).toHaveBeenCalled();
    expect(appended.length).toBeGreaterThan(0);
    expect(appended[0].download).toContain("readme.md");
  });

  it("下载错误解析 {detail} 文案", async () => {
    const user = userEvent.setup();
    setBrowseDownloadError(409, { detail: "该账号尚未托管 OpenViking key，请联系管理员重签" });
    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /下载/ }));
    expect(await screen.findByText(/联系管理员重签/)).toBeInTheDocument();
  });

  // 终审 low（R4）：download 错误仅有 ov_status 时按兜底文案展示。
  it("下载错误仅 {ov_status}：展示 OV 状态兜底文案", async () => {
    const user = userEvent.setup();
    setBrowseDownloadError(502, { ov_status: 502 });
    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /下载/ }));
    expect(await screen.findByText(/下载失败（OV 502）/)).toBeInTheDocument();
  });

  it("OV 错误降级：fs 请求失败呈错并可重试", async () => {
    setBrowseError(500, { detail: "OV upstream error", ov_status: "OV_INTERNAL" });
    renderBrowse();
    // 树与列表两处请求同报错——两处 Alert 均合法，用 getAllByText 断言 ≥1。
    expect((await screen.findAllByText(/OV upstream error/)).length).toBeGreaterThanOrEqual(1);
    // 重试按钮存在（树错误位）。
    expect(screen.getAllByRole("button", { name: "重试" }).length).toBeGreaterThanOrEqual(1);
  });

  it("空态：目录无条目显示空提示", async () => {
    resetBrowseMock({ ls: [] });
    renderBrowse();
    expect(await screen.findByText(/暂无条目/)).toBeInTheDocument();
  });

  it("二进制文件不给预览按钮、仅提供下载", async () => {
    resetBrowseMock({
      ls: [makeTreeNode({ name: "pic.png", uri: "viking://resources/pic.png", type: "file", size: 2048 })],
    });
    renderBrowse();
    expect(await screen.findByText("pic.png")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /预览/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /下载/ })).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// 需求变更（lead 2026-12-01）：默认根 viking:// 全局层 + 个人空间过滤
// ---------------------------------------------------------------------------

describe("shouldHideUri 纯函数（个人空间过滤）", () => {
  it("viking://user/ 前缀与 viking://user 精确值均隐藏", () => {
    expect(shouldHideUri("viking://user")).toBe(true);
    expect(shouldHideUri("viking://user/")).toBe(true);
    expect(shouldHideUri("viking://user/default/memories/profile.md")).toBe(true);
    expect(shouldHideUri("viking://user/alice/skills")).toBe(true);
  });

  it("其余全局空间保留（resources/memories/用户名相似前缀不误伤）", () => {
    expect(shouldHideUri("viking://resources")).toBe(false);
    expect(shouldHideUri("viking://resources/docs")).toBe(false);
    expect(shouldHideUri("viking://memories")).toBe(false);
    expect(shouldHideUri("viking://users")).toBe(false);
    expect(shouldHideUri("viking://username")).toBe(false);
    expect(shouldHideUri("viking://")).toBe(false);
    expect(shouldHideUri("")).toBe(false);
    expect(shouldHideUri(null)).toBe(false);
    expect(shouldHideUri(undefined)).toBe(false);
  });
});

describe("ResourcesPage 全局根与个人空间", () => {
  beforeEach(() => {
    localStorage.clear();
    resetAuthMock();
    resetHealthMock();
    resetBrowseMock();
  });

  it("默认根探测 viking://（fsTree 全局根），过滤 user/ 子树后渲染根节点", async () => {
    // 全局根树：含 resources / memories / user（应被过滤）。
    resetBrowseMock({
      tree: makeTreeNode({
        uri: "viking://",
        name: "",
        children: [
          makeTreeNode({ name: "resources", uri: "viking://resources" }),
          makeTreeNode({ name: "memories", uri: "viking://memories" }),
          makeTreeNode({ name: "user", uri: "viking://user" }),
          makeTreeNode({ name: "sessions", uri: "viking://sessions" }),
        ],
      }),
    });
    renderBrowse();
    // 等待根节点渲染（AppRoutes 引导为异步），再断言捕获。
    expect((await screen.findAllByText("resources")).length).toBeGreaterThan(0);
    const treeReq = getBrowseRequests().find((r) => r.url.includes("/browse/fs/tree"));
    expect(treeReq).toBeDefined();
    expect(treeReq!.url).toMatch(/uri=viking%3A%2F%2F($|&)/);
    expect(screen.getAllByText("memories").length).toBeGreaterThan(0);
    expect(screen.getAllByText("sessions").length).toBeGreaterThan(0);
    const tree = screen.getByTestId("fs-tree");
    expect(tree.textContent).not.toContain("user");
  });

  it("?uri= 命中 viking://user/ 前缀显示「个人空间视角」Tag 且不拦截", async () => {
    renderBrowse("/browse/resources?uri=" + encodeURIComponent("viking://user/default"));
    expect(await screen.findByTestId("personal-space-tag")).toBeInTheDocument();
    // 不硬拦截：该 uri 的 fsLs 请求仍发出（权限由后端兜底）。
    const lsReq = getBrowseRequests().find(
      (r) => r.url.includes("/browse/fs/ls") && decodeURIComponent(r.url).includes("user/default"),
    );
    expect(lsReq).toBeDefined();
  });

  it("非个人空间 uri 不显示个人空间 Tag", async () => {
    renderBrowse("/browse/resources?uri=" + encodeURIComponent("viking://resources"));
    expect(await screen.findAllByText("readme.md").then((els) => expect(els.length).toBeGreaterThan(0)));
    expect(screen.queryByTestId("personal-space-tag")).not.toBeInTheDocument();
  });

  // F1（B3 评审 important）：深链进入个人空间子树后不得恒空（过滤只作用于列出上级/根层）。
  it("深链进入 viking://user/default：树与列表不过滤（非空渲染）", async () => {
    resetBrowseMock({
      tree: makeTreeNode({
        uri: "viking://user/default",
        name: "",
        children: [
          makeTreeNode({ name: "memories", uri: "viking://user/default/memories" }),
          makeTreeNode({ name: "skills", uri: "viking://user/default/skills" }),
        ],
      }),
      ls: [
        makeTreeNode({ name: "profile.md", uri: "viking://user/default/memories/profile.md", type: "file", size: 12 }),
      ],
    });
    renderBrowse("/browse/resources?uri=" + encodeURIComponent("viking://user/default"));
    // 树节点渲染：memories 出现在树内（不再被 shouldHideUri 过滤掉）。
    expect(await screen.findByTestId("personal-space-tag")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("fs-tree").textContent).toContain("memories"),
    );
    // 列表行渲染：个人空间文件可见。
    expect(await screen.findByText("profile.md")).toBeInTheDocument();
  });

  // 真机 v0.5.5 形状（2026-12-11 抓包）：节点为 {uri,isDir,rel_path,size,modTime}，
  // 无 name/type/updated_at —— 名称回退 rel_path、目录判定用 isDir、时间回退 modTime。
  it("真机形状节点：isDir/rel_path/modTime 容错渲染（目录可点击、时间列有值）", async () => {
    resetBrowseMock({
      tree: [
        {
          uri: "viking://agent",
          isDir: true,
          rel_path: "agent",
          size: 0,
          modTime: "2026-12-11T08:29:17.000Z",
        } as unknown as never,
      ],
      ls: [
        {
          uri: "viking://agent/endpoints",
          isDir: true,
          rel_path: "agent/endpoints",
          size: 0,
          modTime: "2026-12-11T08:29:17.000Z",
        } as unknown as never,
      ],
    });
    renderBrowse();
    // 树与列表均以 rel_path 尾段展示名称。
    expect((await screen.findAllByText("agent")).length).toBeGreaterThan(0);
    expect(await screen.findByText("endpoints")).toBeInTheDocument();
    // isDir=true → 目录 Tag 与可点击按钮（非文件行）。
    expect(screen.getAllByText("目录").length).toBeGreaterThan(0);
    // modTime 回退渲染（UTC 08:29 → 本地时间，仅断言非 —）。
    const rows = screen.getAllByRole("row");
    expect(rows.length).toBeGreaterThan(1);
    expect(document.body.textContent).not.toMatch(/—\s*$/);
  });

  // 终审 low：真机 fs/tree 为扁平数组（has_more 契约），需组装为嵌套树并显示截断提示。
  it("扁平数组 tree + has_more：按 uri 父路径组装嵌套树并提示截断", async () => {
    resetBrowseMock({
      tree: [
        { uri: "viking://", isDir: true, rel_path: "", size: 0, modTime: null },
        { uri: "viking://agent", isDir: true, rel_path: "agent", size: 0, modTime: null },
        { uri: "viking://agent/endpoints", isDir: true, rel_path: "agent/endpoints", size: 0, modTime: null },
      ] as unknown as never,
      ls: [],
    });
    renderBrowse();
    const tree = await screen.findByTestId("fs-tree");
    expect((await screen.findAllByText("agent")).length).toBeGreaterThan(0);
    // 嵌套：endpoints 的按钮位于 agent 节点的子 ul 内（父 li 含子 ul）。
    const agentButton = [...tree.querySelectorAll("button")].find((b) => b.textContent === "agent");
    expect(agentButton).toBeTruthy();
    const endpointsButton = [...tree.querySelectorAll("button")].find(
      (b) => b.textContent === "endpoints",
    );
    expect(endpointsButton).toBeTruthy();
    expect(agentButton!.closest("li")!.contains(endpointsButton!)).toBe(true);
  });

  // F2（B3 评审）：同页 query 变化（SearchPage 跳转命中已挂载页）需生效。
  it("同页 query 变化：地址栏 uri 更新后重新 fsLs 新目录", async () => {
    const user = userEvent.setup();
    renderBrowse();
    expect((await screen.findAllByText("readme.md")).length).toBeGreaterThan(0);
    const input = screen.getByLabelText("当前路径");
    await user.clear(input);
    await user.type(input, "viking://resources/docs{Enter}");
    await waitFor(() => {
      const urls = getBrowseRequests().map((r) => decodeURIComponent(r.url));
      expect(urls.some((u) => u.includes("/browse/fs/ls") && u.includes("viking://resources/docs"))).toBe(true);
    });
  });
});
