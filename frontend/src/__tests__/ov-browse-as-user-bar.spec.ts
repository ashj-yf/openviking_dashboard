/**
 * 代看视角切换条（ov/browse/components/AsUserBar.vue）单元测试 —— 现网 AsUserBar.test.tsx 的逐条移植（M14b）
 *
 * 现网用 MSW 捕获 /api/v1/users 请求；FA 口径（DEC-056）改为 vi.mock 的 OVUserAPI.list 替身，
 * 接入断言改为「被调用 / 未被调用」（数据源与 enabled 随角色）。
 * 角色由 view prop 传入（组件无 store 依赖），挂载只需 i18n。
 * 挂载约定照 M13a/M13c：attachTo 文档树 + 关闭 Transition stub（EP 下拉过渡钩子依赖真实 DOM）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvBrowseCommon from "@/locales/langs/ov/browse-common.zh.json";
import type { OVUserListItem } from "@/api/ov/user";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
}));

vi.mock("@/api/ov/user", () => ({
  OVUserAPI: { list: mocks.list },
  default: { list: mocks.list },
}));

import AsUserBar from "@/views/ov/browse/components/AsUserBar.vue";

// ────────────── 夹具（照现网 AsUserBar.test.tsx 的 users 响应形状） ──────────────

function makeUser(overrides: Partial<OVUserListItem> = {}): OVUserListItem {
  return {
    id: 1,
    username: "root",
    role: "admin",
    auth_source: "local",
    is_active: true,
    tenant_id: null,
    account_id: null,
    ov_user_id: null,
    ov_role: null,
    has_key: false,
    key_state: "current",
    key_synced_at: null,
    must_change_password: false,
    last_login_at: null,
    created_at: null,
    is_env_admin: false,
    ...overrides,
  };
}

/** 默认夹具：ov_user_id 缺省 → 选项标签退化为纯 username（与组件回退一致） */
function defaultUsers(): OVUserListItem[] {
  return [
    makeUser({ id: 1, username: "root" }),
    makeUser({ id: 7, username: "alice" }),
    // ov_user_id 有值 → 标签 "bob (bob-ov)"
    makeUser({ id: 9, username: "bob", ov_user_id: "bob-ov" }),
    // 缺 username（空串）→ 不参与下拉
    makeUser({ id: 10, username: "", ov_user_id: "ghost-ov" }),
  ];
}

function listResponse(rows: OVUserListItem[]) {
  return { data: { code: 0, msg: "成功", data: rows, status_code: 200, success: true } };
}

const mounted: VueWrapper[] = [];

async function mountBar(
  options: { role?: "admin" | "team_admin" | "user"; value?: number | null } = {},
): Promise<VueWrapper> {
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh, ...zhOvBrowseCommon } },
  });
  const wrapper = mount(AsUserBar, {
    props: { value: options.value ?? null, view: { role: options.role } },
    attachTo: document.body,
    global: { plugins: [i18n], stubs: { transition: false } },
  });
  mounted.push(wrapper);
  await flushPromises();
  return wrapper;
}

/** attachTo 挂载的 wrapper 须显式卸载，避免 DOM（含 teleport 内容）在用例间残留 */
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

/** 操作组件内的 ElSelect：点开下拉 → 在当前可见 popper 内点选目标选项（同 M13b spec 口径） */
async function pickOption(optionText: string): Promise<void> {
  const wrapper = mounted.at(-1)!;
  const trigger = wrapper.find(".as-user-select .el-select__wrapper");
  expect(trigger.exists(), "应存在下拉触发器").toBe(true);
  await trigger.trigger("click");
  await flushPromises();
  const items = [...document.querySelectorAll<HTMLElement>(".el-select-dropdown__item")].filter(
    (item) => {
      const popper = item.closest<HTMLElement>(".el-popper");
      return !!popper && popper.style.display !== "none";
    }
  );
  const target = items.find((item) => item.textContent?.trim() === optionText);
  expect(target, `下拉中应存在选项 ${optionText}（当前打开的下拉内）`).toBeTruthy();
  target!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
}

/** 清空选择：EP Select clearable 的清除按钮在 hover 后渲染（hover 监听在 select 根元素上） */
async function clearSelection(): Promise<void> {
  const wrapper = mounted.at(-1)!;
  const selectRoot = wrapper.find(".as-user-select");
  await selectRoot.trigger("mouseenter");
  await flushPromises();
  const clear = document.querySelector<HTMLElement>(".as-user-select .el-select__clear");
  expect(clear, "hover 后应出现清除按钮").toBeTruthy();
  clear!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
}

