# 拾级后端向量记忆库实施计划

> 状态：M0–M4 已实施；M5 工具与首轮真实基线已落盘，整体质量改善及长期阈值仍待验证。生产检查与部署后置。
> 日期：2026-11-20  
> 范围：个人记忆、作文素材、数学笔记/知识点的统一向量索引与检索；Free / Premium / Owner 记忆数量限制。  
> 前置基线：`docs/PLAN.md`、`docs/BACKEND.md`、`docs/API_DESIGN.md`。

## 1. 目标与边界

### 1.1 目标

1. 为用户显式保存的个人记忆、作文素材、数学笔记建立用户隔离的统一索引。
2. 用 BGE-M3 做高召回向量检索，用 BGE Reranker 做精排，向 Coach、作文和数学功能返回可追溯的上下文及引用。
3. 支持新增、修改、删除、失败重试和模型升级后的重建索引；更新失败不破坏旧版本检索。
4. 以“记忆条目数”限制套餐，而不是以切块数限制，避免通过长文绕过配额。
5. 建立可重复的检索质量评测，不以“接口返回 200”代替“检索可靠”。

### 1.2 非目标

- 不在本模块中实现通用 LLM 聊天、数学解题或作文生成。
- 不让 BGE-M3 生成文本，也不把 Reranker 分数当作向量或精确概率。
- 第一版不默认读取全部聊天记录自动形成长期记忆；自动抽取必须在后端 Coach 持久化、用户授权和候选确认机制完成后单独立项。
- 第一版不引入独立向量数据库、知识图谱、多模态 embedding 或复杂 Agent 框架。
- 不承诺“免费模型具有生产 SLA”；免费价格和可用性以 SiliconFlow 后续公告为准。

## 2. 已核实的项目基线

- 后端为 FastAPI + SQLAlchemy 2 async + Alembic + httpx，路由统一在 `/api/v1`：`backend/app/main.py:59-82`。
- 默认开发库和测试库是 SQLite；现网文档声明已有 `pgvector/pgvector:pg17`，但仓库无法证明目标库已执行 `CREATE EXTENSION vector`：`backend/app/core/config.py:8`、`docs/BACKEND.md:7`。
- 现有 AI 客户端只实现 `/chat/completions`，没有 embeddings/rerank：`backend/app/ai/providers.py:29-69`。
- 现有 Job 使用数据库轮询和优先级认领；应复用 `app/workers/`，不得误用未接线的 `app/worker/runner.py`：`backend/app/workers/__init__.py:24-90`。
- 已有 `WritingMaterial`、`KnowledgePoint`、`Attempt` 等领域数据，但没有个人记忆和数学笔记模型：`backend/app/models/writing.py:9-28`、`backend/app/models/study.py:9-59`。
- 用户档位已有 free / premium / owner 推导及 AF 配额；记忆容量应使用独立限额，不硬编码到路由：`backend/app/ai/quota.py:15,39-54`。
- 新模型必须同时登记到模型包和 `alembic/env.py`，否则 autogenerate 可能遗漏：`backend/alembic/env.py:10-15`。
- 所有学生数据必须做用户行级隔离，跨用户访问返回 404；响应使用 camelCase，错误使用统一错误包络。

## 3. 外部模型契约

截至 2026-11-20，官方页面确认：

| 用途 | Model ID | 端点 | 已确认约束 |
|---|---|---|---|
| 文本向量 | `BAAI/bge-m3` | `POST https://api.siliconflow.cn/v1/embeddings` | 1024 维、最长 8192 Tokens；当前免费 |
| 候选精排 | `BAAI/bge-reranker-v2-m3` | `POST https://api.siliconflow.cn/v1/rerank` | 输入 query/documents，输出相关性排序；当前免费 |

设计约束：

