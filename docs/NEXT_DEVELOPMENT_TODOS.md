# 拾级下一步开发待办（缺口审计版）

> 日期：2026-11-20  
> 状态：A–E 已实施；本轮 M5 工具、默写尾巴、重试与语音已落盘，未部署。本轮验收边界见 §10；下文原审计结论为历史快照。
> 关联方案：`docs/VECTOR_MEMORY_PLAN.md`  
> 已拍板决策（2026-11-20）：1) 记忆限额冻结 Free 200 / Premium 5,000 / Owner 不限，代码配置化；2) 英语写作 Job kind 迁移到文档名 `english.writing_review`，`english.practice_generate`（无 handler）从契约集合移除；3) 批次 A 三车道（契约修复 / mock 防线 / CI 依赖）已并行启动实现。

## 1. 结论

项目已经不是“只有前端壳”：后端已有认证、档案、今日任务、语文/数学/英语路由、Job Worker、OCR、配额和管理端能力，后端测试也较丰富。

原审计时最大缺口是**前端学习域没有接这些真实能力**，现已按 A–E 接通。以下顺序保留为历史实施依据，最新状态以实施记录和 §10 为准：

1. 修真实模式、契约和生产数据底座。
2. 打通一条可跨设备持久化的最小学习闭环。
3. 分域接语文、数学、英语真实流程。
4. 后端化 Coach，再接向量记忆库。
5. 最后补体验、导出和高级调度。

## 2. 审计证据边界

- 后端静态侦察：25 个测试文件，收集到 181 项测试；本次没有运行全量 pytest。
- 前端复核命令：`./node_modules/.bin/vue-tsc --noEmit`，退出码 0。
- 未运行前端 build、全量测试、线上模型 smoke，未访问生产数据库或修改 Caddy/Authentik。
- 仓库未发现 CI、Docker/部署脚本和前端测试配置；部署目前主要由文档描述。
- 后端测试默认 SQLite，不能代替 PostgreSQL/pgvector、Redis 和真实上游的集成证据：`backend/tests/conftest.py:7-12`。

## 3. 缺口全景

此表为 2026-11-20 审计快照，不代表当前未完成清单。