beforeEach(() => {
  mocks.list.mockReset();
  mocks.list.mockResolvedValue(listResponse(defaultUsers()));
});

describe("AsUserBar 代看视角切换", () => {
  it("user 角色不渲染（自助看板无代看入口），且不拉用户列表", async () => {
    await mountBar({ role: "user" });

    expect(document.querySelector("[data-testid='as-user-bar']")).toBeNull();
    expect(mocks.list).not.toHaveBeenCalled();
  });

  it("admin 渲染代看条与用户选择器；拉取用户列表填充选项；未选择时无代看 Alert", async () => {
    const wrapper = await mountBar({ role: "admin" });

    expect(wrapper.find("[data-testid='as-user-bar']").exists()).toBe(true);
    expect(mocks.list).toHaveBeenCalledTimes(1);
    await pickOption("alice");
    // 选中后受控 value 未回填前，本组件不发代看警示（警示随 value prop 渲染）
    expect(wrapper.find("[data-testid='as-user-bar']").text()).not.toContain("代看模式");

    const second = await mountBar({ role: "admin", value: 7 });
    expect(second.text()).toContain("代看模式");
    expect(second.text()).not.toContain("暂无可代看用户");
  });

  it("team_admin 同样渲染选择器（选项同为全量用户列表，越权由后端 403 兜底）", async () => {
    const wrapper = await mountBar({ role: "team_admin" });

    expect(wrapper.find("[data-testid='as-user-bar']").exists()).toBe(true);
    expect(mocks.list).toHaveBeenCalledTimes(1);
    await pickOption("root");
  });

  it("选项 label：ov_user_id 有值时为 username (ov_user_id)，缺 username 不参与下拉", async () => {
    const wrapper = await mountBar({ role: "admin" });

    const trigger = wrapper.find(".as-user-select .el-select__wrapper");
    await trigger.trigger("click");
    await flushPromises();
    const items = [...document.querySelectorAll<HTMLElement>(".el-select-dropdown__item")].filter(
      (item) => {
        const popper = item.closest<HTMLElement>(".el-popper");
        return !!popper && popper.style.display !== "none";
      }
    );
    const labels = items.map((item) => item.textContent?.trim());
    expect(labels).toContain("root");
    expect(labels).toContain("alice");
    expect(labels).toContain("bob (bob-ov)");
    // 缺 username 的条目不参与下拉
    expect(labels).not.toContain("ghost-ov");
    expect(labels).toHaveLength(3);
  });

  it("选中用户后 change(7) 回传 id；受控回填 value=7 后展示代看警示（id 回显）", async () => {
    const wrapper = await mountBar({ role: "admin" });
    await pickOption("alice");

    expect(wrapper.emitted<{ id: number }>("change")?.at(-1)).toEqual([7]);

    await wrapper.setProps({ value: 7 });
    expect(wrapper.text()).toContain("代看模式");
    expect(wrapper.text()).toContain("正在查看用户 7 的数据");
  });

  it("清空选择回传 null（退出代看）", async () => {
    const wrapper = await mountBar({ role: "admin", value: 7 });
    expect(wrapper.text()).toContain("正在查看用户 7 的数据");

    await clearSelection();

    expect(wrapper.emitted<{ id: number | null }>("change")?.at(-1)).toEqual([null]);
    await wrapper.setProps({ value: null });
    expect(wrapper.text()).not.toContain("代看模式");
  });

  it("用户列表为空时下拉空态「暂无可代看用户」", async () => {
    mocks.list.mockResolvedValue(listResponse([]));
    const wrapper = await mountBar({ role: "admin" });

    const trigger = wrapper.find(".as-user-select .el-select__wrapper");
    await trigger.trigger("click");
    await flushPromises();

    expect(document.body.textContent).toContain("暂无可代看用户");
  });

  it("用户列表请求失败时下拉保持空态不崩（错误由拦截器统一提示）", async () => {
    mocks.list.mockRejectedValue(new Error("boom"));
    const wrapper = await mountBar({ role: "admin" });

    const trigger = wrapper.find(".as-user-select .el-select__wrapper");
    await trigger.trigger("click");
    await flushPromises();

    expect(document.body.textContent).toContain("暂无可代看用户");
  });
});