- 只使用上述非 `Pro/` 模型；不得自动降级到收费 Pro 模型。
- BGE-M3 查询不需要额外指令前缀；数据库固定校验 1024 维。
- 请求使用 `encoding_format="float"`；校验返回数量、index 对齐、维度、有限数值，异常响应不得入库。
- Rerank 使用 `return_documents=false`，按返回的候选 index 映射本地 ID，不用文档文本做关联键。
- Rerank 原始分数只用于同一查询内排序；阈值通过评测集标定，不写死“0.5 即相关”。
- 官方具体账号级 RPM/TPM 未在本次调研中确认，批量大小、并发、超时均做成配置，不在代码中假定无限额度。
- API Key 只从服务端环境变量 `SILICONFLOW_API_KEY` 读取；不得进入前端、日志、Job params 或仓库。

官方依据：

- https://www.siliconflow.cn/models/BAAI%2Fbge-m3
- https://www.siliconflow.cn/models/BAAI%2Fbge-reranker-v2-m3
- https://docs.siliconflow.cn/docs/api/embeddings-post
- https://docs.siliconflow.cn/docs/api/rerank-post
- https://www.siliconflow.cn/pricing

## 4. 总体架构

```text
显式记忆 / 作文素材 / 数学笔记
        │
        ▼
Memory API + 用户隔离 + 套餐容量检查
        │ 同一事务：保存业务条目 + 创建索引 Job
        ▼
DB Job Worker（外部调用发生在业务提交之后）
        │ 规范化 → 领域切块 → BGE-M3 → 响应校验
        ▼
PostgreSQL / pgvector：新版本 chunks
        │ 全部成功后原子切换 active_revision
        ▼
查询规范化 → 用户/类型/学科过滤 → Dense Top-K
        │ 可选词法召回 → 融合去重 → BGE Reranker
        ▼
Top-N + 原文片段 + source 引用 + degraded 标记
        │
        ├── Coach 后端服务
        ├── 作文素材检索
        └── 数学笔记 / 错题关联知识点检索
```

关键原则：向量检索是独立读模型，不取代作文素材、数学笔记和个人记忆的业务表；源数据仍可精确读取、修改和删除。

## 5. 数据模型草案

### 5.1 `memory_items`

| 字段 | 说明 |
|---|---|
| `id` | UUID 或项目统一 ID；实施时沿用现有 ID 策略 |
| `user_id` | 所有者，所有查询强制过滤 |
| `kind` | `personal` / `writing_material` / `math_note` |
| `subject` | 可空；如 `chinese` / `math` |
| `title` | 标题 |
| `content` | 当前业务原文，保留 LaTeX 和必要结构 |
| `metadata` | 白名单元数据：主题、知识点代码、来源、验证状态等 |
| `source_type` / `source_id` | 可空，回链现有业务记录 |
| `status` | `pending` / `active` / `failed`；删除不走回收站，除非产品另有要求 |
| `content_hash` | 规范化文本哈希，用于幂等和跳过重复 embedding |
| `latest_revision` / `active_revision` | 更新期间保留旧的可检索版本 |
| `embedding_model` | 当前生效向量模型，禁止跨模型混查 |
| `last_error_code` | 脱敏、可分类的错误码，不保存上游完整响应 |
| `created_at` / `updated_at` / `last_accessed_at` | 审计与排序 |

约束：`kind`、`subject`、metadata 键均使用枚举或白名单；`source_type + source_id + user_id` 建防重复约束（适用时）。

### 5.2 `memory_chunks`

| 字段 | 说明 |
|---|---|
| `id` | 主键 |
| `memory_id` / `user_id` | 条目及冗余所有者；二者都必须校验 |
| `revision` | 与条目版本共同隔离新旧索引 |
| `chunk_index` | 条目内顺序 |
| `content` | 返回给模型和引用的实际片段 |
| `token_count` / `content_hash` | 限长、排障、幂等 |
| `embedding` | PostgreSQL 使用 `VECTOR(1024)`；SQLite 仅为兼容测试使用 JSON variant |
| `embedding_model` | 向量真实来源 |
| `created_at` | 建索引时间 |

约束与索引：

