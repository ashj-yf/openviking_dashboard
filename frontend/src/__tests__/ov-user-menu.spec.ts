/**
 * 顶栏用户菜单的 OV 迁移守卫
 *
 * 现网 AppLayout.test.tsx 断言顶栏用户下拉的「修改密码」入口：
 * - 普通账号包含修改密码入口（/change-password 静态路由的唯一 UI 入口）；
 * - 超管账号不提供修改密码入口（密码仅可经 .env 轮换）—— FA 侧该门控尚未实现，
 *   属 M17 审计记录的实现缺失（待控制器裁定），本文件先锁定普通账号行为。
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

async function mountUserMenu() {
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

  it("普通账号的用户菜单包含修改密码入口，点击跳转 /change-password", async () => {
    const { wrapper, router } = await mountUserMenu();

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
});