| 领域 | 当前缺口 | 影响 | 证据 |
|---|---|---|---|
| 真实/mock 边界 | 学生端学习 API 全部直接返回 mock；示例配置默认 mock | 页面看似完成，实际无真实学习闭环 | `src/api/today.ts:5-12`、`src/api/chinese.ts:20-47`、`.env.example:1` |
| 今日与档案 | 后端已有 `/today`、`/profile`，前端仍用 mock/localStorage | 刷新、换设备、任务聚合和 streak 不可信 | `backend/app/routers/today.py:92-124`、`src/stores/study.ts:16-32` |
| 今日路由 | 数学任务返回 `/math/mistake`，实际前端是 `/math/mistakes` | 真实接通后会出现错误跳转 | `backend/app/routers/today.py:20-25`、`src/router/index.ts:74-78` |
| 语文作文 | 后端已有材料、版本、反馈及 Worker，前端题目/大纲/批改/版本仍全 mock | 提交不产生真实版本，评分和对比是假动作 | `backend/app/models/writing.py:9-71`、`src/api/chinese.ts:20-43` |
| 作文素材 | 后端有 WritingMaterial 和 CRUD，学生端没有素材库页面/类型 | 无法形成“素材积累 → 检索 → 写作引用” | `backend/app/models/writing.py:9-28`、`src/router/index.ts:41-103` |
| 数学 | 前端拍照、变式、销账仍 mock；无独立数学笔记 | OCR/诊断/训练后端能力没有形成用户闭环 | `src/api/math.ts:5-22`、`src/views/math/DiagnoseView.vue:25-31` |
| 英语单词 | 后端有 queue/attempt，但算法只是 2 的幂次间隔，不是真正 FSRS；前端全 mock | 复习调度与文档宣传不一致 | `backend/app/routers/english.py:171-209`、`src/api/english.ts:5-8` |
| 英语练习/写作 | 后端已有练习和写作路由/Worker，前端自判分或固定点评 | 无真实错因、版本与推荐下一步 | `backend/app/routers/english.py:221-260`、`src/api/english.ts:10-17` |
| AI Coach | SSE 已可用，但会话在 localStorage，system prompt 在客户端，无后端 RAG | 无跨设备历史、统一提示词版本和个人记忆 | `src/stores/coach.ts:16-32`、`src/api/coach.ts:48-90` |
| 管理端契约 | 审核前端打 `/admin/content/{id}/verification`，后端实际分 variants/materials 两路径；状态 rejected/failed 也不一致 | 真实模式审核会 404 或 422 | `src/api/admin.ts:168-181`、`backend/app/routers/admin.py:640-672` |
| 管理端字段 | 前端用量使用 totalCalls/totalAf/af，文档契约为 calls/units | 真实模式可能出现空值或错误统计 | `src/types/admin.ts:62-81`、`docs/API_DESIGN.md:263` |
| Job 契约 | 文档列 `english.practice_generate` / `english.writing_review`，实际注册 `writing.review` | 按文档入队会 `unknown_job_kind` | `docs/API_DESIGN.md:202`、`backend/app/workers/english.py:153-161` |
| Job 可靠性 | running 任务没有租约/心跳/超时恢复；另有未接线旧 Worker | 进程崩溃可能遗留 running；维护者易接错实现 | `backend/app/workers/__init__.py:32-74`、`backend/app/worker/runner.py` |
| 数据库迁移 | lifespan 每次 `create_all`，同时存在 Alembic | 生产可能绕过迁移审查，Schema 来源不唯一 | `backend/app/main.py:59-63` |
| Postgres 验证 | 默认开发与测试是 SQLite，迁移均为双方言通用 DDL | JSONB、事务、索引和 pgvector 行为未被真实验证 | `backend/app/core/config.py:8`、`backend/tests/conftest.py:7-12` |
| 认证生产保护 | trusted header 默认开启，Cookie secure 默认关闭 | 若绕过 Caddy 或生产配置遗漏，存在伪造身份风险 | `backend/app/core/config.py:8-13`、`backend/app/core/deps.py:131-155` |
| 多副本状态 | 今日缓存、内存降级会话/限流及 lifespan 内 Worker 带进程状态 | 多副本下一致性与任务恢复需要额外约束 | `backend/app/routers/today.py:27-35`、`backend/app/ai/billing.py:84-97` |
| 工程保障 | 后端依赖未锁版本，前端无 test 脚本，未见 CI/部署流水线 | 回归、 reproducible build 与发布证据不足 | `backend/pyproject.toml:5-23`、`package.json:6-10` |
| 文档一致性 | BACKEND 仍写“下一步接模型网关”，Redis 队列/缓存描述也超前于实现 | 后续开发容易被旧状态误导 | `docs/BACKEND.md:201-209,271-276` |

## 4. P0：先修真实性与工程底座

> **批次 A 实施记录（2026-11-20/21）**：P0-1/P0-2/P0-4 已完成并验收——Job kind 迁移 `english.writing_review`、admin 双路径审核/字段全对齐后端、today 路由修正、统一 mock 开关 + DemoBanner + 生产构建禁 mock、依赖版本约束 + lock 快照 + `scripts/ci.sh` + GitHub Actions + 新增 `tests/test_contract_admin.py`。最终 CI：vue-tsc 0、生产构建 0、后端全量 passed。**测试稳定性已修复（2026-11-21）**：全量偶发 SQLite 锁错误的根因实证为 lifespan 关闭时 `task.cancel()` 斩断 worker 的 aiosqlite/greenlet 栈、连接未回滚持写锁；修复为 worker 优雅停止（stop Event + 5s grace，`app/main.py`、`app/workers/__init__.py`）+ connect_args timeout=30 兜底 + `test_chinese_domain.py` 补 idle_worker fixture；修复后 150/150 压测、连续两次全量 217 passed / 0 error。另：`docs/ADMIN_CONTRACT_WORKORDER.md` 已标记废弃（与"后端为真相源"拍板相反的旧方案）。

### P0-1 冻结真实 API 契约，修确定性错误

- 以实际后端路由和响应为基准核对 `API_DESIGN.md`，再决定文档或代码哪方调整；不继续让前端类型和文档各自漂移。
- 修复管理端 variants/materials 审核路径、`failed` 状态、note 可选语义及用量字段。
- 统一英语 Job kind：保留实际 `writing.review` 或一次性迁移到文档名，不能同时让多个名字漂移。
- 增加最小契约测试，覆盖真实请求路径、字段名、错误包络和 camelCase。

