# AI 网关设计 · 流式/非流式、密钥管理、配额管理

> 前置：`docs/BACKEND.md`。本文对应 BACKEND.md 第 8 节第 3 步的模型网关部分。
> 范围：流式与非流式对话、用户 API 密钥、预算与用量、渠道模型评价。公共 chat 禁止自定义工具；Coach 通过服务端白名单执行工具。
> 实现位置：`backend/app/ai/`（服务层）+ `backend/app/routers/ai.py`（路由层）+ `backend/app/models/ai.py`（表）。

## 1. 从 ZVP 吸收什么、优化什么

ZVP（zvp5-backend-python）的 AI 网关约 1.4 万行，覆盖多 provider 熔断、封禁、审核、OCR 等。本应用只需要其中三条主干，吸收久经考验的语义，砍掉超出当前规模的链路：

| 主题 | 吸收的 ZVP 语义 | 本版优化/简化 |
|---|---|---|
| 流式 | 首帧探测：首字节前可回退非流式或给干净错误码；首字节后只在流内写 error 帧 + `[DONE]`，不换上游不混流 | 单上游，无候选列表/熔断器；保留「上游 200 但非 SSE → 整包成一帧 SSE」的兜底 |
| 流式资源 | 上游连接在 finally 关闭，槽位幂等归还；流式结算用独立会话并可观测失败 | 进程内套餐优先队列，不承诺跨副本全局并发，不保存 prompt |
| 用量 | `StreamUsageTracker` 增量按帧解析，usage 与正文字符数共用一次 `json.loads`；token 列全 NULL ⟺ units 为估算值；估算只数 `delta.content` 不数帧壳字节；缓存 token 归一化（OpenAI/Anthropic/DeepSeek 三种字段名） | 缓冲改 `bytearray` 消除反复 bytes 拼接；AF 改名 credits；删除历史别名函数与跨版本兼容包袱 |
| 密钥 | `shj_` 前缀（对应 ZVP `zvk_`）；32 字节 CSPRNG；库只存 sha256 hex，明文只在创建响应出现一次；hint 前 8 后 4；统一 401 不区分失效原因防探测；`last_used_at` 采样写 | 校验缓存只用进程内 TTL + CRUD 主动失效（多 worker 语义以短 TTL 收敛，写明限制）；去掉权限映射等 ZVP 平台耦合 |
| 配额 | 调用前预留、调用后结算；管理员手调额度不被默认值覆盖，period 使用配置时区自然月/日 | 双 kind `af` / `af_daily`，公式 `AF = max(1, ceil(total_tokens/1000 × rate))`；月日预算检查 `used+reserved+amount<=limit`。额度唯一口径见 `ACCOUNT_FUEL.md`；owner 不限额但保留真实用量 |

新增纪律（ZVP 没有的或本版明确收紧的）：

- 上游支持环境变量遗留通道和数据库渠道密文库；数据库密钥使用 `AI_MASTER_KEY` 加解密，密钥轮换审计不记录原文或密文；
- 上游异常 message 不进日志与审计（可能含用户正文），只记错误码与异常类名；
- 失败响应为中性结构（错误码 + request_id），不回退假数据；
- 路由层双入口鉴权：浏览器走 SSO 会话，程序化客户端走 `Authorization: Bearer shj_...`，两条路径产出同一个 Principal，后续配额/审计逻辑不分叉。

## 2. 数据表（models/ai.py）

```text
ai_api_keys     id, user_id fk, name, token_hash unique, key_hint, enabled,
                expires_at, last_used_at, created_at
                unique(user_id, name)
ai_quota        id, user_id fk, period char(8), kind(af|af_daily), used, limit_count
                unique(user_id, period, kind)
ai_usage_logs   id, user_id fk, api_key_id nullable, request_id, model, endpoint,
                status, error_code, latency_ms, first_token_ms nullable,
                prompt_tokens/completion_tokens/total_tokens/
                cache_read_tokens/cache_write_tokens 全部 nullable（NULL=未上报或估算）,
                units, created_at
```

## 3. 端点

