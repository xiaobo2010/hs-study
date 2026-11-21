# AI 网关设计 · 流式/非流式、密钥管理、配额管理

> 前置：`docs/BACKEND.md`。本文对应 BACKEND.md 第 8 节第 3 步的模型网关部分。
> 范围：流式与非流式对话、用户 API 密钥、配额与用量。**本期不做工具调用**（请求带 `tools` 字段直接 400）。
> 实现位置：`backend/app/ai/`（服务层）+ `backend/app/routers/ai.py`（路由层）+ `backend/app/models/ai.py`（表）。

## 1. 从 ZVP 吸收什么、优化什么

ZVP（zvp5-backend-python）的 AI 网关约 1.4 万行，覆盖多 provider 熔断、封禁、审核、OCR 等。本应用只需要其中三条主干，吸收久经考验的语义，砍掉超出当前规模的链路：

| 主题 | 吸收的 ZVP 语义 | 本版优化/简化 |
|---|---|---|
| 流式 | 首帧探测：首字节前可回退非流式或给干净错误码；首字节后只在流内写 error 帧 + `[DONE]`，不换上游不混流 | 单上游，无候选列表/熔断器；保留「上游 200 但非 SSE → 整包成一帧 SSE」的兜底 |
| 流式资源 | 并发槽在任何可取消 await 之前归还、归还幂等；上游连接在 finally 关闭；扣费/审计逐步独立兜底 | 并发槽用单个 `asyncio.Semaphore`；无 ban/审核/prompt 留存链路 |
| 用量 | `StreamUsageTracker` 增量按帧解析，usage 与正文字符数共用一次 `json.loads`；token 列全 NULL ⟺ units 为估算值；估算只数 `delta.content` 不数帧壳字节；缓存 token 归一化（OpenAI/Anthropic/DeepSeek 三种字段名） | 缓冲改 `bytearray` 消除反复 bytes 拼接；AF 改名 credits；删除历史别名函数与跨版本兼容包袱 |
| 密钥 | `shj_` 前缀（对应 ZVP `zvk_`）；32 字节 CSPRNG；库只存 sha256 hex，明文只在创建响应出现一次；hint 前 8 后 4；统一 401 不区分失效原因防探测；`last_used_at` 采样写 | 校验缓存只用进程内 TTL + CRUD 主动失效（多 worker 语义以短 TTL 收敛，写明限制）；去掉权限映射等 ZVP 平台耦合 |
| 配额 | peek 只读预检（别把钱花在注定被拒的请求上）+ 原子 consume；档位默认值只在建行时写入，管理员手调不被覆盖；period 用配置时区的自然月 | 双 kind `af`（月，YYYYMM）+ `af_daily`（日，YYYYMMDD），公式唯一：`AF = max(1, ceil(total_tokens/1000 × rate))`；月度与日度两条条件 `UPDATE ... WHERE used+amount<=limit RETURNING` 同事务，任一越界整体回滚；建行竞态靠唯一约束 + 重试；默认额度按档位（free 500/月 50/日、premium 3000/月 200/日、owner 20000/月 不限日），见 `ACCOUNT_FUEL.md` |

新增纪律（ZVP 没有的或本版明确收紧的）：

- 上游密钥只走环境变量，本期不建密文库/主密钥体系，减少泄漏面与密钥轮换负担；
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
| `GET /api/v1/ai/quota/{user_id}`、`PUT .../limit`、`POST .../reset` | owner | 管理他人额度（deprecated：收口迁移至 `/admin/users/{id}/quota/*`，兼容期保留） |
| `GET /api/v1/ai/usage/summary` | 会话或 key | 当月用量汇总（调用次数、AF、token 合计） |

配额错误：`429 AI_QUOTA_EXCEEDED`（带 used/limit）；模型档位门 `403 plan_required`；密钥统一 `401 AI_API_KEY_INVALID`；上游错误映射 `AI_UPSTREAM_*` / `AI_BUSY` / `AI_NO_PROVIDER`。

## 4. 流式时序

```text
鉴权 → 限流（档位倍率 AI_RATE_MULTIPLIER_*：free 1x / premium 3x / owner 不限）→ quota.peek（预检）→ 拿并发槽 → 探首帧
  ├─ 首帧前失败：还槽 → 回退一次非流式（去掉 stream 字段）→ 仍失败给干净错误码
  ├─ 200 非 SSE：整包 JSON 读出一帧 SSE + [DONE]
  └─ 正常 SSE：发 200 text/event-stream（Cache-Control: no-cache, X-Accel-Buffering: no）
       → 逐帧透传 + tracker.feed
       → 中途失败：error 帧 + [DONE] 收尾（不换上游）
       → finally：先还槽 → 关上游 → tracker.close → 计 units（usage 实测或字符估算）
                  → consume 配额 + 写 ai_usage_logs（每步独立 try，互不带崩）
```

非流式时序同主干，只是成功后在返回前完成计费与日志。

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