验收：真实模式下管理审核通过/驳回成功；英语写作 Job 能注册并完成；契约测试失败时 CI 能挡住字段回归。

### P0-2 让 mock 边界可见且生产不可误开

- 保留 mock 作为演示/开发能力，但所有学习页统一经过 `VITE_USE_MOCK` 和 API client，不再直接 `return mock`。
- 生产构建强制 `VITE_USE_MOCK=false`；尚未接通的页面显示统一“功能未接入/演示数据”状态，禁止假提交成功。
- 学生端和管理端使用相同的模式判断，不在构建产物中携带 mock owner 会话。

验收：生产模式无 mock 数据；每个页面要么命中真实 `/api/v1/*`，要么明确不可用；不存在“按钮成功但刷新即丢”的假闭环。

### P0-3 收束生产 Schema、认证和配置边界

> **实施记录（2026-11-21，批次 B）**：`schema_auto_create` 开关落地（默认 True，生产设 False 后 lifespan 只走 Alembic，冒烟通过）；启动自检警告（Redis 降级/AI key 缺失/cookie secure）已挂 lifespan；streak 改为「Attempt ∪ 单词作答」统一活动视图（`today.py`），今日英语任务计数由到期单词+doneCount（per word 去重）驱动，作答后失效 today 缓存；PostgreSQL 集成测试 `tests/test_pg_integration.py`（PG_TEST_URL 开关、NullPool、alembic 动态 head `b7e4c1a90d52`）+ `scripts/pg-it.sh` 已实跑通过（pgvector/pgvector:pg17 容器，2 passed）。已知良性竞态：`create_job` post-commit refresh 可能使 202 返回 running；已知限制：无「取消完成」端点。最终 CI 门：224 passed / 0 error、vue-tsc 0、生产构建 0。

- `create_all` 仅限明确的开发/测试模式；生产只通过 Alembic 升级。
- 增加 PostgreSQL 集成测试，至少覆盖 fresh migrate、从当前 head 升级、核心 CRUD、行级隔离和 Redis 会话/限流。
- 生产启动校验：数据库/Redis 配置、trusted header 来源、Cookie secure、上游 Key 缺失时的明确降级。
- Caddy 清客户端 `X-Authentik-*`、后端仅监听回环地址只形成变更草案；实际生产改动另行授权。

验收：无 `create_all` 也能从空库迁移并启动；直接伪造头不能穿过生产信任边界；Postgres 测试真实通过。

### P0-4 建立最小 CI 与可复现依赖

- 固定后端依赖版本，补 lint/typecheck 策略；前端保留现有 lockfile。
- CI 最小集合：后端 pytest、前端 vue-tsc、前端 build、契约测试、迁移检查。
- 先不接自动部署；CI 只提供可复查证据。

验收：干净 checkout 按文档可重复安装并执行；每条变更保留命令和退出码；失败不自动发布。

## 5. P0 后的第一条真实业务闭环

> **实施记录（2026-11-21）**：P0-5 前端部分已落地并验收——`fetchTodayBundle` 单次调用 + 幂等 `completeTodayTask`、`GET/PUT /profile`（`textbook` 字段天然对齐，`examDate/subjectScopes` 透传）、单词三步 attempt（recog/recall/spell → `POST /english/words/attempt`，dueAt 服务端驱动）、侧栏真实身份。vue-tsc 0、生产构建 0、dev mock 无回归；对运行中 8310 实例 curl 冒烟 6 端点全一致。真实模式无「取消完成」端点（转后端车道事项）。

### P0-5 打通“档案 → 今日任务 → 英语单词作答 → 复习”

选择英语单词作为第一条垂直切片，因为后端 queue/attempt 已存在、页面流程相对短；不是因为它已经完美。

