/**
 * useSiteConfig - 站点配置初始化（标题 + favicon）。
 *
 * 从 configStore 拉取系统配置，同步到浏览器标题和 favicon。
 * 通过 watch 响应配置变更<｜image｜>（如管理员在后台修改后重新拉取时自动更新）。
 *
 * 应在 App.vue 的 onMounted 中调用。
 */

import { watch } from "vue";
import { useConfigStore } from "@stores";
import { normalizeBrandName } from "@utils";
import { isUpstreamOfficialAsset } from "@/config";

const updateFavicon = (url: string) => {
  let link = document.querySelector<HTMLLinkElement>('link[rel="icon"], link[rel="shortcut icon"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  link.href = url;
};

export function useSiteConfig() {
  const configStore = useConfigStore();

  /**
   * 替换浏览器标签标题（M15a.6 口径对齐）。
   *
   * 现网 `document.title` 行为：仅取 `index.html` 的静态站点名，无路由后缀、无拼接。
   * FA 对齐为「标签标题 = 站点名」：不做 `{页面} - {站点}` 拼接（去掉原 lastIndexOf(' - ')
   * 截接逻辑），且站点名走 normalizeBrandName（与顶栏/登录页品牌口径一致，不再用原始
   * sys_name 拼接）。
   */
  const applyConfig = () => {
    const { sys_name, favicon } = configStore.configData;
    if (!sys_name?.config_value) return;
    document.title = normalizeBrandName(sys_name.config_value);
    // 上游官方 favicon 属于上游品牌资源，不采用（保留 index.html 声明的内置站点图标）
    if (favicon?.config_value && !isUpstreamOfficialAsset(favicon.config_value)) {
      updateFavicon(favicon.config_value);
    }
  };

  /** 初始化：优先使用缓存配置同步标题/favicon，无缓存时从接口获取 */
  const initSiteConfig = async () => {
    try {
      await configStore.getConfig();
      applyConfig();
    } catch (error) {
      console.error("[SiteConfig] 获取配置失败:", error);
    }
  };

  /** 配置更新后自动同步（管理员后台修改配置后重新拉取时） */
  watch(
    () => configStore.configData,
    () => applyConfig(),
    { deep: false }
  );

  return { initSiteConfig };
}
