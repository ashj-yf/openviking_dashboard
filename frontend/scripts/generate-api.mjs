#!/usr/bin/env node
/**
 * M15b 契约类型生成器（零依赖手写，不引入 openapi-typescript 等任何包）。
 *
 * 读取 frontend/contract/openapi.json（M18 冻结快照，本任务零改动），
 * 产出 frontend/src/api/generated/api.generated.ts：
 *   - `Envelope<T>`：FA 响应信封（契约 `ResponseSchema` 泛型五键，`data: T | null`）；
 *   - components.schemas 逐名生成 TS 类型（`ResponseSchema_X_` 实例化形态 → `Envelope<X>` 别名）；
 *   - 每操作生成 `<Op>Params`（query）/ `<Op>Request`（请求体）/ `<Op>Data` + `<Op>Envelope`
 *     （信封响应的解包 payload 与外层信封）/ `<Op>Body`（裸响应，healthz / download）。
 *
 * 幂等：输出不含时间戳等易变内容；快照 sha256 写入文件头，同一快照重复运行输出字节级一致。
 *
 * 用法：node scripts/generate-api.mjs
 */
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const contractPath = path.join(root, "contract", "openapi.json");
const outPath = path.join(root, "src", "api", "generated", "api.generated.ts");

// ─────────────────────────── 手工校正声明（M15b.3） ───────────────────────────

/**
 * M18 评审 Minor-1：`POST /system/auth/login` 的 200 schema 快照声明为裸 `LoginOutSchema`，
 * 运行期实际返回 `ResponseSchema` 信封（M18 contract-check smoke 断言信封五键 +
 * `data.access_token`）。生成时按运行期信封形态覆盖；根因：后端 response_model 声明
 * 滞后于运行期行为。
 */
const ENVELOPE_RESPONSE_OVERRIDES = new Set(["POST /system/auth/login"]);

/**
 * 形状选择覆写（契约语义等价但前端保留更宽形状，M15b.3「union vs 契约 const」条款）：
 * `OVUserOut.auth_source` 快照声明为 const "local"（D6 首期不迁 LDAP 的阶段性快照形态），
 * 前端领域模型为 "local" | "ldap" 且视图保留 LDAP 防御分支（M15a 现网 UserActions 移植）。
 * 生成时保留前端 union，避免类型层收紧使防御分支静态不可达（TS2367）；LDAP 迁移落地、
 * 契约放宽为真实枚举后重新生成即自然收敛，届时移除本覆写。
 * 键：组件名.属性名；值：覆写后的 TS 类型表达式。
 */
const SHAPE_OVERRIDES = {
  "OVUserOut.auth_source": '"local" | "ldap"',
};

// ─────────────────────────── schema → TS 转换 ───────────────────────────

/** JSON Schema `$ref` → 契约组件名（生成物与快照同名，保持逐名对账能力） */
function refName(ref) {
  const name = ref.split("/").pop();
  if (!name) throw new Error(`无法解析 $ref：${ref}`);
  return name;
}

function pascal(text) {
  return text.replace(/(^|[^A-Za-z0-9]+)([A-Za-z0-9])/g, (_all, _sep, ch) => ch.toUpperCase());
}