- 前端接 `GET/PUT /profile`，补 `examDate`、`subjectScopes`、`textbookVersion`，缺档案时给补全引导。
- 前端接 `GET /today/tasks` 和 complete，修正 `/math/mistake` 路由；streak、日期、任务数全部来自服务端。
- 前端接 `GET /english/words/queue`、`POST /english/words/attempt`，每次识别/选择/拼写产生真实记录。
- 明确 `VocabState` 与 `ReviewTask` 的调度关系：建议 VocabState 管单词 FSRS 状态，ReviewTask 管今日聚合；同事务更新，避免双真实来源。
- 让单词学习活动进入 streak 统计；当前 streak 只读 Attempt，需补活动记录或统一活动视图。
- localStorage 只保留可重建的 UI 偏好，不再是档案、任务和进度的权威数据源。

验收：新用户补档案后得到真实任务；完成单词作答后刷新/换浏览器进度仍在；到期时间、今日任务和 streak 一致；并发/重复提交不重复计数。

## 6. P1：核心学习功能与记忆能力

### P1-1 语文作文真实闭环

> **实施记录（2026-11-21）**：前端已接通——大纲/框架评判/习作批改/习作库四步全走 202 job + pollJob + 真实 works/versions 版本对比（摆脱 boundary-v2 与写死加分）；新增学生端素材库页（CRUD/主题筛选/AI 生成 + AI 核实，AI 产物带「AI 生成 · 未核实」标识）；大纲/框架请求已带 `materialIds`。**后端缺口已闭**：`CompositionSubmitIn.materialIds`（素材摘要进批改 prompt，未核实素材带「仅作参考」标注，prompt 条件版本 v2）、works 暴露嵌套 feedback（score/dimensions/paragraphNotes/overall），前端版本对比显示真实分数与差值。已知可接受项：素材生成 worker 自动落库（UI 按「已自动保存 + 保留/删除」如实呈现）；`GET /materials` 无 nextCursor 元数据（前端按返回数==limit 推断）。

- 接题目、大纲、框架评判、习作提交、Job 轮询、版本库和真实版本对比。
- 增加学生素材库列表/筛选/新建/编辑/出处校验；写作时可选择 `materialIds`。
- 所有 AI 产物展示 origin/source/verification，未核实素材不能伪装成事实。

验收：提交返回真实 workId/versionId；刷新可恢复；版本分数和改动来自后端；素材能在大纲/写作中引用并追溯来源。

### P1-2 数学拍题到掌握闭环

> **实施记录（2026-11-21）**：前端链路已接通（上传/OCR→诊断→三层讲解、变式列表+生成、错题筛选+mastered 销账）；共享 `src/lib/job.ts` 的 jobError 已修为兼容 worker 的 `{error:{code,message}}` 对象格式。**后端缺口已闭**：1) 新增 `POST /math/variants/{item_id}/attempt`（ContentItem.created_by 行级隔离、自动判分、错误建 `ReviewTask(origin="variant_retrain")`）；2) mistakes 列表按 Mastery.evidence 内存 join 标记/过滤 mastered（方案 A，零迁移，`?status=mastered` 可筛回）；3) `VariantOut.kind` 四类按 PLAN §4.2（isomorphic/conditional/reverse/composite），旧数据默认 isomorphic。共享 `src/lib/job.ts` 的 jobError 已修。待办：前端变式作答接线 ✅ 已完成（2026-11-21：`attemptVariant` + 作答流 UI，`hintUsed` 取自看提示状态，vue-tsc 0）。

- 接资产上传、OCR、可编辑确认识别文本、诊断 Job、变式生成与作答。
- 变式提交产生 Attempt/Mastery/ReviewTask；错题“标记掌握”持久化。
- 增加数学笔记模型/API，关联 knowledge point；保留公式、定理条件和易错点。
- 补齐“综合变式”和 verificationStatus 过滤。

验收：本地图片到诊断全链路可走通；识别失败不假造题目；变式可作答、错题可销账；数学笔记可被精确读取并准备接入向量索引。

### P1-3 英语练习、写作与调度纠偏

