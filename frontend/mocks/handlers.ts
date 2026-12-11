import type { HttpHandler } from "msw";
import { auditHandlers } from "./domains/audit";
import { authHandlers } from "./domains/auth";
// B3 追加：BRW browse 域 handlers（B2 的 skills/search handlers 由 B2 以追加方式并入）。
import { browseHandlers } from "./domains/browse";
import { credentialHandlers } from "./domains/credentials";
import { healthHandlers } from "./domains/health";
import { ldapHandlers } from "./domains/ldap";
import { overviewHandlers } from "./domains/overview";
import { tenantListHandlers } from "./domains/tenants";
import { userHandlers } from "./domains/users";

export const handlers: HttpHandler[] = [
  ...auditHandlers,
  ...authHandlers,
  ...healthHandlers,
  ...overviewHandlers,
  ...tenantListHandlers,
  ...userHandlers,
  ...credentialHandlers,
  ...ldapHandlers,
  // B3 追加：browse fs/content/sessions。
  ...browseHandlers,
];
