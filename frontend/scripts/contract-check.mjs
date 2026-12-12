#!/usr/bin/env node
/**
 * join 门禁：以 contract/openapi.json（前端契约快照）为真实后端 openapi 的子集做核对。
 *
 * 用法：node scripts/contract-check.mjs [baseUrl]
 * 前置：后端已在 baseUrl 运行（默认 http://127.0.0.1:8000），
 *       且 FIRST_ADMIN_USERNAME/PASSWORD 与启动后端时一致（可用同名环境变量覆盖）。
 *       后端须以 CAPTCHA_ENABLE=false 启动（dev 验证形态）：FA 登录默认强制滑块验证码，
 *       本 smoke 无法自动化过滑块；FA 登录端点的免验证码豁免仅限 docs Referer + 非生产。
 *
 * 三道断言：
 *   1. 快照中的每个 path + method 真实后端必须存在；
 *   2. 快照每个 schema 的 properties/required 是真实同名 schema 的子集；
 *   3. 真实登录 → /me → /healthz smoke（M18：FA form-data 登录形态 + 信封断言 + healthz 四键）。
 * 任一项漂移：非零退出并打印差异。
 */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const base = process.argv[2] ?? "http://127.0.0.1:8000";

const snapshot = JSON.parse(
  await readFile(path.join(root, "contract", "openapi.json"), "utf8"),
);

function deref(node, schemas, seen = new Set()) {
  let props = {};
  const required = [];
  if (!node || typeof node !== "object" || seen.has(node)) return { props, required };
  seen.add(node);
  if (node.$ref) {
    return deref(schemas[node.$ref.split("/").pop()], schemas, seen);
  }
  Object.assign(props, node.properties ?? {});
  required.push(...(node.required ?? []));
  for (const part of node.allOf ?? []) {
    const nested = deref(part, schemas, seen);
    props = { ...props, ...nested.props };
    required.push(...nested.required);
  }
  return { props, required: [...new Set(required)] };
}

async function fail(message) {
  console.error(`✗ ${message}`);
  process.exitCode = 1;
  throw new assert.AssertionError({ message });
}

// --- 拉取真实契约 ---
let live;
try {
  const response = await fetch(`${base}/openapi.json`);
  assert.equal(response.status, 200);
  live = await response.json();
} catch (error) {
  await fail(`无法获取 ${base}/openapi.json，请确认后端已启动并合并计划②：${String(error)}`);
}

// --- 1. paths/methods 子集 ---
const pathDrift = [];
for (const [route, operations] of Object.entries(snapshot.paths)) {
  if (!live.paths[route]) {
    pathDrift.push(`缺少路径 ${route}`);
    continue;
  }
  for (const method of Object.keys(operations)) {
    if (!live.paths[route][method]) {
      pathDrift.push(`缺少方法 ${method.toUpperCase()} ${route}`);
    }
  }
}
if (pathDrift.length > 0) {
  await fail(`契约路径漂移：\n${pathDrift.map((line) => `  - ${line}`).join("\n")}`);
}
console.log("✓ paths/methods：快照全部存在于真实后端");

// --- 2. schema 字段与 required 子集 ---
const liveSchemas = live.components?.schemas ?? {};
const snapshotSchemas = snapshot.components.schemas;
const missingSchemas = [];
const propertyDrift = [];
const requiredDrift = [];

for (const [name, schema] of Object.entries(snapshotSchemas)) {
  const liveSchema = liveSchemas[name];
  if (!liveSchema) {
    missingSchemas.push(name);
    continue;
  }
  const expected = deref(schema, snapshotSchemas);
  const actual = deref(liveSchema, liveSchemas);
  for (const key of Object.keys(expected.props)) {
    if (!(key in actual.props)) propertyDrift.push(`${name}.${key}`);
  }
  const actualRequired = new Set(actual.required);
  for (const key of expected.required) {
    if (!actualRequired.has(key)) requiredDrift.push(`${name}:${key}`);
  }
}

