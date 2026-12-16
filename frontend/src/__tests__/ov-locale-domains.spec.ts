/**
 * OV 域文案分域加载单元测试
 *
 * 约定：`src/locales/langs/ov/<域>.<语言>.json`，文件内容是一个 JSON 对象，顶层 key 即命名空间，
 * 由 `@/locales` 同步加载并按语言合并进 `langs/zh.json` / `langs/en.json` 两个大文件的消息。
 * 命名空间冲突或文件名不合约时抛错，不静默覆盖。
 */
import { describe, expect, it } from "vitest";
import en from "@/locales/langs/en.json";
import zh from "@/locales/langs/zh.json";
import i18n, { mergeLocaleDomains } from "@/locales";

describe("OV 域文案分域加载", () => {
  it("合并后的中英文消息都含 changePassword.forceTitle 且值不变", () => {
    const zhMessages = i18n.global.getLocaleMessage("zh") as Record<string, Record<string, string>>;
    const enMessages = i18n.global.getLocaleMessage("en") as Record<string, Record<string, string>>;

    expect(zhMessages.changePassword?.forceTitle).toBe("首次登录或密码已重置，请修改密码");
    expect(enMessages.changePassword?.forceTitle).toBe("Password change required");
  });

  it("两个大文件里不再有 changePassword 命名空间", () => {
    expect(zh).not.toHaveProperty("changePassword");
    expect(en).not.toHaveProperty("changePassword");
  });

  it("分域文件按语言合并：同一命名空间分属不同语言时不冲突，原有 key 与入参保持不变", () => {
    const base = {
      zh: { common: { retry: "重试" } },
      en: { common: { retry: "Retry" } },
    };

    const merged = mergeLocaleDomains(base, {
      "./langs/ov/tenant.zh.json": { ovTenant: { title: "团队管理" } },
      "./langs/ov/tenant.en.json": { ovTenant: { title: "Tenants" } },
    });

    expect(merged).toEqual({
      zh: { common: { retry: "重试" }, ovTenant: { title: "团队管理" } },
      en: { common: { retry: "Retry" }, ovTenant: { title: "Tenants" } },
    });
    expect(base).toEqual({
      zh: { common: { retry: "重试" } },
      en: { common: { retry: "Retry" } },
    });
  });

  it("命名空间与两个大文件里的 key 冲突时抛错", () => {
    expect(() =>
      mergeLocaleDomains(
        { zh: { common: { retry: "重试" } }, en: { common: { retry: "Retry" } } },
        { "./langs/ov/demo.zh.json": { common: { retry: "再来一次" } } }
      )
    ).toThrow(/命名空间冲突.*"common".*langs\/zh\.json.*demo\.zh\.json/);
  });

  it("命名空间与其他分域文件里的 key 冲突时抛错", () => {
    expect(() =>
      mergeLocaleDomains(
        { zh: {}, en: {} },
        {
          "./langs/ov/tenant.zh.json": { ovTenant: { title: "团队管理" } },
          "./langs/ov/user.zh.json": { ovTenant: { title: "用户" } },
        }
      )
    ).toThrow(/命名空间冲突.*"ovTenant".*tenant\.zh\.json.*user\.zh\.json/);
  });

  it.each([
    ["缺少语言", "./langs/ov/tenant.json"],
    ["语言不受支持", "./langs/ov/tenant.ja.json"],
    ["缺少域名", "./langs/ov/zh.json"],
    ["域名与语言之间不是点号", "./langs/ov/tenant-zh.json"],
  ])("文件名不合约时抛错（%s）", (_, path) => {
    expect(() => mergeLocaleDomains({ zh: {}, en: {} }, { [path]: { ovTenant: {} } })).toThrow(
      /文件名不符合/
    );
  });

  it("分域文件的内容不是 JSON 对象时抛错", () => {
    expect(() =>
      mergeLocaleDomains({ zh: {}, en: {} }, { "./langs/ov/broken.zh.json": [] })
    ).toThrow(/必须是一个 JSON 对象.*broken\.zh\.json/);
  });
});
