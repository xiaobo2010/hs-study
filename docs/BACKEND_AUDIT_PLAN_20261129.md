# 后端审计与模型评价规划 · 2026-11-29

## 结论与边界

当前不能签署“所有功能健壮可用”：已确认并发控制、幂等和外键删除问题，且生产 PostgreSQL、真实 AI/搜索/OCR/语音上游与 SSO 链路尚无本轮运行证据。

本轮仅审计和规划，不实现评价端点、不修改业务代码、不执行迁移或发布。审计对象为 HEAD `83d4d1d` 加现有工作区改动，不能等同于已部署版本。工作区原有多处修改，均保留。

静态盘点：28 个路由模块、192 个业务路由装饰器、124 个测试文件。数量表示审计面，不代表逐端点运行验收。

## 已确认问题

| 编号 | 优先级 | 问题与触发条件 | 证据 | 建议 |
|---|---|---|---|---|
| A01 | P1 | API Key 已有 usage 引用时，物理删除触发外键约束失败；未映射为业务错误 | `app/ai/keys.py:183`；`app/models/ai.py:56`；初始迁移 `bc686414d106:209` | 确定撤销/保留审计语义，优先软撤销；若继续物理删除，用 `ON DELETE SET NULL` 并保留日志 |
| A02 | P1 | 非流式 chat 在获取并发槽位之前返回，绕过 `max_concurrency`，可放大上游资源消耗 | `app/ai/gateway.py:376`、`:392` | 流式/非流式统一获取及释放槽位，验证异常、取消及排队释放 |
| A03 | P1 | 幂等实现为“先查后存”，相同 key 并发请求都可能 miss，重复业务操作及 AI 调用 | `app/core/idempotency.py:88`；`app/routers/ai.py:75` | 原子占位＋payload 指纹＋处理中状态＋租约/失败释放；多进程使用共享存储或数据库唯一键 |
| A04 | P1 | 配额在外呼前只 peek，调用后 consume 拒绝仅记日志；usage 仍写计划扣费 units，不能保证实际扣费与日志一致 | `app/ai/gateway.py:352`；`app/ai/billing.py:144` | 统一预算预留/结算/释放；显式区分应计和实扣；费率在调用开始冻结。此项不是声称数据库硬额度被写穿 |
| A05 | P2 | API Key 错误用 dict 作为 HTTPException.detail，统一处理器将其转为泛化 `error`，丢失可用错误码 | `app/routers/ai.py:52`、`:63`；`app/core/errors.py:92` | 统一字符串错误码或安全解析结构化 detail，保持 HTTP 状态与业务码契约 |
| A06 | P2 | 模型列表/默认选择只检查模型 enabled，没有校验渠道是否存在、启用及可路由；显示可选但调用 503 | `app/ai/registry.py:61`、`:103`；`app/ai/providers.py:142` | 共享可路由性判断；返回 available/reason，默认选择跳过不可用目标；不要每次列表主动请求上游 |
| A07 | P2 | 健康检查只返回静态 ok，即使 DB 或 worker 故障也可能成功 | `app/main.py:151` | 保留存活检查，新增有限超时 readiness：DB、必要 Redis、worker 状态；上游探测按需且不得每次产生付费调用 |
| A08 | P2 | 渠道创建、更新、删改与密钥轮换缺少统一管理员审计 | `app/routers/admin_ai.py:400`、`:435`、`:455`、`:505` | 复用现有审计，记录目标/操作者/配置变更，绝不保存密钥原文 |
| A09 | P1 | 图片上传先 `await file.read()` 再检查大小，应用层拒绝前已全量进入内存；并发同内容上传还存在先查后插的唯一键竞态 | `app/routers/assets.py:75`、`:86`、`:107` | 读取最多 limit+1 或分块；并发撞唯一约束时回滚并返回已有资源。实际可上传上限也受代理配置影响，本轮未核实生产代理上限 |
| A10 | P1 | 任务入队没有每用户 pending/running 上限，配额检查只 peek；worker 直接请求上游，欠缺统一入队预留及执行前预算校验 | `app/routers/jobs.py:18`；`app/routers/math.py:109`；`app/workers/math.py:169` | 原子限制队列深度、提交速率与执行预算；保留现有优先级。队列堆积和额外外呼属可见风险，本轮未做负载实验 |
| A11 | P2 | trusted_header 模式每个请求均更新 user 并 commit，读请求也产生用户行写竞争 | `app/core/deps.py:101`、`:139` | 身份字段变化才更新，last_login_at 节流；权限撤销仍需及时生效，不宜无边界缓存 |
| A12 | P2 | 资料库先加载个人多类全文后 Python 排序/切页，today 扫全部历史作答日期和词汇状态 | `app/routers/library.py:289`、`:516`；`app/routers/today.py:58`、`:80` | 将过滤、分页和聚合下推 SQL；以隔离大数据样本验收内存/延迟，当前无实际容量数字 |
| A13 | P2 | 定义了 renew_lease 但业务无调用；过期任务扫描仅在 worker 空闲执行 | `app/workers/context.py:37`；`app/workers/__init__.py:259` | 长任务续租、定时回收独立于队列是否空闲；现有 fencing 可保护任务终态，但不能据此保证外部调用/所有业务副作用恰好一次 |
| A14 | P2 | 公共 chat 网关只浅验 messages 列表，没有自身的输入/输出 token 硬上限 | `app/ai/gateway.py:131` | 校验消息结构、总输入长度和输出上限；结合模型能力和预算，避免只靠上游拒绝或代理体积限制 |
| A15 | P1 | 上游只上报 prompt/completion 而未给 total 时，has_tokens 为 true，但计费仅取 total=None，退成最低 1 AF | `app/ai/usage.py:53`、`:78`、`:91`；`app/ai/billing.py:121` | 当分项完整时推导 total；分项不完整时明确估算策略与来源标记，避免静默按 0 token 计 |

