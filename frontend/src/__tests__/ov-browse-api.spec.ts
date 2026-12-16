/**
 * OV browse 域接口封装单元测试 —— 现网 browse.test.ts（147 行）+ browse-fs.test.ts（100 行）的逐条移植（M14b）
 *
 * `/ov_browse/*` 后端 M10 才落地（DEC-052），接口模块以 mock 的 `request` 断言 URL、method、
 * 参数位置（query / body / 路径参数）、白名单 body 与代看透传（as_user_id null/undefined 不发）；
 * `contentDownload` 的裸流式口径以全局 fetch 桩断言（Bearer 头、token 不进 URL、Blob 返回、
 * `{detail}` / `{ov_status}` 错误解析，F5 口径）。
 *
 * 现网用例 7/8（OV 403/409 错误文案经 ApiError.message 透出）在 FA 下由冻结的拦截器负责
 * （HttpError.message 即后端 msg），本文件仅断言错误原样透传不吞不改写；文案到达页面的
 * 意图由 ov-browse-skills-view / ov-browse-search-view 的错误用例锁定。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
}));

// 只替换 request（contentDownload 读 useUserStore().accessToken，其余 @utils 导出须真实可用）
vi.mock("@utils", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@utils")>();
  return {
    ...actual,
    request: mocks.request,
  };
});

import OVBrowseAPI, { contentDownload, OVBrowseAPI as OVBrowseAPIModule } from "@/api/ov/browse";
import { useUserStore } from "@stores";

const OK_ENVELOPE = { code: 0, msg: "成功", data: null, status_code: 200, success: true };

/** 最近一次 request 配置（url/method/params/data 断言用） */
function lastConfig(): Record<string, unknown> {
  expect(mocks.request).toHaveBeenCalled();
  return mocks.request.mock.calls.at(-1)![0] as Record<string, unknown>;
}

describe("OVBrowseAPI — skills 列表与详情（对账表 #35/#36）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("skills() 请求 /ov_browse/skills 且不携带 as_user_id（null/undefined 不发）", async () => {
    await OVBrowseAPI.skills({});

    const config = lastConfig();
    expect(config.url).toBe("/ov_browse/skills");
    expect(config.method).toBe("get");
    expect(config.data).toBeUndefined();
    const params = config.params as Record<string, unknown> | undefined;
    expect(params?.["as_user_id"]).toBeUndefined();
  });

  it("skills({ as_user_id: 7, node_limit: 20 }) 拼装 query；as_user_id null 显式省略", async () => {
    await OVBrowseAPI.skills({ as_user_id: 7, node_limit: 20 });
    let params = lastConfig().params as Record<string, unknown>;
    expect(params).toEqual({ as_user_id: 7, node_limit: 20 });

    await OVBrowseAPI.skills({ as_user_id: null });
    params = lastConfig().params as Record<string, unknown>;
    expect(params?.["as_user_id"]).toBeUndefined();
  });

  it("skillDetail(name, params) 命中 /skills/{name} 并透传 include_* 与 as_user_id", async () => {
    await OVBrowseAPI.skillDetail("openviking-memory", {
      include_content: true,
      include_source: true,
      as_user_id: 7,
    });

    const config = lastConfig();
    expect(config.url).toBe("/ov_browse/skills/openviking-memory");
    expect(config.method).toBe("get");
    const params = config.params as Record<string, unknown>;
    expect(params["include_content"]).toBe("true");
    expect(params["include_source"]).toBe("true");
    expect(params["as_user_id"]).toBe(7);
    expect(params["include_files"]).toBeUndefined();
  });

  it("skillDetail 布尔 false / undefined 省略不发（后端 bool 默认 false）；name 经 encodeURIComponent", async () => {
    await OVBrowseAPI.skillDetail("my skill/v2", {
      include_content: false,
      include_files: undefined,
    });

    const config = lastConfig();
    expect(config.url).toBe("/ov_browse/skills/my%20skill%2Fv2");
    const params = (config.params ?? {}) as Record<string, unknown>;
    expect(params["include_content"]).toBeUndefined();
    expect(params["include_files"]).toBeUndefined();
    expect(params["as_user_id"]).toBeUndefined();
  });

  it("skills() 响应为 OV 透传数组：未知字段原样保留（Record<string, unknown>）", async () => {
    const raw = [{ name: "s1", custom_unknown_field: { nested: [1, 2] } }];
    mocks.request.mockResolvedValue({ data: { ...OK_ENVELOPE, data: raw } });

    const response = await OVBrowseAPI.skills({});

    expect(response.data.data).toHaveLength(1);
    expect((response.data.data![0] as Record<string, unknown>)["custom_unknown_field"]).toEqual({
      nested: [1, 2],
    });
  });
});

