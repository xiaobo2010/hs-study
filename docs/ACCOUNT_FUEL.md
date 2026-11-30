# 账户、用户组与 AI Fuel（AF）设计

- 文档版本：v0.1（2026-11-20）
- 状态：设计方案，待批准后实施
- 关联文档：`AI_GATEWAY.md`（网关与计费现状）、`BACKEND.md`（表结构）、`API_DESIGN.md`（前端契约）

## 2026-11-30 实施口径

- 计费调用前固定模型/渠道/费率并预留月、日 AF，`used` 为实际已扣、`reserved` 为在途预算；可用额度判断同时扣除这两者。结算释放预留、实扣和用量记录同事务，应计与实扣分列，不以日志应计冒充已扣。
- 上游未给 total、分项齐全时相加；只给部分分项时估算缺失部分并记录来源。正常取消/断流仍按已观测用量结算；崩溃后结果不确定的 active 预留不能自动退款，需核对。
- owner 不限 AF 但保留用量；套餐降级不清零。实际默认值以 `app/ai/config.py` 与 `/ai/pricing`、`/ai/quota` 为准，下文早期盘点不是当前配置。
- 请求幂等在 Redis 故障时拒绝执行，不降级为本地去重；未配置 Redis 只保证单进程。历史 deprecated 配额接口本轮不夹带本地清理，管理员应使用 `/admin/users/{id}/quota/*`。

## 2026-11-21 修订

- `owner` 为管理身份，公开套餐列表仅展示 `free` 与 `premium`。
- 可信 SSO 组头同时兼容 Authentik 的竖线分隔格式与已有逗号格式，按完整组名匹配 `admins`。修复后已有用户在下一次可信身份请求时更新角色与档位，保留原用户 ID 和学习数据。
- owner 的月度与每日 AF 均无限，仍累计真实用量；配额响应以 `unlimited: true`、`limit: 0` 表示。旧额度行与旧环境中的 owner 数值不限制 owner。free/premium 的 `limit: 0` 仍表示无可用额度。
- 套餐可用模型以「基础模型」「更多高级模型」展示，实际模型授权仍由后端 gate 判定。
- 个人档案增加独立昵称及本站头像覆盖值，不改写 SSO 身份或授予权限；学习统计、知识点掌握度和月历由真实学习数据聚合。
- 月历按上海时区统计，计划数为当日到期复习数与当日实际完成数的较大值。复习任务没有完成时间，不以其到期日冒充完成日；词汇仅保留最近作答时间，历史月历受此数据模型限制。

## 1. 现状盘点（已实现）

### 1.1 身份与权限

| 项 | 现状 | 问题 |
|---|---|---|
| 身份来源 | Authentik trusted headers（uid/username/email/name/groups）→ 每请求 upsert `users` 表 | — |
| 角色 | 二值：`admins` 组 → `owner`，其余 → `student`（`role_from_groups`） | 无法表达付费档 |
| 用户组 | 每请求从 header 带入，只存在于 `CurrentUser` 内存对象，**不落库** | 无法审计用户历史档位 |
| 管理端点 | owner-only：`GET /admin/users/{id}`、`PUT /admin/users/{id}/quota/limit`、`POST /admin/users/{id}/quota/reset`；API keys owner 可管他人（`/ai/quota/{userId}*` 旧三端点已于 2026-11-29 移除） | 够用 |

### 1.2 计费与配额（AI Fuel 的雏形）

| 项 | 现状 |
|---|---|
| 统一单位 | `credits`：LLM 按 `ceil(total_tokens/1000 × model_rate)` 向上取整；OCR 固定 2 units；**OCR 与 LLM 已共用同一池**（`AiQuota` 表，唯一约束 user+period+kind） |
| 周期 | 自然月，`period='YYYYMM'`，Asia/Shanghai |
| 扣减 | 单语句原子 `used + units <= limit_count`；失败/坏 JSON 零扣费；429 预检 `quota.peek` 覆盖全部计费 POST |
| 默认额度 | student 200_000 / owner 1_000_000 credits/月 —— **开发期宽松值，等于没有限制** |
| 限额调整 | owner 可对单用户 set limit / reset used |
| 限流 | 每分钟 60 次（chat）/ 20 次（OCR），进程内存实现 |
| 账单 | `AiUsageLog`（endpoint/status/tokens/units）+ `GET /ai/usage/summary` |

