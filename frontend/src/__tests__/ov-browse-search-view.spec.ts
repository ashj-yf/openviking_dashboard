/**
 * 检索页（ov/browse/search/index.vue）单元测试 —— 现网 SearchPage.test.tsx 的逐条移植（M14b）
 *
 * find / grep / glob 三模式；grep/glob 必填 uri（默认 viking://resources）且前端先行校验
 * viking:// 前缀（不合法内联报错且不发请求）；个人空间命中（viking://user 精确值或 viking://user/
 * 前缀）不隐藏、仅标注 Tag；结果点击跳转 /browse/resources?uri=<path>（跳转参数在本文件锁定）。
 *
 * 替身接口（DEC-052）：接口模块 vi.mock 替身，断言被调用的方法与 body/query；
 * 现网 MSW 捕获改由替身调用参数断言（DEC-056）。挂载约定照 M13a/M13c：
 * attachTo 文档树 + 关闭 Transition stub；导航用 memory router 真实断言跳转。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import zh from "@/locales/langs/zh.json";
import zhOvBrowseCommon from "@/locales/langs/ov/browse-common.zh.json";
import zhOvBrowseSearch from "@/locales/langs/ov/browse-search.zh.json";
import { HttpError } from "@utils";
import { useUserStore } from "@stores";
import type { OVMeOut } from "@/api/ov/user";
import type { OVUserListItem } from "@/api/ov/user";

const mocks = vi.hoisted(() => ({
  searchFind: vi.fn(),
  searchGrep: vi.fn(),
  searchGlob: vi.fn(),
  userList: vi.fn(),
}));

vi.mock("@/api/ov/browse", () => ({
  OVBrowseAPI: {
    searchFind: mocks.searchFind,
    searchGrep: mocks.searchGrep,
    searchGlob: mocks.searchGlob,
  },
  default: {
    searchFind: mocks.searchFind,
    searchGrep: mocks.searchGrep,
    searchGlob: mocks.searchGlob,
  },
}));

vi.mock("@/api/ov/user", () => ({
  OVUserAPI: { list: mocks.userList },
  default: { list: mocks.userList },
}));

import SearchPage from "@/views/ov/browse/search/index.vue";

// ────────────── 夹具（照现网 mocks/domains/browse.ts 的形状） ──────────────

function makeFindHit(overrides: Record<string, unknown> = {}) {
  return {
    uri: "viking://resources/docs/plan.md",
    score: 0.91,
    title: "BRW 看板计划",
    content: "……检索命中片段……",
    ...overrides,
  };
}

function makeGrepHit(overrides: Record<string, unknown> = {}) {
  return {
    uri: "viking://resources/docs/plan.md",
    line: 12,
    content: "命中行文本",
    ...overrides,
  };
}

function makeGlobHit(overrides: Record<string, unknown> = {}) {
  return { uri: "viking://resources/docs/plan.md", ...overrides };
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

function envelope(data: unknown) {
  return { data: { code: 0, msg: "成功", data, status_code: 200, success: true } };
}

const mounted: VueWrapper[] = [];

async function mountSearch(role: "admin" | "user"): Promise<{ wrapper: VueWrapper; router: Router }> {
  const pinia = setupPinia(role);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ["/browse/search", "/browse/resources"].map((path) => ({
      path,
      component: { template: "<div />" },
    })),
  });
  router.push("/browse/search");
  await router.isReady();
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh, ...zhOvBrowseCommon, ...zhOvBrowseSearch } },
  });
  const wrapper = mount(SearchPage, {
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
  mocks.searchFind.mockReset();
  mocks.searchGrep.mockReset();
  mocks.searchGlob.mockReset();
  mocks.userList.mockReset();
  // 检索默认载荷故意使用三种不同容器键（results/matches/files），锁定前端容错抽取逻辑
  mocks.searchFind.mockResolvedValue(envelope({ total: 1, results: [makeFindHit()] }));
  mocks.searchGrep.mockResolvedValue(envelope({ matches: [makeGrepHit()] }));
  mocks.searchGlob.mockResolvedValue(envelope({ files: [makeGlobHit()] }));
  mocks.userList.mockResolvedValue({
    data: { code: 0, msg: "成功", data: [makeUser()], status_code: 200, success: true },
  });
});

// ────────────── 定位辅助 ──────────────

async function submitSearch(wrapper: VueWrapper, query: string): Promise<void> {
  await wrapper.find("input[data-testid='search-query']").setValue(query);
  await wrapper.find("[data-testid='search-submit']").trigger("click");
  await flushPromises();
  await flushPromises();
}

async function switchMode(wrapper: VueWrapper, label: string): Promise<void> {
  const target = wrapper.findAll(".el-radio-button").find((r) => r.text().includes(label));
  expect(target, `应存在模式单选 ${label}`).toBeDefined();
  await target!.find("input[type='radio']").setValue(true);
  await flushPromises();
}

async function pickImpersonateUser(wrapper: VueWrapper, optionText: string): Promise<void> {
  const trigger = wrapper.find(".as-user-select .el-select__wrapper");
  expect(trigger.exists(), "应存在代看下拉触发器").toBe(true);
  await trigger.trigger("click");
  await flushPromises();
  const items = [...document.querySelectorAll<HTMLElement>(".el-select-dropdown__item")].filter(
    (item) => {
      const popper = item.closest<HTMLElement>(".el-popper");
      return !!popper && popper.style.display !== "none";
    }
  );
  const target = items.find((item) => item.textContent?.trim() === optionText);
  expect(target, `下拉中应存在选项 ${optionText}`).toBeTruthy();
  target!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
}

function personalTags(wrapper: VueWrapper) {
  return wrapper.findAll(".el-tag").filter((t) => t.text().trim() === "个人空间");
}

/** 文本精确等于的元素集合（现网 getByText 全字匹配语义；父元素拼接文本不算） */
function findExactTexts(wrapper: VueWrapper, text: string) {
  const all = wrapper.findAll("*").filter((el) => el.text().trim() === text);
  return all.filter((el) => el.findAll("*").filter((c) => c.text().trim() === text).length === 0);
}

