/**
 * 总览页私有常量（现网 `OverviewPage.tsx` 的常量逐个照搬语义）
 *
 * `OVERVIEW_REFRESH_INTERVAL_MS` — summary 与 observer 双查询共用的自动刷新间隔（OVR-6，30s 轮询）。
 * `BROWSE_ENTRIES` — 「数据看板入口」快捷入口：路径与左侧「数据看板」菜单同路径（DEC-036），
 *   检索项同名「数据检索」避免与 observer「检索」卡冲突；跳转目标页由 M14c 交付。
 * 组件中文名不走本文件的硬编码映射：文案统一走 vue-i18n（`ovOverview.observerLabels.*`），
 * key 清单与现网 `COMPONENT_LABELS` 一致；未知组件 key 兜底显示原值（页面内处理）。
 */

/** summary 与 observer 双查询共用 30s 轮询（OVR-6 自动刷新） */
export const OVERVIEW_REFRESH_INTERVAL_MS = 30_000;

/** observer 组件的已知 key 清单（现网 COMPONENT_LABELS 的键）；未知 key 显示原值 */
export const OBSERVER_COMPONENT_KEYS = [
  "queue",
  "models",
  "retrieval",
  "system",
  "vikingdb",
  "filesystem",
  "lock",
] as const;

/** BRW 数据看板快捷入口：label 走 i18n，to 与现网 BROWSE_ENTRIES 常量一致 */
export const BROWSE_ENTRIES: { labelKey: string; to: string }[] = [
  { labelKey: "ovOverview.browseResources", to: "/browse/resources" },
  { labelKey: "ovOverview.browseSkills", to: "/browse/skills" },
  { labelKey: "ovOverview.browseSessions", to: "/browse/sessions" },
  { labelKey: "ovOverview.browseSearch", to: "/browse/search" },
];