### 1.3 已知缺口

1. 没有「组 → 档位 → 预算」的映射，付费组无从谈起。
2. 默认额度形同虚设，上线前必须收紧。
3. `GET /ai/quota` 响应不暴露档位与单价，前端无法展示「还剩多少 AF、一次调用花多少」。
4. 限流是进程内存实现，多 worker 部署即失效（现网接 Redis 后可换）。

## 2. 目标与非目标

**目标**

1. 用户组 → 档位（plan）映射，为后续付费组预留，Authentik 加组即升级，零后端发券操作。
2. AI Fuel（AF）作为 OCR 与 LLM 的统一结算单位对外显式化：余额可见、单价可查、超额可预期。
3. 按档位分层月度 AF 预算，超额 429，保持现有幂等与错误包络契约不变。
4. 前端契约同步：quota 响应带 plan/余额，新增只读价目端点。

**非目标（本轮不做）**

- 支付/订单/发票流（付费只表现为 Authentik 组，收款在平台外）。
- AF 充值卡/兑换码（后续可加，设计不阻塞）。
- owner 内容审核端点（变式/素材人工核）——另行立项。
- 全库 RBAC 细化（role 二值保持）。

## 3. 方案

### 3.1 档位模型：组 → plan

```
Authentik 组            role      plan
admins                  owner     owner
study-premium           student   premium   （后续建组）
study-users             student   free
```

- 映射表走配置不走库：`AiSettings.plan_group_map`（JSON，env `AI_PLAN_GROUP_MAP`，默认 `{"admins":"owner","study-premium":"premium"}`，兜底 `study-users`/未匹配 → `free`）。规模小，配置表是过度设计。
- **组事实来源分两层**：组织分配走 Authentik（每次请求 upsert 写 `users.plan` 落库审计）；自助购买走兑换码的 DB 覆盖（`user_plan_grants` 带过期）。**生效档位 = 两者取高**（owner 只能来自 Authentik admins 组，码永不授予 owner）。组变更即期生效；DB 覆盖到期自动失效。
- role 语义不变：owner 仍是管理权限判断，plan 只影响 AF 预算与功能门。

### 3.2 AI Fuel（AF）定义

- **1 AF = 现行 1 credit unit，换算口径零改动**：
  - LLM：`AF = ceil(total_tokens / 1000 × model_rate)`（无 usage 时按字符估算；失败零产出零扣费不变）
  - OCR：固定 `AF_OCR_VISION`（vision 通道按 tokens 计）与 `AF_OCR_FIXED`（腾讯通道固定，现行 2）
- 单位命名对外统一为 AF：`AiQuota.kind` 值由 `credits` 改为 `af`（Alembic 数据迁移一条 `UPDATE`，标准 DDL 双方言兼容）。
- 响应改名：`GET /ai/quota` →

```json
{
  "fuel": {"period": "202611", "used": 3, "limit": 500, "plan": "free", "source": "plan_default"}
}
```

`source` 三态：`plan_default`（无配额行，按档位默认）/ `explicit`（存在配额行——含用量触发的自动建行或 owner 调整后恰好等于默认）/ `override`（显式行且与本档默认不同）。前端可据此提示「管理员已单独调整你的额度」（仅 override 时）。

### 3.3 档位预算（默认值，env 可配）

| 档位 | 月度 AF | 日 AF | 备注 |
|---|---|---|---|
| free | 500 | 50 | 约合 50 万 tokens 默认费率；日上限防单日刷爆（2026-11-20 拍板） |
| premium | 3000 | 200 | 付费组，后续建组时启用 |
| owner | 20000 | 不限 | 自留地 |