> **实施记录（2026-11-21）**：前端已接通——练习服务端判分（完形后端无逐空 id，本地判分并如实标注）、写作框架评判/习作提交走 202 job + pollJob + 习作库；FSRS 命名纠偏完成（`routers/english.py` 注释、`docs/API_DESIGN.md:42,170`、`docs/BACKEND.md:110`；`fsrs_state` 列名如实保留）。**两个硬 bug 已修并冒烟实证（invalid_params → AI_NO_PROVIDER）**：1) `writing/submit` 补 `stage="submit"`；2) framework-review 参数断层在 worker 侧修（`_framework_fields` 从 params.framework 读要素、顶层兼容、`type` 回退 `taskType`——顺带修掉 application 信被静默当 continuation 批改的同源断层）。`PracticeSubmitOut` 补 `details[].errorType`（无分类数据为 null）+ `recommendedNext` 启发式；API_DESIGN 同步实际形状并删除不存在的 `relearning` 态。已知：本机 8310 实例为旧版部署，联调需重启同步（待用户指示）。

- 接练习组卷/服务端提交，返回 errorType 和 recommendedNext。
- 接英语框架评判、习作提交、Job 轮询和版本库。
- 将当前指数间隔算法正式命名成简单复习策略，或接入经审计的 FSRS 实现；不得继续把指数间隔称为 FSRS。

验收：练习结果来自服务端；写作产生真实反馈和版本；复习算法名称、行为和测试一致。

### P1-4 Coach 后端化

> **实施记录（2026-11-21）**：已落地——`CoachSession/CoachMessage` 模型 + 迁移 `c7d2e8a4f9b1`（单一 head）、`/coach` 会话 CRUD + SSE chat（**server-side system prompt** `coach-v1`，客户端伪造 system 一律忽略、落库 meta 可审计；12×2000 历史服务端强制；`contextRef` 三类注入 composition_work/word/problem，他人 404、注入块标注防提示注入；quota/限流/计费完全复用 `handle_chat` 网关零侵入）；前端 store 服务端权威 + localStorage 一次性导入横幅（不自动删旧数据）；mock 零回归。全量 336 passed / 0 failed，vue-tsc 0、生产构建 0。已知取舍：客户端断连落库路径仅代码审查覆盖（测试无法模拟断连）；contextRef 前端入口已全链路接通但各页面尚未传 ID（后续按页面逐个接）。追加两个规格外小端点：清空会话消息、删单条失败回复（支撑既有 UI）。

- 新增后端会话/消息持久化与跨设备恢复，迁移时保留用户本地历史的选择权。
- system prompt 和 promptVersion 移到服务端；当前题目、作文正文、单词上下文由后端按 ID 读取并鉴权。
- 保留现有 SSE、中止、重试和错误 requestId 体验。

验收：换设备可恢复会话；前端不能篡改系统提示词；从学科页打开 Coach 能带正确场景；他人上下文 ID 不可读取。

### P1-5 向量记忆库 M0–M4

> **实施记录（2026-11-21）**：M0 决议——Free 200 / Premium 5,000 / Owner 不限已拍板冻结；SiliconFlow 冒烟已授权（key 在用户密钥库，M2/M3 落地后执行）；生产 pgvector 检查用户指示「部署再说」，开发侧以 pg-it 容器实证。**M1 已落地**：独立记忆配置（`ai/memory_config.py`，Pro/ 模型拒绝、key SecretStr）、`models/memory.py`（双方言 embedding 列：PG `VECTOR(1024)` 直写 DDL、SQLite JSON 降级，零新依赖）、迁移 `d8c2a4f6e1b3`（PG 方言 `CREATE EXTENSION IF NOT EXISTS vector`）、`ai/memory_providers.py`（严格响应校验 + MEM_ 错误分类 + 退避重试）、`services/memory_chunking.py`、`core/memory_quota.py`；44 项新测试 + pg-it 容器实证 `vector(1024)`；旧测试 `test_asset_blobs` 的 head 耦合已由 Orchestrator 修正（降级目标应为 `f2c8d5b70a14`，M1 车道原建议有误）。**M2 已落地（全量 304 passed / 0 failed）**：jobs 事务化拆分（`_enqueue_job` 不 commit，既有调用方零回归）、`/memories` CRUD + 同事务配额（超限 409 `MEMORY_LIMIT_EXCEEDED`）+ retry + `/memories/quota`、`memory.index` worker（stale 幂等/revision 隔离/失败不破坏旧 active/向量二次校验）；偏差归档：PG advisory lock 并发防超额留 TODO、DELETE 显式删 chunks、subject 拍板 chinese/math/english、PATCH 后回 pending 旧 active 继续服务。**M3 已落地（全量 315 passed / 0 failed）**：`services/memory_retrieval.py`（Dense Top 40 内存 cosine → 每 memory ≤2 chunks 去重 → ≤20 候选 rerank → Top N）、`POST /memories/search`（白名单 filter、topK 1–10、脱敏日志）、内部入口 `search_memory_context`（db 调用方传入）；降级矩阵全实测（rerank 失败→Dense 顺序 degraded=true；embed 失败→503/504 无伪造；空语料零调用；仅 active_revision 可检索）。**M0 冒烟已执行（2026-11-21，已授权，key 从密钥库注入不外显）**：真实 SiliconFlow 全链路 PASS——embed 3 条/1024 维/0.36s，rerank 语义正确（数学句 0.9994 排第一）/0.13s。**M4 已落地（2026-11-22 CI 门 378 passed）**：MathNote 模型/API（迁移 `b9e5f2a7c4d8`）写穿记忆库（硬配额）、作文素材 source 同步（`services/memory_sync.py` 共享层，routers 与 `material_generate` worker 路径统一，`material_verify` 刷 meta.verification）、**素材配额「计入不阻断」**（用户拍板：素材照常保存、计入 used、超限后不再新建同步条目）、Coach 记忆注入（`useMemory` 默认 true 可关、注入块防提示注入、coach_meta.memoryUsed/memoryCount 契约、检索失败静默降级）。剩余：M5 评测与增强（评测集、指标、重建工具、PG 方言余弦下推）。