- 唯一约束：`(memory_id, revision, chunk_index)`。
- 普通组合索引：`(user_id, kind, subject, memory_id, revision)`，具体顺序用真实查询执行计划复核。
- 第一版在“单用户、active revision、指定模型”的候选集合内做精确 cosine 排序，避免小规模数据过早引入 ANN 过滤召回问题。
- 数据量达到基准阈值后再评估 HNSW；必须实测用户过滤后的 Recall，不得直接加全局 HNSW 就视为完成。
- 删除 `memory_items` 时级联删除全部 chunks；源业务记录删除时同步删除对应索引。

### 5.3 SQLite 与 PostgreSQL

- SQLite 只用于现有单元测试和不依赖向量的 CRUD 测试；不能据此声称向量检索已验证。
- pgvector 的真实迁移、cosine 查询、级联删除和租户隔离必须在 PostgreSQL 集成库验证。
- 新迁移以当前 head `f2c8d5b70a14` 为 down_revision；执行生产迁移前单独确认扩展权限、备份和实时 head。
- 不修改或删除现有业务表数据。

## 6. 切块与写入策略

### 6.1 通用规则

1. 去除无意义空白，但不改写公式、事实或来源。
2. 将标题、学科、知识点名称等短上下文附加到切块输入，原文仍单独保存。
3. 默认按 300–600 中文字符等效长度、少量重叠切块；最终按 Token 实测校准，绝不接近 8192 上限硬塞。
4. 单条记忆设置最大正文字符数和最大 chunks 数；建议初值分别为 20,000 字符、50 chunks，待压测调整。
5. 内容未变化只更新元数据，不调用 embedding；内容变化生成新 revision。
6. 新 revision 全部 chunks 成功后才切换 `active_revision`；失败时旧 revision 继续服务。

### 6.2 领域规则

- **个人记忆**：一条只表达一个稳定事实、偏好或约定；短条目不切块。默认不保存私密聊天全文、模型思维链或敏感凭证。
- **作文素材**：一个论点/人物/事件/金句及适用角度保持完整；索引文本包含主题、适用角度、来源和验证状态，检索结果展示来源，未核实素材必须标记。
- **数学笔记**：定义、定理条件、公式、例题、易错点尽量独立成块；保留 LaTeX、符号和必要条件，关联 `knowledge_points.code`，避免只剩公式而丢失适用条件。

### 6.3 幂等与并发

- 创建条目、容量占用和 Job 创建在一个数据库事务中完成。
- 现有 `routers/jobs.create_job` 会自行 commit（`backend/app/routers/jobs.py:18-36`）；实施时先拆出不提交事务的内部 enqueue 函数，由业务调用方统一 commit，不能直接把现函数当作事务内工具。
- Job 仅携带 ID、revision、contentHash 等引用，不携带全文和凭证。
- Worker 执行前重新读取条目并核对 revision/hash；过期 Job 安全结束，不覆盖新版本。
- 429、超时、5xx 按 `Retry-After` 或指数退避加抖动重试；400/401/403 不重试。
- 重试次数、退避和并发均配置化；达到上限后标记 failed，允许用户对未变化内容重新入队。

## 7. 检索管线

### 7.1 MVP

1. 校验 query 非空、长度合法，并强制从认证上下文获取 `user_id`。
2. 应用 `kind`、`subject`、知识点、主题等白名单过滤。
3. 查询向量只调用 `BAAI/bge-m3`，候选仅取相同 `embedding_model` 和 active revision。
4. Dense cosine 召回默认 Top 40；同一 memory 的多个 chunk 先保留必要证据，再做条目级多样性去重。
5. 将最多 20 个候选传给 `BAAI/bge-reranker-v2-m3`，返回默认 Top 5，允许范围 1–10。
6. 返回 `memoryId`、`chunkId`、snippet、source、metadata、denseScore、rerankScore、model、degraded。

### 7.2 降级与失败

- Rerank 失败：可返回 Dense 顺序，响应必须带 `degraded=true` 和 `degradedReason="rerank_unavailable"`。
- Query embedding 失败：返回明确的 503/504 业务错误，不返回伪造或随机结果。
- 无结果：返回空数组和检索元信息，不回退到其他用户数据或其他向量模型。
- 索引 pending/failed：条目的旧 active revision 可继续检索；首次创建失败则明确显示索引状态。
- 所有降级只影响相关性，不绕过用户隔离。

