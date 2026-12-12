/**
 * 上游品牌资源隔离：后端种子配置里的默认 logo / favicon / 登录背景指向 FastapiAdmin 官方主机，
 * 属于上游品牌，前端一律不采用；管理员自定义上传的资源仍照常生效。
 */
import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { isUpstreamOfficialAsset, UPSTREAM_OFFICIAL_ASSET_HOST } from "@/config";
import FaLogo from "@/components/base/fa-logo/index.vue";

const OFFICIAL_LOGO = `https://${UPSTREAM_OFFICIAL_ASSET_HOST}/api/v1/static/image/logo.svg`;

describe("isUpstreamOfficialAsset", () => {
  it("识别上游官方主机下的资源地址", () => {
    expect(isUpstreamOfficialAsset(OFFICIAL_LOGO)).toBe(true);
    expect(isUpstreamOfficialAsset(`https://${UPSTREAM_OFFICIAL_ASSET_HOST}/api/v1/static/image/favicon.ico`)).toBe(true);
  });

  it("自定义资源、空值与仅域名后缀相同的地址不算上游资源", () => {
    expect(isUpstreamOfficialAsset("/static/logo.png")).toBe(false);
    expect(isUpstreamOfficialAsset("https://cdn.example.com/logo.svg")).toBe(false);
    expect(isUpstreamOfficialAsset(`https://${UPSTREAM_OFFICIAL_ASSET_HOST}.example.com/logo.svg`)).toBe(false);
    expect(isUpstreamOfficialAsset(`//${UPSTREAM_OFFICIAL_ASSET_HOST}/api/v1/static/image/logo.svg`)).toBe(true);
    expect(isUpstreamOfficialAsset(`https://cdn.example.com/${UPSTREAM_OFFICIAL_ASSET_HOST}/logo.svg`)).toBe(false);
    expect(isUpstreamOfficialAsset("")).toBe(false);
    expect(isUpstreamOfficialAsset(undefined)).toBe(false);
    expect(isUpstreamOfficialAsset(null)).toBe(false);
  });
});

describe("FaLogo 默认标识", () => {
  it("内置默认标识不是上游 FastapiAdmin 品牌", async () => {
    const wrapper = mount(FaLogo);
    const src = wrapper.find("img").attributes("src") ?? "";
    expect(src).not.toContain(UPSTREAM_OFFICIAL_ASSET_HOST);
    // 直接读取内置 svg，确认不含上游品牌字样
    const svg = (await import("@fa_imgs/logo.svg?raw")).default as string;
    expect(svg).toContain('aria-label="OpenViking Dashboard"');
    expect(svg).not.toMatch(/fastapiadmin/i);
  });

  it("接口下发的上游官方 logo 地址被替换为内置标识", () => {
    const withOfficial = mount(FaLogo, { props: { src: OFFICIAL_LOGO } });
    const fallback = mount(FaLogo);
    expect(withOfficial.find("img").attributes("src")).toBe(fallback.find("img").attributes("src"));
  });

  it("管理员自定义上传的 logo 地址照常生效", () => {
    const wrapper = mount(FaLogo, { props: { src: "/static/upload/my-logo.png" } });
    expect(wrapper.find("img").attributes("src")).toBe("/static/upload/my-logo.png");
  });
});
