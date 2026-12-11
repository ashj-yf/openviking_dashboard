/// <reference types="vitest/config" />
import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
      "@mocks": path.resolve(__dirname, "mocks"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://localhost:8000", changeOrigin: true },
      "/healthz": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    css: false,
    restoreMocks: true,
    // antd Form 在 jsdom 下每个 FormItem 的错误去抖定时器（约 10ms）会被
    // userEvent 的 act 包装逐键等待，含校验/提交的交互用例在本机约需 5-6s。
    // 2026-12-11 全量实测：审计/用户列表等重交互用例在文件级串行、多模块同进程
    // 负载下偶发逼近 10s 上限（实测 10068ms 超时）；20s 不影响正常用例耗时，换取门禁确定性。
    testTimeout: 20000,
    // 交互型 UI 用例对时间敏感，多文件并行时会互相争抢 CPU 使 20-30s 预算的重交互
    // 用例随机超时（T6 实测并行下每次失败集合都在漂移）；改为文件级串行换取门禁确定性。
    fileParallelism: false,
  },
});
