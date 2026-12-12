/**
 * OV 凭证域接口封装单元测试（契约对账表 #26–#29）
 *
 * `/ov_credential/*` 后端要到 M7 才落地（DEC-052），故以 mock 的 `request` 断言
 * 精确的 URL、method 与参数位置（reveal/copy 无请求体，regenerate 的 seed 在请求体）。
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
}));

vi.mock("@utils", () => ({
  request: mocks.request,
}));

import { OVCredentialAPI } from "@/api/ov/credential";

const CREDENTIAL_VIEW = {
  endpoint: "https://ov.example.com",
  account_id: "acme",
  ov_user_id: "alice",
  has_key: true,
  key_masked: "ovk-a************wxyz",
  key_hint: "ovk-abcd",
  seed_used: false,
  key_synced_at: "2026-10-29T08:00:00Z",
};

function envelope(data: unknown) {
  return { code: 0, msg: "成功", data, status_code: 200, success: true };
}

describe("OVCredentialAPI — GET /ov_credential", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: envelope(CREDENTIAL_VIEW) });
  });

  it("以 GET 请求 /ov_credential（相对 baseURL，无 query、无请求体）", async () => {
    await OVCredentialAPI.getView();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_credential");
    expect(config.method).toBe("get");
    expect(config.params).toBeUndefined();
    expect(config.data).toBeUndefined();
  });

  it("原样返回 ResponseSchema[CredentialView] 信封（仅打码视图，无明文字段）", async () => {
    const response = await OVCredentialAPI.getView();

    expect(response.data).toEqual(envelope(CREDENTIAL_VIEW));
    expect(response.data.data).toEqual(CREDENTIAL_VIEW);
    expect(Object.keys(response.data.data as object)).not.toContain("key");
  });
});

describe("OVCredentialAPI — POST /ov_credential/reveal", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: envelope({ ...CREDENTIAL_VIEW, key: "ovk-plain" }) });
  });

  it("以 POST 请求 /ov_credential/reveal，无请求体", async () => {
    await OVCredentialAPI.revealKey();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_credential/reveal");
    expect(config.method).toBe("post");
    expect(config.data).toBeUndefined();
    expect(config.params).toBeUndefined();
  });

  it("成功提示由页面按现网行为给出（关闭拦截器默认成功提示）", async () => {
    await OVCredentialAPI.revealKey();

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.showSuccessMessage).toBe(false);
  });

  it("原样返回 ResponseSchema[RevealedKeyOut] 信封（data 含明文 key）", async () => {
    const response = await OVCredentialAPI.revealKey();

    expect(response.data).toEqual(envelope({ ...CREDENTIAL_VIEW, key: "ovk-plain" }));
    expect(response.data.data.key).toBe("ovk-plain");
  });
});

describe("OVCredentialAPI — POST /ov_credential/copy", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: envelope({ ...CREDENTIAL_VIEW, key: "ovk-plain" }) });
  });

  it("以 POST 请求 /ov_credential/copy，无请求体（后端据此落 key.copy 语义审计）", async () => {
    await OVCredentialAPI.copyKey();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_credential/copy");
    expect(config.method).toBe("post");
    expect(config.data).toBeUndefined();
  });

  it("成功提示由页面按现网行为给出（关闭拦截器默认成功提示）", async () => {
    await OVCredentialAPI.copyKey();

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.showSuccessMessage).toBe(false);
  });
});

describe("OVCredentialAPI — POST /ov_credential/regenerate", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: envelope({ ...CREDENTIAL_VIEW, key: "ovk-rotated" }) });
  });

  it("不填 seed 时请求体以空 seed（null）提交（现网口径）", async () => {
    await OVCredentialAPI.regenerateKey();

    expect(mocks.request).toHaveBeenCalledTimes(1);
    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.url).toBe("/ov_credential/regenerate");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({ seed: null });
  });

  it("显式传入空串 seed 同样以 null 提交", async () => {
    await OVCredentialAPI.regenerateKey("");

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.data).toEqual({ seed: null });
  });

  it("填 seed 时请求体携带该 seed（确定性重建密钥）", async () => {
    await OVCredentialAPI.regenerateKey("my-seed-2026");

    const config = mocks.request.mock.calls[0]![0] as Record<string, unknown>;
    expect(config.data).toEqual({ seed: "my-seed-2026" });
  });
});
