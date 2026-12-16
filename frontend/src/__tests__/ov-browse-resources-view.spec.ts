/**
 * 资源浏览页（ov/browse/resources/index.vue）单元测试 —— 现网 ResourcesPage.test.tsx 的逐条移植（M14c）
 *
 * 双栏树（fsTree level_limit=2）+ 右列表（fsLs）+ 预览（contentRead）/下载（contentDownload）；
 * 默认根 viking:// 全局层并过滤 viking://user/ 子树（shouldHideUri 纯函数）；
 * ?uri= 深链不拦截、命中个人空间前缀显「个人空间视角」Tag、子树内不过滤（F1 口径）。
 *
 * 替身接口（DEC-052/DEC-056）：接口模块 vi.mock 替身并断言调用参数（现网 MSW 捕获的等价移植）；
 * contentDownload 断言 mock 到模块级函数（fetch/Bearer 形态由 M14b 请求层测试锁定）。
 * 挂载约定照 M13a/M13c/M14b：attachTo 文档树 + 关闭 Transition stub；导航用 memory router。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import zh from "@/locales/langs/zh.json";
import zhOvBrowseCommon from "@/locales/langs/ov/browse-common.zh.json";
import zhOvBrowseResources from "@/locales/langs/ov/browse-resources.zh.json";
import { HttpError } from "@utils";
import { useUserStore } from "@stores";
import type { OVMeOut, OVUserListItem } from "@/api/ov/user";
import ResourcesPage, { shouldHideUri } from "@/views/ov/browse/resources/index.vue";

const mocks = vi.hoisted(() => ({
  fsTree: vi.fn(),
  fsLs: vi.fn(),
  contentRead: vi.fn(),
  contentDownload: vi.fn(),
  userList: vi.fn(),
}));

vi.mock("@/api/ov/browse", () => ({
  OVBrowseAPI: {
    fsTree: mocks.fsTree,
    fsLs: mocks.fsLs,
    contentRead: mocks.contentRead,
  },
  contentDownload: mocks.contentDownload,
  default: {
    fsTree: mocks.fsTree,
    fsLs: mocks.fsLs,
    contentRead: mocks.contentRead,
  },
}));

vi.mock("@/api/ov/user", () => ({
  OVUserAPI: { list: mocks.userList },
  default: { list: mocks.userList },
}));

// ────────────── 夹具（照现网 mocks/domains/browse.ts 的 B3 区块形状） ──────────────

interface TreeNode {
  name?: string;
  uri?: string;
  type?: string;
  size?: number | null;
  updated_at?: string | null;
  children?: TreeNode[];
  [key: string]: unknown;
}

function makeTreeNode(overrides: Partial<TreeNode> = {}): TreeNode {
  return {
    name: "resources",
    uri: "viking://resources",
    type: "dir",
    size: null,
    updated_at: null,
    children: [],
    ...overrides,
  };
}

const DEFAULT_TREE: TreeNode = makeTreeNode({
  children: [
    makeTreeNode({ name: "docs", uri: "viking://resources/docs" }),
    makeTreeNode({ name: "readme.md", uri: "viking://resources/readme.md", type: "file", size: 120 }),
  ],
});

const DEFAULT_LS_ROWS: TreeNode[] = [
  makeTreeNode({ name: "docs", uri: "viking://resources/docs" }),
  makeTreeNode({
    name: "readme.md",
    uri: "viking://resources/readme.md",
    type: "file",
    size: 120,
    updated_at: "2026-11-30T09:00:00Z",
  }),
];

let treePayload: unknown;
let lsPayload: unknown;
let readPayload: unknown;

/** 对应现网 resetBrowseMock（fs/content 区块）：默认树/列表/读取载荷。 */
function resetBrowseFixtures(options: { tree?: unknown; ls?: unknown } = {}): void {
  treePayload = options.tree ?? DEFAULT_TREE;
  lsPayload = options.ls ?? DEFAULT_LS_ROWS;
  readPayload = { uri: "viking://resources/readme.md", content: "# hello\nworld" };
}

function envelope(data: unknown) {
  return { data: { code: 0, msg: "成功", data, status_code: 200, success: true } };
}