- 配置项：`AI_MONTHLY_AF_FREE/PREMIUM/OWNER` 与 `AI_DAILY_AF_FREE/PREMIUM/OWNER`（0 = 不限；替代现行 `monthly_credits_*`，旧 env 废弃）。
- 日预算实现：`AiQuota` 增加 `kind='af_daily'`、`period='YYYYMMDD'` 行，扣减与月度同为单语句原子；月度与日度两条 UPDATE 同事务，任一越界整体回滚；`peek`/`snapshot` 同时校验与展示两层。
- **实施时点即收紧**：现有行 `kind='credits'` 迁移为 `af` 后，`limit_count` 超过新档上限的显式行不动（owner 单点调过的仍生效），未显式调整的用户自然落到档位默认。
- 超额行为不变：预检 429 `AI_QUOTA_EXCEEDED`（错误包络），扣减仍单语句原子。
- 档位升降（组织组路径）：月内升档 used 保留不清零、limit 即期抬升；月内降档 used 保留、limit 即期回落，可能出现 `used > limit`（本期不再扣，下月重置）——「软上限」语义，文档明示。

### 3.4 功能门（plan 影响的第二个维度）

- 高价模型限制：`AI_MODEL_PLAN_GATE`（JSON：model → 最低 plan，默认空 = 全开），`GET /ai/models` 与 chat 请求校验；free 档看不到/用不了 gate 后模型，429 → 403 `plan_required`。
- OCR 频次维持全档统一（20 次/分钟），不按档分层——滥用由限流兜底。

### 3.5 赞助与兑换码（sponsor / redeem）

定位：平台外收款（赞助/付费）→ 发码 → 用户自助兑换。兑换码可携带两类授予：**AF 充值**与**档位提升**。

**数据模型（两张新表 + 一张覆盖表）**

- `redeem_codes`（owner 铸码）：
  - `code_hash`（sha256 唯一索引；明文只在铸码响应里出现一次，DB 不存明文）、`code_hint`（前段+尾 2 字符，供列表辨认）
  - `grants` JSON：`{"af": 50, "plan": "premium", "planDays": 30}`——字段均可选，至少一项
  - `max_uses`（默认 1；多用码支持）、`used_count`、`enabled`、`expires_at`（码本身的过期）、`note`（铸码备注）、`created_by`（owner id）、`created_at`
- `redemptions`（兑换流水，审计+防重）：`code_id` + `user_id` 唯一约束（同一码同一用户只能兑一次）、`granted` 快照 JSON、`created_at`
- `user_plan_grants`（档位覆盖）：`user_id`、`plan`、`expires_at`、`source_code_id`、`created_at`；同一用户同档多条并存取最晚过期者

**生效档位合并**：`effective_plan(user) = max(header_plan, 未过期 plan_grants)`（owner > premium > free）。header 层每次请求刷新 `users.plan`；grant 层在鉴权装配 `CurrentUser` 时查询（可用性优先，单行索引查询）。

**AF 充值语义**：**当月加成**，非永久钱包——兑码时对当月 `AiQuota(kind='af')` 行做 `limit_count += grants.af`（行不存在先按档位默认建行）。月切自动回落档位默认；owner 后续 `set limit` 以管理员操作为准（会覆盖加成，属预期）。与月度/日度预算共用同一 consume 链路，无需改扣减语句。

**API 规划**

| 端点 | 方法/权限 | 契约 |
|---|---|---|
| `/sponsor/redeem` | POST · student | `{code}` → 原子兑换 → `{granted: {af, plan?, planExpiresAt?}}`；幂等键 scope `redeem:{uid}` 重放返回首次结果 |
| `/sponsor/status` | GET · 本人 | `{effectivePlan, planSources: {group, grant}, fuel 概要, redeemHistory: 最近 N 条}` |
| `/admin/redeem-codes` | POST · owner | `{grants, maxUses?, expiresInDays?, note?}` → 201，**响应含完整明文码，仅此一次** |
| `/admin/redeem-codes` | GET · owner | 分页列表：hint、grants、used/max、enabled、expiresAt、note——不含明文 |
| `/admin/redeem-codes/{id}` | PATCH · owner | `{enabled?, note?}` 停用/备注（不删除，保流水） |