### 7.3 混合召回（评测门后启用）

Dense + Rerank 是第一条可交付链路。若评测显示公式、专有名词、人物名或精确短语漏召回，再增加 PostgreSQL 词法候选：

- 优先评估 `pg_trgm` 或经审计的中文分词/BM25 方案；不假定 SQLite 能复现。
- Dense 与词法候选使用 RRF 等可解释融合，再交给 Reranker。
- 是否启用由同一评测集上的 Recall@20、MRR@10、nDCG@5 和延迟决定，而非为了架构复杂而添加。

## 8. API 草案

统一前缀 `/api/v1`，字段使用 camelCase，列表沿用 cursor 分页。

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/memories` | 创建 personal / writing_material / math_note，返回条目及 pending 状态 |
| `GET` | `/memories` | 按 kind、subject、status 过滤和分页 |
| `GET` | `/memories/{id}` | 读取本人条目及索引状态 |
| `PATCH` | `/memories/{id}` | 修改本人条目；内容变化触发新 revision |
| `DELETE` | `/memories/{id}` | 删除本人条目及全部向量 |
| `POST` | `/memories/{id}/retry` | 对 failed 索引重新入队 |
| `POST` | `/memories/search` | 本人语料的过滤、向量召回和精排 |
| `GET` | `/memories/quota` | 返回 plan、used、limit、remaining、canCreate |

约束：

- 他人 ID 一律 404；禁止请求体传入 `userId` 改变所有者。
- 超限返回统一业务错误 `MEMORY_LIMIT_EXCEEDED`，HTTP 409 或项目既有配额错误语义，响应携带 used/limit/plan。
- Search 请求只允许白名单 filter，禁止把任意 metadata 片段拼成 SQL。
- 批量导入、自动记忆抽取、重建全量索引不在第一批公共 API 中；重建管理接口必须 owner 权限并单独授权执行。
- 内部提供 `search_memory_context(user_id, query, filters, top_k)` 给后端 Coach/作文/数学服务复用，前端不自行拼接“私密系统提示词”。

## 9. Free / Premium / Owner 配额

> 2026-11-20 已拍板：按建议初值冻结（Free 200 / Premium 5,000 / Owner 不限）；代码读取统一套餐策略，数值做成配置可调。

| 项目 | Free | Premium | Owner |
|---|---:|---:|---:|
| 非删除状态 memory items | 200 | 5,000 | 不限 |
| 单条最大 chunks | 50 | 50 | 50 |
| 单条最大正文字符 | 20,000 | 20,000 | 20,000 |

计数与降级语义：

- 按条目数而非 chunks 计数；pending / active / failed 都占用名额，防止反复创建失败任务绕过限制。
- 创建和容量检查必须在同一事务中串行化到用户维度，覆盖并发最后一条名额测试。
- 删除后释放名额；更新不新增条目，不重复占用。
- Premium 到期降为 Free 时保留全部数据和检索能力，不自动删记忆；超过 Free 限额后只禁止新增，直到用户主动删到限额以下或恢复 Premium。
- 第一版向量调用当前价格为 0，建议不扣 AI Fuel，但记录脱敏 usage；若改用收费模型，必须先更新套餐和计费方案，不得静默扣费。
- 另设每用户/全局检索速率限制和上游并发上限，具体数值由 smoke/压测确定，不在本计划中虚构供应商限流值。

2026-11-20 增补（ACCOUNT_FUEL §3.10）：`memory_items.content` 字节届时并入个人空间字节配额（`GET /me/storage` 的 usedBytes），软上限同语义；条目数配额独立不变，字节+条目双维度防绕过。基建（Alembic 迁移链、错误包络、档位合并 grants 机制）与 `asset_blobs` 同链共享，资产二进制已先行入库。

## 10. 模块落点

```text
backend/app/
├── models/memory.py             # items / chunks / 约束
├── schemas/memory.py            # camelCase 请求响应
├── routers/memory.py            # CRUD / search / quota
├── services/
│   ├── memory.py                # 业务事务、配额、revision
│   ├── memory_chunking.py       # 通用及领域切块
│   └── memory_retrieval.py      # 召回、去重、精排、降级
├── ai/memory_providers.py       # embeddings / rerank 独立客户端
└── workers/memory.py            # 异步建索引和重试
```

同时修改：`app/models/__init__.py`、`alembic/env.py`、新 Alembic 迁移、`app/main.py` 路由登记、`app/workers/__init__.py` handler 登记、配置示例和 API 文档。

注意：

- 记忆上游配置与现有 Chat 上游分离，避免修改 `AI_UPSTREAM_BASE_URL` 时把 Chat 和 Memory 意外切到同一供应商。
- 复用现有错误、用户 scope、cursor 和 Job priority 机制；不复制第二套队列。
- 新依赖仅限经审计且确有必要者，例如 `pgvector` Python 包；实施前检查维护状态、版本和安装脚本并锁版本。

## 11. 隐私、安全与提示词边界

- 个人记忆和学习笔记会发送到第三方模型做向量化/精排，UI 与隐私说明需明确；不发送 API Key、Cookie、密码、证件等敏感信息。
- 日志只记录 requestId、traceId、模型、耗时、状态、token 数、条目/chunk ID；不记录正文、完整 query、Authorization 或上游原始错误体。
- 检索结果属于不可信用户内容，注入 Coach 时必须与系统指令分隔并带来源；不能让记忆文本修改系统规则或触发工具。
- 用户可查看、更正、删除自己的记忆；后端删除必须级联清理 chunks。
- Caddy 必须清除客户端伪造的 `X-Authentik-*`，后端仅监听内网/回环地址；不能仅靠前端隐藏入口做授权。

## 12. 分阶段实施

### M0：前置确认

- 确认目标 Postgres 数据库、`vector` 扩展权限、当前 Alembic head 和备份路径。
- 确认套餐初值、第三方文本处理提示、是否接受“降级只读不删数据”。
- 经单独授权后，用无敏感内容的固定短句做 SiliconFlow smoke，确认免费模型实际可用、维度、返回顺序、延迟和错误码。

### M1：存储与 Provider 基础

- 增加配置、模型、迁移、PostgreSQL 集成测试环境。
- 实现 Embedding/Rerank 客户端、严格响应校验、错误分类和单元测试。
- 不接业务路由前，先证明 SQLite 现有测试不受 Vector 类型影响。

### M2：记忆 CRUD、配额与异步索引

- 实现 CRUD、用户隔离、事务配额、revision、Job handler、重试与删除级联。
- 接通个人记忆显式写入；完成并发配额和更新失败保留旧索引测试。

### M3：检索与内部服务

- 实现 Dense Top 40 → Rerank Top 20 → Top 5、条目去重、引用和 degraded 语义。
- 提供内部 `search_memory_context`；接后端 Coach 前必须先有后端会话/授权边界，不把 localStorage 当成长期记忆数据库。

### M4：学习语料连接

- 为作文素材建立 source 同步索引，替换当前 Python 全表主题过滤前先保持原 CRUD 行为兼容。
- 新增数学笔记业务模型/API，并关联知识点；错题检索只引用必要笔记，不把向量相似度当作解题正确性的证明。

### M5：质量评测与增强

实施记录（2026-11-21）：PG 检索已下推 `<=> CAST(:query_vector AS vector)` 与 Top 40，保留 SQLite 路径和用户/revision/model 过滤；PG 容器集成 7 passed（exit 0）。检索默认每用户 12 次/分钟，embed/rerank 共享外呼并发 4，均属应用保护值。

`scripts/mem_eval.py` 已提供 52 条语料、28 查询、6 场景的 fake/真实评测，使用唯一临时库，拒绝覆盖已有库与 symlink；`scripts/mem_reindex.py` 默认 dry-run，访问控制依赖 OS/DB 凭证，未实现应用层 owner 身份校验；`scripts/mem_eval_check.py` 按显式阈值检查真实报告，0=通过、1=告警、2=无效或未配置，不接受 fake 作为质量门。工具与检索定向测试通过；未执行真实用户库重建。

真实基线：Dense-only 与 Dense+Rerank 的 Recall@20、MRR@10 均为 1；整体 nDCG@5 0.9894→0.9864，p95 237.16→613.54ms。跨主题场景改善，长查询回退；整体质量改善未通过，长期阈值未冻结，未启用混合召回。方法、指标边界与离线检查器用法见 `MEMORY_EVAL_BASELINE.md`。告警仅为离线门禁，尚无 runtime 指标导出、生产定时任务或外部通知。

- 建立评测集和基线报告；根据漏召回类型决定是否加入词法混合召回。
- 增加指标、告警、重建索引工具和限流参数校准。
- 自动记忆候选抽取、用户确认、矛盾合并作为后续独立功能，不阻塞 MVP。

## 13. 验证与验收证据

### 13.1 自动化测试

- **切块**：中文长文、空文本、边界长度、LaTeX、定理条件、来源字段不丢失。
- **Provider**：批量顺序、index 映射、非 1024 维、NaN/Infinity、空向量、重复/缺失 index、超时、429、5xx、401/403。
- **事务**：并发创建不能越额；失败任务也占额；删除释放；Premium 降级不删数据。
- **授权**：跨用户 CRUD/search 均为 404 或空域结果；任何 filter 都不能扩大用户范围。
- **索引**：重复 Job 幂等；旧 Job 不覆盖新 revision；部分内容更新失败时旧索引仍可查；删除后 chunks 消失。
- **检索**：固定向量和 fake reranker 验证排序、去重、Top-K、无结果及 rerank 降级。
- **兼容性**：现有 SQLite 测试通过；真实 pgvector 测试在 PostgreSQL 执行，不用 mock 替代数据库证据。

### 13.2 检索质量集

建立不含真实私密数据的固定评测集，至少覆盖：

- 个人记忆：别名、改写、中英文混合、时间/偏好冲突。
- 作文素材：主题语义匹配、人物/作品精确匹配、适用角度和来源追溯。
- 数学笔记：公式、定理别名、适用条件、易错点、知识点代码。

每条 query 标注相关条目，比较 Dense-only、Dense+Rerank、必要时 Hybrid+Rerank：Recall@20、MRR@10、nDCG@5、无结果率、p50/p95 延迟。发布门槛为隔离测试零泄漏、核心自动化全绿、Dense+Rerank 相对 Dense-only 在目标场景有实测改善；具体数值门槛在首轮基线后冻结。

### 13.3 最终检查

实施完成后执行项目既有后端测试、lint/typecheck、前端相关测试和 build；保留命令、退出码和关键输出。线上模型 smoke、数据库迁移、生产部署均需要单独授权，不与代码验收混为一步。

本轮验收边界：前端类型检查与生产构建 exit 0；M5 定向测试、PG 集成及真实基线有效。最终后端全量运行未完成，按用户要求主动停止（143），不能宣称当前代码全量通过；不重复启动全量以补台账。具体日志与跨功能证据见 `NEXT_DEVELOPMENT_TODOS.md` §10。

## 14. 风险与待拍板

| 项目 | 当前建议 | 风险/需确认 |
|---|---|---|
| Free/Premium 条目数 | 200 / 5,000 | 已拍板冻结（2026-11-20），实现为配置项；Owner 不限 |
| 自动形成长期记忆 | 不进入 MVP | 依赖后端 Coach 持久化、授权与候选确认 |
| 向量存储 | 复用 Postgres pgvector | 扩展与权限尚需实测 |
| 第一版召回 | 用户内精确 Dense + Rerank | 小规模简单可靠；规模化后再测 HNSW |
| 混合检索 | 评测不达标再加 | 中文分词和公式检索方案未定 |
| AI Fuel | 免费模型不扣，仅记 usage | 若套餐规则要求所有 AI 请求扣 AF，需改此决策 |
| 降档 | 只读保留，不自动删除 | 需产品确认 |
| 第三方数据处理 | 明示并最小化发送 | 用户隐私文案与前端确认入口待补 |
