# 后端可靠性、评价与工具实施 · 2026-11-30

## 范围与发布边界

依据 `BACKEND_AUDIT_PLAN_20261129.md` 的 A01–A15 实施，版本前后端同步为 `0.2.1`。本轮范围为代码、迁移、隔离验收和经确认的 main 提交/push；不执行生产迁移、真实付费上游调用或部署。

进入任务前已有多处未提交清理改动，原始差异及状态留底至 `/tmp/opencode/hs-study-20261130-baseline.patch`、`hs-study-20261130-baseline-status.txt`；不撤销、不静默打包无关改动。使用 HEAD 加本轮增量的独立导出树 `/tmp/opencode/hs-study-20261130-candidate` 验收真正提交内容，保留原 HEAD 的废弃兼容端点和 UI 导出，不连带提交本地清理；原工作树及原暂存内容不动。

随后以独立提交收口这批公开仓库准备改动（死代码清理、旧配额端点移除、文档整理），本报告的验收结论只对应 `3ac1174` 及其候选树。

## 已固定的行为

| 审计项 | 实施边界 |
|---|---|
| A01 / A05 | 删除 key 保留用量并清空 key 引用；结构化业务错误保留可识别 code |
| A02 / A04 / A14 / A15 | 每次模型调用校验消息/输出边界，固定 route/rate，原子预留；流式、阻塞、worker 与 OCR 统一槽位和结算；完整分项可推导 total，缺项估算有来源 |
| A03 | 原子 owner/fingerprint/pending claim；处理中返回 409，Redis 故障 503，不自动释放已提交但结果缓存不确定的 claim |
| A06 / A07 / A08 | 默认模型过滤不可路由目标；就绪与存活分离；渠道创建、改名、启停、轮换和删除均记录脱敏审计 |
| A09 / A10 | 上传只读到 limit+1，数据库串行检查配额与去重；任务按账户原子限制深度与速率，执行时再预留外呼预算 |
| A11 / A12 / A13 | 身份字段变化才写、登录时间节流；资料列表和活动统计下推 SQL；长任务续租及独立周期回收，不绕过 fencing |

## 评价身份与资格

- `ai_rating_targets` 以不可变 `(provider_id, upstream_name)` 标识目标，别名共享；改绑不迁移票，改展示名和正常轮换 key 不拆票。
- `ai_model_ratings` 约束 `(user_id, target_id)` 唯一且 `value ∈ {-1,1}`。PUT 改票，DELETE 撤回；不提供客户端 user/provider/upstream 覆写入口。
- 资格只取执行时同一 target 的本人成功且有实际输出的 usage，不按当前绑定推断旧记录。legacy/env 的历史 target 留空；流式结算延迟期间不提前开放资格。
- 目标停用后不可新投票，但本人历史票仍可撤回。已被目标引用的渠道停用而不是物理删除。当前态票不支持历史榜单回放，本期无榜单页和投票 UI。
- 前端增加类型与请求函数，并让模型选择遵守服务端 availability；不调整视觉布局。

## Coach 工具范围

工具由原 13 项扩为 22 项：新增 `get_learning_profile`、`list_mistakes`、`read_mistake`、`calculate_math`、`ocr_attached_asset`、`search_math_bank`、`read_math_bank_question`、`search_my_library`、`read_reference_context`。注册、严格参数 schema、执行分支与进度描述同步。

新增读取均强制本人归属、窗口/分页及约 4k 字符输出预算；个人记忆关闭时资料检索也排除记忆。数学计算使用受限 AST 手工求值、固定函数集和数值上界，只给浮点近似/指定代入点比较，不声称符号恒等证明。图片识别仅处理本轮明确附加且属于本人的图片，优先复用 OCR 文本，单轮最多一次新识别；扫描 PDF 不自动 OCR。题库只读公开已审核条目，未作答不展示答案；参考邻段只接受本轮已检索片段且文档仍为 active。

工具轮数/调用数维持原边界；抓取/PDF 提取合计预算与工具超时对齐，OCR 单独使用有界 deadline。新增工具不写学习记录、不修改公共题库，不实现学习计划自动写入。

## 验证路径与责任

