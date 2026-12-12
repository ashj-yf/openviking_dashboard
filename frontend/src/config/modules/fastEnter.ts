/**
 * 快速入口配置（OpenViking Dashboard）
 */
import type { FastEnterConfig } from "@/types/config";

const fastEnterConfig: FastEnterConfig = {
  minWidth: 1200,
  applications: [
    {
      name: "用户管理",
      description: "系统用户管理与维护",
      icon: "ri:user-settings-line",
      iconColor: "#377dff",
      enabled: true,
      order: 1,
      routeName: "User",
    },
    {
      name: "角色管理",
      description: "角色权限配置与分配",
      icon: "ri:shield-user-line",
      iconColor: "#FF6B35",
      enabled: true,
      order: 2,
      routeName: "Role",
    },
    {
      name: "菜单管理",
      description: "系统菜单与路由配置",
      icon: "ri:menu-line",
      iconColor: "#13DEB9",
      enabled: true,
      order: 3,
      routeName: "Menu",
    },
    {
      name: "字典管理",
      description: "数据字典类型与字典项维护",
      icon: "ri:book-2-line",
      iconColor: "#009688",
      enabled: true,
      order: 4,
      routeName: "Dict",
    },
    {
      name: "在线用户",
      description: "当前在线会话监控与管理",
      icon: "ri:user-location-line",
      iconColor: "#38C0FC",
      enabled: true,
      order: 5,
      routeName: "MonitorOnline",
    },
    {
      name: "操作日志",
      description: "系统操作审计与日志查询",
      icon: "ri:file-list-3-line",
      iconColor: "#ffb100",
      enabled: true,
      order: 6,
      routeName: "Log",
    },
  ],
  quickLinks: [
    {
      name: "修改密码",
      enabled: true,
      order: 1,
      routeName: "ChangePassword",
    },
    {
      name: "操作日志",
      enabled: true,
      order: 2,
      routeName: "Log",
    },
  ],
};

export default Object.freeze(fastEnterConfig);
