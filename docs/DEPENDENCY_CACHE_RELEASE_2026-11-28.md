# 依赖与缓存优化发布记录

## 授权与状态

用户已授权本轮完成后自行提交、推送，跟进 CI 并执行部署，无需逐节点确认。该授权仅适用于 hs-study 本轮依赖升级、缓存与 AI 执行可靠性改动。版本保持 `0.2.0`，发布身份由 SHA 与时间戳区分。

本地统一验收已通过，准备提交推送。最终 SHA、CI 与部署结果另存本机交接记录，避免为更新本次提交 SHA 再产生未验收提交。

## 改动范围

- 前端依赖升级至 Node 22、Vite 8、TypeScript 5.9，图标迁至官方 `@lucide/vue`；Tailwind 4 迁移需完成同参数视觉对照后验收。
- 前端缓存按账号与身份代次隔离，匿名身份提升时丢弃旧响应并重新请求；清理等待已登记写入完成，档案加载期间禁止保存。
- 账号生命周期、Coach 历史加载、备份导入、重试意图及服务端幂等按实际交付逐项验收。
- SSE 区分正常终帧、截断、空闲超时和取消；任务轮询等待预算覆盖响应头及响应体。
- AI 结算使用独立任务与数据库会话，任务租约通过认领快照与 CAS 保护状态写回；提示词缓存与今日任务缓存补充失效边界。

## 已核实证据

| 范围 | 结果 | 证据 |
|---|---|---|
| 前端缓存 focused | 59 pass，exit 0 | `/tmp/opencode/hs-focus-final-r2.log` |
| 真实 IndexedDB | 25/25，两次复现 exit 0；源码哈希一致 | `/tmp/opencode/hs-browser-cache-verification.md`、`/tmp/opencode/hs-browser-cache-verify-run4.txt` |
| SSE 与任务轮询 focused | 29 pass，exit 0 | `/tmp/opencode/hs-designer-focused-final.log` |
| Tailwind 视觉对照 | 7 页、双视口与双主题，56 对截图均无超过 3/255 阈值的差异，尺寸一致 | `/tmp/opencode/hs-tw4-report.md`、`/tmp/opencode/hs-tw4-compare/hs-tw4-compare.json` |
| 账号生命周期与导入 focused | 19 pass，exit 0；真实 store CDP/SSR smoke 通过 | `/tmp/opencode/hs-auth-coach-focused-tests.log`、`/tmp/opencode/coach-store-cdp.log` |
| Coach/档案 UI | 69 项浏览器检查通过，含切号、旧导入/头像上传迟到、备份重新确认、旧统计/掌握度清空；类型检查通过 | `/tmp/opencode/hs-ui-smoke.log`、`/tmp/opencode/hs-vuetsc-wave5.log` |
| 前端重试意图 | 38 项 focused、真实 store SSR/CDP smoke 通过；新发送不同键、失败重试同键同参数、重放不重复、无 DELETE；错误提示补齐后 9 项复验通过 | `/tmp/opencode/hs-coach-intent-focused-tests.log`、`/tmp/opencode/hs-coach-intent-smoke.log`、`/tmp/opencode/hs-intent-copy-check.log` |
| 前端最终统一验收 | 类型检查、全量 478 项测试、生产构建、diff 检查全部 exit 0；283 个源码文件前后哈希一致 | `/tmp/opencode/hs-final-frontend-status.txt`、`/tmp/opencode/hs-final-frontend-tests.log` |
| 今日缓存 focused | 56 项完成，exit 0；完整 case 输出待合并复验 | `/tmp/opencode/hs-today-cache-tests.log` |
| 发布契约 | 127 pass，exit 0；已对齐四项新依赖审计下界 | `/tmp/opencode/hs-release-contract-final.log` |
| Worker 初轮 focused | 49 pass，exit 0；旧依赖环境，仅保存汇总 | 最终须在升级后的依赖环境补完整输出并核查 warnings |
| Worker/今日缓存新依赖回归 | 101 pass，exit 0；完整 case 与两条弃用 warning 已核。后续时间线确认计费文件在本轮结束后修改，本证据不代表计费最终版本 | `/tmp/opencode/hs-worker-today-final.log`、`/tmp/opencode/hs-worker-today-final-status.txt` |
| Gateway 断流结算 | focused 59 项完成、exit 0，新增真实 ASGI 发送失败、旧协议断连、未消费响应与 worker 异常收尾；Coach 外层流仍需接续验证 | `/tmp/opencode/settle-run11.log`、`/tmp/opencode/probe_asgi_send_fail.py` |
| Coach 缓存与重试 | 核心 34 项、相关 67 项通过；真实 ASGI 外层断流已覆盖。相关组曾排除 1 条结算等待测试，须修复并纳入全量后才能最终通过 | `backend/tests/test_coach_stream_lifecycle.py`、`backend/tests/test_coach_tools.py` |
| 被排除用例补验 | 测试显式等待异步结算后保留全部断言；单用例 1 项、Coach tools 全文件 31 项、settlement 全文件 11 项均通过，无排除 | `/tmp/opencode/tools-single-after.log`、`/tmp/opencode/tools-file.log`、`/tmp/opencode/settlement-file-final.log` |

