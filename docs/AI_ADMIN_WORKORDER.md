# AI 服务管理工单（模型定价库 + 上游密钥库 + key 监管 + 监控）

- 日期：2026-11-21
- 背景裁决（用户拍板）：按模型定 AF 价做成**运营台可编辑（落 DB）**；上游密钥建 **DB 密钥库可轮换**。两项都推翻「env-only 只读」的最小方案。
- 前端契约唯一真实来源：`src/types/adminAi.ts` + `src/api/adminAi.ts`（随本工单一并冻结）。
- 命名约定沿用已对齐的 admin 契约：camelCase、用量计量统一 `units`、时间 ISO 8601 带时区、分页 `{items, nextCursor}`。
- 实现位置建议：新 `backend/app/routers/admin_ai.py`（prefix `/admin/ai`，全部 `require_owner`）+ `backend/app/models/ai.py` 加两张表 + `app/ai/` 内部改造。旧 `/admin/usage/summary` 不动（别和 ADMIN_CONTRACT_WORKORDER 的改动纠缠）。
- 密钥纪律不变：DB 不存明文（Fernet 密文）、API 永不回明文、不进日志。

## 1. 数据模型

### 新表 `ai_models`（模型注册表，费率/档位门/开关的唯一真实来源）

```python
class AiModel(Base):
    id: int PK
    name: str unique index        # 上游模型标识，请求原样透传
    display_name: str | None
    rate: float not null default 1.0   # AF 倍率，公式不变 ceil(tokens/1000*rate)
    min_plan: str | None              # 'free'|'premium'|'owner'，null=不限
    enabled: bool default true
    updated_by: int | None FK users.id
    updated_at: datetime
```

行为：
- 启动 seeding：`AI_MODELS` + `AI_MODEL_RATES` + `AI_MODEL_PLAN_GATE` 三个 env 合成初始行，**只插入缺失 name**（幂等，绝不覆盖已有行的 rate/enabled）。
- `billing.model_rate()`：优先查本表（进程内 TTL 缓存 ≤10s 即可，简单优先），无行回落 env 旧值 → 1.0。
- `enabled=false` 的模型在 gateway 白名单校验处拒绝（沿用 400 `AI_MODEL_NOT_ALLOWED`）。
- `GET /ai/models`、`GET /ai/pricing` 数据源切换到本表（对普通用户仍只读）。
- 调价只影响之后的 settle；配合 §3 的 `rate_snapshot` 列可追溯历史单价。

### 新表 `ai_providers`（上游密钥库）

```python
class AiProvider(Base):
    id: int PK
    name: str unique
    base_url: str
    key_encrypted: str not null    # Fernet(base64 key from AI_MASTER_KEY)
    key_hint: str                 # 尾 4 位即可
    enabled: bool default true
    priority: int default 0       # 小者先用
    last_used_at / last_ok_at: datetime | None
    last_error_code: str | None
    last_error_at: datetime | None
    created_at / updated_at: datetime
    updated_by: int | None
```

行为：
- 加密：env `AI_MASTER_KEY`（Fernet key）。**表有行而 key 缺失 → 启动 fail-fast**；表空且 env 未配 → 完全回落现行 `AI_UPSTREAM_BASE_URL/API_KEY`（向后兼容，部署不强制迁移）。
- `providers.py` 候选 = enabled 按 priority asc, id asc；请求 error ∈ `RETRYABLE_CODES` → 换下一候选；全部失败才抛错。
- `last_ok/last_error` 状态变化时写（避免写放大）。
- 删光行自动回落 env。
- **腾讯 OCR 凭证维持 env 不动**（不在本工单范围）。

### `ai_usage_logs` 加列

`rate_snapshot: float | None` — settle 时写入当次 model_rate，供前端展示历史单价。

## 2. 端点契约（全部 owner-only，prefix `/admin/ai`）

### GET /admin/ai/overview?period=YYYYMM
```json
{"period":"202611","totals":{"calls":83,"units":1284},
 "byModel":[{"model":"gpt-4o-mini","calls":10,"units":345,"promptTokens":0,"completionTokens":0}],
 "byStatus":[{"status":"success","calls":80},{"status":"error","calls":3}],
 "byErrorCode":[{"errorCode":"upstream_timeout","calls":2},{"errorCode":null,"calls":1}],
 "latency":{"avgMs":812,"p50Ms":640,"p95Ms":2100}}
```
`byModel/byStatus/byErrorCode` 按 calls 降序；`latency` 仅统计成功行、窗口内行数 <10 时可 null。数据源全部 `ai_usage_logs`。

### GET /admin/ai/status
```json
{"upstreamConfigured":true,"defaultModel":"gpt-4o-mini","ocrMode":"auto","ocrEngine":"tencent",
 "providersEnabled":2,"modelCount":5,"rateLimitStore":"redis",
 "slots":{"limit":8,"inUse":2,"waiting":0}}
```
`rateLimitStore` 复用 `billing.rate_store_kind()`；`slots` 需给 `gateway._get_slots()` 加公开 stats 函数。不暴露任何 base_url 全路径与密钥。