严格按 `docs/VECTOR_MEMORY_PLAN.md` 推进：

1. M0：确认 Free/Premium 数值、pgvector 权限和隐私文案，经授权后做无敏感数据 smoke。
2. M1：Postgres/pgvector 模型、迁移、SiliconFlow Embedding/Rerank Provider 和严格响应校验。
3. M2：个人记忆 CRUD、事务配额、revision、异步索引、重试和删除。
4. M3：Dense + Rerank 检索、引用和 degraded 降级；先供内部服务使用。
5. M4：作文素材和数学笔记接入；Coach 接入必须在 P1-4 后完成。

验收：Free 200 / Premium 5000 建议值可配置且并发不越额；跨用户零泄漏；更新失败保留旧索引；Rerank 故障明确降级；检索评测优于 Dense-only。

### P1-6 学生端套餐、兑换与空间入口

> **实施记录（2026-11-21）**：已落地——`/account/redeem`（兑换 + 幂等键 + 错误码人话 + 兑换后刷新 session/quota）、`/account/plans`（三档矩阵全部字段来自后端 plans 端点，记忆条目只做「即将上线」脚注不硬编码；当前档位高亮；空间用量卡）；mock 演示码覆盖成功/已用/过期/停用/无效。vue-tsc 0；8310 冒烟五个端点形状全一致。侧栏档位徽章未做（PlanBadge 在 admin 域，跨域引用冲突，档位徽章在两页内展示）——列为小尾巴待统一组件时处理。

- 接 `POST /sponsor/redeem`、`GET /account/plans`、`GET /me/storage`。
- 展示 Free/Premium 的 AF、记忆条目、存储空间差异和到期时间。
- Premium 降级按向量方案采用“数据保留、超限只读新增”的一致语义。

验收：学生可完成兑换并看到最新档位；套餐数值来自唯一后端策略；空间与记忆用量可查看。

### P1-7 Job 可靠性与部署运行手册

> **实施记录（2026-11-21）**：已落地——jobs 表加 `attempts`/`lease_expires_at`（迁移 `c5e9a2f8d1b7`，batch_alter 双方言安全）；`claim_next` 写租约（`JOB_LEASE_SECONDS=300` 可配）且 pending 复用 lease 为 not_before；`sweep_expired`（启动+空闲期 5s 节流）恢复崩溃残留 running（attempts 计入防毒任务，耗尽判 `WORKER_LEASE_EXPIRED` failed）；可重试集合 `{AI_UPSTREAM_TIMEOUT, AI_UPSTREAM_RATE_LIMITED, MEM_UPSTREAM_TIMEOUT/UNAVAILABLE/RATE_LIMITED}` + 指数退避抖动，`JOB_MAX_ATTEMPTS=3` 可配；**`AI_UPSTREAM_UNAVAILABLE` 刻意排除**（既有三处测试断言一次 failed，纳入必改其断言，放开需同步改测试——已注释留口）；死代码 `app/worker/runner.py` 整目录退役（零引用实证）；BACKEND.md §4 更新含多副本幂等约束与长任务调租约建议。全量 370 passed / 0 failed 零回归。

