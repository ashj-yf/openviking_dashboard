/**
 * Skills 页（ov/browse/skills/index.vue）单元测试 —— 现网 SkillsPage.test.tsx 的逐条移植（M14b）
 *
 * 替身接口（DEC-052）：`/ov_browse/*` 后端 M10 才落地，接口模块以 vi.mock 替身；
 * 代看条内的 OVUserAPI.list 同样替身（admin/team_admin 视角填充下拉）。
 * 文案与现网原文逐字一致（ovBrowseSkills / ovBrowseCommon 命名空间）。
 * 挂载约定照 M13a/M13c：attachTo 文档树 + 关闭 Transition stub（EP 抽屉过渡钩子依赖真实 DOM）。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvBrowseCommon from "@/locales/langs/ov/browse-common.zh.json";
import zhOvBrowseSkills from "@/locales/langs/ov/browse-skills.zh.json";
import { HttpError } from "@utils";
import { useUserStore } from "@stores";
import type { BrowseSkillItem, BrowseSkillDetail } from "@/api/ov/browse";
import type { OVMeOut } from "@/api/ov/user";

const mocks = vi.hoisted(() => ({
  skills: vi.fn(),
  skillDetail: vi.fn(),
  userList: vi.fn(),
}));

vi.mock("@/api/ov/browse", () => ({
  OVBrowseAPI: {
    skills: mocks.skills,
    skillDetail: mocks.skillDetail,
  },
  default: {
    skills: mocks.skills,
    skillDetail: mocks.skillDetail,
  },
}));

vi.mock("@/api/ov/user", () => ({
  OVUserAPI: { list: mocks.userList },
  default: { list: mocks.userList },
}));

import SkillsPage from "@/views/ov/browse/skills/index.vue";
import type { OVUserListItem } from "@/api/ov/user";

// ────────────── 夹具（照现网 mocks/domains/browse.ts 的形状） ──────────────

function makeBrowseSkill(overrides: Record<string, unknown> = {}): BrowseSkillItem {
  return {
    name: "openviking-memory",
    description: "读写 OpenViking 记忆与上下文",
    updated_at: "2026-11-20T08:00:00Z",
    ...overrides,
  };
}

function makeBrowseSkillDetail(overrides: Record<string, unknown> = {}): BrowseSkillDetail {
  return {
    name: "openviking-memory",
    description: "读写 OpenViking 记忆与上下文",
    content: "# openviking-memory\n\n按 SKILL.md 指引使用本技能。",
    files: ["SKILL.md"],
    ...overrides,
  };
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

async function mountSkills(role: "admin" | "user"): Promise<VueWrapper> {
  const pinia = setupPinia(role);
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh, ...zhOvBrowseCommon, ...zhOvBrowseSkills } },
  });
  const wrapper = mount(SkillsPage, {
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
  mocks.skills.mockReset();
  mocks.skillDetail.mockReset();
  mocks.userList.mockReset();
  mocks.skills.mockResolvedValue({
    data: { code: 0, msg: "成功", data: [makeBrowseSkill()], status_code: 200, success: true },
  });
  mocks.skillDetail.mockResolvedValue({
    data: {
      code: 0,
      msg: "成功",
      data: makeBrowseSkillDetail(),
      status_code: 200,
      success: true,
    },
  });
  mocks.userList.mockResolvedValue({
    data: { code: 0, msg: "成功", data: [makeUser()], status_code: 200, success: true },
  });
});

// ────────────── 定位辅助 ──────────────

function findButton(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll("button").find((b) => b.text().trim() === text);
  expect(button, `找不到按钮「${text}」`).toBeDefined();
  return button!;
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

/** 清空代看选择（hover select 根元素后点击清除按钮） */
async function clearImpersonation(wrapper: VueWrapper): Promise<void> {
  await wrapper.find(".as-user-select").trigger("mouseenter");
  await flushPromises();
  const clear = document.querySelector<HTMLElement>(".as-user-select .el-select__clear");
  expect(clear, "hover 后应出现清除按钮").toBeTruthy();
  clear!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  await flushPromises();
}

