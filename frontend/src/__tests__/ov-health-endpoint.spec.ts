/**
 * M15a.1 修复轮 1（C1 回归锁定）：健康探活请求路径断言
 *
 * 后端 `/healthz` 只挂应用根路径（M11 红线 #5；`WHITE_API_LIST_PATH` 白名单项同为裸
 * `/healthz`，与同表系统端点全部带 `/api/v1/` 前缀刻意不对称），FA dev 代理按前缀分流，
 * `/api/v1/healthz` 会打到后端 404。现网口径：`fetch("/healthz")` + 代理 `/healthz` 条目。
 *
 * 本 spec 用 stubGlobal("fetch") 截获真实 `getHealth` 的请求 URL——不再被接口模块级
 * vi.mock 掩盖（评审 C1 的教训）。
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import { getHealth } from "@/api/ov/health";
import { Auth } from "@utils/auth";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("getHealth 请求路径（C1 回归锁定）", () => {
  it("请求根路径 /healthz（不拼 /api/v1 前缀，与现网 fetch(\"/healthz\") 对齐）", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "ok", db: true, openviking: true, version: "v1" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const status = await getHealth();

    expect(status).toEqual({ status: "ok", db: true, openviking: true, version: "v1" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url] = fetchMock.mock.calls[0]! as [string, RequestInit?];
    // 锁定根路径形态：既不是 /api/v1/healthz，也不得带任何前缀拼接
    expect(url).toBe("/healthz");
  });

  it("公开探活端点不携带 Authorization 头、token 不进 URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ db: true, openviking: false }), { status: 200 })
    );
    vi.stubGlobal("fetch", fetchMock);

    await getHealth();

    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit | undefined];
    expect(url).toBe("/healthz");
    expect(String(url).toLowerCase()).not.toContain("token");
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBeNull();
  });

  it("透传 AbortSignal（组件卸载场景预留），非 2xx 抛错走三态红点", async () => {
    const controller = new AbortController();
    const fetchMock = vi.fn().mockResolvedValue(new Response("fallback html", { status: 404 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getHealth(controller.signal)).rejects.toThrow("404");
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit | undefined];
    expect(url).toBe("/healthz");
    expect(init?.signal).toBe(controller.signal);
  });

  it("即使 401 也不清 token、无任何会话失效副作用（现网 client.test「/healthz…401 也不清 token、不派 authExpired」对位）", async () => {
    // 现网断言形态：seed token → 401 → rejects → token 原样 → 无过期事件。
    // FA 对位：原生 fetch 不经 axios 拦截器，401 静默续期/清 token/redirectToLogin 等
    // 会话失效副作用在结构上不可达（「不派 authExpired」的 FA 等价不变式 =
    // 请求仍不带 Authorization 头 + token 与 localStorage 原样 + 仅以 Error 抛出走红点）。
    Auth.setTokens("jwt-keep", "refresh-keep", true);
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ detail: "nope" }), { status: 401 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getHealth()).rejects.toThrow("healthz responded 401");

    const [, init] = fetchMock.mock.calls[0]! as [string, RequestInit | undefined];
    expect(new Headers(init?.headers).get("Authorization")).toBeNull();
    expect(Auth.getAccessToken()).toBe("jwt-keep");
    // Auth 持久化键为 access_token（utils/auth AUTH_KEYS），断言落盘 token 原样
    expect(localStorage.getItem("access_token")).toBe("jwt-keep");
  });
});