| 端点 | 鉴权 | 说明 |
|---|---|---|
| `POST /api/v1/ai/chat/completions` | 会话或 API key | `stream` 决定 SSE / JSON；带 `tools` 返回 400 `AI_TOOLS_UNSUPPORTED` |
| `GET /api/v1/ai/models` | 会话或 key | 模型白名单 + `modelGate`（模型→所需档位） |
| `GET /api/v1/ai/pricing` | 会话或 key | 只读价目：每模型 rate、OCR 固定 AF、计价公式 |
| `GET/POST /api/v1/ai/keys`、`PATCH/DELETE /api/v1/ai/keys/{id}` | 会话 | 密钥 CRUD；创建响应唯一一次带回明文 |
| `GET /api/v1/ai/quota` | 会话或 key | 当月 `{"fuel": {period, used, limit, plan, source, daily}}` |
| `GET /api/v1/ai/quota/{user_id}`、`PUT .../limit`、`POST .../reset` | owner | 历史 deprecated 兼容接口；本轮提交不夹带本地清理，管理端应使用 `/admin/users/{id}/quota/*` |
| `GET /api/v1/ai/usage/summary` | 会话或 key | 当月用量汇总（调用次数、AF、token 合计） |

配额错误：`429 AI_QUOTA_EXCEEDED`（带 used/limit）；模型档位门 `403 plan_required`；密钥统一 `401 AI_API_KEY_INVALID`；上游错误映射 `AI_UPSTREAM_*` / `AI_BUSY` / `AI_NO_PROVIDER`。

## 4. 流式时序

```text
鉴权 → 限流 → 校验消息与输出硬上限 → 固定执行渠道/模型和费率 → 原子预留月/日预算 → 拿并发槽 → 探首帧
  ├─ 首帧前失败：保留同一槽位/预留/渠道 → 回退一次非流式 → 仍失败给干净错误码
  ├─ 200 非 SSE：整包 JSON 读出一帧 SSE + [DONE]
  └─ 正常 SSE：发 200 text/event-stream（Cache-Control: no-cache, X-Accel-Buffering: no）
       → 逐帧透传 + tracker.feed
       → 中途失败：error 帧 + [DONE] 收尾（不换上游）
        → finally：关上游 → tracker.close → 计 units（usage 实测、分项推导或显式估算）
                   → 同事务释放预留、实扣额度、写 ai_usage_logs → 幂等归还槽位
```

非流式时序同主干，只是成功后在返回前完成计费与日志。

## 当前实现补充 · 2026-11-30

- `ai_quota.reserved` 与 `used` 分离，准入检查 `used + reserved + amount <= limit`。每次实际外呼都有持久化 reservation；费率、模型与渠道在调用开始冻结，结算不能按当前绑定重算。`units/billed_units` 为应计，`charged_units` 为实扣，差额保留可追溯；不把上游超报或余额不足伪装为已全额扣费。
- 上游缺 `total_tokens` 而输入/输出分项完整时相加推导；部分缺失使用明确的估算策略与 `token_source`。文本预留按 UTF-8 字节及消息/工具开销保守估算，图片使用可配置的估计预算，不按 base64 字符膨胀计费；图像实际 token 仍取决于上游，差额必须记录，不能宣称预留严格覆盖所有图像成本。
- 进程崩溃后仍 active 的预留属于结果不确定的调用，不能仅凭时间到期退款。需结合用量日志和上游证据人工核对；正常异常、取消与流式结束均走同一结算。后台结算故障有计数，不吞成成功。
- `/healthz` 只判断进程存活；`/readyz` 对 DB、已配置 Redis 及本进程 worker/回收心跳做有限超时检查，不探测付费上游。
- 使用记录引用的 API Key 删除后用量保留、key 引用置空；已形成评价目标的渠道删除语义为停用，历史目标及用量不可级联删除。

### 渠道模型评价

`GET /api/v1/ai/models` 保留现有结构，`modelInfo` 增加 `modelId`、`ratingTargetId`、`providerName`、`available`、`unavailableReason`、`rating{likes,dislikes,sample,myRating,canRate,reason}`。响应为账户私有、`no-store`，不可跨用户缓存。默认模型跳过不可路由渠道，不用真实请求探测。

| 操作 | 路径 | 报文 |
|---|---|---|
| 设置或改票 | `PUT /api/v1/ai/rating-targets/{target_id}/rating` | `{"value":"like"}` 或 `{"value":"dislike"}`；返回 `{targetId,myRating,likes,dislikes,sample}` |
| 撤回 | `DELETE /api/v1/ai/rating-targets/{target_id}/rating` | 204，可重复撤回，停用或套餐降级后仍可撤回自己的历史票 |