describe("SkillsPage（/browse/skills）", () => {
  it("user 角色渲染技能列表：name/description/更新时间容错展示，缺失列显 —", async () => {
    mocks.skills.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: [
          makeBrowseSkill({
            name: "openviking-memory",
            description: "读写记忆",
            updated_at: "2026-11-20T08:00:00Z",
          }),
          // 容错样本：无 name 有 title、无 description、updated_at 缺失
          makeBrowseSkill({
            name: undefined,
            title: "经验记忆",
            description: undefined,
            updated_at: undefined,
          }),
        ],
        status_code: 200,
        success: true,
      },
    });
    const wrapper = await mountSkills("user");

    expect(wrapper.text()).toContain("openviking-memory");
    expect(wrapper.text()).toContain("读写记忆");
    expect(wrapper.text()).toContain("2026-11-20 08:00");
    // title 回退作为展示名；description / updated_at 缺失列显示 —
    expect(wrapper.text()).toContain("经验记忆");
    expect(wrapper.findAll("*").filter((el) => el.text().trim() === "—").length).toBeGreaterThanOrEqual(1);
  });

  it("admin 视角含代看条（user 视角不含）", async () => {
    const admin = await mountSkills("admin");
    expect(admin.find("[data-testid='as-user-bar']").exists()).toBe(true);
    mounted.pop()?.unmount();

    const user = await mountSkills("user");
    expect(user.find("[data-testid='as-user-bar']").exists()).toBe(false);
  });

  it("行详情按钮打开 Drawer：调 skillDetail(include_content&include_source) 并渲染 SKILL.md 内容", async () => {
    const wrapper = await mountSkills("user");
    expect(wrapper.text()).toContain("openviking-memory");

    await findButton(wrapper, "详情").trigger("click");
    await flushPromises();
    await flushPromises();

    const drawer = visibleDrawer();
    expect(drawer, "应存在可见抽屉").toBeTruthy();
    expect(mocks.skillDetail).toHaveBeenCalledTimes(1);
    expect(mocks.skillDetail).toHaveBeenCalledWith("openviking-memory", {
      include_content: true,
      include_source: true,
      as_user_id: undefined,
    });
    expect(drawer!.textContent).toContain("按 SKILL.md 指引使用本技能");
  });

  it("代看视角切换后打开详情：skillDetail 携带 as_user_id 且列表随视角重查", async () => {
    const wrapper = await mountSkills("admin");
    expect(wrapper.text()).toContain("openviking-memory");

    await pickImpersonateUser(wrapper, "alice (alice)");
    await flushPromises();
    // 列表随视角 key 重查：携带 as_user_id=3
    expect(mocks.skills).toHaveBeenCalledWith({ as_user_id: 3 });

    await findButton(wrapper, "详情").trigger("click");
    await flushPromises();
    await flushPromises();

    expect(mocks.skillDetail).toHaveBeenCalledWith("openviking-memory", {
      include_content: true,
      include_source: true,
      as_user_id: 3,
    });
  });

  it("切回本人视角：列表重查且请求不含 as_user_id", async () => {
    const wrapper = await mountSkills("admin");
    expect(wrapper.text()).toContain("openviking-memory");

    await pickImpersonateUser(wrapper, "alice (alice)");
    await flushPromises();
    expect(mocks.skills).toHaveBeenCalledWith({ as_user_id: 3 });
    const listCountWithPerspective = mocks.skills.mock.calls.length;

    await clearImpersonation(wrapper);
    await flushPromises();
    // 代看警示消失，且不再发出携带旧 as_user_id 的列表请求
    expect(wrapper.text()).not.toContain("代看模式");
    expect(mocks.skills.mock.calls.length).toBeGreaterThan(listCountWithPerspective);
    expect(mocks.skills.mock.calls.at(-1)![0]).toEqual({});
    expect(
      mocks.skills.mock.calls.filter((call) => (call[0] as { as_user_id?: number })["as_user_id"] !== undefined)
    ).toHaveLength(1);
  });

  it("详情请求失败（OV 409 OV_KEY_MISSING）时 Drawer 内错误降级展示 detail 文案", async () => {
    mocks.skillDetail.mockRejectedValue(
      new HttpError("该账号尚未托管 OpenViking key，请联系管理员重签", 409)
    );
    const wrapper = await mountSkills("user");
    expect(wrapper.text()).toContain("openviking-memory");

    await findButton(wrapper, "详情").trigger("click");
    await flushPromises();
    await flushPromises();

    const drawer = visibleDrawer();
    expect(drawer, "应存在可见抽屉").toBeTruthy();
    expect(drawer!.textContent).toContain("该账号尚未托管 OpenViking key，请联系管理员重签");
  });

  it("列表请求失败（OV 403）时页面 Alert 展示错误原文与重试，而非空表假成功", async () => {
    mocks.skills.mockRejectedValue(new HttpError("普通用户仅可查看本人数据", 403));
    const wrapper = await mountSkills("user");

    expect(wrapper.find("[data-testid='skills-load-error']").text()).toContain(
      "普通用户仅可查看本人数据"
    );
    expect(findButton(wrapper, "重试")).toBeDefined();
    expect(wrapper.text()).not.toContain("openviking-memory");
  });

  it("重试成功后列表恢复渲染", async () => {
    mocks.skills.mockRejectedValue(new HttpError("OV 暂不可用", 500));
    const wrapper = await mountSkills("user");
    expect(wrapper.text()).toContain("OV 暂不可用");

    mocks.skills.mockResolvedValue({
      data: { code: 0, msg: "成功", data: [makeBrowseSkill()], status_code: 200, success: true },
    });
    await findButton(wrapper, "重试").trigger("click");
    await flushPromises();
    await flushPromises();

    expect(wrapper.text()).toContain("openviking-memory");
    expect(wrapper.find("[data-testid='skills-load-error']").exists()).toBe(false);
  });

  it("真机形状 {skills:[...]} 包装：列表正常解包渲染", async () => {
    mocks.skills.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: {
          root_uris: ["viking://user/alice/skills", "viking://agent/skills"],
          skills: [makeBrowseSkill({ name: "real-skill", description: "真机技能" })],
          total: 1,
        },
        status_code: 200,
        success: true,
      },
    });
    const wrapper = await mountSkills("user");

    expect(wrapper.text()).toContain("real-skill");
    expect(wrapper.text()).toContain("真机技能");
  });

  it("空列表渲染空态占位", async () => {
    mocks.skills.mockResolvedValue({
      data: { code: 0, msg: "成功", data: [], status_code: 200, success: true },
    });
    const wrapper = await mountSkills("user");

    expect(wrapper.find(".el-table__empty-block").exists()).toBe(true);
    expect(wrapper.findAll("button").filter((b) => b.text().trim() === "详情")).toHaveLength(0);
  });

  it("详情 Drawer 内容以纯文本预渲染（pre 容器），无 markdown 依赖", async () => {
    mocks.skillDetail.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: makeBrowseSkillDetail({
          name: "openviking-memory",
          content: "# 标题\n\n正文 **加粗** 不解析",
        }),
        status_code: 200,
        success: true,
      },
    });
    const wrapper = await mountSkills("user");
    expect(wrapper.text()).toContain("openviking-memory");

    await findButton(wrapper, "详情").trigger("click");
    await flushPromises();
    await flushPromises();

    const drawer = visibleDrawer();
    const pre = drawer!.querySelector("pre");
    expect(pre, "详情内容应以 pre 容器预渲染").toBeTruthy();
    expect(pre!.textContent).toContain("**加粗**");
  });

  it("条目缺 name 时详情按钮禁用、不发起详情请求", async () => {
    mocks.skills.mockResolvedValue({
      data: {
        code: 0,
        msg: "成功",
        data: [makeBrowseSkill({ name: undefined, title: "经验记忆" })],
        status_code: 200,
        success: true,
      },
    });
    const wrapper = await mountSkills("user");
    expect(wrapper.text()).toContain("经验记忆");

    const detailButton = findButton(wrapper, "详情");
    expect(detailButton.attributes("disabled")).toBeDefined();
    await detailButton.trigger("click");
    await flushPromises();

    expect(visibleDrawer()).toBeNull();
    expect(mocks.skillDetail).not.toHaveBeenCalled();
  });
});
