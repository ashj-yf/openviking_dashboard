/**
 * 会话页（ov/browse/sessions/index.vue）单元测试 —— 现网 SessionsPage.test.tsx 的逐条移植（M14c）
 *
 * 列表 → 详情只读时间线（detail.messages + context.messages 按序组装）；context 与 tool-results
 * 默认折叠；失败与「空」区分（F3 口径）；真机 v0.5.5 形状（session_id/uri/mod_time、
 * context.parts[].text、{tool_results:[...]} 包装）容错渲染；代看视角经 AsUserBar 注入 as_user_id。
 *
 * 替身接口（DEC-052/DEC-056）：接口模块 vi.mock 替身并断言调用参数（现网 MSW 捕获的等价移植）。
 * 挂载约定照 M13a/M13c/M14b：attachTo 文档树 + 关闭 Transition stub（EP 抽屉过渡钩子依赖真实 DOM）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvBrowseCommon from "@/locales/langs/ov/browse-common.zh.json";
import zhOvBrowseSessions from "@/locales/langs/ov/browse-sessions.zh.json";
import { HttpError } from "@utils";
import { useUserStore } from "@stores";
import type { OVMeOut, OVUserListItem } from "@/api/ov/user";
import SessionsPage from "@/views/ov/browse/sessions/index.vue";

const mocks = vi.hoisted(() => ({
  sessionList: vi.fn(),
  sessionDetail: vi.fn(),
  sessionContext: vi.fn(),
  sessionToolResults: vi.fn(),
  userList: vi.fn(),
}));

vi.mock("@/api/ov/browse", () => ({
  OVBrowseAPI: {
    sessionList: mocks.sessionList,
    sessionDetail: mocks.sessionDetail,
    sessionContext: mocks.sessionContext,
    sessionToolResults: mocks.sessionToolResults,
  },
  default: {
    sessionList: mocks.sessionList,
    sessionDetail: mocks.sessionDetail,
    sessionContext: mocks.sessionContext,
    sessionToolResults: mocks.sessionToolResults,
  },
}));

vi.mock("@/api/ov/user", () => ({
  OVUserAPI: { list: mocks.userList },
  default: { list: mocks.userList },
}));

// ────────────── 夹具（照现网 mocks/domains/browse.ts 的 sessions 区块形状） ──────────────

interface SessionRow {
  id?: string;
  title?: string | null;
  status?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
  [key: string]: unknown;
}

function makeSessionRow(overrides: Partial<SessionRow> = {}): SessionRow {
  return {
    id: "sess-1",
    title: "默认会话",
    status: "active",
    created_at: "2026-11-30T08:00:00Z",
    updated_at: "2026-11-30T09:00:00Z",
    ...overrides,
  };
}

/** 真机 v0.5.5 会话行形状（2026-12-11 抓包）：session_id/uri/is_dir/mod_time。 */
function makeRealSessionRow(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    session_id: "sess-real-1",
    uri: "viking://user/alice/sessions/sess-real-1",
    is_dir: false,
    mod_time: "2026-12-11T08:29:17.000Z",
    ...overrides,
  };
}

const DEFAULT_DETAIL_PAYLOAD: Record<string, unknown> = {
  id: "sess-1",
  title: "默认会话",
  status: "active",
  messages: [
    { role: "user", content: "你好", created_at: "2026-11-30T08:00:00Z" },
    { role: "assistant", content: "你好，有什么可以帮你？", created_at: "2026-11-30T08:00:05Z" },
  ],
};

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

/** 现网 renderSessions 的等价物：admin 登录态 + 默认会话夹具 + 渲染。 */
async function mountSessions(): Promise<VueWrapper> {
  const pinia = setupPinia("admin");
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh, ...zhOvBrowseCommon, ...zhOvBrowseSessions } },
  });
  const wrapper = mount(SessionsPage, {
    attachTo: document.body,
    global: { plugins: [pinia, i18n], stubs: { transition: false } },
  });
  mounted.push(wrapper);
  await flushPromises();
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

