# M20 修复轮 1 定向复审报告

复审员：sonnet（scoped re-review）· 输入：task-M20-review.md（首轮）/ task-M20-report.md（worktree 最新版）/ review-f631ae2..36da5b9.diff（2 提交）/ worktree 实际文件 + 独立复跑取证
worktree 核验：HEAD=`36da5b9` ✓ 与 diff 范围一致，`git status --porcelain` 干净 ✓

## 总裁决：**ADDRESSED（全部发现闭环）**

1 Important + 6 Minor 全部落地，fix diff 未引入新破坏，覆盖验证独立复跑通过。建议转 Approved。

## 逐发现 verdict 表

| 发现 | verdict | 证据（文件:行） |
|---|---|---|
| **I-1** OV 预算计数 3→5 | **ADDRESSED** | 六处全落：report.md:5（§0）、:265（§2.4 补步4=2 说明）、:276（§2.5 明细 2+2+1=5）、:347（§4）、:363（§5.2）+ deploy/README.md:103-105；明细合计 5 与首轮证据链一致；grep 全文「3 个」仅命中更正性引用，无旧口径残留 |
| **M-1** noeviction 显式化 | **ADDRESSED** | deploy/docker-compose.yml:53 redis command 追加；独立 config 渲染确认落位 |
| **M-2** REDIS_HOST 留口 | **ADDRESSED** | deploy/docker-compose.yml:88 `${REDIS_HOST:-redis}`；独立渲染确认未定义键时回落 `redis` 与原硬编码等价 |
| **M-3** env 模板补注记 | **ADDRESSED** | deploy/.env.production.example:54-55 新增 2 行注释 |
| **M-4** nginx 两处 proxy_http_version 1.1 | **ADDRESSED** | deploy/nginx.conf:59（healthz）与 :68（openapi.json）位置合法，与 `^~ /api/v1` 一致 |
| **M-5** 构建上下文体积分注记（裁量项） | **ADDRESSED** | deploy/backend.Dockerfile:15-16 头注补 upstream/ 约 37MB 注记 |
| **M-6** /openapi.json 生产关闭注记 | **ADDRESSED** | deploy/README.md:94-96 §生产形态 补注记 |

## fix diff 新破坏检查：**无**（无 Critical/Important）

- compose：command 数组 exec 形式合法；`${REDIS_HOST:-redis}` 插值默认值语法正确；noeviction 为默认策略显式声明，无行为变化。
- nginx 两处指令位置合法，独立 `nginx -t` exit 0 兜底确认。
- `.env.production.example` 新增 2 行均为纯注释，占位纪律不破坏。
- 报告更正均为文档级，未触及验收证据内容。

## 独立复跑结果（本会话自跑，非引用实现者输出）

```
$ docker compose -f docker-compose.yml --env-file .env.production.example config --quiet
CONFIG_DRYRUN_EXIT=0                                              ✓
渲染值：redis command → redis-server --requirepass change-me-redis-password
        --maxmemory-policy noeviction                             （M-1）✓
渲染值：backend env → REDIS_HOST: redis（模板未定义键回落）         （M-2）✓
$ docker run --rm ... nginx:1.27.4-alpine nginx -t
NGINX_T_EXIT=0（syntax is ok / test is successful）                （M-4 兜底）✓
```

## 实现者裁量判断（未复跑全栈验收）：**成立**

本轮改动均为配置显式化与文档更正，无实质运行时行为变化；且 I-1 证实预算已恰卡 5 上限，复跑全栈必突破现网 OV 请求预算——不复跑是正确裁量。

## out-of-scope 观察（仅记一笔，不扩展 loop）

- 报告 §3.2「关键配置摘录」yaml 节选未随 M-1/M-2 同步（report.md:320/:326 仍为旧形态），与 compose 实态轻微漂移；修复轮 1 节已完整记录新形态可对账；建议后续触碰该报告时顺手同步，不强制。