function makeUser(overrides: Partial<OVUserListItem> = {}): OVUserListItem {
  return {
    id: 3,
    username: "alice",
    role: "user",
    auth_source: "local",
    is_active: true,
    tenant_id: 1,
    account_id: "acme",
    ov_user_id: "alice",
    ov_role: "user",
    has_key: true,
    key_state: "current",
    key_synced_at: null,
    must_change_password: false,
    last_login_at: null,
    created_at: null,
    is_env_admin: false,
    ...overrides,
  };
}

const OV_ME_BASE = {
  id: 1,
  username: "admin",
  role: "admin" as const,
  is_active: true,
  tenant_id: null,
  account_id: null,
  ov_user_id: null,
  ov_role: null,
  has_ov_key: true,
  key_synced_at: null,
  must_change_password: false,
  is_env_admin: false,
};

function setupPinia(role: "admin" | "user"): Pinia {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  userStore.info = { username: role === "admin" ? "admin" : "alice", is_superuser: false } as never;
  userStore.ovMe = { ...OV_ME_BASE, role, id: role === "admin" ? 1 : 10 } as OVMeOut;
  return pinia;
}

const mounted: VueWrapper[] = [];

/** 现网 renderBrowse 的等价物：admin 登录态 + 渲染（reset 统一放 beforeEach，避免清掉错误注入）。 */
async function mountResources(uri?: string): Promise<{ wrapper: VueWrapper; router: Router }> {
  const pinia = setupPinia("admin");
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ["/browse/resources", "/browse/search"].map((path) => ({
      path,
      component: { template: "<div />" },
    })),
  });
  await router.push(uri ? `/browse/resources?uri=${encodeURIComponent(uri)}` : "/browse/resources");
  await router.isReady();
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh, ...zhOvBrowseCommon, ...zhOvBrowseResources } },
  });
  const wrapper = mount(ResourcesPage, {
    attachTo: document.body,
    global: { plugins: [pinia, i18n, router], stubs: { transition: false } },
  });
  mounted.push(wrapper);
  await flushPromises();
  await flushPromises();
  return { wrapper, router };
}

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

beforeEach(() => {
  mocks.fsTree.mockReset();
  mocks.fsLs.mockReset();
  mocks.contentRead.mockReset();
  mocks.contentDownload.mockReset();
  mocks.userList.mockReset();
  resetBrowseFixtures();
  mocks.fsTree.mockImplementation(() => Promise.resolve(envelope(treePayload)));
  // 懒加载：uri 深于根时返回该目录自己的行（区分根列表，便于断言展开渲染）。
  mocks.fsLs.mockImplementation((uri: string) => {
    if (typeof uri === "string" && uri.includes("/docs")) {
      return Promise.resolve(
        envelope([
          makeTreeNode({ name: "guide.md", uri: "viking://resources/docs/guide.md", type: "file", size: 30 }),
        ]),
      );
    }
    return Promise.resolve(envelope(lsPayload));
  });
  mocks.contentRead.mockImplementation(() => Promise.resolve(envelope(readPayload)));
  mocks.contentDownload.mockResolvedValue(new Blob(["file-bytes"]));
  mocks.userList.mockResolvedValue(envelope([makeUser()]));
});

// ────────────── 定位辅助 ──────────────

/** EP 会把列模板渲染进 .hidden-columns 度量宽度（row 为空壳），定位真按钮时必须排除。 */
function findButtonMaybe(wrapper: VueWrapper, text: string) {
  return wrapper
    .findAll("button")
    .filter((b) => !b.element.closest(".hidden-columns"))
    .find((b) => b.text().trim() === text);
}

function findButton(wrapper: VueWrapper, text: string) {
  const button = findButtonMaybe(wrapper, text);
  expect(button, `找不到按钮「${text}」`).toBeDefined();
  return button!;
}

/** 文本精确等于的元素集合（现网 getByText 全字匹配语义；父元素拼接文本不算） */
function findExactTexts(wrapper: VueWrapper, text: string) {
  const all = wrapper.findAll("*").filter((el) => el.text().trim() === text);
  return all.filter((el) => el.findAll("*").filter((c) => c.text().trim() === text).length === 0);
}

// ══════════════════ ResourcesPage ══════════════════

