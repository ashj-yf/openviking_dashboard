/**
 * 国际化配置
 *
 * 基于 vue-i18n 实现的多语言国际化解决方案。
 * 支持中文和英文切换，自动从本地存储恢复用户的语言偏好。
 *
 * ## 主要功能
 *
 * - 多语言支持 - 支持中文（简体）和英文两种语言
 * - 语言切换 - 运行时动态切换语言，无需刷新页面
 * - 持久化存储 - 自动保存和恢复用户的语言偏好
 * - 全局注入 - 在任何组件中都可以使用 $t 函数进行翻译
 * - 类型安全 - 提供 TypeScript 类型支持
 * - 分域文案 - `langs/ov/<域>.<语言>.json` 下的 OV 域文案按语言合并进消息表，
 *   命名空间冲突或文件名不合约时抛错（业务域新增文案不必再改两个大文件）
 *
 * ## 支持的语言
 *
 * - zh: 简体中文
 * - en: English
 *
 * @module locales
 * @author FastapiAdmin Team
 */

import { LanguageEnum } from "@/enums/appEnum";
import { createI18n } from "vue-i18n";
import type { I18n, I18nOptions } from "vue-i18n";
import type { App } from "vue";
import { getSystemStorage, StorageKeyManager } from "@utils/storage";

// 同步导入语言文件
import enMessages from "./langs/en.json";
import zhMessages from "./langs/zh.json";

/** 语言 → 顶层命名空间 → 文案，即 `createI18n` 的 `messages` */
type LocaleMessageTree = NonNullable<I18nOptions["messages"]>;

/** 支持的语言，与 `messages` 的键一致 */
const LOCALES: string[] = Object.values(LanguageEnum);

/** OV 域分域文案的文件名：`<域>.<语言>.json` */
const OV_DOMAIN_FILE_NAME = /^([^.]+)\.([^.]+)\.json$/;

/**
 * 解析分域文件所属的语言
 * @param path 文件路径（`import.meta.glob` 的键）
 * @returns 语言
 * @throws 文件名不是 `<域>.<语言>.json`（语言取 `zh` / `en`）时抛错
 */
function resolveOvDomainLocale(path: string): string {
  const fileName = path.slice(path.lastIndexOf("/") + 1);
  const locale = OV_DOMAIN_FILE_NAME.exec(fileName)?.[2];
  if (!locale || !LOCALES.includes(locale)) {
    throw new Error(
      `[i18n] 分域文案文件名不符合 \`<域>.<语言>.json\`（语言取 ${LOCALES.join(" / ")}）：${path}`
    );
  }
  return locale;
}

/**
 * 把 OV 域分域文案合并进各语言的消息表
 *
 * 分域文件放在 `src/locales/langs/ov/<域>.<语言>.json`，内容是一个 JSON 对象，顶层 key 即命名空间
 * （例：`{ "changePassword": { ... } }`）。合并只发生在顶层：整个命名空间加入对应语言，不做深层合并。
 * 业务域各自新增文案文件即可，不必再往 `langs/zh.json` / `langs/en.json` 两个大文件里追加 key。
 *
 * @param base 两个大文件的消息，键为语言
 * @param domainModules `import.meta.glob` 的结果：键为文件路径，值为解析后的 JSON
 * @returns 合并后的消息表（不修改入参）
 * @throws 文件名不符合约定、内容不是 JSON 对象，或命名空间与已有 key 冲突时抛错，不静默覆盖
 */