- A 车道：AI 账务、执行归属、模型边界、迁移；只跑 AI 定向测试。
- B 车道：原子幂等、队列准入、租约和回收；只跑核心/任务定向测试及 Redis 实服务契约。
- C 车道：上传、鉴权节流、SQL 列表与活动聚合；只跑对应边界回归。
- D 车道：Coach 学习/错题、计算、附加 OCR、题库、资料和参考邻段；使用 mock、账户隔离及输出预算测试。
- 主代理复核源码/接口/原始日志；所有写车道收敛后由测试专责在最终候选树执行后端全套、前端测试/typecheck/build、部署门禁和 PG/Redis 集成。

本地隔离服务使用已有 `pgvector/pgvector:pg17` 与 `redis:7-alpine` 镜像、loopback 端口与临时数据目录；不进入现有生产容器，不读取凭证。CI 同步增加临时 PG/Redis services，保留手动生产部署门禁。

## 资金与故障恢复边界

预算采用 `used/reserved` 分离，释放预留、真实扣费、usage 写入必须在同一事务。应计与实扣不得混淆；上游超报不得侵占其他活动请求的预留。失败、取消、断流有实际输出仍需结算可观测用量。

崩溃后 active reservation 属结果不确定，不能凭到期时间自动退款。管理员需按 reservation/request ID、usage 和上游结算证据核对；未核对不生成成功资格。幂等保证窗口为 24h；未配置 Redis 仅单进程保证，跨副本必须启用 Redis。

保守预留会在上游调用前拒绝预算不足的长上下文。例如 12 条各 2000 汉字历史加系统提示及 4096 输出上限约预留 77 AF，超过 free 默认日预算 50；实际可能更便宜也不会绕过预留。历史装配测试单独提供足够日预算来验证裁剪/顺序，不调整生产额度或降低估算。

## 迁移与回滚

唯一新增 revision 为 `f3a9c1d7e5b2`，前序 `a4d8e2c7f901`。新增预算预留、不可变目标/评价及 usage 归属/应计实扣字段；旧用量保持 target 与新计费来源为空，不伪填历史。迁移同时加入队列账户/状态与时间索引、key 外键 `ON DELETE SET NULL` 和目标身份数据库更新保护。

发布前需在独立 staging 以应用角色验证新表、序列和函数权限；生产备份必须验证可恢复，备份命令及角色权限当前未知，本轮不操作生产。降级会移除新评价/预留表与快照字段，可能丢失新数据：只有先停止新版本写入、确认无 active 预留并导出新增数据后才能评估降级，不能把测试中的 round-trip 当作生产无损回滚承诺。

## 验收记录

阶段性证据不等于最终验收：

- 主代理评价/安全/渠道审计/key 定向测试首次 19 passed，退出码 0，日志 `/tmp/opencode/hs-study-main-focused-20261130.log`。
- 前端评价请求契约 4 passed，退出码 0，日志 `/tmp/opencode/hs-study-rating-frontend-20261130.log`。
- 扩展评价链路 10 passed，退出码 0，日志 `/tmp/opencode/hs-study-ratings-execution-20261130.log`；包含 MockTransport 执行中改绑/改费率，原 usage 保留原 target 和 rate。
- SQLite 存量用量升级、目标身份不可变/外键保护、降级与再次升级测试 1 passed，退出码 0，日志 `/tmp/opencode/hs-study-migration-focused-20261130.log`。
- 主代理最终集成定向 20 passed，退出码 0，日志 `/tmp/opencode/hs-study-main-integration-20261130.log` 与同名 JUnit XML；覆盖评价 12 项、key/就绪/幂等错误契约 7 项及渠道审计 1 项。
- 早期组合命令包含不存在的 `tests/test_today.py`，pytest 退出码 4、未执行测试，日志 `/tmp/opencode/hs-study-lane-regression-20261130.log`；不记为回归失败或通过，最终命令使用仓库实际文件。
- 发布路径额外检查发现新迁移首次不支持 PostgreSQL 离线 SQL 生成（运行时外键反射遇 `MockConnection`，退出 1）。A 已修复离线外键 DDL；主代理独立使用 dialect-only URL 复核 `alembic upgrade a4d8e2c7f901:f3a9c1d7e5b2 --sql`，退出 0，包含目标表、trigger、SET NULL 外键和版本更新。证据 `/tmp/opencode/hs-study-offline-review-20261130.{sql,log,exit}`；候选在临时 PG 库按发布脚本 strip + `psql -X -1` 的实际应用仍待最终专责验收。
- 首次冻结候选 manifest `b660fa33cc31a3c8ac4f878a5742add9243a61413ef4a7213233f1c2c10e137a`（94 路径）后端全套退出 1：1527 passed、3 failed、3 skipped，JUnit 共 1533 项、errors 0，耗时 4111 秒。失败为管理端 env 渠道统计断言、Coach 长历史请求未到上游、超长附加记忆未拒绝；三项独立新 SQLite 库均复现，不能放行。3 skip 均为本机无 bubblewrap sandbox。证据 `/tmp/opencode/hs-study-candidate-ev-20261130/44-backend.{log,xml,exit}` 与 `45-isolate-*.log`。由原 owner 修复后复验；未提交/push。
- 同批候选迁移链路通过：第二临时库旧 head → 离线生成 → 版本写入门禁 → strip 外层 BEGIN/COMMIT → `psql -X -v ON_ERROR_STOP=1 -1` 应用 → current 为新 head、不可变 trigger 存在 → upgrade head no-op；各步退出 0。证据目录同上 `50–60` 文件。临时库已清理，未残留应用测试角色，未触碰生产。