describe("ResourcesPage", () => {
  it("树初始化：fsTree 根路径 level_limit=2，右侧列出根下条目", async () => {
    const { wrapper } = await mountResources();
    // 先等数据落地再断言捕获（现网同款时序）。
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    expect(mocks.fsTree).toHaveBeenCalledTimes(1);
    // 需求变更：默认根为 viking:// 全局层。
    expect(mocks.fsTree.mock.calls[0]![0]).toBe("viking://");
    expect(mocks.fsTree.mock.calls[0]![1]).toEqual({ level_limit: 2 });
    expect(mocks.fsLs).toHaveBeenCalledTimes(1);
    expect(mocks.fsLs.mock.calls[0]![0]).toBe("viking://");
  });

  it("?uri= query 初始化：直接定位到指定目录并 fsLs 该目录", async () => {
    const { wrapper } = await mountResources("viking://resources/docs");
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    const lsCall = mocks.fsLs.mock.calls.find(([u]) => typeof u === "string" && u.includes("docs"));
    expect(lsCall, "应存在针对 docs 的 fsLs 请求").toBeDefined();
    expect(lsCall![0]).toBe("viking://resources/docs");
  });

  it("节点展开懒加载：点击树中目录触发 fsLs 子目录请求", async () => {
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    // 树内点击 docs 目录：选中 navigate 后右侧列表以 fsLs(docs) 重查（懒加载）。
    // F6（现网 B3 评审）：mock docs 分支已去掉 as_user 门，展开即断言渲染结果（guide.md）。
    const treeEl = wrapper.find("[data-testid='fs-tree']");
    const docsButton = treeEl.findAll("button").find((b) => b.text().trim() === "docs");
    expect(docsButton, "树内应存在 docs 节点").toBeTruthy();
    await docsButton!.trigger("click");
    await flushPromises();
    await flushPromises();
    expect(findExactTexts(wrapper, "guide.md").length).toBeGreaterThan(0);
    const lsCall = mocks.fsLs.mock.calls.find(([u]) => typeof u === "string" && u.includes("docs"));
    expect(lsCall![0]).toBe("viking://resources/docs");
  });

  it("预览：文本文件点击预览调 contentRead 并展示内容", async () => {
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    await findButton(wrapper, "预览").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(mocks.contentRead).toHaveBeenCalledTimes(1);
    expect(mocks.contentRead.mock.calls[0]![0]).toBe("viking://resources/readme.md");
    expect(wrapper.text()).toContain("# hello");
  });

  it("413 大内容错误展示（后端 CONTENT_TOO_LARGE，文案由拦截器并入 HttpError.message）", async () => {
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    mocks.contentRead.mockRejectedValue(new HttpError("内容超过单次读取上限（1MB）", 413));
    await findButton(wrapper, "预览").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(wrapper.text()).toContain("内容超过单次读取上限");
  });

  // 下载口径（现网 F5）：contentDownload 模块级替身断言调用参数；Blob → a[download] 触发浏览器下载。
  // token 走 Authorization 头不进 URL 的形态由 M14b 请求层测试锁定（DEC-056 职责切分）。
  it("下载走 contentDownload：触发浏览器下载（token 不进 URL）", async () => {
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
    const clicked: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push(this);
    });

    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    await findButton(wrapper, "下载").trigger("click");
    await flushPromises();
    await flushPromises();

    expect(mocks.contentDownload).toHaveBeenCalledTimes(1);
    expect(mocks.contentDownload.mock.calls[0]![0]).toBe("viking://resources/readme.md");
    // 断言下载参数不含 token 形态的额外键（token 走 Bearer 头，见 M14b 请求层测试）
    expect(Object.keys(mocks.contentDownload.mock.calls[0]![1] ?? {})).toEqual(["as_user_id"]);
    expect(createObjectURL).toHaveBeenCalled();
    expect(clicked.length).toBeGreaterThan(0);
    expect(clicked[0]!.download).toContain("readme.md");
    expect(clicked[0]!.href).toBe("blob:mock-url");
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });

  it("下载错误解析 {detail} 文案", async () => {
    mocks.contentDownload.mockRejectedValue(
      new Error("该账号尚未托管 OpenViking key，请联系管理员重签"),
    );
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    await findButton(wrapper, "下载").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(wrapper.find("[data-testid='download-error']").text()).toContain("联系管理员重签");
  });

  // 终审 low（现网 R4）：download 错误仅有 ov_status 时按兜底文案展示。
  it("下载错误仅 {ov_status}：展示 OV 状态兜底文案", async () => {
    mocks.contentDownload.mockRejectedValue(new Error("下载失败（OV 502）"));
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    await findButton(wrapper, "下载").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(wrapper.find("[data-testid='download-error']").text()).toContain("下载失败（OV 502）");
  });

  it("OV 错误降级：fs 请求失败呈错并可重试", async () => {
    mocks.fsTree.mockRejectedValue(new HttpError("OV upstream error", 500));
    mocks.fsLs.mockRejectedValue(new HttpError("OV upstream error", 500));
    const { wrapper } = await mountResources();
    // 树与列表两处请求同报错——两处 Alert 均合法，现网用 getAllByText 断言 ≥1。
    expect(wrapper.find("[data-testid='tree-error']").text()).toContain("OV upstream error");
    expect(wrapper.find("[data-testid='ls-error']").text()).toContain("OV upstream error");
    // 重试按钮存在。
    expect(findButtonMaybe(wrapper, "重试")).toBeTruthy();
    // 重试重新发起 fs 请求。
    mocks.fsTree.mockResolvedValue(envelope(treePayload));
    await findButton(wrapper, "重试").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(mocks.fsTree.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("空态：目录无条目显示空提示", async () => {
    resetBrowseFixtures({ ls: [] });
    const { wrapper } = await mountResources();
    expect(wrapper.text()).toContain("暂无条目");
  });

  it("二进制文件不给预览按钮、仅提供下载", async () => {
    resetBrowseFixtures({
      ls: [makeTreeNode({ name: "pic.png", uri: "viking://resources/pic.png", type: "file", size: 2048 })],
    });
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "pic.png").length).toBeGreaterThan(0);
    expect(findButtonMaybe(wrapper, "预览")).toBeUndefined();
    expect(findButtonMaybe(wrapper, "下载")).toBeTruthy();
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
  it("默认根探测 viking://（fsTree 全局根），过滤 user/ 子树后渲染根节点", async () => {
    // 全局根树：含 resources / memories / user（应被过滤）。
    resetBrowseFixtures({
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
    const { wrapper } = await mountResources();
    expect(findExactTexts(wrapper, "resources").length).toBeGreaterThan(0);
    expect(mocks.fsTree.mock.calls[0]![0]).toBe("viking://");
    expect(findExactTexts(wrapper, "memories").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "sessions").length).toBeGreaterThan(0);
    const tree = wrapper.find("[data-testid='fs-tree']");
    expect(tree.text()).not.toContain("user");
  });

  it("?uri= 命中 viking://user/ 前缀显示「个人空间视角」Tag 且不拦截", async () => {
    const { wrapper } = await mountResources("viking://user/default");
    expect(wrapper.find("[data-testid='personal-space-tag']").exists()).toBe(true);
    // 不硬拦截：该 uri 的 fsLs 请求仍发出（权限由后端兜底）。
    expect(mocks.fsLs.mock.calls.some(([u]) => u === "viking://user/default")).toBe(true);
  });

  it("非个人空间 uri 不显示个人空间 Tag", async () => {
    const { wrapper } = await mountResources("viking://resources");
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    expect(wrapper.find("[data-testid='personal-space-tag']").exists()).toBe(false);
  });

  // F1（现网 B3 评审 important）：深链进入个人空间子树后不得恒空（过滤只作用于列出上级/根层）。
  it("深链进入 viking://user/default：树与列表不过滤（非空渲染）", async () => {
    resetBrowseFixtures({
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
    const { wrapper } = await mountResources("viking://user/default");
    expect(wrapper.find("[data-testid='personal-space-tag']").exists()).toBe(true);
    // 树节点渲染：memories 出现在树内（不再被 shouldHideUri 过滤掉）。
    const tree = wrapper.find("[data-testid='fs-tree']");
    expect(tree.text()).toContain("memories");
    // 列表行渲染：个人空间文件可见。
    expect(findExactTexts(wrapper, "profile.md").length).toBeGreaterThan(0);
  });

  // 真机 v0.5.5 形状（2026-12-11 抓包）：节点为 {uri,isDir,rel_path,size,modTime}，
  // 无 name/type/updated_at —— 名称回退 rel_path、目录判定用 isDir、时间回退 modTime。
  it("真机形状节点：isDir/rel_path/modTime 容错渲染（目录可点击、时间列有值）", async () => {
    resetBrowseFixtures({
      tree: [
        {
          uri: "viking://agent",
          isDir: true,
          rel_path: "agent",
          size: 0,
          modTime: "2026-12-11T08:29:17.000Z",
        },
      ],
      ls: [
        {
          uri: "viking://agent/endpoints",
          isDir: true,
          rel_path: "agent/endpoints",
          size: 0,
          modTime: "2026-12-11T08:29:17.000Z",
        },
      ],
    });
    const { wrapper } = await mountResources();
    // 树与列表均以 rel_path 尾段展示名称。
    expect(findExactTexts(wrapper, "agent").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "endpoints").length).toBeGreaterThan(0);
    // isDir=true → 目录 Tag 与可点击按钮（非文件行）。
    expect(findExactTexts(wrapper, "目录").length).toBeGreaterThan(0);
    expect(
      wrapper
        .findAll("button")
        .filter((b) => !b.element.closest(".hidden-columns"))
        .find((b) => b.text().trim() === "endpoints"),
    ).toBeTruthy();
    // modTime 回退渲染（fmtDateTime 按 UTC 口径，现网只断言时间列非 —，这里锁定具体值）。
    expect(wrapper.text()).toContain("2026-12-11 08:29");
  });

  // 终审 low：真机 fs/tree 为扁平数组（has_more 契约），需组装为嵌套树并显示截断提示。
  it("扁平数组 tree + has_more：按 uri 父路径组装嵌套树并提示截断", async () => {
    resetBrowseFixtures({
      tree: [
        { uri: "viking://", isDir: true, rel_path: "", size: 0, modTime: null },
        { uri: "viking://agent", isDir: true, rel_path: "agent", size: 0, modTime: null },
        { uri: "viking://agent/endpoints", isDir: true, rel_path: "agent/endpoints", size: 0, modTime: null },
      ],
      ls: [],
    });
    const { wrapper } = await mountResources();
    const tree = wrapper.find("[data-testid='fs-tree']");
    expect(findExactTexts(wrapper, "agent").length).toBeGreaterThan(0);
    // 嵌套：endpoints 的按钮位于 agent 节点的子 ul 内（父 li 含子 ul）。
    const agentButton = tree.findAll("button").find((b) => b.text().trim() === "agent");
    expect(agentButton, "树内应存在 agent 节点").toBeTruthy();
    const endpointsButton = tree.findAll("button").find((b) => b.text().trim() === "endpoints");
    expect(endpointsButton, "树内应存在 endpoints 节点").toBeTruthy();
    expect(agentButton!.element.closest("li")!.contains(endpointsButton!.element)).toBe(true);

    // {nodes, has_more} 包装形态：截断提示渲染（用例名承诺的另一半）。
    while (mounted.length) mounted.pop()?.unmount();
    document.body.innerHTML = "";
    resetBrowseFixtures({
      tree: {
        nodes: [
          { uri: "viking://agent", isDir: true, rel_path: "agent", size: 0, modTime: null },
          { uri: "viking://agent/endpoints", isDir: true, rel_path: "agent/endpoints", size: 0, modTime: null },
        ],
        has_more: true,
      },
      ls: [],
    });
    const second = await mountResources();
    const truncated = second.wrapper.find("[data-testid='tree-truncated']");
    expect(truncated.exists()).toBe(true);
    expect(truncated.text()).toContain("节点过多，已截断（has_more）");
  });

  // F2（现网 B3 评审）：同页 query 变化（SearchPage 跳转命中已挂载页）需生效。
  it("同页 query 变化：地址栏 uri 更新后重新 fsLs 新目录", async () => {
    const { wrapper, router } = await mountResources();
    expect(findExactTexts(wrapper, "readme.md").length).toBeGreaterThan(0);
    const input = wrapper.find("input[data-testid='address-input']");
    await input.setValue("viking://resources/docs");
    await input.trigger("keyup.enter");
    await flushPromises();
    await flushPromises();
    // 地址栏同步更新（SearchPage 跳转的落点）。
    expect(router.currentRoute.value.query.uri).toBe("viking://resources/docs");
    const urls = mocks.fsLs.mock.calls.map(([u]) => u);
    expect(urls.some((u) => u === "viking://resources/docs")).toBe(true);
  });
});