describe("OVBrowseAPI — search 三模（对账表 #47–#49，白名单 body）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("searchFind(body) POST /search/find：query 进 body、as_user_id 进 query", async () => {
    await OVBrowseAPI.searchFind({
      query: "看板计划",
      limit: 5,
      as_user_id: 7,
    });

    const config = lastConfig();
    expect(config.url).toBe("/ov_browse/search/find");
    expect(config.method).toBe("post");
    expect(config.data).toEqual({ query: "看板计划", limit: 5 });
    expect(config.params).toEqual({ as_user_id: 7 });
  });

  it("searchFind 不带 as_user_id 时 query 无该参数", async () => {
    await OVBrowseAPI.searchFind({ query: "x" });

    const config = lastConfig();
    expect(config.params).toBeUndefined();
    expect(config.data).toEqual({ query: "x" });
  });

  it("searchFind 白名单外字段不发 body（FindBody extra=forbid，未知字段 422）", async () => {
    // 现网类型约束下无法构造非法字段；此处以「超出白名单的运行时对象」验证剥离纪律
    const rogue = { query: "x", unknown_field: "泄漏即缺陷" } as never;
    await OVBrowseAPI.searchFind(rogue);

    expect(lastConfig().data).toEqual({ query: "x" });
  });

  it("searchGrep/searchGlob POST 对应端点，pattern+uri 进 body", async () => {
    await OVBrowseAPI.searchGrep({ pattern: "BRW", uri: "viking://resources", node_limit: 50 });
    const grepConfig = lastConfig();
    expect(grepConfig.url).toBe("/ov_browse/search/grep");
    expect(grepConfig.method).toBe("post");
    expect(grepConfig.data).toEqual({ pattern: "BRW", uri: "viking://resources", node_limit: 50 });

    await OVBrowseAPI.searchGlob({ pattern: "**/*.md", uri: "viking://resources" });
    const globConfig = lastConfig();
    expect(globConfig.url).toBe("/ov_browse/search/glob");
    expect(globConfig.method).toBe("post");
    expect(globConfig.data).toEqual({ pattern: "**/*.md", uri: "viking://resources" });
  });

  it("searchGrep as_user_id 走 query 不进 body（GrepBody 白名单不含代看）", async () => {
    await OVBrowseAPI.searchGrep({ pattern: "p", uri: "viking://resources", as_user_id: 3 });

    const config = lastConfig();
    expect(config.params).toEqual({ as_user_id: 3 });
    expect(config.data).toEqual({ pattern: "p", uri: "viking://resources" });
  });
});

describe("OVBrowseAPI — fs 三端点（对账表 #37–#40）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("fsTree 透传 uri / level_limit / as_user_id", async () => {
    await OVBrowseAPI.fsTree("viking://resources", { level_limit: 2, as_user_id: 3 });

    const config = lastConfig();
    expect(config.url).toBe("/ov_browse/fs/tree");
    expect(config.method).toBe("get");
    expect(config.params).toEqual({ uri: "viking://resources", level_limit: 2, as_user_id: 3 });
  });

  it("fsLs / fsStat / fsAttrs 透传 uri 与 as_user_id", async () => {
    await OVBrowseAPI.fsLs("viking://resources/docs", { as_user_id: 5 });
    let config = lastConfig();
    expect(config.url).toBe("/ov_browse/fs/ls");
    expect(config.params).toEqual({ uri: "viking://resources/docs", as_user_id: 5 });

    await OVBrowseAPI.fsStat("viking://resources/readme.md");
    config = lastConfig();
    expect(config.url).toBe("/ov_browse/fs/stat");
    expect(config.params).toEqual({ uri: "viking://resources/readme.md" });

    await OVBrowseAPI.fsAttrs("viking://resources/readme.md", { as_user_id: 5 });
    config = lastConfig();
    expect(config.url).toBe("/ov_browse/fs/attrs");
    expect(config.params).toEqual({ uri: "viking://resources/readme.md", as_user_id: 5 });
  });
});