### GET /admin/ai/models?period=
`{items: AdminAiModel[], nextCursor: null}`，按 name 排序，`usage` 为当月聚合（可 null）：
```json
{"id":1,"name":"gpt-4o-mini","displayName":null,"rate":1.5,"minPlan":null,
 "enabled":true,"updatedBy":7,"updatedAt":"…","usage":{"calls":10,"units":345}}
```

### POST /admin/ai/models
`{name, rate, minPlan?, displayName?, enabled?}` → 201 `{model: AdminAiModel}`；name 重复 → 409；rate ≤0 或 minPlan 非法 → 422。

### PATCH /admin/ai/models/{id}
`{rate?, minPlan?, displayName?, enabled?}` → `{model}`；至少一项 → 空体 422。`displayName: null` 表示清空展示名（落 NULL）；`minPlan: null` 表示不限档位。

### GET /admin/ai/providers
`{items: AdminAiProvider[], nextCursor: null}` 按 priority asc：
```json
{"id":1,"name":"main","baseUrlHost":"api.openai.com","keyHint":"…sk9f","enabled":true,
 "priority":0,"lastUsedAt":"…","lastOkAt":"…","lastErrorCode":null,"lastErrorAt":null,
 "createdAt":"…"}
```
只回 host（`urlsplit(base_url).hostname`），不回完整 URL。

### POST /admin/ai/providers
`{name, baseUrl, apiKey}` → 201 `{provider}`；明文 apiKey 只入库存密文，响应不回显。

### PATCH /admin/ai/providers/{id}
`{enabled?, priority?, name?}` → `{provider}`。

### POST /admin/ai/providers/{id}/key（轮换）
`{apiKey}` → `{provider}`（换 key_encrypted + key_hint；hint 更新）。

### POST /admin/ai/providers/{id}/test
`{ok: true, latencyMs: 412, errorCode: null}` — 最小连通性请求（如 GET {base_url}/models），失败给 error_code。

### DELETE /admin/ai/providers/{id}
删行；删空回落 env。幂等（404 语义可接受）。

### GET /admin/ai/keys?userId=&cursor=&limit=
`{items: AdminAiKey[], nextCursor}` join users，按 id desc 游标：
```json
{"id":3,"userId":4,"username":"stu01","name":"my key","keyHint":"shj_AB12…EF","enabled":true,
 "expiresAt":null,"lastUsedAt":"…","createdAt":"…","usage":{"calls":12,"units":345}}
```

### PATCH /admin/ai/keys/{id}
`{enabled?, expiresAt?}` — 复用 `keys.update_key(..., is_owner=True)`。

### DELETE /admin/ai/keys/{id}
吊销，复用 `keys.delete_key(..., is_owner=True)`。

不做 owner 代创建用户 key（v1 不需要）。

## 3. 同批修复

1. `billing.settle()` 检查 `quota.consume()` 返回的 `(False, …)`：当前记账但不扣额的窗口，至少记 error 级日志（带 user_id/units），语义决策留 TODO。
2. `backend/.env.example` 变量名刷新为现行 `AI_MONTHLY_AF_*` / `AI_AF_OCR_FIXED`，补 `AI_MASTER_KEY` 示例（Fernet key 生成注释）。
3. `/ai/quota/{user_id}` 三端点标 `deprecated=True`（收口 `/admin/users/{id}/quota/*`）。→ 已完成：三端点于 2026-11-29 移除。
4. 启动时校验 seeding 后的注册表自洽：`AI_MODEL_RATES`/`AI_MODEL_PLAN_GATE` 里不在白名单的 key 记 warn 日志（拼写错误静默失效的现状修复）。

## 4. 不动清单

- AF 公式 `max(1, ceil(tokens/1000*rate))`、OCR 固定价、日/月双层原子扣减、`AiQuota` 语义。
- `keys.py` 签发/哈希/缓存语义（`shj_`、sha256、30s 缓存、10 个上限）。
- 腾讯 OCR env 凭证。
- 旧 `/admin/usage/summary`、`/admin/status`（后者可另行加字段但不阻塞本工单）。

## 5. 验收

1. pytest 新增：ai_models（seed 幂等/rate 覆盖/enabled 拒绝）、ai_providers（加密存取/fail-fast/轮换/回落 env）、admin_ai 契约断言（overview/models/providers/keys 形态）。
2. 手动 smoke：无 AI_MASTER_KEY 时旧行为不变；建 provider 后 `providers.py` 走库；轮换后旧 key 失效。
3. 通知前端侧后由前端 session 跑 `VITE_USE_MOCK=false` real-mode e2e。