if (missingSchemas.length > 0) {
  await fail(`真实文档缺少 schema：${missingSchemas.join(", ")}`);
}
if (propertyDrift.length > 0) {
  await fail(`真实响应缺少快照字段：${propertyDrift.join(", ")}`);
}
if (requiredDrift.length > 0) {
  await fail(`真实 required 约束相对快照收缩：${requiredDrift.join(", ")}`);
}
console.log("✓ schemas：字段与 required 约束均为真实后端的子集");

// --- 3. 登录 → /me → /healthz smoke（M18：FA 登录形态） ---
const username = process.env.FIRST_ADMIN_USERNAME ?? "cc_admin";
const password = process.env.FIRST_ADMIN_PASSWORD ?? "Cc#contract-2026";

// FA 登录：POST /api/v1/system/auth/login，表单字段 username/password
// （OpenAPI 文档形态 application/x-www-form-urlencoded；multipart form-data 运行期同样接受）
const loginForm = new URLSearchParams({ username, password });
const loginResponse = await fetch(`${base}/api/v1/system/auth/login`, {
  method: "POST",
  headers: { "Content-Type": "application/x-www-form-urlencoded" },
  body: loginForm.toString(),
});
if (loginResponse.status !== 200) {
  await fail(`登录 smoke 失败：HTTP ${loginResponse.status} ${await loginResponse.text()}`);
}
const loginBody = await loginResponse.json();

// 信封五键断言（FA 业务信封 {code, msg, data, status_code, success}，DEC-040）
const envelopeKeys = ["code", "msg", "data", "status_code", "success"];
const missingEnvelopeKeys = envelopeKeys.filter((key) => !(key in loginBody));
if (missingEnvelopeKeys.length > 0) {
  await fail(`登录响应信封缺少键：${missingEnvelopeKeys.join(", ")}`);
}
if (loginBody.success !== true || loginBody.code !== 0) {
  await fail(`登录响应非成功信封：success=${loginBody.success} code=${loginBody.code} msg=${loginBody.msg}`);
}

// access_token 取信封 data（FA AccessTokenOut / JWTOutSchema），不再有旧顶层 access_token/role
const accessToken = loginBody.data?.access_token;
if (!accessToken || typeof accessToken !== "string") {
  await fail("登录响应信封 data 缺少 access_token");
}

// /me：GET /api/v1/ov_user/me（MeOut 即 M3/M12 的 OVMeOutSchema；FA 侧对应端点为
// /system/user/current/info，本 smoke 取 OV 域 /me 断言信封 data 用户标识）
const meResponse = await fetch(`${base}/api/v1/ov_user/me`, {
  headers: { Authorization: `Bearer ${accessToken}` },
});
if (meResponse.status !== 200) {
  await fail(`/me smoke 失败：HTTP ${meResponse.status}`);
}
const meBody = await meResponse.json();
if (meBody.data?.username !== username) {
  await fail(`/me 信封 data 用户标识不一致：期望 ${username}，实际 ${meBody.data?.username}`);
}
console.log("✓ login → /me smoke 通过（FA form-data 登录，信封 data.access_token / data.username）");

// healthz：GET /healthz（根路径、免鉴权、不走信封），200 四键 {status, db, openviking, version}
const healthResponse = await fetch(`${base}/healthz`);
if (healthResponse.status !== 200) {
  await fail(`healthz smoke 失败：HTTP ${healthResponse.status}（期望 200 免鉴权可达）`);
}
const health = await healthResponse.json();
const healthKeys = ["status", "db", "openviking", "version"];
const missingHealthKeys = healthKeys.filter((key) => !(key in health));
if (missingHealthKeys.length > 0) {
  await fail(`healthz 响应缺少键：${missingHealthKeys.join(", ")}`);
}
if (typeof health.db !== "boolean" || typeof health.openviking !== "boolean") {
  await fail(`healthz db/openviking 应为布尔：db=${health.db} openviking=${health.openviking}`);
}
if (!(health.version === null || typeof health.version === "string")) {
  await fail(`healthz version 应为 string|null：${JSON.stringify(health.version)}`);
}
if (health.status !== "ok" && health.status !== "degraded") {
  await fail(`healthz status 应为 ok|degraded：${JSON.stringify(health.status)}`);
}
console.log(
  `✓ healthz smoke 通过（status=${health.status} db=${health.db} openviking=${health.openviking}）`,
);

console.log("契约核对全部通过。");