beforeEach(() => {
  mocks.sessionList.mockReset();
  mocks.sessionDetail.mockReset();
  mocks.sessionContext.mockReset();
  mocks.sessionToolResults.mockReset();
  mocks.userList.mockReset();
  mocks.sessionList.mockResolvedValue(
    envelope([
      makeSessionRow({ id: "sess-1", title: "默认会话" }),
      makeSessionRow({ id: "sess-2", title: "迁移会话", status: "archived" }),
    ]),
  );
  mocks.sessionDetail.mockResolvedValue(envelope(DEFAULT_DETAIL_PAYLOAD));
  mocks.sessionContext.mockResolvedValue(
    envelope({ uri: "viking://sessions/sess-1/context", abstract: "上下文摘要" }),
  );
  mocks.sessionToolResults.mockResolvedValue(
    envelope([
      { id: "tr-1", tool: "search", content: "结果文本" },
      { id: "tr-2", tool: "glob", content: "文件列表" },
    ]),
  );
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

/** 点击会话行名称（现网行点击进入详情的入口） */
async function openSessionDetail(wrapper: VueWrapper, title: string): Promise<void> {
  await findButton(wrapper, title).trigger("click");
  await flushPromises();
  await flushPromises();
}

/** 折叠面板头：EP Collapse 的 header 元素按文本匹配 */
function findCollapseHeader(wrapper: VueWrapper, text: string) {
  const header = wrapper
    .findAll(".el-collapse-item__header")
    .find((h) => h.text().includes(text));
  expect(header, `找不到折叠面板「${text}」`).toBeDefined();
  return header!;
}

/** 当前打开的抽屉：EP Drawer 的 v-show 挂在 .el-overlay 上，面板本身不带 display 样式 */
function visibleDrawer(): HTMLElement | null {
  return (
    [...document.querySelectorAll<HTMLElement>(".el-drawer")].find((d) => {
      const overlay = d.closest<HTMLElement>(".el-overlay");
      if (!overlay) return false;
      return overlay.style.display !== "none" && d.style.display !== "none";
    }) ?? null
  );
}

/** 操作页面内 AsUserBar 的 ElSelect：点开下拉 → 在可见 popper 中点选选项 */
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

// ══════════════════ SessionsPage ══════════════════

describe("SessionsPage（/browse/sessions）", () => {
  it("列表渲染会话行：名称/时间/状态", async () => {
    const wrapper = await mountSessions();
    expect(findExactTexts(wrapper, "默认会话").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "迁移会话").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "active").length).toBeGreaterThan(0);
  });

  it("行点击进入详情：加载详情+context+tool-results，时间线按序渲染", async () => {
    const wrapper = await mountSessions();
    await openSessionDetail(wrapper, "默认会话");
    expect(visibleDrawer(), "应存在可见抽屉").toBeTruthy();
    // 详情消息时间线（detail.messages：user 你好 → assistant 你好，有什么可以帮你？）
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "你好").length).toBeGreaterThan(0);
    // context 与 tool-results 请求已发出
    expect(mocks.sessionDetail).toHaveBeenCalledWith("sess-1", { as_user_id: undefined });
    expect(mocks.sessionContext).toHaveBeenCalledWith("sess-1", { as_user_id: undefined });
    expect(mocks.sessionToolResults).toHaveBeenCalledWith("sess-1", { as_user_id: undefined });
    // role 标签区分
    expect(findExactTexts(wrapper, "user").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "assistant").length).toBeGreaterThan(0);
  });

  it("tool-results 默认收起，点击展开", async () => {
    const wrapper = await mountSessions();
    await openSessionDetail(wrapper, "默认会话");
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    // 收起态看不到工具结果内容（antd Collapse 默认 activeKey 为空 → 本移植用 v-if 惰性渲染锁定）。
    expect(wrapper.text()).not.toContain("结果文本");
    // 嵌套 Collapse：外层「工具结果」与内层「search」（夹具 tool 字段）两级都需展开。
    await findCollapseHeader(wrapper, "工具结果").trigger("click");
    await flushPromises();
    await findCollapseHeader(wrapper, "search").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("结果文本");
  });

  it("context 区折叠展示", async () => {
    const wrapper = await mountSessions();
    await openSessionDetail(wrapper, "默认会话");
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    expect(wrapper.text()).not.toContain("上下文摘要");
    await findCollapseHeader(wrapper, "上下文").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("上下文摘要");
  });

  it("代看视角切换经 AsUserBar 注入 as_user_id", async () => {
    const wrapper = await mountSessions();
    expect(findExactTexts(wrapper, "默认会话").length).toBeGreaterThan(0);
    // AsUserBar：admin 视角下拉默认夹具用户 alice（id=3），选择后列表带 as_user_id 重查。
    await pickImpersonateUser(wrapper, "alice (alice)");
    await flushPromises();
    await flushPromises();
    expect(mocks.sessionList).toHaveBeenCalledWith({ as_user_id: 3 });
  });

  // F3（现网 B3 评审）：context / tool-results 失败需与「空」区分，独立错误态呈现。
  it("context 请求失败：展开后显示错误 Alert 而非空 body", async () => {
    const wrapper = await mountSessions();
    mocks.sessionContext.mockRejectedValue(
      new HttpError("context upstream error", 500),
    );
    await openSessionDetail(wrapper, "默认会话");
    // 详情正常渲染，但 context 区展开后应见错误文案。
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    await findCollapseHeader(wrapper, "上下文").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(wrapper.text()).toContain("context upstream error");
  });

  it("tool-results 请求失败：显示错误 Alert，不误显「无工具结果」", async () => {
    const wrapper = await mountSessions();
    mocks.sessionToolResults.mockRejectedValue(
      new HttpError("tool results upstream error", 500),
    );
    await openSessionDetail(wrapper, "默认会话");
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    await findCollapseHeader(wrapper, "工具结果").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(wrapper.text()).toContain("tool results upstream error");
    expect(wrapper.text()).not.toContain("无工具结果");
  });

  // H1（终审）：真机 v0.5.5 会话行形状 session_id/uri/is_dir/mod_time（2026-12-11 抓包）。
  it("真机形状会话行：session_id/uri 渲染、行点击按 session_id 打开详情", async () => {
    mocks.sessionList.mockResolvedValue(envelope([makeRealSessionRow()]));
    const wrapper = await mountSessions();

    // uri 尾段作为标题，mod_time 作为时间列。
    expect(findExactTexts(wrapper, "sess-real-1").length).toBeGreaterThan(0);
    await openSessionDetail(wrapper, "sess-real-1");
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    // 详情请求使用 session_id。
    expect(mocks.sessionDetail).toHaveBeenCalledWith("sess-real-1", { as_user_id: undefined });
  });

  // H1（终审）：真机详情只含元数据，消息在 context.messages[].parts[].text。
  it("真机形状消息：详情无 messages 时时间线从 context.parts[].text 组装", async () => {
    mocks.sessionList.mockResolvedValue(envelope([makeRealSessionRow()]));
    mocks.sessionDetail.mockResolvedValue(
      envelope({
        session_id: "sess-real-1",
        uri: "viking://user/alice/sessions/sess-real-1",
        message_count: 2,
      }),
    );
    mocks.sessionContext.mockResolvedValue(
      envelope({
        uri: "viking://user/alice/sessions/sess-real-1/context",
        messages: [
          {
            role: "user",
            created_at: "2026-12-11T08:00:00Z",
            parts: [{ type: "text", text: "真机问题" }],
          },
          {
            role: "assistant",
            created_at: "2026-12-11T08:00:05Z",
            parts: [{ type: "text", text: "真机回答" }],
          },
        ],
      }),
    );
    const wrapper = await mountSessions();

    await openSessionDetail(wrapper, "sess-real-1");
    expect(findExactTexts(wrapper, "真机问题").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "真机回答").length).toBeGreaterThan(0);
  });

  // H1（终审）：tool-results 真机为 {tool_results:[...]} 包装。
  it("真机形状 tool-results：{tool_results:[...]} 包装解包渲染、非「无工具结果」", async () => {
    mocks.sessionList.mockResolvedValue(envelope([makeRealSessionRow()]));
    mocks.sessionToolResults.mockResolvedValue(
      envelope({
        tool_results: [
          { tool_name: "search", status: "ok", result: "匹配 3 条" },
          { tool_name: "glob", status: "ok", result: "文件 2 个" },
        ],
      }),
    );
    const wrapper = await mountSessions();

    await openSessionDetail(wrapper, "sess-real-1");
    expect(findExactTexts(wrapper, "你好，有什么可以帮你？").length).toBeGreaterThan(0);
    await findCollapseHeader(wrapper, "工具结果").trigger("click");
    await flushPromises();
    // 外层展开后两条目可见（条目正文在二级折叠内，再点开第一条断言）。
    expect(findExactTexts(wrapper, "结果 #1").length).toBeGreaterThan(0);
    expect(findExactTexts(wrapper, "结果 #2").length).toBeGreaterThan(0);
    expect(wrapper.text()).not.toContain("无工具结果");
    await findCollapseHeader(wrapper, "结果 #1").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("匹配 3 条");
  });

  it("OV 错误降级：列表失败呈错", async () => {
    // 先注入再渲染（现网同款顺序：错误注入在渲染前，避免被夹具 reset 冲掉）。
    mocks.sessionList.mockRejectedValue(new HttpError("OV upstream error", 500));
    const wrapper = await mountSessions();
    expect(wrapper.find("[data-testid='sessions-load-error']").text()).toContain(
      "OV upstream error",
    );
    // 重试后错误态保持（替身仍 reject），请求已重新发起。
    await findButton(wrapper, "重试").trigger("click");
    await flushPromises();
    await flushPromises();
    expect(wrapper.find("[data-testid='sessions-load-error']").text()).toContain(
      "OV upstream error",
    );
    expect(mocks.sessionList.mock.calls.length).toBeGreaterThanOrEqual(2);
  });
});
