import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/dom";
import { afterAll, afterEach, beforeAll } from "vitest";
import { server } from "@mocks/server";

// 套件文件级串行执行，长交互用例（用户列表/审计/总览）在负载下 findBy 默认 1s
// 轮询预算偏紧，2026-12-11 全量实测出现随机超时；统一放宽异步查询预算换取门禁确定性。
configure({ asyncUtilTimeout: 5000 });

// antd 组件在 jsdom 下需要的最小 polyfill。
if (!window.matchMedia) {
  window.matchMedia = ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
}

if (!window.ResizeObserver) {
  class ResizeObserverMock implements ResizeObserver {
    observe(): void {}
    unobserve(): void {}
    disconnect(): void {}
  }
  window.ResizeObserver = ResizeObserverMock;
}

if (!HTMLElement.prototype.scrollIntoView) {
  HTMLElement.prototype.scrollIntoView = () => {};
}

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());