P1 表示应优先修复的可靠性/成本问题，不表示已确认生产事故。A01 在启用外键的内存 SQLite 中复现，生产 PostgreSQL 的约束定义也没有删除策略；本轮未在生产执行删除。

其他明确边界：未配置 Redis 时会话、幂等和限流使用进程内存；Redis 限流故障也会退到本地内存（`core/startup_checks.py:8`、`ai/billing.py:84`）。多副本下不能把该降级当作全局限制，应有监控和明确策略。

工具 deadline 也需对齐：工具 15 秒，而抓取和 PDF 提取分别有 12 秒预算（`services/web_fetch.py:25`、`:32`）。应共享总 deadline 或按工具区分预算；本轮未复现“取消后残留快照”，不把它当成已确认的数据泄露或存储泄漏。

## 验证证据

主代理执行（工作目录 `backend`，退出码均为 0）：

- Python AST 解析 `app` 与 `alembic` 共 162 个文件，语法错误 0。
- `.venv/bin/python -B -m pip check`：`No broken requirements found.`，只验证已安装依赖兼容性，不等于供应链漏洞扫描。
- `.venv/bin/python -B -m alembic heads`：唯一 head `a4d8e2c7f901`；仅验证迁移图，不代表迁移已在 PostgreSQL 执行成功。
- 合成内存数据库、`PRAGMA foreign_keys=ON`：有 usage 引用的 key 删除抛出 `IntegrityError`，确认 A01。
- 合成进程内幂等 store，使用 asyncio barrier 同时发起两次相同 key：业务操作执行 2 次（期望 1），确认 A03。未调用真实 AI。
- 错误转换函数输入合成 dict detail：业务码降为 `error`，确认 A05。
- 合成 usage 为 prompt=10000、completion=10000、未给 total：rate=1 时 compute_units 返回 1 AF，而合计 20000 token 应为 20 AF，确认 A15。