export function mergeLocaleDomains(
  base: LocaleMessageTree,
  domainModules: Record<string, unknown>
): LocaleMessageTree {
  const merged: LocaleMessageTree = {};

  // 语言 → 命名空间 → 声明它的文件，冲突时据此指出与谁重名
  const holders = new Map<string, Map<string, string>>();

  /** 登记一个命名空间；同一语言下已被声明即抛错 */
  const claim = (
    locale: string,
    namespace: string,
    from: string,
    messages: LocaleMessageTree[string][string]
  ): void => {
    const namespaces = holders.get(locale) ?? new Map<string, string>();
    const holder = namespaces.get(namespace);
    if (holder !== undefined) {
      throw new Error(
        `[i18n] 分域文案命名空间冲突（${locale}）：顶层 key "${namespace}" 已由 ${holder} 声明，${from} 不能重复声明`
      );
    }
    namespaces.set(namespace, from);
    holders.set(locale, namespaces);
    merged[locale] = { ...merged[locale], [namespace]: messages };
  };

  for (const [locale, namespaces] of Object.entries(base)) {
    for (const [namespace, messages] of Object.entries(namespaces)) {
      claim(locale, namespace, `langs/${locale}.json`, messages);
    }
  }

  for (const [path, content] of Object.entries(domainModules)) {
    const locale = resolveOvDomainLocale(path);
    if (typeof content !== "object" || content === null || Array.isArray(content)) {
      throw new Error(`[i18n] 分域文案文件必须是一个 JSON 对象：${path}`);
    }
    for (const [namespace, messages] of Object.entries(content)) {
      claim(locale, namespace, path, messages);
    }
  }

  return merged;
}

/**
 * 存储键管理器实例
 */
const storageKeyManager = new StorageKeyManager();

/**
 * 语言消息对象：两个大文件 + OV 域分域文案（同步加载）
 */
const messages = mergeLocaleDomains(
  {
    [LanguageEnum.EN]: enMessages,
    [LanguageEnum.ZH]: zhMessages,
  },
  import.meta.glob("./langs/ov/*.json", { eager: true, import: "default" })
);

/**
 * 语言选项列表
 * 用于语言切换下拉框
 */
export const languageOptions = [
  { value: LanguageEnum.ZH, label: "简体中文" },
  { value: LanguageEnum.EN, label: "English" },
];

/**
 * 从存储中获取语言设置
 * @returns 语言设置，如果获取失败则返回默认语言
 */
const getDefaultLanguage = (): LanguageEnum => {
  // 尝试从版本化的存储中获取语言设置
  try {
    const storageKey = storageKeyManager.getStorageKey("user");
    const userStore = localStorage.getItem(storageKey);

    if (userStore) {
      const { language } = JSON.parse(userStore);
      if (language && Object.values(LanguageEnum).includes(language)) {
        return language;
      }
    }
  } catch (error) {
    console.warn("[i18n] 从版本化存储获取语言设置失败:", error);
  }

  // 尝试从系统存储中获取语言设置（getSystemStorage 已返回解析后的对象）
  try {
    const sys = getSystemStorage() as { user?: { language?: string } } | null;
    const lang = sys?.user?.language;
    if (lang && Object.values(LanguageEnum).includes(lang as LanguageEnum)) {
      return lang as LanguageEnum;
    }
  } catch (error) {
    console.warn("[i18n] 从系统存储获取语言设置失败:", error);
  }

  // 返回默认语言
  console.debug("[i18n] 使用默认语言:", LanguageEnum.ZH);
  return LanguageEnum.ZH;
};

/**
 * i18n 配置选项
 */
const i18nOptions: I18nOptions = {
  locale: getDefaultLanguage(),
  legacy: false,
  globalInjection: true,
  fallbackLocale: LanguageEnum.ZH,
  messages,
};

/**
 * i18n 实例
 */
const i18n: I18n = createI18n(i18nOptions);

/**
 * 翻译函数类型
 */
interface Translation {
  (key: string): string;
}

/**
 * 全局翻译函数
 * 可在任何地方使用，无需导入 useI18n
 */
export const $t = i18n.global.t as Translation;

export default i18n;

/**
 * 初始化 i18n（由 `initPlugins` / `main` 注册）
 * @param app Vue 应用实例
 */
export function initI18n(app: App<Element>) {
  app.use(i18n);
}