- 为 running Job 增加 lease/heartbeat/超时恢复和可配置重试，清理或明确退役旧 `app/worker/runner.py`。
- 明确单进程 worker 与多副本 API 的部署约束；规模化时再拆独立 worker，不提前引入第二套队列。
- 补备份恢复、迁移回滚、日志脱敏、指标和告警文档；生产操作继续单独授权。

验收：kill worker 后租约超时任务可恢复；重复执行幂等；备份恢复有实测记录；文档与代码一致。

## 7. P2：体验与完整性

> **实施记录（2026-11-21）**：已落地——Coach Markdown 安全渲染（`packages/xiaobo-ui/src/lib/markdown.ts` 零依赖 escape-first 白名单渲染器，XSS 核心用例实测；ChatMessage assistant 分支 v-html）；作文 PDF 导出接线（`GET /chinese/works/{id}/export?format=pdf`，blob 下载，`pdf_font_unavailable` 专属文案）；管理端 AF 池余量改为明确「暂不提供」；侧栏档位徽章（owner 用 session 角色，学生用 sponsor/status 的 effectivePlan，失败不展示）；写死日期/身份/boundary-v2/+8分/日历月份已在批次 B/C 清理。**Coach 记忆开关 UI（用户拍板默认开启+可关）**：面板开关+隐私小字+「已引用 N 条记忆」徽标，偏好 localStorage UI 层。**后端缺口（如实记录）**：默写 queue 无 difficulty 参数（`chinese.py:557-590`）且 DictationItemOut 无难度字段 → 难度控件已移除；补齐需后端加参数。**未做**：日历翻月（mock-only 低价值）、评分曲线/考前清单。**默写两题型已补（2026-11-21 收尾车道）**：三题型 chip（情境/词义/翻译）、`POST /dictation/attempt` 服务端判分（失败退本地并提示）、diff 补「多字」类型；已知限制如实归档——错句复习跨轮持久化缺「按到期拉取」端点（attempt 已建 ReviewTask，展示 nextReviewAt）、真实模式无 phenomenon 类目端点、难度参数后端缺口（控件已移除）。

1. 默写补 word_meaning、translation，多字 diff 和真正生效的难度筛选。
2. 清理写死日期、用户身份、月份、任务数、版本 ID 和分数；日历支持翻月。
3. Coach Markdown 做安全渲染，覆盖标题、列表、代码和加粗，并防 XSS。
4. 作文导出、评分曲线、考前问题清单、优秀段落收藏。
5. 管理端 AF 池余量接真实数据，无数据时明确“暂不提供”。
6. 统一英语 `application` 等命名和剩余前后端字段。

## 8. 推荐执行批次

> **批次进度（2026-11-21）**：A ✅（契约修复 + mock 防线 + CI 底座，门 PASS）；B ✅（Schema/认证底座 + streak/今日补线 + PG 集成 harness，门 PASS）；C ✅（语文/数学/英语三域真实闭环 + 五项后端缺口/硬 bug 补齐，门 PASS）；D ✅（Coach 后端化 + 向量记忆 M0–M3 + 学生账户入口，门 PASS 336 项 + SiliconFlow 真实冒烟 PASS）；E ✅（M4 语料连接 + 素材配额「计入不阻断」收口 + AI 生成素材 worker 路径同步 + Coach 记忆注入默认开启可关 + P1-7 Job 租约/重试/死代码退役 + P2 六项与默写三题型收尾，门 PASS 378 项）；F — P2 剩余低价值项（日历翻月/评分曲线/考前清单）明确不做或后续随手补。**遗留部署侧事项**（按用户指示部署时再办）：生产 pgvector 扩展只读检查、Caddy 头清理审计、8310 dev 实例重启同步、生产部署本身。