describe("SearchPage（/browse/search，find / grep / glob 三模）", () => {
  it("语义 find 模式：输入 query 提交 → POST /search/find 携带 body {query}", async () => {
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "看板计划");

    expect(mocks.searchFind).toHaveBeenCalledTimes(1);
    expect(mocks.searchFind.mock.calls[0]![0]).toEqual({ query: "看板计划" });
    // 结果渲染：默认夹具 results 容器
    expect(wrapper.text()).toContain("BRW 看板计划");
    expect(wrapper.text()).toContain("viking://resources/docs/plan.md");
  });

  it("三模式切换：grep/glob 模式显示必填 uri 输入（默认值 viking://resources）", async () => {
    const { wrapper } = await mountSearch("user");
    expect(wrapper.find("input[data-testid='search-uri']").exists()).toBe(false);

    await switchMode(wrapper, "内容 grep");
    const uriInput = wrapper.find("input[data-testid='search-uri']");
    expect(uriInput.exists()).toBe(true);
    expect((uriInput.element as HTMLInputElement).value).toBe("viking://resources");
    const queryInput = wrapper.find("input[data-testid='search-query']");
    expect(queryInput.attributes("placeholder")).toBe("内容 grep 关键词");

    await switchMode(wrapper, "文件名 glob");
    expect(queryInput.attributes("placeholder")).toBe("文件名 glob 模式");
  });

  it("grep/glob 模式 uri 缺 viking:// 前缀：内联错误且不发请求", async () => {
    const { wrapper } = await mountSearch("user");
    await switchMode(wrapper, "文件名 glob");
    await wrapper.find("input[data-testid='search-uri']").setValue("resources/docs");

    await submitSearch(wrapper, "**/*.md");

    expect(wrapper.text()).toContain("uri 须以 viking:// 开头");
    expect(mocks.searchGlob).not.toHaveBeenCalled();
    expect(mocks.searchFind).not.toHaveBeenCalled();
    expect(mocks.searchGrep).not.toHaveBeenCalled();
  });

  it("glob 模式合法 uri 提交：POST /search/glob，body {pattern, uri}", async () => {
    mocks.searchGlob.mockResolvedValue(
      envelope({ files: [makeGlobHit({ uri: "viking://resources/a/b.md" })] })
    );
    const { wrapper } = await mountSearch("user");
    await switchMode(wrapper, "文件名 glob");
    await wrapper.find("input[data-testid='search-uri']").setValue("viking://resources");

    await submitSearch(wrapper, "**/*.md");

    expect(mocks.searchGlob).toHaveBeenCalledTimes(1);
    expect(mocks.searchGlob.mock.calls[0]![0]).toEqual({
      pattern: "**/*.md",
      uri: "viking://resources",
    });
    // title 回退取 uri，与路径列同文本 → 至少出现一次即可
    expect(findExactTexts(wrapper, "viking://resources/a/b.md").length).toBeGreaterThanOrEqual(1);
  });

  it("grep 模式提交：POST /search/grep，命中列表渲染行号与片段", async () => {
    mocks.searchGrep.mockResolvedValue(
      envelope({ matches: [makeGrepHit({ uri: "viking://resources/x.md", line: 3, content: "目标行" })] })
    );
    const { wrapper } = await mountSearch("user");
    await switchMode(wrapper, "内容 grep");
    await wrapper.find("input[data-testid='search-uri']").setValue("viking://resources");

    await submitSearch(wrapper, "目标");

    expect(mocks.searchGrep).toHaveBeenCalledTimes(1);
    expect(mocks.searchGrep.mock.calls[0]![0]).toEqual({
      pattern: "目标",
      uri: "viking://resources",
    });
    expect(wrapper.text()).toContain("目标行");
    expect(wrapper.text()).toContain("L3");
  });

  it("结果条目点击跳转 /browse/resources?uri=<path>（跳转参数被测试锁定）", async () => {
    const { wrapper, router } = await mountSearch("user");

    await submitSearch(wrapper, "看板");

    const hit = findExactTexts(wrapper, "viking://resources/docs/plan.md")[0];
    expect(hit, "应存在命中条目路径").toBeDefined();
    await hit!.trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/browse/resources");
    expect(router.currentRoute.value.query.uri).toBe("viking://resources/docs/plan.md");
  });

  it("as_user_id 注入：admin 选择代看后提交 find，请求携带被选用户 id", async () => {
    const { wrapper } = await mountSearch("admin");
    await pickImpersonateUser(wrapper, "alice (alice)");
    expect(wrapper.text()).toContain("代看模式");

    await submitSearch(wrapper, "看板");

    expect(mocks.searchFind).toHaveBeenCalledTimes(1);
    expect(mocks.searchFind.mock.calls[0]![0]).toMatchObject({ query: "看板", as_user_id: 3 });
  });

  it("真机形状 find 分组响应：resources/skills 命中平铺渲染并标注个人空间", async () => {
    mocks.searchFind.mockResolvedValue(
      envelope({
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
      })
    );
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "memory");

    // 无 title 命中以 uri 兼作标题与路径，故同一 uri 出现 ≥1 次即可（不断言唯一）
    expect(findExactTexts(wrapper, "viking://user/brwadmin/.abstract.md").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "viking://user/brwadmin/skills/.overview.md").length).toBeGreaterThan(0);
    // 两条命中均属个人空间 → 两个「个人空间」Tag
    expect(personalTags(wrapper)).toHaveLength(2);
    // 分数渲染（真机浮点保留 4 位）
    expect(wrapper.text()).toContain("0.7030");
  });

  it("find 高级参数：limit/score_threshold 进入 body", async () => {
    const { wrapper } = await mountSearch("user");

    await wrapper.find("[data-testid='advanced-toggle']").trigger("click");
    await flushPromises();
    await wrapper.find("input[data-testid='advanced-limit']").setValue("5");
    await wrapper.find("input[data-testid='advanced-score-threshold']").setValue("0.5");
    await submitSearch(wrapper, "记忆");

    expect(mocks.searchFind).toHaveBeenCalledTimes(1);
    expect(mocks.searchFind.mock.calls[0]![0]).toEqual({
      query: "记忆",
      limit: 5,
      score_threshold: 0.5,
    });
  });

  it("grep 高级参数：node_limit 进入 body；非数字内联报错且不发请求", async () => {
    const { wrapper } = await mountSearch("user");
    await switchMode(wrapper, "内容 grep");

    await wrapper.find("[data-testid='advanced-toggle']").trigger("click");
    await flushPromises();
    await wrapper.find("input[data-testid='advanced-node-limit']").setValue("abc");
    await submitSearch(wrapper, "TODO");

    expect(wrapper.text()).toContain("高级参数须为数字");
    expect(mocks.searchGrep).not.toHaveBeenCalled();

    await wrapper.find("input[data-testid='advanced-node-limit']").setValue("10");
    await submitSearch(wrapper, "TODO");

    expect(mocks.searchGrep).toHaveBeenCalledTimes(1);
    expect(mocks.searchGrep.mock.calls[0]![0]).toEqual({
      pattern: "TODO",
      uri: "viking://resources",
      node_limit: 10,
    });
  });

  it("提交后切换代看视角：检索自动重发并携带新 as_user_id", async () => {
    const { wrapper } = await mountSearch("admin");

    await submitSearch(wrapper, "记忆");

    expect(mocks.searchFind).toHaveBeenCalledTimes(1);
    expect(mocks.searchFind.mock.calls[0]![0]).toEqual({ query: "记忆" });

    await pickImpersonateUser(wrapper, "alice (alice)");
    await flushPromises();
    await flushPromises();

    expect(mocks.searchFind.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(mocks.searchFind.mock.calls.at(-1)![0]).toMatchObject({ query: "记忆", as_user_id: 3 });
  });

  it("检索失败（OV 403）时 Alert 展示错误原文而非空结果假成功", async () => {
    mocks.searchFind.mockRejectedValue(new HttpError("普通用户仅可查看本人数据", 403));
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "看板");

    expect(wrapper.find("[data-testid='search-load-error']").text()).toContain(
      "普通用户仅可查看本人数据"
    );
    expect(wrapper.text()).not.toContain("BRW 看板计划");
  });

  it("个人空间标注：viking://user/ 前缀命中渲染「个人空间」Tag，且结果不被隐藏", async () => {
    mocks.searchFind.mockResolvedValue(
      envelope({
        results: [
          makeFindHit({
            uri: "viking://user/default/memories/profile.md",
            title: "个人档案",
          }),
        ],
      })
    );
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "档案");

    expect(personalTags(wrapper).length).toBe(1);
    // 不隐藏：命中条目与路径仍完整渲染
    expect(wrapper.text()).toContain("个人档案");
    expect(wrapper.text()).toContain("viking://user/default/memories/profile.md");
  });

  it("个人空间标注：viking://user 精确值同样标注 Tag", async () => {
    mocks.searchFind.mockResolvedValue(
      envelope({ results: [makeFindHit({ uri: "viking://user", title: "用户根" })] })
    );
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "用户");

    expect(personalTags(wrapper).length).toBe(1);
    // title 回退取 uri，与路径列同文本 → 至少出现一次即可
    expect(findExactTexts(wrapper, "viking://user").length).toBeGreaterThanOrEqual(1);
  });

  it("个人空间标注：全局空间命中不渲染 Tag", async () => {
    // 默认夹具即 viking://resources/docs/plan.md 全局命中
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "看板");

    expect(wrapper.text()).toContain("BRW 看板计划");
    expect(personalTags(wrapper)).toHaveLength(0);
  });

  it("个人空间标注：viking://users 相似前缀不误标", async () => {
    mocks.searchFind.mockResolvedValue(
      envelope({ results: [makeFindHit({ uri: "viking://users/team/a.md", title: "团队资源" })] })
    );
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "团队");

    expect(wrapper.text()).toContain("团队资源");
    expect(wrapper.text()).toContain("viking://users/team/a.md");
    expect(personalTags(wrapper)).toHaveLength(0);
  });

  it("find 结果字段容错：未知形态条目不崩溃，缺字段列显 —", async () => {
    // 故意给非标准条目：无 title、无 score、content 为数字（类型漂移容忍）
    mocks.searchFind.mockResolvedValue(
      envelope({ items: [{ uri: "viking://resources/odd.md", content: 42 }, "纯字符串条目"] })
    );
    const { wrapper } = await mountSearch("user");

    await submitSearch(wrapper, "x");

    expect(mocks.searchFind).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain("纯字符串条目");
    expect(findExactTexts(wrapper, "viking://resources/odd.md").length).toBeGreaterThanOrEqual(1);
    expect(findExactTexts(wrapper, "—").length).toBeGreaterThanOrEqual(1);
  });
});
