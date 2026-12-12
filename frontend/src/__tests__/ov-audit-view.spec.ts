/**
 * 操作审计页（ov/audit/index.vue）单元测试 —— 现网 AuditListPage.test.tsx 的逐条移植（M13c）
 *
 * 替身接口（DEC-052）：`/ov_audit/*` 后端 M9 落地，接口模块以 vi.mock 替身；
 * 标签页按权限点显示（`ov:audit:query` / `ov:audit:ov`，经 checkPerm），标签文案按角色呈现（现网口径）。
 *
 * 时间口径：夹具与断言一律用带时区偏移（Z 结尾）的 ISO 串；fmtDateTime 按 UTC 渲染，与时区无关。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { nextTick } from "vue";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvAudit from "@/locales/langs/ov/audit.zh.json";
import { ElDatePicker, ElSelect } from "element-plus";
import { HttpError } from "@utils";
import { useUserStore } from "@stores";

const mocks = vi.hoisted(() => ({
  listLogs: vi.fn(),
  listOvLogs: vi.fn(),
}));

vi.mock("@/api/ov/audit", () => ({
  OVAuditAPI: {
    listLogs: mocks.listLogs,
    listOvLogs: mocks.listOvLogs,
  },
  default: {
    listLogs: mocks.listLogs,
    listOvLogs: mocks.listOvLogs,
  },
}));

import AuditPage from "@/views/ov/audit/index.vue";

interface AuditLogFixture {
  id: number;
  actor_user_id: number | null;
  actor_name: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  detail: Record<string, unknown> | null;
  ip: string | null;
  created_at: string;
}

function makeAuditLog(overrides: Partial<AuditLogFixture> = {}): AuditLogFixture {
  return {
    id: 1,
    actor_user_id: 1,
    actor_name: "root",
    action: "tenant.create",
    target_type: "tenant",
    target_id: "acme",
    detail: { account_id: "acme" },
    ip: "10.0.0.8",
    created_at: "2026-11-01T08:00:00Z",
    ...overrides,
  };
}

function paged(items: AuditLogFixture[], total = items.length, page = 1, pageSize = 20) {
  return {
    data: {
      code: 0,
      msg: "成功",
      data: { items, total, page, page_size: pageSize },
      status_code: 200,
      success: true,
    },
  };
}

/** 测试用消息与 `@/locales` 的加载结果一致：两个大文件 + OV 审计域分域文案 */
const zhMessages = { ...zh, ...zhOvAudit };

const OV_ME_BASE = {
  id: 1,
  username: "admin",
  role: "admin" as const,
  is_active: true,
  tenant_id: null,
  account_id: null,
  ov_user_id: null,
  ov_role: null,
  has_ov_key: false,
  key_synced_at: null,
  must_change_password: false,
  is_env_admin: false,
};

function setupPinia(role: "admin" | "team_admin"): Pinia {
  const pinia = createPinia();
  setActivePinia(pinia);
  const userStore = useUserStore(pinia);
  // checkPerm 依据：非超管 + 显式权限点集合（admin 双权限点，team_admin 仅本地审计）
  userStore.info = {
    id: role === "admin" ? 1 : 5,
    username: role === "admin" ? "admin" : "boss",
    roles: [],
  };
  userStore.prems = role === "admin" ? ["ov:audit:query", "ov:audit:ov"] : ["ov:audit:query"];
  userStore.ovMe = { ...OV_ME_BASE, role, id: role === "admin" ? 1 : 5 };
  return pinia;
}

async function mountAuditPage(role: "admin" | "team_admin"): Promise<VueWrapper> {
  const pinia = setupPinia(role);
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });
  // 挂载约定（同 M13a tenant 页 spec）：attachTo 文档树 + 关闭 VTU 的 Transition stub
  const wrapper = mount(AuditPage, {
    global: { plugins: [pinia, i18n], stubs: { transition: false } },
    attachTo: document.body,
  });
  await flushPromises();
  mounted.push(wrapper);
  return wrapper;
}

