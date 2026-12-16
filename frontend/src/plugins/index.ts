/**
 * Vue 应用插件注册 —— **唯一入口**：`initPlugins`（由 `main.ts` 调用）
 *
 * 约定：
 * - 凡对 `app.use(...)` 的封装，在本目录下独立文件导出 `initXxx(app)`（与 `icons.ts` 一致）。
 * - `echarts.ts` 为图表按需注册模块，供 `import { echarts } from '@/plugins/echarts'`，
 *   不由 `initPlugins` 挂载；本文件**不再 re-export** 它（M15a.8：re-export 会把 echarts
 *   拉进首屏入口图，总览/图表组件在懒加载视图内按需引用即可）。
 * - 通用下载工具见 `@utils/download`，不属于 Vue 插件。
 */

import type { App } from "vue";
import { initGlobDirectives } from "@/directives";
import { initI18n } from "@/locales";
import { initRouter } from "@/router";
import { initStore } from "@stores";
import { initErrorHandle } from "@utils";

/**
 * 插件注册入口 —— 调用顺序依赖说明：
 *
 * 1. initStore           Pinia 状态管理（路由守卫、指令、组件均依赖 store，须在 router 之前）
 * 2. initRouter          Vue Router（守卫中用到已初始化的 store）
 * 3. initGlobDirectives  全局指令（v-auth、v-highlight 等，依赖 router 的 meta 权限）
 * 4. initErrorHandle     全局错误处理（window.onerror、unhandledrejection）
 * 5. initI18n            国际化
 */
export async function initPlugins(app: App<Element>): Promise<void> {
  initStore(app);
  await initRouter(app);
  initGlobDirectives(app);
  initErrorHandle(app);
  initI18n(app);
}