前端工作树冻结批次（尚非排除旧改动后的提交树）：清单 333 文件逐一一致，`vue-tsc`、499 项前端测试、production build、127 项部署门禁均退出 0，actionlint 修正调用参数后退出 0。证据目录 `/tmp/opencode/hs-study-final-20261130/`。第一次 actionlint 使用非法 `-color=never`，退出 2，未产生 lint 结论；改为工具支持的 `-no-color` 后退出 0，保留原始记录。最终提交树保留未授权清理的旧文件，需在导出候选树重新验收，不复用这批结果冒充精确提交通过。

独立候选前端/CI 验收已完成：371 个输入文件测试前后逐字节一致，aggregate `210b9450765790e19b30522410538c9d9e7f176c7a1aea8947fe0646c92098ff`。`vue-tsc`、499 项前端测试、production build、127 项部署门禁、显式两文件 actionlint 均退出 0。候选恢复的 `FeedbackNote` / `ProgressRing` 额外严格 typecheck 和 SSR 渲染 smoke 退出 0（`SMOKE_OK html_len=875`）。证据 `/tmp/opencode/hs-study-candidate-ev-20261130/`，主代理已读测试尾部、门禁结果及输入复算记录。actionlint 自动发现因候选无 `.git` 退出 3，仅为调用环境，显式文件调用退出 0；构建仅有原有 chunk 大小告警。

首次全套失败收敛：管理端状态用例原先固定期望零渠道，与新增合成 env 渠道冲突；改为分别覆盖有/无配置，`test_admin_ai.py` 10 passed，exit 0，JUnit 无 failure/error（`/tmp/opencode/hs-study-admin-status-fix-20261130.{log,xml,exit}`）。资料引用用例经逐案例复现，实际失败是无文本且 `ocrStatus=failed` 的图片被当作待识别图片放行，并非超长记忆限制失效；D 恢复 failed/error 状态拒绝，保留未识别图片元信息和新 OCR 工具能力，未改断言。focused 1 passed、references/controls 21 passed，exit 0，日志 `/tmp/opencode/hs-study-D-20261130-ref-len-after.log`、`hs-study-D-20261130-ref-regression.log`。最终候选复验仍待完成。

候选依赖使用共享现有安装、不新增依赖；workspace 包单独指向候选的 `packages/xiaobo-ui`，避免测试偷偷解析原工作树。Python venv 复用现有 Python 3.14，而 CI 为 3.12；最终检查必须断言 `app.__file__` 来自候选路径，CI 的解释器兼容性只有远端执行后才能确认。

最终收敛复验：候选 `dfb417884c2bfebe10452fd1030ade57640a677d8c09049f9c2aee04f813027e`（95 路径）相较首次全套仅修改 references 失败状态分支、两份测试及本报告，前端 371 输入不变，迁移输入不变。collect-only 为 1534 项；受影响的 admin/Coach chat/controls/references/learning/tools 六文件串行复验 98 passed、exit 0，JUnit failures/errors/skipped 均 0，原三项失败及新增参数化均通过。证据 `/tmp/opencode/hs-study-candidate-ev-20261130/70–74`。组合验收采用首次全套有效通过项加此次影响范围复验，不宣称重新运行了 1534 项全套；保留三个 bubblewrap 环境跳过。主代理已复核 JUnit 和退出码。最终补写证据仅改变本报告，不改变运行输入。

仍需另行授权 staging/生产验收：真实 SSO、所有已启用上游最小成功请求、搜索/OCR/语音、记忆索引和代表性学习任务闭环。隔离测试不替代这些生产事实。