四项合成复现已统一重验并留存输出：`/tmp/opencode/hs-study-audit-20261129-reproductions.log`，执行 `.venv/bin/python -B -`（内存数据库及合成参数脚本），退出码 0。

定向 pytest 完成，退出码 0：268 passed、无失败/错误/跳过（日志四段成功进度点 72+72+72+52）。主代理已读取原日志及网络隔离插件复核。日志：`/tmp/opencode/hs-study-audit-20261129-tests.log`。执行环境为现有 Python 3.14 venv，与 CI Python 3.12 存在版本差异；有 Starlette 弃用告警，未因此改依赖。

精确命令（工作目录 `backend`）：

```bash
HS_TEST_DB=/tmp/opencode/hs-study-audit-20261129-a231747.db \
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/opencode \
.venv/bin/python -m pytest -p no:cacheprovider -p hs_guard_net -q \
  tests/test_auth.py tests/test_api_auth_json.py tests/test_isolation.py tests/test_core_contract.py \
  tests/test_job_lease_retry.py tests/test_job_fencing.py \
  tests/test_assets_api.py tests/test_asset_blobs.py tests/test_storage.py tests/test_storage_api.py \
  tests/test_ai_model_routing.py tests/test_ai_quota.py tests/test_ai_settlement.py tests/test_ai_gateway.py \
  tests/test_coach_tools.py tests/test_coach_web_tools.py \
  tests/test_web_fetch.py tests/test_web_search.py
```

测试使用本轮隔离临时 SQLite，不使用仓库开发库或生产库；外部 HTTP 使用 mock，进程网络 guard `/tmp/opencode/hs_guard_net.py` 拦截非 loopback socket/DNS。未执行全套；课件、语数英所有业务、管理员全域、全部迁移和真实并发集成不能据此判定通过。

验证缺口：默认 CI 未配置 PostgreSQL/pgvector 服务，`test_pg_*` 依赖 `PG_TEST_URL`；SQLite 引擎未开启 foreign_keys，测试中的 create_all/drop_all 也不验证 Alembic 升级路径。后续必须补隔离 PostgreSQL＋Redis 集成测试，不能用 SQLite 通过代替生产兼容性结论。

静态审阅覆盖鉴权/归属、学习档案与今日任务、语数英主要路由、私有资料库与课件/资产、任务框架、管理员门禁、AI 网关/工具和迁移约束。不是逐行形式化证明：大型题目整理服务、数学判题矩阵、HTML 清洗器、全部后台统计口径与前后端契约尚未逐项穷尽；安全检查未发现已确认可利用的工具越权/SSRF 路径，也不能据此声明无漏洞。

本轮不执行全量测试、真实 AI/搜索/OCR/语音调用、线上 SSO 操作或压测。当前状态指纹：`/tmp/opencode/hs-study-audit-20261129-source-manifest.json`。

## 平台 AI 工具是否足够

`app/services/coach_tools.py:127` 注册 13 个工具，执行分发与 schema 名称对应；工具最多 3 轮、每轮最多 6 次、单次执行超时 15 秒。参数模型拒绝额外字段；个人数据有账户归属检查，附加课件还有本轮允许集。工具结果明确视为不可信材料，数学候选不直接进入公共题库。

| 能力 | 工具 | 可用性与限制 |
|---|---|---|
| 共享学科资料 | `search_references` | 依赖可用 embedding 与已建索引，不等于资料全文按页读取 |
| 网络搜索、正文提取 | `search_web`、`read_web_page` | 依赖 Tavily 配置；有 key 仅代表已配置，不证明上游实际健康 |
| 公网来源快照 | `fetch_web_resource`、`read_web_capture` | 可不经搜索服务直接抓取；账户私有；受抓取、安全、体积与正文预算限制 |
| 附加课件 | `read_courseware_pages` | 仅当前账户且本轮已附加的课件，每次最多 10 页 |
| 数学题候选 | `get_math_bank_contract`、`propose_math_questions` | 读取契约、整理真实来源到私有草稿，需用户网页复核确认 |
| 个人记忆 | `search_memories`、`read_memory`、`save_memory` | 用户可关闭；需上游/索引支持，不应当成学习成绩查询接口 |
| 可视化 | `plot_function`、`render_mermaid` | 函数图与受限流程图/脑图，不是计算验证器或任意代码执行 |