/** 路径 + method → 操作类型名（如 `/ov_user/me` GET → `OvUserMeGet`） */
function opTypeName(path, method) {
  const segments = path
    .replace(/^\//, "")
    .split("/")
    .filter((seg) => seg.length > 0)
    .map((seg) => (seg.startsWith("{") ? pascal(seg.slice(1, -1)) : pascal(seg)));
  return segments.join("") + pascal(method);
}

const IDENTIFIER_RE = /^[A-Za-z_$][A-Za-z0-9_$]*$/;

function propKey(name) {
  return IDENTIFIER_RE.test(name) ? name : JSON.stringify(name);
}

/** JSON Schema → TS 类型表达式（契约权威形态：anyOf [X, null] → `X | null`） */
function tsType(schema) {
  if (schema === undefined || schema === null) return "unknown";
  if (typeof schema !== "object") throw new Error(`非法 schema 节点：${String(schema)}`);
  if (schema.$ref) return refName(schema.$ref);
  if (schema.allOf || schema.oneOf || schema.not) {
    throw new Error(`快照出现未支持的组合关键字（allOf/oneOf/not）：${JSON.stringify(schema)}`);
  }
  if (Array.isArray(schema.anyOf)) {
    const parts = schema.anyOf.map((part) => tsType(part));
    return dedupeUnion(parts);
  }
  if (schema.const !== undefined) return literal(schema.const);
  if (Array.isArray(schema.enum)) return dedupeUnion(schema.enum.map(literal));
  switch (schema.type) {
    case "string":
      return "string";
    case "integer":
    case "number":
      return "number";
    case "boolean":
      return "boolean";
    case "null":
      return "null";
    case "array": {
      const item = tsType(schema.items);
      // 联合元素需括号包裹再接 []
      return item.includes(" | ") ? `(${item})[]` : `${item}[]`;
    }
    case "object":
      return objectType(schema);
    default:
      // 无类型约束（仅 title/description 或空 schema）→ unknown（如 ResponseSchema[Any].data、FindBody.level）
      return "unknown";
  }
}

function dedupeUnion(parts) {
  return [...new Set(parts)].join(" | ");
}

function literal(value) {
  return typeof value === "string" ? JSON.stringify(value) : String(value);
}

/** object schema → TS 类型表达式（内联场景：属性对象 / Record） */
function objectType(schema) {
  const additional = schema.additionalProperties;
  const hasProps = schema.properties && Object.keys(schema.properties).length > 0;
  if (hasProps) {
    const lines = Object.entries(schema.properties).map(([key, prop]) => {
      const required = Array.isArray(schema.required) && schema.required.includes(key);
      const optional = required ? "" : "?";
      return `${propKey(key)}${optional}: ${tsType(prop)};`;
    });
    return `{ ${lines.join(" ")} }`;
  }
  if (additional && typeof additional === "object") {
    return `Record<string, ${tsType(additional)}>`;
  }
  // additionalProperties: true / 未声明 → 任意键值对象
  return "Record<string, unknown>";
}

/** 单行化 schema 描述（用于生成文件内的注释） */
function oneLine(text) {
  return String(text).replace(/\s+/g, " ").trim();
}

// ─────────────────────────── 信封与组件 schema 生成 ───────────────────────────

/**
 * 解析 `ResponseSchema_X_` 实例化组件的 data 载荷类型表达式。
 * data 形态：anyOf [X, null] → X（$ref / list[...] 数组 / 空对象 → unknown）；无类型 → unknown；null → null。
 */
function envelopePayload(instantiated) {
  const data = instantiated.properties?.data;
  if (!data) return "unknown";
  if (Array.isArray(data.anyOf)) {
    const nonNull = data.anyOf.filter((part) => part.type !== "null");
    return tsType(nonNull.length === 1 ? nonNull[0] : { anyOf: nonNull });
  }
  return tsType(data);
}

const ENVELOPE_KEYS = ["code", "msg", "data", "status_code", "success"];

/** 信封形状判定：五键齐全即视为 ResponseSchema 实例化信封（含 TenantCreatedResponse 等 201 特化形态） */
function isEnvelopeShape(component) {
  const props = component?.properties;
  if (!props) return false;
  return ENVELOPE_KEYS.every((key) => key in props);
}

function emitNamedSchema(name, schema, lines) {
  if (name === "ResponseSchema") return; // 泛型本体 → 已由 Envelope<T> 承载
  const description = schema.description ? oneLine(schema.description) : "";

  if (isEnvelopeShape(schema)) {
    // 信封实例化形态（ResponseSchema_X_ 与 201 特化 TenantCreatedResponse 等）→ Envelope<payload> 别名
    const payload = envelopePayload(schema);
    if (description) lines.push(`/** ${description} */`);
    lines.push(`export type ${name} = Envelope<${payload}>;`);
    lines.push("");
    return;
  }

  if (schema.type === "object" && schema.properties && Object.keys(schema.properties).length > 0) {
    const required = Array.isArray(schema.required) ? schema.required : [];
    if (description) lines.push(`/** ${description} */`);
    lines.push(`export interface ${name} {`);
    for (const [key, prop] of Object.entries(schema.properties)) {
      const optional = required.includes(key) ? "" : "?";
      const override = SHAPE_OVERRIDES[`${name}.${key}`];
      const propType = override ?? tsType(prop);
      lines.push(`  ${propKey(key)}${optional}: ${propType};`);
    }
    lines.push("}");
    lines.push("");
    return;
  }

  const expr = tsType(schema);
  if (description) lines.push(`/** ${description} */`);
  lines.push(`export type ${name} = ${expr};`);
  lines.push("");
}

// ─────────────────────────── 操作级类型生成 ───────────────────────────

function pickQueryParams(operation) {
  return (operation.parameters ?? []).filter((param) => param.in === "query");
}

function pickRequestSchema(operation) {
  const content = operation.requestBody?.content ?? {};
  const media = content["application/json"] ?? content["application/x-www-form-urlencoded"];
  return media?.schema ?? null;
}

/** 优先取有 content schema 的 200，其次 201（create 端点 200 无 content、201 为信封） */
function pickResponse(operation) {
  const responses = operation.responses ?? {};
  for (const code of ["200", "201"]) {
    const media = responses[code]?.content?.["application/json"];
    if (media?.schema) return { code, schema: media.schema };
  }
  return null;
}

function emitOperationTypes(path, method, operation, opName, schemas, lines) {
  lines.push(`// ─── ${method.toUpperCase()} ${path}（op: ${operation.operationId}） ───`);

  const queryParams = pickQueryParams(operation);
  if (queryParams.length > 0) {
    lines.push(`export interface ${opName}Params {`);
    for (const param of queryParams) {
      const optional = param.required ? "" : "?";
      lines.push(`  ${propKey(param.name)}${optional}: ${tsType(param.schema)};`);
    }
    lines.push("}");
    lines.push("");
  }

  const requestSchema = pickRequestSchema(operation);
  if (requestSchema) {
    const mediaType = operation.requestBody.content["application/x-www-form-urlencoded"]
      ? "application/x-www-form-urlencoded（表单字段）"
      : "application/json";
    lines.push(`// 请求体（${mediaType}）`);
    lines.push(`export type ${opName}Request = ${tsType(requestSchema)};`);
    lines.push("");
  }

  const response = pickResponse(operation);
  if (response) {
    const schema = response.schema;
    const overrideEnvelope = ENVELOPE_RESPONSE_OVERRIDES.has(`${method.toUpperCase()} ${path}`);
    const isRef = Boolean(schema.$ref);
    const target = isRef ? refName(schema.$ref) : null;
    // $ref 解引用到快照组件（信封 payload 需要从实例化组件的 data 属性取形状）
    const resolved = isRef ? schemas[target] : schema;

    if (overrideEnvelope) {
      // 手工校正：按运行期信封形态生成（契约声明为裸 schema）
      lines.push(
        `// 【手工校正 M18 评审 Minor-1】快照 200 schema 声明为裸 ${target ?? "内联 schema"}，`,
      );
      lines.push(
        `// 运行期实际返回 ResponseSchema 信封（M18 smoke 断言信封五键 + data.access_token）；`,
      );
      lines.push(`// 根因：后端 response_model 声明滞后于运行期行为，此处按运行期信封形态生成。`);
      const payload = tsType(schema);
      lines.push(`export type ${opName}Data = ${payload};`);
      lines.push(`export type ${opName}Envelope = Envelope<${payload}>;`);
      lines.push("");
      return;
    }

    if (target && isEnvelopeShape(resolved)) {
      const payload = envelopePayload(resolved);
      const title = oneLine(resolved.title ?? target);
      lines.push(`// 信封响应（${response.code}：${title}）：解包 payload + 外层信封`);
      lines.push(`export type ${opName}Data = ${payload};`);
      lines.push(`export type ${opName}Envelope = Envelope<${payload}>;`);
      lines.push("");
      return;
    }

    // 裸响应（非信封）：healthz 四键 / download 裸二进制流
    const bareNote = target
      ? "裸 JSON，不走信封"
      : "契约未给载荷形状（StreamResponse 裸二进制流）";
    lines.push(`// 裸响应（${bareNote}）`);
    lines.push(`export type ${opName}Body = ${tsType(schema)};`);
    lines.push("");
  }
}

// ─────────────────────────── 组装输出 ───────────────────────────

function buildOutput(spec, contractSha256) {
  const lines = [];

  lines.push("/**");
  lines.push(" * ⚠️ 生成文件——请勿手工编辑（DO NOT EDIT）。");
  lines.push(" *");
  lines.push(" * 来源快照：frontend/contract/openapi.json（M18 冻结产物，本文件生成器零改动该快照）");
  lines.push(` * 快照标识：info.title="${spec.info?.title ?? ""}" info.version="${spec.info?.version ?? ""}"`);
  lines.push(` * 快照 sha256：${contractSha256}（重跑生成器即校验快照与生成物对应关系）`);
  lines.push(" * 契约基点：M18（快照实拉收编于集成分支提交 f9c8381，f371d65 收账）");
  lines.push(" * 生成命令：node scripts/generate-api.mjs（frontend/ 下零依赖手写生成器）");
  lines.push(" * 幂等性：同一快照重复运行输出字节级一致（无时间戳等易变内容）。");
  lines.push(" *");
  lines.push(" * 手工校正清单（M15b.3，M18 评审 Minor-1 透传）：");
  lines.push(" * 1. POST /system/auth/login——快照 200 schema 为裸 LoginOutSchema（后端 response_model");
  lines.push(" *    声明滞后于运行期行为），运行期实际返回 ResponseSchema 信封（M18 smoke 断言信封五键");
  lines.push(" *    + data.access_token）。生成物按运行期信封形态输出：SystemAuthLoginPostData =");
  lines.push(" *    LoginOutSchema、SystemAuthLoginPostEnvelope = Envelope<LoginOutSchema>。");
  lines.push(" * 2. 同类审查（M18 smoke 实测端点逐一核对声明 vs 运行期）：GET /ov_user/me（声明");
  lines.push(" *    ResponseSchema[OVMeOutSchema]，运行期信封 data.username ✓ 一致）、GET /healthz");
  lines.push(" *    （声明裸 HealthResponse，运行期裸四键 ✓ 一致）、其余 ov_* 端点声明即信封形态");
  lines.push(" *    ✓ 一致——仅 login 需要校正。");
  lines.push(" * 3. 形状选择（M15b.3「union vs 契约 const」条款，非运行期不一致）：OVUserOut.auth_source");
  lines.push(" *    快照声明为 const \"local\"（D6 首期不迁 LDAP 的阶段性快照形态），生成时保留前端领域");
  lines.push(" *    union \"local\" | \"ldap\"——视图保留 LDAP 防御分支（M15a 现网 UserActions 移植），类型层");
  lines.push(" *    收紧会使防御分支静态不可达；LDAP 落地、契约放宽为真实枚举后重新生成即自然收敛。");
  lines.push(" *");
  lines.push(" * 生成范围：快照全部 42 个 ov_* 操作 + /healthz + 3 个 FA 等价端点（/system/auth/login、");
  lines.push(" * /system/auth/logout、/system/user/current/info）。browse 域 14 端点契约 data 为 Any");
  lines.push(" * （无形状）→ Data=unknown，api 层宽形状透传类型为前端口径（M18 报告 §5.5 同口径）。");
  lines.push(" */");
  lines.push("");
  lines.push("// ─────────────────────────── 信封（契约 ResponseSchema 泛型） ───────────────────────────");
  lines.push("");
  emitEnvelope(spec.components.schemas, lines);
  lines.push("");
  lines.push("// ─────────────────────────── 组件 schema（components.schemas，逐名对账） ───────────────────────────");
  lines.push("");
  for (const [name, schema] of Object.entries(spec.components.schemas)) {
    emitNamedSchema(name, schema, lines);
  }
  lines.push("// ─────────────────────────── 各操作类型（paths，快照顺序） ───────────────────────────");
  lines.push("");
  for (const [path, methods] of Object.entries(spec.paths)) {
    for (const [method, operation] of Object.entries(methods)) {
      if (!operation?.operationId) continue;
      emitOperationTypes(path, method, operation, opTypeName(path, method), spec.components.schemas, lines);
    }
  }

  return lines.join("\n").replace(/\n{3,}/g, "\n\n").replace(/\s*$/, "\n");
}

/** 信封接口：从契约 ResponseSchema 泛型机械推导（data 槽位参数化为 T | null） */
function emitEnvelope(schemas, lines) {
  const generic = schemas.ResponseSchema;
  if (!generic || generic.type !== "object" || !generic.properties?.data) {
    throw new Error("快照缺少 ResponseSchema 泛型（信封五键），无法生成 Envelope<T>");
  }
  lines.push("/**");
  lines.push(" * FA 响应信封（契约 `ResponseSchema` 泛型五键；实例化形态 `data` 为 anyOf [X, null] → 可空）。");
  lines.push(" * 注意：前端运行时全局约定 `ApiResponse<T>`（types/global.d.ts）将 `data` 声明为必有（T）；");
  lines.push(" * 本类型为契约权威形态（含可空性），供对账与后续切换使用。api 层函数返回形态仍用 ApiResponse。");
  lines.push(" */");
  lines.push("export interface Envelope<T = unknown> {");
  for (const [key, prop] of Object.entries(generic.properties)) {
    if (key === "data") {
      lines.push("  data: T | null;");
      continue;
    }
    lines.push(`  ${propKey(key)}: ${tsType(prop)};`);
  }
  lines.push("}");
}

// ─────────────────────────── main ───────────────────────────

const contractSha256 = createHash("sha256").update(readFileSync(contractPath)).digest("hex");
const spec = JSON.parse(readFileSync(contractPath, "utf8"));
if (!spec.paths || !spec.components?.schemas) {
  throw new Error("快照缺少 paths / components.schemas，疑似非 OpenAPI 文档");
}

const output = buildOutput(spec, contractSha256);
mkdirSync(path.dirname(outPath), { recursive: true });
writeFileSync(outPath, output, "utf8");

const schemaCount = Object.keys(spec.components.schemas).length;
const opCount = Object.values(spec.paths).reduce(
  (sum, methods) => sum + Object.values(methods).filter((op) => op?.operationId).length,
  0,
);
console.log(`✓ 生成 ${outPath}`);
console.log(`  快照 sha256=${contractSha256}`);
console.log(`  组件 schema ${schemaCount} 名（ResponseSchema 泛型 → Envelope<T>）、操作 ${opCount} 个`);