**兑换原子性与错误码**：先用单语句 `UPDATE redeem_codes SET used_count=used_count+1 WHERE id=? AND enabled AND (expires_at IS NULL OR expires_at>now) AND used_count<max_uses` 原子占位，失败按原因返回 404 `redeem_invalid_code` / 422 `redeem_code_disabled` / 422 `redeem_code_expired` / 422 `redeem_code_exhausted`；占位成功后插 `redemptions`，撞唯一约束回滚占位并返回 422 `redeem_already_used`。授予失败（AF 加成/plan 覆盖写库异常）整体回滚，码用量不损失。

**码格式**：`STAIRS-<8>-<8>`（secrets 模块 32+ 位随机 base32，防字典枚举；hint 显示 `STAIRS-XXXXXXXX…xx`）。

**非目标**：自动过期清理（查询时过滤即可）、Stripe/支付直连、兑换码导出批次管理（要时再加）。

### 3.6 限流修正（本批实施）

- `billing.rate_limited` 改 async：Redis 路径 `INCR rl:{key} + EXPIRE 60`（首计设置窗口），语义与签名参数不变；`settings.redis_url` 缺省或 Redis 异常时降级内存实现（与幂等层同一降级模式）。
- `/admin/status` 补 `rateLimitStore`（"redis"/"memory"）。
- 真实 Redis 连通性验证仍归现网批次（测试以注入 fake store 验证窗口语义）。

### 3.7 权限矩阵（实施后）

| 能力 | student/free | student/premium | owner |
|---|---|---|---|
| 全部学习域端点 | ✓ | ✓ | ✓ |
| API keys | 本人 | 本人 | 任何人 |
| 查/调/重置他人 AF | — | — | ✓ |
| gate 后模型 | 按 gate | 按 gate | ✓ |
| AF 月度预算 | 500 | 3000 | 20000 |

### 3.8 Premium 特权矩阵（优先队列 · 个人空间 · 速率）

定名与视觉：档位键保持 `premium`；展示定名**「拾级 Premium」**，仿 Claude Pro 套餐结构（更高用量 × 优先处理 × 更大空间 × 高级模型）。前端配色走 Claude 色系（terracotta `#D97757`、暖米白 `#F4F3EE`、深棕 `#3D3929`），设计 token 由前端 agent 落入 DESIGN 体系，本节只定数值契约。

| 特权 | free | premium | owner | 状态 |
|---|---|---|---|---|
| AF 预算（月/日） | 500 / 50 | 3000 / 200 | 20000 / 不限 | 已实现 §3.3 |
| 高级模型门 | 按 gate | 按 gate | 全开 | 已实现 §3.4 |
| AI 任务优先队列 | 0 | 1 | 2 | 本批 |
| 个人空间 | 1 GB | 10 GB | 50 GB | 本批 |
| 单文件上限 | 10 MB | 25 MB | 100 MB | 本批 |
| chat 速率倍率 | 1x（60/min） | 3x（180/min） | 不限 | 本批 |

**优先队列**（AI 特权队列机制核心）

- `jobs.priority`（int，0/1/2）：入队时由 `CurrentUser.plan` 定格（快照语义，不随升档回溯）；全站 enqueue 收口在 `routers/jobs.create_job`，单点写入。
- worker 认领改 `ORDER BY priority DESC, id ASC`：同档 FIFO、跨档严格优先。
- 防饿底：单 worker 串行消费，本规模 free 档不会饿死；若未来高峰出现 free 长期滞留，加 aging（等待越久优先级渐升）——记档不在本批。
- 同步/流式 chat 无排队语义（信号量等待即占位），不做优先级——记档；OCR 频次维持 §3.4 全档统一。

**个人空间**（存笔记与 OCR 图片）

- 计量口径：用户主动保存的内容 = `assets.size_bytes` 求和 + 文本内容字节（`writing_materials.content` + `writing_versions.text`）；系统行为数据（attempts/jobs/usage logs）不计入。
- 唯一真实来源：按需 DB SUM 聚合，不维护计数器表，零漂移。
- 配额 env：`STORAGE_MB_FREE=1024 / STORAGE_MB_PREMIUM=10240 / STORAGE_MB_OWNER=51200`，软上限语义同 AF：降档即期回落，超配额只拦新写入不删存量。
- 拦截策略：**资产上传硬拦截** 413 `storage_quota_exceeded`（带 usedBytes/limitBytes）；文本写入只计量展示不拦截（图片主导存储，文本拦截不值当）。
- 单文件上限按档：`ASSET_MAX_MB_FREE=10 / ASSET_MAX_MB_PREMIUM=25 / ASSET_MAX_MB_OWNER=100`，超限沿用 413 `ASSET_TOO_LARGE`。

