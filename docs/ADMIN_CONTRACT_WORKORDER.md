# /admin 契约对齐工单（后端向前端冻结契约收敛）

> **状态：已废弃（superseded）** — 2026-11-20 晚些拍板改为「以后端实际实现为唯一真相源」：前端 `src/types/admin.ts` / `src/api/admin.ts` 已按后端真实路由与字段收敛（variants/materials 双路径、状态 `failed`、`effectivePlan/quota`、用量 `totals.calls/units`），`docs/API_DESIGN.md` §admin 同步。本文仅留作历史方案存档，其目标形态（单路径 + `rejected` + 扁平用户字段）**不再执行**。

- 日期：2026-11-20
- 背景裁决：`/admin/*` 端点已在后端落地，但 11 个前端冻结函数中 8 个的响应形态与后端现状不一致。经拍板，**后端 DTO 向前端冻结契约收敛**（前端 UI + 46/32 项断言 + e2e 均已按此建成）；`docs/API_DESIGN.md` §admin 段落随后同步改写。
- 前端契约唯一真实来源：`src/types/admin.ts` + `src/api/admin.ts`（本会话不修改后端文件，改完通知后由前端侧跑 real-mode e2e 验收）。
- 本工单只涉及响应 DTO、参数名、路径与幂等；不改鉴权（`require_owner` 已就位）、不改表结构（三张表齐）。

## 1. 逐端点目标形态

所有响应 camelCase；分页统一 `{items: [], nextCursor: string|null}`；时间 ISO 8601 带时区。

### GET /admin/users?q&cursor&limit
`{items: AdminUser[], nextCursor}`，`AdminUser` 扁平：

```json
{"id":1,"uid":"ak-uid-原文","username":"x","email":"x@y","plan":"free|premium|owner",
 "role":"student|owner","used":120,"limit":200000,"dailyUsed":3,"dailyLimit":50,
 "lastLoginAt":"2026-11-20T10:00:00+08:00"}
```

- `uid` = authentikUid（不是 `authentikUid` 键名）；`plan` = 生效档位（组映射与 DB 覆盖取高）；`used/limit` = 月度 AF（kind=`af`，period=YYYYMM）；`daily*` 可空；`email/lastLoginAt` 可 null。

### GET /admin/users/{id}
`AdminUserDetail` = `AdminUser` +：

```json
{"planSource":"group|redeem_code|manual","planExpiresAt":"…|null","apiKeyCount":2,
 "usage":{"calls":10,"af":345},"redemptions":[
   {"codeId":3,"codeHint":"STAIRS-XXXXXXXX…ZK","granted":{"af":50,"plan":"premium","planDays":30},
    "createdAt":"…"}]}
```

- `planSource`：owner 或无 DB 覆盖 → `group`；兑换码覆盖 → `redeem_code`；owner 手工 → `manual`。
- `redemptions[].codeId` 必填（UI 用作列表 key）。
- 现有 `storage{usedBytes,limitBytes}` 保留可继续附带，前端忽略。

### PUT /admin/users/{id}/quota/limit（`{limit}`）与 POST /admin/users/{id}/quota/reset
已可用，保持。**断言语义：reset 只清月度 `used`，不清 `dailyUsed`**。

### PUT /admin/users/{id}/plan（`{plan, expiresAt?}`）
已可用，保持；owner 422 拒绝不变。

### GET /admin/redeem-codes?cursor&limit
`{items: AdminRedeemCode[], nextCursor}`：

```json
{"id":1,"codeHint":"STAIRS-XXXXXXXX…ZK","grants":{"af":50,"plan":null,"planDays":30},
 "maxUses":5,"usedCount":1,"enabled":true,"expiresAt":"…|null","note":"…",
 "createdAt":"…","createdBy":7}
```

- `createdBy` 必填（数字用户 id，缺失即契约失败）。

### POST /admin/redeem-codes
请求体已符合（`{grants:{af?,plan?,planDays?}, maxUses, expiresInDays?, note?}`）。
响应改为**嵌套包络**（破坏性差异，当前是扁平 + code 平铺）：

```json
{"code":"STAIRS-9JXK2M3P-7YZGEKZK","item":{ …AdminRedeemCode… }}
```

- 明文 code 只出现在本响应；列表/详情只回 `codeHint`。
- **新增**：接受 `Idempotency-Key` 头，复用 `core/idempotency`（参照 `sponsor.py` 的接法），重试不重复铸码。

### PATCH /admin/redeem-codes/{id}（`{enabled?, note?}`）
已可用，保持。

### GET /admin/usage/summary?period=YYYYMM
```json
{"period":"202611","totalCalls":83,"totalAf":1284,
 "byEndpoint":[{"endpoint":"ai.chat.completions","calls":10,"af":120}],
 "topUsers":[{"id":4,"username":"stu01","calls":12,"af":345}]}
```

- 键名 `totalCalls/totalAf`，行内 `calls+af`（不是 `units`、不是 `totals` 包络）；`topUsers[].id` 是数字用户 id（不是 `userId`）。

### GET /admin/content/pending?subject&kind&cursor
**单端点合并队列**（破坏性：当前 `itemType=variant|material` 双表切换改为按 `kind` 过滤，两表 union 后过滤）：

```json
{"items":[{"itemId":"variant:12","subject":"math","kind":"variant","title":"…",
 "preview":"题干前 ~120 字","createdAt":"…","verification":"pending","note":null,"decidedAt":null}],
 "nextCursor":null}
```

- `itemId` 为**字符串复合键**（`variant:<id>` / `material:<id>`），verify 时原样回传。
- 前端传的过滤参数名就是 `kind`（`variant|material`）与 `subject`，不传 = 全部。

### PATCH /admin/content/{itemId}/verification
**单一路径**（破坏性：当前 `content/variants/{id}/verification` 两段式改为单段，`itemId` 复合键路由内拆分）：

```json
{"status":"verified|rejected","note":"必填理由"}
```

- 枚举从 `{verified, failed}` 改为 `verified|rejected`；`rejected` 无 note → 422。
- `PATCH /admin/content/pending` 旧路径可保留过渡或直接删除（前端不会调用）。

## 2. 顺带修复（同批）

1. `GET /admin/status` 补 worker 心跳：最近一次轮询时间 + 存活布尔（PLAN §7.4 要求，前端暂未消费，预留字段）。
2. `docs/API_DESIGN.md` §admin（:240-265 附近）整段改写为上述最终形态，删除 `groupPlan/effectivePlan/quota` 包络、`itemType` 双路径描述。
3. （可选 P2）错误包络 `request_id` 接入入口中间件（`X-Request-Id` 透传/生成并回填日志），前端 `ApiError.requestId` 目前无法回溯。

## 3. 不动清单

- `GET /auth/session`：已实测通过（`groups` 在顶层、`username/name/email` 可 null、含 `authentikUid`），勿改。
- 三张表结构、`role_from_groups`（只认 `admins`/`study-users` 组名）、`require_owner`、cursor 内部实现：不动。
- `/admin/storage/gc` 等超前端点：保留，无需前端配套。

## 4. 验收

1. 后端 pytest：admin/sponsor 相关套件全过，并新增针对上述 DTO 的契约断言（重点：users 扁平字段、铸码嵌套包络、usage 键名、content 复合 id 单路径）。
2. 通知前端侧后，由前端在 `VITE_USE_MOCK=false` 下跑四页 real-mode e2e（浏览器 + 真实 SSO 链路），全绿即闭环。
