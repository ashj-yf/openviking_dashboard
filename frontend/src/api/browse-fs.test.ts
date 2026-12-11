import { browseApi, contentDownload } from "@/api/browse";
import {
  getBrowseRequests,
  resetBrowseMock,
  setBrowseDownloadError,
} from "@mocks/domains/browse";

// browse 请求层测试（B3 独占文件，避免与 B2 的 browse.test.ts 同文件竞争）。
// 全部经 MSW 真实 fetch 发出，断言通过 mock 捕获的请求 URL / Authorization 头完成。

describe("browse API — fs / content / sessions", () => {
  beforeEach(() => {
    localStorage.setItem("ov-dashboard-token", "jwt-admin");
    resetBrowseMock();
  });

  it("fsTree 透传 uri / level_limit / as_user_id", async () => {
    await browseApi.fsTree("viking://resources", { level_limit: 2, as_user_id: 3 });
    const req = getBrowseRequests().find((r) => r.url.includes("/browse/fs/tree"));
    expect(req).toBeDefined();
    expect(req!.url).toMatch(/uri=viking%3A%2F%2Fresources($|&)/);
    expect(req!.url).toContain("level_limit=2");
    expect(req!.url).toContain("as_user_id=3");
  });

  it("fsLs / fsStat / fsAttrs 透传 uri 与 as_user_id", async () => {
    await browseApi.fsLs("viking://resources/docs", { as_user_id: 5 });
    await browseApi.fsStat("viking://resources/readme.md");
    await browseApi.fsAttrs("viking://resources/readme.md", { as_user_id: 5 });
    const urls = getBrowseRequests().map((r) => r.url);
    const ls = urls.find((u) => u.includes("/browse/fs/ls"));
    const stat = urls.find((u) => u.includes("/browse/fs/stat"));
    const attrs = urls.find((u) => u.includes("/browse/fs/attrs"));
    expect(ls).toMatch(/uri=viking%3A%2F%2Fresources%2Fdocs/);
    expect(ls).toContain("as_user_id=5");
    expect(stat).toMatch(/uri=viking%3A%2F%2Fresources%2Freadme\.md/);
    expect(attrs).toMatch(/uri=viking%3A%2F%2Fresources%2Freadme\.md/);
    expect(attrs).toContain("as_user_id=5");
  });

  it("contentRead 透传 uri / offset / limit / raw", async () => {
    await browseApi.contentRead("viking://resources/readme.md", {
      offset: 10,
      limit: 100,
      raw: true,
      as_user_id: 2,
    });
    const req = getBrowseRequests().find((r) => r.url.includes("/browse/content/read"));
    expect(req).toBeDefined();
    expect(req!.url).toMatch(/uri=viking%3A%2F%2Fresources%2Freadme\.md/);
    expect(req!.url).toContain("offset=10");
    expect(req!.url).toContain("limit=100");
    expect(req!.url).toContain("raw=true");
    expect(req!.url).toContain("as_user_id=2");
  });

  it("contentRead 默认不发 raw / offset / limit", async () => {
    await browseApi.contentRead("viking://resources/readme.md");
    const req = getBrowseRequests().find((r) => r.url.includes("/browse/content/read"));
    expect(req!.url).not.toContain("raw=");
    expect(req!.url).not.toContain("offset=");
    expect(req!.url).not.toContain("limit=");
  });

  it("sessions 四端点透传 as_user_id", async () => {
    await browseApi.sessionList({ as_user_id: 7 });
    await browseApi.sessionDetail("s1", { as_user_id: 7 });
    await browseApi.sessionContext("s1", { as_user_id: 7 });
    await browseApi.sessionToolResults("s1", { as_user_id: 7 });
    const urls = getBrowseRequests().map((r) => new URL(r.url));
    const byPath = (suffix: string) => urls.find((u) => u.pathname.endsWith(suffix));
    expect(byPath("/api/v1/browse/sessions")!.search).toContain("as_user_id=7");
    expect(byPath("/api/v1/browse/sessions/s1")!.search).toContain("as_user_id=7");
    expect(byPath("/api/v1/browse/sessions/s1/context")!.search).toContain("as_user_id=7");
    expect(byPath("/api/v1/browse/sessions/s1/tool-results")!.search).toContain("as_user_id=7");
  });

  it("contentDownload 走原生 fetch：token 仅在 Authorization 头、不进 URL", async () => {
    // jsdom 全局 Blob 与 undici fetch 的 Blob 非同类，以内容+尺寸断言代替 instanceof。
    const blob = await contentDownload("viking://resources/readme.md", { as_user_id: 7 });
    expect(await blob.text()).toBe("file-bytes");
    expect(blob.size).toBe(10);
    const req = getBrowseRequests().find((r) => r.url.includes("/browse/content/download"));
    expect(req).toBeDefined();
    expect(req!.url).toMatch(/uri=viking%3A%2F%2Fresources($|%2F)/);
    expect(req!.url).toContain("as_user_id=7");
    expect(req!.url.toLowerCase()).not.toContain("token");
    expect(req!.authorization).toBe("Bearer jwt-admin");
  });

  it("contentDownload 错误解析 {detail} 文案（409 无 key）", async () => {
    setBrowseDownloadError(409, {
      detail: "该账号尚未托管 OpenViking key，请联系管理员重签",
      ov_status: "OV_KEY_MISSING",
    });
    await expect(
      contentDownload("viking://resources/readme.md"),
    ).rejects.toThrow("联系管理员重签");
  });
});