| 批次 | 内容 | 依赖 |
|---|---|---|
| A | P0-1 契约修复 + P0-2 mock 防线 + P0-4 CI | 可立即开始，按后端/前端分车道 |
| B | P0-3 Postgres/认证底座 + P0-5 第一条真实闭环 | A 的契约冻结；生产改动仍需授权 |
| C | P1-1 语文、P1-2 数学、P1-3 英语 | B 的真实 API client、持久化和测试模式 |
| D | P1-4 Coach + P1-5 向量记忆 M0–M3 | 向量 CRUD 可与 Coach 并行，Coach RAG 依赖两者 |
| E | 向量 M4、学生套餐页、Job/运维增强 | 对应领域数据模型和 P0 底座完成 |
| F | P2 体验项 | 核心真实闭环稳定后 |

## 9. 所有任务的共同完成标准

- 不用 mock 成功、固定分数或本地状态冒充真实服务端结果。
- 刷新和换设备后数据仍在；跨用户访问被后端拒绝。
- 写操作具备幂等/重复提交语义，失败有明确状态，不静默回退硬编码内容。
- 更新 API 契约与相关文档；测试覆盖成功、失败、边界和授权。
- 保留实际命令、退出码和必要日志；模型 smoke、迁移、部署、Caddy/Authentik 修改分别授权。

## 10. 本轮收尾交付与验收边界（2026-11-21）

本节覆盖并更新前文 P1-5、P1-7、P2 的旧状态；A–E 的 378 passed / 3 skipped 为本轮改动前证据，不能代表当前代码全量通过。

| 范围 | 本轮结果 | 有效证据 |
|---|---|---|
| 默写难度与到期复习 | queue 支持 difficulty=1..3；新增 due；答对完结 pending、答错顺延明日且不堆叠；limit 显式 1..100；前端区分作答、本轮错题、到期复习，混合题型提交省略 kind | 后端定向 11 passed；前端 mock 浏览器 15 项、真实模式失败路径 3 项通过 |
| Job 重试 | `AI_UPSTREAM_UNAVAILABLE` 已纳入可重试集合，替代前文“刻意排除”的旧决议；三处 Job 测试覆盖 attempts 耗尽、最终失败、每次失败不扣 AF | `test_job_lease_retry.py`、`test_math_diagnose.py`、`test_math_training.py`、`test_composition_workers.py` 定向 41 passed，exit 0 |
| 向量 M5 | PG 余弦下推、检索限流、共享外呼并发、52 条语料/28 查询评测、默认 dry-run 重建 CLI、离线报告告警检查器已落地 | PG 集成 7 passed，exit 0，日志 `/tmp/opencode/pg_mem_it_m5.log`；工具与检索相关定向通过；真实评测 exit 0 |
| 学习语音 | Edge 范读接入单词/例句/写作材料；SenseVoiceSmall 语音输入接入写作与 Coach，转写填入可编辑草稿，由用户确认发送 | 后端 51 passed；浏览器 27 项、WAV 37 项、状态机 37 项通过；真实 Edge→WAV→STT 冒烟通过，详见 `VOICE.md` |

最终统一 CI 中前端 vue-tsc 与生产构建均 exit 0，日志 `/tmp/opencode/ci_voice_m5_final.log`。后端全量未完成：首次被终止（143），后续运行到约 49% 无失败报告后，按用户轻量验证要求主动终止（143），日志 `/tmp/opencode/pytest_voice_m5_final.log`。本轮**没有后端最终全量绿灯**；不再为补台账重复启动全量。

最后一处 `mem_eval_check.py --max-p95-ms` 有限数值校验已单独验证：`nan`、`inf`、`-1` 均返回 invalid/exit 2；验证脚本 exit 0，无数据库或上游调用。

仍待后续处理：M5 整体质量改善与长期阈值冻结（整体 nDCG@5 0.9894→0.9864，不能报改善，详见 `MEMORY_EVAL_BASELINE.md`）；生产种子难度全部默认 1，二、三级数据回填尚未做；Safari/iOS 麦克风与自动播放、真实 Edge MP3 浏览器播放尚未实机验收。离线检查器未接生产定时任务、runtime 指标导出或外部通知。

所有改动已落盘，未提交、推送或部署；8310 未重启。生产 pgvector 检查、Caddy 审计、开发实例同步和发布继续按既定授权边界后置。后续验证只做必要定向检查，复用仍有效证据，避免多车道重复全量与共享测试库竞争。