/** attachTo 挂载的 wrapper 须显式卸载，避免 DOM 在用例间残留 */
const mounted: VueWrapper[] = [];
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

function findButton(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll("button").find((b) => b.text().includes(text));
  expect(button, `找不到按钮「${text}」`).toBeDefined();
  return button!;
}

function findTab(wrapper: VueWrapper, label: string) {
  return wrapper.findAll(".el-tabs__item").find((item) => item.text().includes(label));
}

describe("操作审计页（/audit-logs）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
  });

  it("1. 渲染审计行：操作人、动作、UTC 时间与目标拼接；目标为空时显示 —", async () => {
    mocks.listLogs.mockResolvedValue(
      paged([
        makeAuditLog({
          id: 1,
          actor_name: "root",
          action: "tenant.create",
          target_type: "tenant",
          target_id: "acme",
          ip: "10.0.0.8",
          created_at: "2026-11-01T08:30:00Z",
          detail: { account_id: "acme" },
        }),
        makeAuditLog({
          id: 2,
          actor_name: "boss",
          action: "user.disable",
          target_type: null,
          target_id: null,
          ip: "192.168.1.2",
          created_at: "2026-11-02T09:00:00Z",
          detail: null,
        }),
      ])
    );
    const wrapper = await mountAuditPage("admin");

    expect(wrapper.text()).toContain("tenant.create");
    expect(wrapper.text()).toContain("root");
    expect(wrapper.text()).toContain("2026-11-01 08:30");
    expect(wrapper.text()).toContain("tenant:acme");
    expect(wrapper.text()).toContain("boss");
    expect(wrapper.text()).toContain("user.disable");
    expect(wrapper.text()).toContain("2026-11-02 09:00");
    // 第二行 target 为空 → 目标列显示占位符（其 IP 存在，避免多个 — 竞争）
    expect(wrapper.text().match(/—/g)).toHaveLength(1);
  });

  it("2. 详情抽屉展示基础字段与 detail JSON；detail 为 null 时显示「无详情」占位", async () => {
    mocks.listLogs.mockResolvedValue(
      paged([
        makeAuditLog({
          id: 1,
          actor_name: "root",
          action: "tenant.create",
          detail: { account_id: "acme", count: 3 },
        }),
        makeAuditLog({
          id: 2,
          actor_name: "boss",
          action: "user.disable",
          target_type: null,
          detail: null,
        }),
      ])
    );
    const wrapper = await mountAuditPage("admin");

    const detailButtons = wrapper.findAll("button").filter((b) => b.text() === "详情");
    expect(detailButtons.length).toBeGreaterThanOrEqual(2);

    await detailButtons[0]!.trigger("click");
    await flushPromises();

    const drawer = wrapper.find(".el-drawer");
    expect(drawer.exists()).toBe(true);
    expect(drawer.text()).toContain('"account_id": "acme"');
    expect(drawer.text()).toContain('"count": 3');
    expect(drawer.text()).toContain("操作人");
    expect(drawer.text()).toContain("tenant.create");

    // 不关抽屉直接查看第二行：抽屉内容切换为该记录，detail 为 null → 无详情占位
    await detailButtons[1]!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".el-drawer").text()).toContain("无详情");
    expect(wrapper.find(".el-drawer").text()).toContain("user.disable");
  });

  it("3. 选择动作域并输入操作人后查询：请求携带 action 与 actor，并回到第 1 页", async () => {
    // 先切到第 2 页再提交筛选，「回到第 1 页」由此可被真实区分（非初始页的巧合）。
    // 过滤结果须跨多页（45 行）：否则 EP 分页器会把越界页自动纠正回 1，掩盖页面是否真的重置。
    const authRows: AuditLogFixture[] = Array.from({ length: 25 }, (_, index) =>
      makeAuditLog({
        id: index + 1,
        actor_name: index % 2 === 0 ? "root" : "boss",
        action: "auth.login.success",
        target_type: null,
        target_id: null,
      })
    );
    const tenantRows: AuditLogFixture[] = Array.from({ length: 45 }, (_, index) =>
      makeAuditLog({
        id: 100 + index,
        actor_name: "boss",
        action: "tenant.create",
        target_type: "tenant",
        target_id: "acme",
      })
    );
    const rows = [...authRows, ...tenantRows];
    mocks.listLogs.mockImplementation(
      (query: { action?: string; actor?: string; page: number; page_size: number }) => {
        const filtered = rows.filter(
          (row) =>
            (!query.action || row.action.startsWith(query.action)) &&
            (!query.actor || row.actor_name.includes(query.actor))
        );
        return Promise.resolve(
          paged(
            filtered.slice((query.page - 1) * query.page_size, query.page * query.page_size),
            filtered.length,
            query.page,
            query.page_size
          )
        );
      }
    );
    const wrapper = await mountAuditPage("admin");
    expect(wrapper.text()).toContain("auth.login.success");

    const pageTwo = wrapper.findAll(".el-pager li").find((li) => li.text().trim() === "2");
    expect(pageTwo).toBeDefined();
    await pageTwo!.trigger("click");
    await flushPromises();
    expect(mocks.listLogs).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));

    // jsdom 下直接以组件事件驱动筛选控件（现网以 antd canonical 方式操作，意图相同）：
    // 动作域 Select 取第一个（筛选卡片先于分页 sizeChanger 渲染）。
    const actionSelect = wrapper.findComponent(ElSelect);
    actionSelect.vm.$emit("update:modelValue", "tenant.");
    await nextTick();
    await wrapper.find("input[placeholder='操作人']").setValue("boss");
    await findButton(wrapper, "查询").trigger("click");
    await flushPromises();

    expect(mocks.listLogs).toHaveBeenLastCalledWith(
      expect.objectContaining({ action: "tenant.", actor: "boss", page: 1, page_size: 20 })
    );
    // 过滤后 auth 域行不再出现
    expect(wrapper.text()).not.toContain("auth.login.success");
    expect(wrapper.text()).toContain("tenant.create");
  });

  it("4. 提交时间范围后请求携带 start / end（ISO 8601 的 UTC 表示）", async () => {
    mocks.listLogs.mockResolvedValue(paged([makeAuditLog()]));
    const wrapper = await mountAuditPage("admin");

    // rc-picker → ElDatePicker：受控模型以 Date 对径提交，页面负责以 toISOString() 转 ISO UTC 后随查询提交
    const datePicker = wrapper.findComponent(ElDatePicker);
    datePicker.vm.$emit("update:modelValue", [
      new Date("2026-01-01T08:00:00Z"),
      new Date("2026-01-02T09:00:00Z"),
    ]);
    await nextTick();
    await findButton(wrapper, "查询").trigger("click");
    await flushPromises();

    expect(mocks.listLogs).toHaveBeenLastCalledWith(
      expect.objectContaining({
        start: "2026-01-01T08:00:00.000Z",
        end: "2026-01-02T09:00:00.000Z",
        page: 1,
      })
    );
  });

  it("5. 受控分页：切到第 2 页时请求携带 page=2 并渲染第二页数据", async () => {
    const rows: AuditLogFixture[] = Array.from({ length: 25 }, (_, index) =>
      makeAuditLog({
        id: index + 1,
        actor_name: `user${index + 1}`,
        action: "auth.logout",
        target_type: null,
        target_id: null,
        detail: null,
        ip: null,
        created_at: "2026-11-01T00:00:00Z",
      })
    );
    mocks.listLogs.mockImplementation((query: { page: number; page_size: number }) =>
      Promise.resolve(
        paged(
          rows.slice((query.page - 1) * query.page_size, query.page * query.page_size),
          rows.length,
          query.page,
          query.page_size
        )
      )
    );
    const wrapper = await mountAuditPage("admin");

    expect(wrapper.text()).toContain("user1");
    expect(mocks.listLogs).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ page: 1, page_size: 20 })
    );

    const pageTwo = wrapper.findAll(".el-pager li").find((li) => li.text().trim() === "2");
    expect(pageTwo).toBeDefined();
    await pageTwo!.trigger("click");
    await flushPromises();

    expect(mocks.listLogs).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 2, page_size: 20 })
    );
    expect(wrapper.text()).toContain("user21");
    expect(wrapper.text()).not.toContain("user1");
  });

  it("6. 团队管理员可见本地审计列表，但没有「OV 审计」标签页", async () => {
    mocks.listLogs.mockResolvedValue(paged([makeAuditLog()]));
    const wrapper = await mountAuditPage("team_admin");

    expect(wrapper.text()).toContain("tenant.create");
    // team_admin 数据为本团队收窄视图（AUD-3 / DEC-038），标签不再是「本平台审计」
    expect(findTab(wrapper, "本团队审计")).toBeDefined();
    expect(findTab(wrapper, "本平台审计")).toBeUndefined();
    expect(findTab(wrapper, "OV 审计")).toBeUndefined();
  });

  it("7. 平台管理员两个标签页都有；OV 审计标签页展示原始 JSON 并可查看完整 JSON", async () => {
    mocks.listLogs.mockResolvedValue(paged([makeAuditLog()]));
    const wrapper = await mountAuditPage("admin");

    expect(findTab(wrapper, "本平台审计")).toBeDefined();
    expect(findTab(wrapper, "OV 审计")).toBeDefined();

    mocks.listOvLogs.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: {
          total: 1,
          items: [{ ts: "2026-11-01T00:00:00Z", actor: "ovadmin", action: "vm.create" }],
        },
        status_code: 200,
        success: true,
      },
    });
    await findTab(wrapper, "OV 审计")!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain('"actor": "ovadmin"');
    expect(wrapper.text()).toContain("OV 侧审计原始数据，字段随真机抓包固化");

    await findButton(wrapper, "查看完整 JSON").trigger("click");
    await flushPromises();
    // 关闭状态的抽屉 DOM 仍存在（v-show），按标题过滤出 OV 审计的 JSON 抽屉
    const jsonDrawer = wrapper
      .findAll(".el-drawer")
      .find((drawer) => drawer.text().includes("OV 审计原始 JSON"));
    expect(jsonDrawer).toBeDefined();
    expect(jsonDrawer!.text()).toContain('"action": "vm.create"');
  });

  it("8. OV 透传失败时展示后端错误原文并提供「重试」", async () => {
    mocks.listLogs.mockResolvedValue(paged([makeAuditLog()]));
    mocks.listOvLogs.mockRejectedValue(new HttpError("OV 审计暂不可用", 500));
    const wrapper = await mountAuditPage("admin");

    await findTab(wrapper, "OV 审计")!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("OV 审计暂不可用");
    expect(findButton(wrapper, "重试")).toBeDefined();
    // 重试会再次发起透传请求
    const calledBefore = mocks.listOvLogs.mock.calls.length;
    await findButton(wrapper, "重试").trigger("click");
    await flushPromises();
    expect(mocks.listOvLogs.mock.calls.length).toBe(calledBefore + 1);
  });

  it("9. 本地列表查询失败时在页面内以告警条展示后端错误原文，而不是空表假成功", async () => {
    // 注入须晚于 beforeEach 的默认 mock：本用例显式 reject（同现网先例）
    mocks.listLogs.mockRejectedValue(new HttpError("boom", 500));
    const wrapper = await mountAuditPage("admin");

    expect(wrapper.text()).toContain("boom");
    expect(findButton(wrapper, "重试")).toBeDefined();
    expect(wrapper.text()).not.toContain("tenant.create");
    // 重试会再次发起列表请求
    const calledBefore = mocks.listLogs.mock.calls.length;
    await findButton(wrapper, "重试").trigger("click");
    await flushPromises();
    expect(mocks.listLogs.mock.calls.length).toBe(calledBefore + 1);
  });
});
