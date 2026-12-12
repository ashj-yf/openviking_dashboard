/**
 * M15a.3 错误页对齐——现网 ForbiddenPage / NotFoundPage 的文案与行为 parity
 *
 * - 403：标题「无权访问」、副文「当前账号没有访问该页面的权限；如需开通请联系平台管理员或团队管理员。」、
 *   按钮「返回首页」（且不渲染 FA 壳的「返回上一页」）
 * - 404：标题「页面不存在」、副文「路径 {pathname} 不存在或尚未开放」（动态当前路径）、按钮「返回首页」
 * - 「返回首页」落点 = menuStore 首页路径（M15a.2 按角色解析）
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { createI18n } from "vue-i18n";
import zh from "@/locales/langs/zh.json";
import zhOvChangePassword from "@/locales/langs/ov/change-password.zh.json";

import Exception403 from "@/views/exception/403/index.vue";
import Exception404 from "@/views/exception/404/index.vue";
import FaException from "@/components/exception/fa-exception/index.vue";
import { ElButton } from "element-plus";
import { useMenuStore } from "@stores";

const zhMessages = { ...zh, ...zhOvChangePassword };

const mounted: VueWrapper[] = [];
afterEach(() => {
  while (mounted.length) mounted.pop()?.unmount();
  document.body.innerHTML = "";
});

beforeEach(() => {
  setActivePinia(createPinia());
});

async function createTestRouter(initial: string): Promise<Router> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", name: "Root", component: { template: "<div />" } },
      { path: "/tenants", name: "Tenants", component: { template: "<div />" } },
      { path: "/users", name: "Users", component: { template: "<div />" } },
      { path: "/credentials", name: "Credentials", component: { template: "<div />" } },
      { path: "/403", name: "403", component: { template: "<div />" } },
      { path: "/404", name: "404", component: { template: "<div />" } },
      { path: "/:pathMatch(.*)*", name: "CatchAll404", component: { template: "<div />" } },
    ],
  });
  router.push(initial);
  await router.isReady();
  return router;
}

async function mountException(
  component: typeof Exception403 | typeof Exception404,
  initial: string
): Promise<{ wrapper: VueWrapper; router: Router; pushSpy: ReturnType<typeof vi.spyOn> }> {
  const router = await createTestRouter(initial);
  const pushSpy = vi.spyOn(router, "push").mockImplementation(async () => undefined);
  const i18n = createI18n({
    legacy: false,
    locale: "zh",
    fallbackLocale: "zh",
    messages: { zh: zhMessages },
  });
  const wrapper = mount(component, {
    // FaException 走 unplugin-vue-components 构建期自动注册，vitest 下显式注册真实组件；
    // v-ripple 同理（构建期指令），测试用空指令替身
    global: {
      plugins: [router, i18n],
      components: { FaException, ElButton },
      directives: { ripple: {} },
    },
  });
  mounted.push(wrapper);
  await flushPromises();
  return { wrapper, router, pushSpy };
}

function findButton(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll("button").find((b) => b.text().trim() === text);
  expect(button, `找不到按钮「${text}」`).toBeDefined();
  return button!;
}

describe("403 页（现网 ForbiddenPage parity）", () => {
  it("展示标题「无权访问」、副文与「返回首页」按钮，不渲染「返回上一页」", async () => {
    const { wrapper } = await mountException(Exception403, "/403");
    const text = wrapper.text();
    expect(text).toContain("无权访问");
    expect(text).toContain("当前账号没有访问该页面的权限；如需开通请联系平台管理员或团队管理员。");
    findButton(wrapper, "返回首页");
    // 现网口径：只有「返回首页」一个按钮
    expect(wrapper.text()).not.toContain("返回上一页");
    expect(wrapper.findAll("button")).toHaveLength(1);
    // 大号异常码保留 FA 视觉
    expect(wrapper.find(".exception-code").text()).toBe("403");
    expect(wrapper.find(".exception-title").text()).toBe("无权访问");
  });

  it("点击「返回首页」跳 menuStore 首页路径（角色首页）", async () => {
    const menuStore = useMenuStore();
    menuStore.setHomePath("/tenants");
    const userStore = (await import("@stores")).useUserStore();
    userStore.isLogin = true;
    const { wrapper, pushSpy } = await mountException(Exception403, "/403");

    await findButton(wrapper, "返回首页")!.trigger("click");
    await flushPromises();

    expect(pushSpy).toHaveBeenCalledWith("/tenants");
  });

  it("未登录时「返回首页」带 redirect 去登录页（menuStore 首页路径）", async () => {
    const menuStore = useMenuStore();
    menuStore.setHomePath("/credentials");
    const { wrapper, pushSpy } = await mountException(Exception403, "/403");
    const userStore = (await import("@stores")).useUserStore();
    userStore.isLogin = false;

    await findButton(wrapper, "返回首页")!.trigger("click");
    await flushPromises();

    expect(pushSpy).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Login", query: { redirect: "/credentials" } })
    );
  });
});

describe("404 页（现网 NotFoundPage parity）", () => {
  it("展示标题「页面不存在」与动态路径副文", async () => {
    const { wrapper, router } = await mountException(Exception404, "/some/missing/path");
    const text = wrapper.text();
    expect(text).toContain("页面不存在");
    expect(text).toContain(`路径 ${router.currentRoute.value.path} 不存在或尚未开放`);
    expect(wrapper.find(".exception-code").text()).toBe("404");
    expect(wrapper.find(".exception-title").text()).toBe("页面不存在");
  });

  it("catch-all 未匹配路径同样动态显示当前路径", async () => {
    const { wrapper } = await mountException(Exception404, "/deep/nested/unknown");
    expect(wrapper.text()).toContain("路径 /deep/nested/unknown 不存在或尚未开放");
  });

  it("点击「返回首页」跳 menuStore 首页路径（角色首页）", async () => {
    const menuStore = useMenuStore();
    menuStore.setHomePath("/users");
    const userStore = (await import("@stores")).useUserStore();
    userStore.isLogin = true;
    const { wrapper, pushSpy } = await mountException(Exception404, "/404");

    await findButton(wrapper, "返回首页")!.trigger("click");
    await flushPromises();

    expect(pushSpy).toHaveBeenCalledWith("/users");
  });
});