describe("OVBrowseAPI — content/read（对账表 #41）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("contentRead 透传 uri / offset / limit / raw", async () => {
    await OVBrowseAPI.contentRead("viking://resources/readme.md", {
      offset: 10,
      limit: 100,
      raw: true,
      as_user_id: 2,
    });

    const config = lastConfig();
    expect(config.url).toBe("/ov_browse/content/read");
    expect(config.method).toBe("get");
    expect(config.params).toEqual({
      uri: "viking://resources/readme.md",
      offset: 10,
      limit: 100,
      raw: "true",
      as_user_id: 2,
    });
  });

  it("contentRead 默认不发 raw / offset / limit", async () => {
    await OVBrowseAPI.contentRead("viking://resources/readme.md");

    const config = lastConfig();
    expect(config.params).toEqual({ uri: "viking://resources/readme.md" });
  });
});

describe("OVBrowseAPI — sessions 四端点（对账表 #43–#46）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
    mocks.request.mockResolvedValue({ data: OK_ENVELOPE });
  });

  it("sessions 四端点透传 as_user_id，路径参数经 encodeURIComponent", async () => {
    await OVBrowseAPI.sessionList({ as_user_id: 7 });
    expect(lastConfig().url).toBe("/ov_browse/sessions");
    expect(lastConfig().params).toEqual({ as_user_id: 7 });

    await OVBrowseAPI.sessionDetail("s1", { as_user_id: 7 });
    expect(lastConfig().url).toBe("/ov_browse/sessions/s1");
    expect(lastConfig().params).toEqual({ as_user_id: 7 });

    await OVBrowseAPI.sessionContext("s1", { as_user_id: 7 });
    expect(lastConfig().url).toBe("/ov_browse/sessions/s1/context");
    expect(lastConfig().params).toEqual({ as_user_id: 7 });

    await OVBrowseAPI.sessionToolResults("s1", { as_user_id: 7 });
    expect(lastConfig().url).toBe("/ov_browse/sessions/s1/tool-results");
    expect(lastConfig().params).toEqual({ as_user_id: 7 });
  });

  it("sessionDetail id 含特殊字符时转义（现网 encodeURIComponent 口径）", async () => {
    await OVBrowseAPI.sessionDetail("a/b c");

    expect(lastConfig().url).toBe("/ov_browse/sessions/a%2Fb%20c");
  });
});

describe("OVBrowseAPI — 错误透传（现网 {detail, ov_status} 文案在 FA 下由拦截器承载）", () => {
  beforeEach(() => {
    mocks.request.mockReset();
  });

  it("403 错误原样 reject（不吞错、不改写文案；页面展示 msg 原文）", async () => {
    const rejection = Object.assign(new Error("普通用户仅可查看本人数据"), { code: 403 });
    mocks.request.mockRejectedValue(rejection);

    await expect(OVBrowseAPI.skills({})).rejects.toBe(rejection);
  });

  it("409 OV_KEY_MISSING 错误原样 reject（「联系管理员重签」文案原样透出）", async () => {
    const rejection = Object.assign(new Error("该账号尚未托管 OpenViking key，请联系管理员重签"), {
      code: 409,
    });
    mocks.request.mockRejectedValue(rejection);

    await expect(OVBrowseAPI.skills({})).rejects.toThrow("联系管理员重签");
  });
});