判断：日常问答、资料辅助和题目整理基本够用；要成为基于真实学习数据的教练，还缺以下能力。建议顺序：

1. **学习数据只读工具**：读取个人学习档案、近期作答/错题、掌握度、复习任务；给出时间窗、分页与出处 ID，不开放任意 SQL。当前只自动附加页面/单题/作文/单词上下文，不能等同于完整学习历史。
2. **受限数学计算/验证工具**：复用已有数学服务，支持数值求值、方程/表达式等价等明确操作；限制表达式复杂度、时间和输出。不能直接开放 Python/shell，也不能把绘图成功当作答案正确。
3. **私有图片/扫描件 OCR 工具**：复用既有 OCR 链路，允许模型处理当前账户明确附加的图片或来源页，带页数/体积/AF 预算。后端已有 OCR 端点，缺的是 Coach 可调用闭环；扫描 PDF 分页另行受限实现。
4. **共享资料片段定位/延续读取**：按已检索到的 document/chunk ID 获取相邻段和页码，减少用短 snippet 猜全文。
5. **计划/复习任务写入**：放到后续，先生成可预览草稿，经用户确认再写。不要让模型无确认地改学习记录或公共题库。

可在第一批只读能力中合并加入 `search_math_bank` / `read_math_bank_question` 和 `search_my_library`，复用现有题库与私有资料查询；优先展示 verified 题，训练中答案是否解锁遵守业务规则。已有题目候选写工具，不等于 AI 能浏览现有题库。避免一次暴露大量重叠小工具，先按实际任务合并设计。

## 模型 like/dislike 端点方案

### 评价对象

用户评价的是“某个渠道的某个上游模型”。平台模型名只是入口：两个别名若指向同一渠道及同一实际 upstream，应共享评价，不能靠加别名重复上榜。

新增不可变 `ai_rating_targets`：

- `id`：稳定、可公开的评价目标 ID。
- `provider_id`：稳定渠道身份，非空；引用渠道记录并禁止删除已被引用的渠道，管理端改为停用，避免 ID 被重用。目标建立后不允许改渠道。
- `upstream_name`：实际发送的上游模型字符串，非空，大小写保持原样；目标建立后不可修改。
- `provider_name_snapshot`、`created_at`；唯一约束 `(provider_id, upstream_name)`。

新增 `ai_model_ratings`：`user_id`（FK users，删除用户时级联）、`target_id`（FK targets，禁止删除被引用目标）、`value`（1/-1）、`created_at`、`updated_at`；数据库唯一约束 `(user_id, target_id)`、CHECK value 范围、索引 `(target_id, value)`。目标表必须登记至现有 ORM metadata 导入链，保证测试与运行时一致。

改绑新渠道/新 upstream 时产生或选择另一 target，原票留在原 target；改展示名/渠道名和正常轮换 key 不拆票。管理员若实际上替换了渠道服务，应建新渠道。仅凭上游模型名无法识别供应商背后静默换版本，未来可增加显式版本身份。

不对旧用量按“当前模型绑定”回填 target，否则会伪造历史归属。legacy/env 通道缺乏持久渠道身份，需显式登记渠道后才可评价。

### 真实调用归属与资格

当前 `AiUsageLog` 只有 `model` 字符串，模型绑定又可修改，因此不能直接据此鉴定“用过这个渠道”。同批扩展 usage 的 `rating_target_id`、`model_id` 和执行时模型/渠道名称快照；target 必须从真正执行的 `ModelRoute` 获取，不能在请求结束时重读当前绑定。流式/非流式、Coach、异步任务等可评价调用路径都要透传同一归属。