评价目标为不可变 `(provider_id, upstream_name)`，别名共享目标、改绑产生另一个目标。一个账户对同一目标最多一票，同值重复不增样本；改展示名或正常换 key 不拆票。只有属于本人、执行时记录同一目标、成功且有实际模型输出的 usage 解锁评价；同名旧日志、失败和纯元数据流不能充当资格。legacy/env 未登记渠道没有 target，旧日志不按当前绑定补填。

错误：未知目标 404 `rating_target_not_found`，无成功使用 403 `rating_successful_usage_required`，目标停用/不可路由 409 `rating_target_unavailable`，限流 429 `rating_rate_limited`，存储故障 503 `rating_storage_unavailable`。评价不扣 AF，不受当前套餐降级影响；流式后台结算完成前 `canRate` 可能短暂为 false。本期只收集当前态票，不实现榜单或历史回放。

## 5. 配置（env 前缀 `AI_`）

`UPSTREAM_BASE_URL`、`UPSTREAM_API_KEY`、`DEFAULT_MODEL`、`MODELS`（白名单逗号分隔）、`MODEL_RATES`（JSON 倍率表）、`REQUEST_TIMEOUT_S`、`MAX_CONCURRENCY`、`MONTHLY_CREDITS_STUDENT/OWNER`、`QUOTA_TZ`（默认 Asia/Shanghai）、`RATE_LIMIT_PER_MINUTE`、`OCR_MODE`（auto/vision/tencent，默认 auto）、`OCR_VISION_MODEL`（缺省用 DEFAULT_MODEL，须在白名单内）、`OCR_MAX_IMAGE_BYTES`（默认 8MB）、`OCR_CREDITS`（腾讯通道固定扣减，默认 2）、`OCR_RATE_LIMIT_PER_MINUTE`（默认 20）。

OCR 另需非 `AI_` 前缀凭证：`TENCENT_OCR_SECRET_ID`、`TENCENT_OCR_SECRET_KEY`、`TENCENT_OCR_REGION`（env，不落库不进日志，与上游密钥同一纪律）。

## 6. 验证

- 纯函数单测：usage 帧解析（跨 TCP 切片、多帧合包、无尾帧收尾）、credits 公式、NULL 语义；
- 密钥单测：创建/校验/吊销/过期/统一 401；
- 配额单测：角色默认、原子扣减到顶拒绝、并发扣减不超发、set_limit/reset；
- 网关单测（假上游）：非流式计费、SSE 帧序与 [DONE]、首帧前回退、中途 error 帧、超额 429；
- OCR 单测：双通道解析（vision 优先/腾讯回退/全无中性 503）、vision 按 tokens 计费、腾讯固定 credits、上游失败零产出不扣费、配额预检拒时不打上游；
- 集成接线（main 注册路由、alembic 迁移）在骨架车道完成后统一做并跑全量 pytest + uvicorn 冒烟。

## 7. OCR（图片资产域，实现已完成）

数据流：`POST /assets`（multipart，本地磁盘 + DB 元数据）→ `POST /assets/{id}/ocr` **同步**识别 → 结果回写 `assets.ocr_*` 并计费。与 ZVP 的差异：

| 主题 | ZVP | 本版 |
|---|---|---|
| 引擎 | 多云引擎注册表（腾讯/阿里/百度，凭证加密落库）+ priority 轮换 + 站点/用户双额度 | 双通道按配置解析：vision 走现有上游（零新凭证面），腾讯 GeneralBasicOCR 走 env 凭证（TC3 签名自实现，零新依赖）；无引擎注册表、无站点额度 |
| 形态 | 附件状态机 + 后台任务 + 轮询 | 单上游调用内同步返回；失败零产出不扣费、配额预检拒时不打上游 |
| 计费 | 独立 `AI_OCR_AF_COST` + 站点额度链 | 与 chat 共用同一 credits 池与 `ai_usage_logs`（`endpoint="ocr"`），vision 按 usage tokens 折算、腾讯按 `AI_OCR_CREDITS` 固定值；审计行统一记 usage/latency |

已知口径（有意为之）：vision 上游未回 usage 时，估算只数完成侧正文字符、不数 base64 图像字节（帧壳与编码膨胀会放大一到两个数量级），此时 credits 偏保守（低估图像 token）；估算行 token 列维持 NULL 语义不变。存储侧文件名由服务端 uuid 生成并用严格正则校验读取，天然路径 jail；上传原子写（tmp + replace）。