**chat 速率倍率**

- `AI_RATE_MULTIPLIER_FREE=1 / AI_RATE_MULTIPLIER_PREMIUM=3 / AI_RATE_MULTIPLIER_OWNER=0`（0 = 不限），作用于 chat 限流（429 `AI_RATE_LIMITED`）；Redis 化仍按 §3.6 现网批次，不在本批。

**API**

| 端点 | 方法/权限 | 契约 |
|---|---|---|
| `/me/storage` | GET · 本人 | `{plan, usedBytes, limitBytes, assets: {count, bytes}, texts: {bytes}}` |
| `/account/plans` | GET · 公开 | 套餐特性矩阵（定价页唯一数值源）：`{plans: [{key, monthlyAf, dailyAf, storageMb, maxUploadMb, rateMultiplier, models: [该档可用 gate 模型]}]}` |
| `POST /assets` | 超配额/超单文件 | 413 `storage_quota_exceeded`（带 usedBytes/limitBytes）/ 413 `ASSET_TOO_LARGE`（按档阈值） |
| `GET /admin/users/{id}` | 补充 | 详情新增 `storage: {usedBytes, limitBytes}` |

**非目标**：存储计数器表、支付直连。（文本写入拦截/清理工具/chat 并发槽优先已于 2026-11-20 授权转正，见 §3.9。）

### 3.9 补做批次：并发槽优先 · 文本写入拦截 · 存储清理（2026-11-20 授权）

**chat 并发槽优先**（补齐同步路径与异步队列的一致性）

- gateway 并发槽从 `asyncio.Semaphore` 换为 `PrioritySlots`：总上限仍 `max_concurrency`（保护 upstream），满槽时 waiter 按档位排序（`priority DESC`，同档 FIFO）等待，release 唤醒队首；owner 不免占上限、只排最前。
- waiter 取消安全：客户端断开时从等待队列剔除，不泄漏槽位。

**文本写入拦截**（修订 §3.8「文本只计量」的决定）

- 用户主动写入拦：`POST /chinese/materials`（新建 content）与 `PATCH /chinese/materials/{id}`（content 变更取增量）超配额 → 413 `storage_quota_exceeded`（统一包络 + `detail: {usedBytes, limitBytes}`，与 assets 同形）。
- AI worker 写回（`WritingVersion.text`）放行：任务入队时 AF 已扣，产出写回失败得不偿失——记档明示，计量照常展示。

**存储清理工具**（owner GC）

- `POST /admin/storage/gc`（body `{dryRun: bool = true}`，owner-only）：扫描 storage 根目录中合法命名文件，对照 `assets` 行找孤儿（盘上有、库中无）；`dryRun=true` 只预览，`false` 执行删除。
- 响应 `{dryRun, scannedFiles, orphanCount, orphanBytes, removedCount, removedBytes}`；不匹配存储命名规则的文件一律不动（保守）。

### 3.10 个人空间 DB 化与向量记忆共享（2026-11-20 授权）

**决策**：资产二进制从磁盘迁入数据库，与向量记忆（`VECTOR_MEMORY_PLAN.md`）共享同一套基建与配额框架。

