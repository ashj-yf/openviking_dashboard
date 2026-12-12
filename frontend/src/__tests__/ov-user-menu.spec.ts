/**
 * 顶栏用户菜单的 OV 迁移守卫
 *
 * 现网 AppLayout.test.tsx 断言顶栏用户下拉的「修改密码」入口：
 * - 普通账号包含修改密码入口（/change-password 静态路由的唯一 UI 入口）；
 * - 超管账号不提供修改密码入口（密码仅可经 .env 轮换，01 AUTH-3；
 *   FA 门控经 M17 补齐轮落地：FaUserMenu 按 ovMe.is_env_admin 隐藏入口）。
 *
 * FaUserMenu 是 FA 框架壳层组件，修改密码入口由 OV 迁移加入（点击跳
 * /change-password）；ElPopover 以内联桩渲染以便断言菜单项与点击导航。
 */
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import { createMemoryHistory, createRouter } from "vue-router";
import { describe, expect, it, vi, beforeEach } from "vitest";
import zh from "@/locales/langs/zh.json";

vi.mock("@/router", () => ({
  HOME_PAGE_PATH: "/home",
  router: {
    currentRoute: { value: { path: "/", fullPath: "/" } },
    push: vi.fn(),
    replace: vi.fn(),
    resolve: vi.fn((p: string) => ({ path: p, query: {} })),
  },
}));

import FaUserMenu from "@/layouts/fa-header-bar/widgets/FaUserMenu.vue";
import { useUserStore } from "@stores";

function createTestI18n() {
  return createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: { ...zh } },
  });
}

async function mountUserMenu(options: { isEnvAdmin?: boolean } = {}) {
  const pinia = createPinia();
  setActivePinia(pinia);

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", name: "Root", component: { template: "<div />" } },
      { path: "/change-password", name: "ChangePassword", component: { template: "<div />" } },
      { path: "/login", name: "Login", component: { template: "<div />" } },
    ],
  });
  await router.push("/");
  await router.isReady();

  const userStore = useUserStore(pinia);
  userStore.info = { username: "ov_member", name: "成员", avatar: "" } as never;
  // OV 身份（/ov_user/me）：is_env_admin 由后端按用户名判断（DEC M6 口径）
  userStore.ovMe = {
    id: 7,
    username: "ov_member",
    role: "user",
    is_active: true,
    tenant_id: 3,
    account_id: "team-a",
    ov_user_id: "u-1",
    ov_role: "member",
    has_ov_key: true,
    key_synced_at: null,
    must_change_password: false,
    is_env_admin: options.isEnvAdmin === true,
  } as never;

  const wrapper = mount(FaUserMenu, {
    global: {
      plugins: [pinia, router, createTestI18n()],
      stubs: {
        // ElPopover 以内联桩渲染：同时展开 reference 与内容槽，便于断言菜单项与点击行为
        ElPopover: { template: '<div class="user-menu-stub"><slot name="reference" /><slot /></div>' },
        FaSvgIcon: { template: "<span />" },
      },
    },
  });

  await flushPromises();
  return { wrapper, router };
}

describe("FaUserMenu — OV 迁移的修改密码入口（现网 AppLayout.test「普通账号包含修改密码入口」）", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("普通账号（is_env_admin=false）的用户菜单包含修改密码入口，点击跳转 /change-password", async () => {
    const { wrapper, router } = await mountUserMenu({ isEnvAdmin: false });

    expect(wrapper.text()).toContain("修改密码");
    expect(wrapper.text()).toContain("退出登录");

    // 点击修改密码入口 → 导航到改密页（静态独立路由）
    const items = wrapper.findAll("li");
    const changePasswordItem = items.find((li) => li.text().includes("修改密码"));
    expect(changePasswordItem).toBeDefined();
    await changePasswordItem!.trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/change-password");
  });

  it("超管账号（is_env_admin=true）不提供修改密码入口，仅保留退出登录（现网 AppLayout.test「超管账号不提供修改密码入口」）", async () => {
    const { wrapper } = await mountUserMenu({ isEnvAdmin: true });

    // 双向断言：入口隐藏，注销仍在（现网 buildUserMenu(true) 仅保留 logout）
    expect(wrapper.text()).not.toContain("修改密码");
    expect(wrapper.text()).toContain("退出登录");
  });
});