describe("contentDownload — 裸流式口径（对账表 #42 豁免信封）", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    setActivePinia(createPinia());
    useUserStore().accessToken = "jwt-admin";
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function okResponse(body: string): Response {
    return new Response(body, {
      status: 200,
      headers: { "Content-Type": "application/octet-stream" },
    });
  }

  function errorResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }

  it("走原生 fetch：token 仅在 Authorization Bearer 头、绝不进 URL；返回 Blob", async () => {
    fetchMock.mockResolvedValue(okResponse("file-bytes"));

    const blob = await contentDownload("viking://resources/readme.md", { as_user_id: 7 });

    // jsdom Blob 与 undici Response 的 Blob 非同类，以内容+尺寸断言代替 instanceof（现网口径）
    expect(await blob.text()).toBe("file-bytes");
    expect(blob.size).toBe(10);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("/api/v1/ov_browse/content/download?uri=viking%3A%2F%2Fresources%2Freadme.md&as_user_id=7");
    expect(url.toLowerCase()).not.toContain("token");
    const headers = init.headers as Record<string, string>;
    expect(headers["Authorization"]).toBe("Bearer jwt-admin");
  });

  it("无代看时 query 只有 uri；未登录时不带 Authorization 头", async () => {
    useUserStore().accessToken = "";
    fetchMock.mockResolvedValue(okResponse("x"));

    await contentDownload("viking://resources");

    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("/api/v1/ov_browse/content/download?uri=viking%3A%2F%2Fresources");
    expect(init.headers as Record<string, string>).toEqual({});
  });

  it("M15a.4a 错误解析 FA 信封 msg（409 OV_KEY_MISSING：msg 即现网 detail 文案）", async () => {
    fetchMock.mockResolvedValue(
      errorResponse(409, {
        code: 409,
        msg: "该账号尚未托管 OpenViking key，请联系管理员重签",
        data: { ov_status: "OV_KEY_MISSING" },
        status_code: 409,
        success: false,
      }),
    );

    await expect(contentDownload("viking://resources/readme.md")).rejects.toThrow("联系管理员重签");
  });

  it("msg 缺失时消费 data.ov_status（DEC-040 兜底文案「下载失败（OV {status}）」）", async () => {
    fetchMock.mockResolvedValue(
      errorResponse(403, { code: 403, msg: "", data: { ov_status: 4033 }, status_code: 403, success: false }),
    );
    await expect(contentDownload("viking://resources/readme.md")).rejects.toThrow("下载失败（OV 4033）");

    // 字符串形态的 ov_status 同样消费
    fetchMock.mockResolvedValue(
      errorResponse(403, { code: 403, msg: "", data: { ov_status: "OV_LOCKED" }, status_code: 403, success: false }),
    );
    await expect(contentDownload("viking://resources/readme.md")).rejects.toThrow("下载失败（OV OV_LOCKED）");
  });

  it("msg 与 data.ov_status 均缺失时回退 HTTP 码文案；网络异常给固定文案", async () => {
    fetchMock.mockResolvedValue(errorResponse(500, { code: 500, msg: "", data: null, success: false }));
    await expect(contentDownload("viking://resources/readme.md")).rejects.toThrow("下载失败（500）");

    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    await expect(contentDownload("viking://resources/readme.md")).rejects.toThrow("网络异常，请稍后重试");
  });
});

describe("OVBrowseAPI — 导出面（M14c 共用契约）", () => {
  it("15 接口方法齐备（#35–#49），与默认导出同源", () => {
    const names = [
      "fsTree",
      "fsLs",
      "fsStat",
      "fsAttrs",
      "contentRead",
      "sessionList",
      "sessionDetail",
      "sessionContext",
      "sessionToolResults",
      "skills",
      "skillDetail",
      "searchFind",
      "searchGrep",
      "searchGlob",
    ];
    for (const name of names) {
      expect(typeof (OVBrowseAPI as Record<string, unknown>)[name]).toBe("function");
      expect(typeof (OVBrowseAPIModule as Record<string, unknown>)[name]).toBe("function");
    }
    expect(OVBrowseAPIModule).toBe(OVBrowseAPI);
    // content/download（#42）为独立函数（裸流式，不走 request）
    expect(typeof contentDownload).toBe("function");
  });
});