上述为分车道证据，不替代全部 writer 停写后的统一验收。

## Mock 审计边界

主要页面静态链路已检查为真实 API，检查范围内未发现生产态 mock 渲染。未执行线上逐页完整 E2E，不能承诺全部路径均已验证。当时本地构建仍含五个不可达公开演示 fixture 分包，约 30 KB；此为产物残留，不代表业务页面使用假数据，也不代表最终发布产物状态。详细审计位于 `/tmp/opencode/hs-mock-audit-2026-11-28.md`。

Tailwind 迁移后的本地产物补审仍为 178 个 JS 分包、173 个入口可达、5 个不可达演示分包，共 29,740 字节；未做体积清理。生产 mock 门禁保留，Router 5.5.3 的 `loadRouteLocation` 已通过本地类型与 ESM/CJS 导出核对。补审证据：`/tmp/opencode/hs-final-static-audit.md`，不代表最终构建或线上逐页验收。

2026-11-29 00:08 的最终前端构建再次核对仍为上述 5 个不可达分包、29,740 字节。构建中 mock 开关变量名零命中只证明常量已内联，不能证明演示模块未 emit；此项没有清理，也不影响入口可达代码使用真实 API 的静态结论。校正后的证据见 `/tmp/opencode/hs-final-frontend-status.txt`。

## 发布前提与剩余边界

- 旧生产 venv 不满足新依赖约束。必须准备独立 venv，通过依赖审计与独立 staging，再交给现有部署链；不原地修改旧 venv。
- 生产已实查为 Python 3.14.4、后端 release `0.2.0-20261128-140559`、前端同名 dist，数据库 head `a4d8e2c7f901`。独立 venv 可沿用系统 Python，锁定的 51 包已核有 ARM 对应 wheel；具体安装仍须核验结果。
- 候选独立 venv 已 provision：`/opt/hs-study/venvs/py314-0.2.0-20261128T155441Z`，51 个 wheel 安装、freeze 与 lock 精确匹配、pip check 和服务账号导入审计通过。依赖 lock SHA-256 为 `8a7754cfa61c4fc4691f6c4ca76be6289dfade374f0ae818bb0a4692e14a30ca`，提交后须再次匹配再用于部署。证据：`/tmp/opencode/hs-venv-provision.md`。
- 现有部署 workflow 仅支持 owner 的 `workflow_dispatch`。本轮在精确 SHA 的 push CI 三个 job 全绿后，由助手按授权触发，保持既有批准门禁。
- 租约围栏保护任务状态，业务副作用仍可能至少执行一次；不宣称 exactly-once 或跨副本 Coach 幂等保证。
- 今日任务失效为进程内逻辑，多 worker/多副本之间仍由 300 秒 TTL 与跨日上限兜底；构建期间失效的结果不会回填缓存，但该次已在途响应可能仍是变更前快照。
- 流式结算为进程内独立任务，停机最多额外等待 3 秒；进程崩溃、强制终止或超出等待预算仍可能丢失结算。配额与用量日志沿用既有两次提交，尚不具备数据库故障下的原子一致保证。
- Coach 首响应上限 900 秒为防无限等待的保守兜底，后续需结合后端心跳或进度反馈缩短。
- 前端重试快照保存在当前页面内存中；历史会话缺少原始快照时明确拒绝重试并提示重新发送。只允许重试最后一条失败回复，不删除后续消息。默认模型配置在两次请求间变化仍可能触发服务端参数冲突，提示重新发送。
- 本机 Coach 备份不会自动删除，导入仍由用户显式操作；未授权的研究候选不入库。
- 早期 PPT 转换因缺少 bubblewrap 的跳过项不作为验收证据；最终后端验证环境已确认 bwrap、LibreOffice 与 python-pptx 可用，是否通过以全量最终日志为准。

## 最终结果

前端全量 478 项通过、类型检查与生产构建 exit 0；后端收集 1430 项，1416 passed、14 skipped、0 failed，exit 0；发布契约 127 passed、0 failed。前后端最终验证源码哈希均稳定。

后端跳过 3 项真实课件转换（bubblewrap namespace 创建失败）与 11 项 PostgreSQL/pgvector（未配置 `PG_TEST_URL`）。39 条 warning 中，38 条为已知 Starlette 状态码或 TestClient 弃用提示，另 1 条为 GC 时出现的 `Connection.cursor` 未 await；尚不能判定新增或既有，记录为后续排查项。不得据此宣称真实转换或 PG 全覆盖。

完整后端验收：`/tmp/opencode/hs-final-backend-status.txt`、`/tmp/opencode/hs-final-backend.log`；发布契约：`/tmp/opencode/hs-final-deploy-contract.log`。后续 CI 和部署运行链接及线上核验记录写入 `/tmp/opencode/hs-release-final-handoff.md`。
