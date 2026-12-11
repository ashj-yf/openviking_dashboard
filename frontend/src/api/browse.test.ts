import { http, HttpResponse } from "msw";
import { server } from "@mocks/server";
import { makeBrowseSkill, resetSkillsSearchMock, setSkillsError } from "@mocks/domains/browse";
import { browseApi, type BrowseSkillItem } from "@/api/browse";

function captureSkills(): Promise<string> {
  return new Promise((resolve) => {
    server.use(
      http.get("*/api/v1/browse/skills", ({ request }) => {
        resolve(request.url);
        return HttpResponse.json([]);
      }),
    );
  });
}

function captureFind(): Promise<{ url: string; body: unknown }> {
  return new Promise((resolve) => {
    server.use(
      http.post("*/api/v1/browse/search/find", async ({ request }) => {
        resolve({ url: request.url, body: await request.clone().json() });
        return HttpResponse.json({});
      }),
    );
  });
}

describe("browseApi 请求层", () => {
  beforeEach(() => {
    localStorage.clear();
    resetSkillsSearchMock();
  });

  it("skills() 请求 /api/v1/browse/skills 且不携带 as_user_id（null/undefined 不发）", async () => {
    const urlPromise = captureSkills();
    const promise = browseApi.skills({});
    const url = new URL(await urlPromise);
    expect(url.pathname).toBe("/api/v1/browse/skills");
    expect(url.searchParams.has("as_user_id")).toBe(false);
    await expect(promise).resolves.toEqual([]);
  });

  it("skills({ as_user_id: 7, node_limit: 20 }) 拼装 query；as_user_id null 显式省略", async () => {
    let seen: string[] = [];
    server.use(
      http.get("*/api/v1/browse/skills", ({ request }) => {
        seen.push(request.url);
        return HttpResponse.json([]);
      }),
    );
    await browseApi.skills({ as_user_id: 7, node_limit: 20 });
    await browseApi.skills({ as_user_id: null });
    expect(seen).toHaveLength(2);
    const first = new URL(seen[0]!);
    expect(first.searchParams.get("as_user_id")).toBe("7");
    expect(first.searchParams.get("node_limit")).toBe("20");
    expect(new URL(seen[1]!).searchParams.has("as_user_id")).toBe(false);
  });

  it("skillDetail(name, params) 命中 /skills/{name} 并透传 include_* 与 as_user_id", async () => {
    let url = "";
    server.use(
      http.get("*/api/v1/browse/skills/openviking-memory", ({ request }) => {
        url = request.url;
        return HttpResponse.json({ name: "openviking-memory" });
      }),
    );
    await browseApi.skillDetail("openviking-memory", {
      include_content: true,
      include_source: true,
      as_user_id: 7,
    });
    const parsed = new URL(url);
    expect(parsed.pathname).toBe("/api/v1/browse/skills/openviking-memory");
    expect(parsed.searchParams.get("include_content")).toBe("true");
    expect(parsed.searchParams.get("include_source")).toBe("true");
    expect(parsed.searchParams.get("as_user_id")).toBe("7");
    expect(parsed.searchParams.has("include_files")).toBe(false);
  });

  it("searchFind(body) POST /search/find：query 进 body、as_user_id 进 query", async () => {
    const capturedPromise = captureFind();
    await browseApi.searchFind({
      query: "看板计划",
      limit: 5,
      as_user_id: 7,
    });
    const { url, body } = await capturedPromise;
    expect(new URL(url).searchParams.get("as_user_id")).toBe("7");
    expect(body).toEqual({ query: "看板计划", limit: 5 });
  });

  it("searchFind 不带 as_user_id 时 query 无该参数", async () => {
    const capturedPromise = captureFind();
    await browseApi.searchFind({ query: "x" });
    const { url, body } = await capturedPromise;
    expect(new URL(url).searchParams.has("as_user_id")).toBe(false);
    expect(body).toEqual({ query: "x" });
  });

  it("searchGrep/searchGlob POST 对应端点，pattern+uri 进 body", async () => {
    const seen: { path: string; body: unknown }[] = [];
    server.use(
      http.post("*/api/v1/browse/search/grep", async ({ request }) => {
        seen.push({ path: "grep", body: await request.clone().json() });
        return HttpResponse.json({});
      }),
      http.post("*/api/v1/browse/search/glob", async ({ request }) => {
        seen.push({ path: "glob", body: await request.clone().json() });
        return HttpResponse.json({});
      }),
    );
    await browseApi.searchGrep({ pattern: "BRW", uri: "viking://resources", node_limit: 50 });
    await browseApi.searchGlob({ pattern: "**/*.md", uri: "viking://resources" });
    expect(seen).toHaveLength(2);
    expect(seen[0]!.body).toEqual({ pattern: "BRW", uri: "viking://resources", node_limit: 50 });
    expect(seen[1]!.body).toEqual({ pattern: "**/*.md", uri: "viking://resources" });
  });

  it("OV 错误形态 {detail, ov_status} 403：ApiError.message 取 detail 文案", async () => {
    setSkillsError(403, { detail: "普通用户仅可查看本人数据", ov_status: 403 });
    await expect(browseApi.skills({})).rejects.toMatchObject({
      status: 403,
      message: "普通用户仅可查看本人数据",
    });
  });

  it("409 OV_KEY_MISSING：文案「联系管理员重签」原样透出", async () => {
    setSkillsError(409, {
      detail: "该账号尚未托管 OpenViking key，请联系管理员重签",
      ov_status: 409,
    });
    await expect(browseApi.skills({})).rejects.toMatchObject({
      status: 409,
      message: "该账号尚未托管 OpenViking key，请联系管理员重签",
    });
  });

  it("skills() 响应为 OV 透传数组：未知字段原样保留（Record<string, unknown>）", async () => {
    const raw = [makeBrowseSkill({ custom_unknown_field: { nested: [1, 2] } })];
    server.use(http.get("*/api/v1/browse/skills", () => HttpResponse.json(raw)));
    const data = await browseApi.skills({});
    expect(data).toHaveLength(1);
    const item = (data as BrowseSkillItem[])[0]!;
    expect(item["custom_unknown_field"]).toEqual({ nested: [1, 2] });
  });
});