推荐仅成功、有实际模型输出的调用解锁该用户对该 target 的评价。数据库查资格失败返回 503；未有记录返回可识别的资格错误，不能放宽为“用过任意同名模型即可”。流式后台结算有短暂延迟，前端应等资格就绪后启用按钮。需要修复日志写入可靠性并增加指标，不能吞失败后假装资格已完整记录。

### API 契约

所有路径前缀 `/api/v1`，写入使用当前登录用户身份，不接受客户端 user_id，也不授予跨用户写权限。

| 操作 | 端点 | 语义 |
|---|---|---|
| 看目标与统计 | `GET /ai/models` | 保持兼容，在 modelInfo 增加 modelId、ratingTargetId、渠道公开展示名、available、rating{likes,dislikes,sample,myRating,canRate,reason}；按目标批量聚合，避免 N+1 |
| 点赞/点踩及修改 | `PUT /ai/rating-targets/{target_id}/rating` | body `{"value":"like"}` 或 `{"value":"dislike"}`；服务端校验目标及成功使用资格，原子 upsert；同值重复不增加样本量 |
| 撤回 | `DELETE /ai/rating-targets/{target_id}/rating` | 204；重复删除仍 204；只能删自己的票，即使目标已停用、模型已改绑或套餐降级也可撤回 |

PUT 返回 `{targetId, myRating, likes, dislikes, sample}`。不接受客户端渠道/upstream 覆写字段。未知目标 404、未登录 401、无成功使用资格 403、目标停用 409、限流 429、存储/资格服务故障 503。投票不扣 AF，不要求付费套餐；曾真实用过的目标不会因为套餐降级而丧失评价资格。

对写入加用户级限流，数据库唯一约束是防重复计票主防线；SSO 用户也不能彻底防小号，未来榜单需保留反作弊策略空间。读取响应因包含 myRating，不能用跨用户共享缓存。

### 未来榜单

本期先收集票，不实现排名页。榜单按 target 去重，展示赞/踩、独立投票人数、样本量与统计区间；设最小样本门槛，用 Wilson 下界等置信方法排序，低样本标“样本不足”。不按调用次数或点赞总量直接评“模型智力”。该评价反映渠道体验和主观质量，受价格、延迟与用户任务分布影响。

当前票表只保留每人的最新态，足够做累计榜或按最近更新时间筛选的当前态榜；无法重建“过去某月结束时的历史榜”。若后续需要历史回放，再增加评价变更事件或定时聚合快照，不能把 updated_at 过滤冒充历史投票记录。

## 实施顺序与验收

1. 修复 A01–A05、A09–A10、A15 的外键、并发、原子幂等、计费、上传与任务预算；为确定的触发条件补回归，不趁机重构全站。
2. 补模型可路由性与服务 readiness，处理 A11–A14 的写放大、查询容量、租约和消息边界；用隔离 PostgreSQL＋Redis 验证迁移、唯一约束、并发、故障与多进程行为。
3. 同一批实现 target/usage 归属、评价表和 PUT/DELETE/模型列表扩展，更新 API 设计及对应类型。生产迁移前验证应用角色表/序列权限、备份与回滚策略。
4. 验证后再分批接入推荐 AI 工具，优先个人学习查询与受限计算。

评价验收至少覆盖：两用户隔离、同值重放、like↔dislike、并发唯一票、撤回重放、别名共享目标、改绑隔离旧票、渠道改名不拆票、停用后撤回、无真实成功使用不允许评价、客户端伪造额外字段、legacy 未登记不可评、结算延迟/失败、统计分页及查询量、SQLite/PG 一致、空库升级及存量库升级。

上线前仍需独立 staging 验证真实 SSO、所有启用渠道/模型的最小成功请求、工具调用、流式取消、搜索、OCR、语音、记忆索引和典型学习任务闭环。此类外部调用和发布不在本轮执行范围内。