- **`asset_blobs` 新表**：`asset_id` PK + FK `assets.id` ON DELETE CASCADE，`content` 字节列——PG `BYTEA` / SQLite `BLOB` / MySQL 必须 `LargeBinary().with_variant(LONGBLOB, "mysql")`（SQLAlchemy 在 MySQL 默认映射 BLOB 仅 64KB，兼容陷阱记录在案）；独立成表避免列表查询拖拽大字段（SQLite 整行读出）。
- **磁盘层退役**：`app/core/storage.py` 重写为 DB 字节存取（保留 sha256/sanitize 语义与 `StorageError` 形态）；既有 `assets.filename` 列保留为 legacy 不删；开发期磁盘存量由迁移回填，磁盘文件保留不删（遗留清理归 GC 端点）。
- **上传事务化简化**：sha256 计算 → 去重短路 → 配额检查 → asset + blob 同事务提交；配额拒绝不再需要「落盘后删文件」的回滚动作。
- **计量口径不变**：仍 `assets.size_bytes` + 文本字节；`GET /me/storage` 契约零变化。
- **与向量记忆共享**：
  - 基建同链：memory_items/memory_chunks 落地时共用同一条 Alembic 迁移链、`models/__init__` + `env.py` 注册模式、统一错误包络、档位合并（grants）机制；
  - 配额共享：`memory_items.content` 字节届时**并入个人空间 usedBytes**（软上限语义同 §3.8），条目数配额独立（free 200 / premium 5000 / owner 不限，按 VECTOR_MEMORY_PLAN §9，env 可调）——字节与条目双维度，防长文绕过也防海量小条目绕过；
  - 向量记忆本体（M0–M5：SiliconFlow smoke、provider、检索管线）不在本批，需单独授权与 `SILICONFLOW_API_KEY`。

## 4. 实施改动清单（待批准后执行）

| # | 文件 | 改动 |
|---|---|---|
| 1 | `app/models/user.py` | `User.plan` 列（String(32)，default "free"） |
| 2 | alembic | 新迁移：加列 + `UPDATE ai_quota SET kind='af' WHERE kind='credits'` |
| 3 | `app/ai/config.py` | `plan_group_map` / `monthly_af_*` / `af_ocr_fixed` / `model_plan_gate` |
| 4 | `app/core/deps.py` | `plan_from_groups`、upsert 写 plan、`CurrentUser.plan` |
| 5 | `app/ai/quota.py` | KIND='af'；`default_limit_for(plan)`；snapshot 带 plan/source |
| 6 | `app/routers/ai.py` | quota 响应换 `fuel` 包络；新增 `GET /ai/pricing`（模型费率 + OCR 固定价，只读）；chat/models 接 model gate |
| 7 | `app/ai/ocr.py` / billing 调用点 | 固定 AF 引用配置项（行为不变） |
| 8 | 429 预检点（chinese/math/ai/assets） | 接口签名不变，仅 plan 传参 |
| 9 | 测试 | plan 解析（组→档）、三档默认预算、429 超额、explicit/override 两态、模型 gate 403、迁移后 kind 数据 |
| 10 | 文档 | AI_GATEWAY §配额改 AF 口径；API_DESIGN quota/pricing/redeem 端点契约；BACKEND 表结构 |
| 11 | `app/models/redeem.py` + 迁移 | `redeem_codes`/`redemptions`/`user_plan_grants` 三表（标准 DDL） |
| 12 | `app/routers/sponsor.py` + `app/routers/admin.py` | 兑换/状态两端点（原子占位、五种错误码、幂等键）；铸码/列表/停用三端点（owner-only） |
| 13 | `app/core/deps.py` 合并逻辑 | `CurrentUser` 装配时查 `user_plan_grants` 合并生效档位 |
| 14 | 测试 | 兑换全链路（成功/五种失败/防重/多用码/幂等重放/AF 加成入账/plan 覆盖与过期回落/铸码 owner-only） |

预计 2 条 fixer 车道（AF 档位改造一条、sponsor 一条，写域互斥：前者动 quota/deps/ai 路由，后者动新表新路由）+ 本人统一审计，一天内完成；现有 124 项测试的 quota 断言需同步改口径。

## 5. 开放问题（需拍板）

已拍板（2026-11-20）：free 档 **500 AF/月**；加日预算 **free 50 AF/日**（premium 200/日、owner 不限，env 可配）；额度**实施即收紧**。

仍待定：

1. **AF 充值语义**：兑码加成是「当月额度 +N（月切回落）」还是「永久余额钱包」？本方案按前者设计（与月度预算模型自洽，零扣减链路改动）；若期望钱包制需重构 quota 模型，工作量约翻倍。
2. **兑换码存储**：DB 只存哈希、明文仅铸码时出现一次（安全，推荐）；还是存明文供 owner 反复查看（方便，泄露面大）。
