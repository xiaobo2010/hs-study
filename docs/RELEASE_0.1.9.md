# 拾级 0.1.9 发布记录

## 2026-11-27 搜索与作文全屏增量

发布标识 `0.1.9-20261127-165305`，发布前活动标识 `0.1.9-20261127-125500`。

- 精简平台机制说明，保留学习正文与必要操作提示。作文片段修改、语言升格统一全屏教练，保留手动发送、共享模型与思考设置、暂存、采纳、撤销及会话隔离。
- 题库、素材和教练新增 Tavily 搜索入口；教练默认允许模型搜索，可关闭。打开搜索弹窗不发请求，正文抓取由用户点击触发。搜索结果保留来源、日期与截断信息，可编辑摘录并存个人空间或素材库；网页素材始终为待核实，不写公共题库。
- 搜索 Key 由后端受限文件读取；固定 Tavily 上游、超时及限流，不自动重试。保存按用户隔离并去重，空摘录不允许保存，附加到教练草稿超限时保留编辑内容。
- 无依赖安装、数据库迁移、种子导入或公共正文更新；数学补图继续隔离。
- 前端 typecheck、生产构建通过；来源 artifact 6 项、搜索解析 5 项、文案逻辑 49 项通过。搜索服务 44 项、教练工具 34 项、网页素材保存 23 项通过；独立数据库最终后端组合 135 项通过，退出 0。最终 dist 浏览器搜索严格验收 81/81（无 pending）、作文全屏 100/100，均退出 0，所有业务请求由本地 mock 拦截。
- 两机备份位于 `/var/backups/hs-study/0.1.9-20261127-165305`，归档和校验通过，后端 dump 可读；未执行整库恢复演练。完整发布交接 `/tmp/opencode/HS_SEARCH_RELEASE_20261127_165305.md`。

开发始于 2026-11-25；部署验收跨至 2026-11-26。发布标识保留首次备份时间 `20261125-232000`。

## 范围与数据边界

- 修复前后端 nginx 上传入口的 12 MiB 限制，同时对齐内部 SSO 校验子请求的继承上限。代理上限为 101 MiB，为套餐最高 100 MiB 的文件与 multipart 留余量；套餐 10 / 25 / 100 MiB 的实际限制仍由后端执行，前端按 `/me/storage.maxUploadMb` 预检。鉴权规则与请求体禁止转发保持原样。
- 个人空间直接读取当前 `myPassages`，不创建副本、不迁移或删除个人内容；点开后回到语段原稿。未恢复旧版练习档案兼容。
- 套餐展示与 `/memories/quota` 使用同一记忆条数来源。新增个人记忆和业务同步按用户串行检查剩余额度；已有条目修改不占新名额，素材满额仍保留原素材。
- 图谱只读当前用户、当前模型、active revision 的已存向量；不新增嵌入或精排调用，不持久化相似边、不导出原向量。节点最多 150 个、默认最近 120 个；每条最多取前 4 个分块归一化后构造质心，以余弦相似度筛选邻居，再合并为无向边。连线表示语义相似，不代表事实关联。
- 无数据库迁移、依赖安装、种子导入或公共正文更新。复用既有 venv，发布前重新核实其真实目标。

## 验证

- `VITE_USE_MOCK=false pnpm build`：退出 0，含 vue-tsc；最终日志 `/tmp/opencode/hs019-build-final.log`，保留既有大分包提示。
- `HS_TEST_DB=/tmp/opencode/hs019-courseware-regression.db PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_courseware.py tests/test_wenshu.py tests/test_writing_practice_library.py -q`：43 项通过，退出 0；`/tmp/opencode/hs019-api-regression.log`。含真实 PPT/PPTX 沙箱转换与写作资源回归。
- `PG_TEST_URL=postgresql+asyncpg://postgres@127.0.0.1:55439/postgres HS_TEST_DB=/tmp/opencode/hs_final_graph3.db .venv/bin/python -m pytest tests/test_memory_graph.py tests/test_memory_quota_lock.py tests/test_pg_memory_graph_quota.py -q`：21 项通过（17 SQLite、4 PostgreSQL），退出 0，日志 `/tmp/opencode/hs_graph_lane.log`。独立 pgvector 容器验证真实 vector 读回、最后一名额并发、同 source 并发去重与业务同步名额并发；不操作生产库。
- `HS_TEST_DB=/tmp/opencode/hs_related_final.db .venv/bin/python -m pytest tests/test_memory_crud.py tests/test_material_memory_sync.py tests/test_account_models_registry.py tests/test_storage_api.py tests/test_library_api.py tests/test_memory_search.py tests/test_memory_search_rate_limit.py -q`：74 项通过，退出 0；日志 `/tmp/opencode/hs_related_final.log`。
- 上传错误提示 TypeScript 按项目既有 tsc 编译至 `/tmp/opencode/hs-upload-errors-final`，再 `node --test /tmp/opencode/hs-upload-errors-final/tests/frontend/courseware-upload-errors.test.js`：6 项通过，退出 0。直接使用本机 Node 的 strip-types 首次失败，原因为 Node 未编译 TypeScript 支持，未更改产品代码规避；编译执行日志 `/tmp/opencode/hs019-upload-ui-tests-compiled.log`。
- `bash scripts/release/tests/run-tests.sh`：48 项通过，退出 0；日志 `/tmp/opencode/hs019-release-script-tests.log`。`python3 scripts/release/tests/test_upload_limit.py -v`：6 项通过，含内部 SSO location 配置、失败恢复、定点回滚与漂移拒绝。全部 release shell 脚本 `bash -n` 通过。
- 生产 dist + 隔离真实 FastAPI/SQLite 浏览器 11/11，通过保存、编辑、删除、失败保稿、重试不重复、图谱筛选、套餐数值、账号隔离及移动端溢出/reduced-motion 检查。日志 `/tmp/opencode/hs019-browser-final.log`，截图及结果 `/tmp/opencode/hs019-shots/`。初轮测试因旧标题断言、将扁平 `/wenshu/me` 误认作嵌套响应而停下，按真实契约修正临时脚本后完整重跑通过。
- 独立浏览器补验 2/2：129 条测试记忆按 50 条分页完整管理，图谱保持最近 120 条，窗口外深链仍可编辑；记忆 PATCH 失败保留输入、恢复后重试读回成功。日志 `/tmp/opencode/hs019-extra-browser.log`。8 张桌面/移动截图分两轮只读视觉验收，无阻塞；图谱文字较小，独立列表与详情提供可读管理入口。
- 两机独立 nginx 实例完整读取 14,177,128、26,218,496、104,861,696 字节请求并返回 204，超过 101 MiB 头部拒绝 413；日志 `/tmp/opencode/hs019-nginx-stage-{backend-host,frontend-host}.log`。此项仅证明隔离代理收包，不声称生产登录后转换 100 MiB 文件。

## 发布与回滚

复用 `scripts/release/` 下备份、打包、准备、独立实例、激活与回滚脚本。生产变更前做两机备份与独立验证；上传上限配置有专用定点回滚，可保留其他后续配置变动。

两机备份完成且校验通过：`/var/backups/hs-study/0.1.9-20261125-232000`。数据库 dump 仅做目录可读和校验和验证，未整库恢复演练；venv 归档是符号链接，仍依赖原运行环境。

上传配置已完成预演和应用，nginx 配置检查、reload 通过。前端 `/api/`、内部 `/_study_auth` 与后端代理均为 101 MiB。只放开主上传路径时，SSO 子请求曾按继承上限拒绝并导致 500；补齐内部 location 后，前端携带真实 SNI 的 14,177,128 字节未认证请求返回 302，后端同样请求返回 403，门禁仍生效。立即 reload 后的首个探针曾命中旧 worker，待后续新请求验证成功。未写入生产课件、个人语段或记忆，未执行付费 AI 调用。

## 生产结果

2026-11-26 已上线 0.1.9。功能提交 `d6bfd4467f89d63572faa814367203f848c6503c` 已推送 main；发布包 `SOURCE.txt` 指向该提交，打包时工作区干净。发布包及两机解包校验通过。

- 后端：`/opt/hs-study/releases/0.1.9-20261125-232000/backend`，active/running，healthz 正常，OpenAPI 0.1.9，135 条路径含 `/api/v1/memories/graph`。套餐接口读回免费 200、赞助 5000 条。Alembic head 仍为 `c4a7e1d9b260`，未迁移。
- 新 `prepare-backend.sh` 已在生产后端机实际使用：复用 `/opt/hs-study/releases/0.1.3-20261122-092253/.venv`，独立临时 SQLite/端口 8339 启动、health、版本及 135 条 OpenAPI 路径检查通过，临时进程和文件已清理。未读取生产环境启动该独立实例。
- 前端：`/www/study/prepared/0.1.9-20261125-232000/dist`。新 `prepare-frontend.sh` 已实际使用，staging 与 prepared 各 172 个文件逐项 SHA256 校验通过。nginx 检查/reload 通过，SSO 仍为 302，证书校验路径不变。
- 源站入口 `/assets/index-DWqANDJZ.js` 返回 200，响应与磁盘 SHA256 均为 `9c176d35bcfb7a92d8e4d45ed737831a353c0250153e16e2d36b4fae2aca8ee4`。前端主上传与内部鉴权 location 的 101 MiB 配置仍在。
- 生产记忆表当前为空；只读事务检查确认无记忆条目，未生成虚假节点或写入测试记忆。真实向量连线、管理操作、并发与账号隔离证据来自独立 PostgreSQL/SQLite/浏览器。
- 两机备份再次校验通过，后端 dump 98,267,242 字节，`pg_restore -l` 可读；未做整库恢复测试。代码激活后再次实发 14,177,128 字节请求，前端 302、后端 403，未认证请求仍被门禁拦截，未落生产个人数据。

本地证据：`/tmp/opencode/hs019-{package,prepare-backend,prepare-frontend,activate-backend-dry,activate-backend,activate-frontend,production-backend,production-static,production-final-backend,production-final-frontend}.log`。上传配置初次补验未携带 SNI 时曾命中默认虚拟主机；探针已改为真实 SNI。reload 后首个请求曾由旧 worker 处理，最终新请求已验证正常。

## 回滚命令

代码可回退至原活动 0.1.8，使用两机备份 state 中快照脚本：

```bash
sudo bash /var/backups/hs-study/0.1.9-20261125-232000/scripts/rollback-backend.sh 0.1.9 20261125-232000
sudo bash /var/backups/hs-study/0.1.9-20261125-232000/scripts/rollback-frontend.sh 0.1.9 20261125-232000
```

前端代码回滚使用代码激活前的 nginx 快照，保留已修复的上传上限。如需同时回退上传配置，应在代码回滚后再分别执行以下命令（前两条在前端机，第三条在后端机）：

```bash
sudo bash /var/backups/hs-study/0.1.9-20261125-232000/scripts/configure-upload-limit.sh --role frontend --state /var/backups/hs-study/0.1.9-20261125-232000 --restore
sudo bash /var/backups/hs-study/0.1.9-20261125-232000/scripts/configure-upload-limit.sh --role frontend-auth --state /var/backups/hs-study/0.1.9-20261125-232000 --restore
sudo bash /var/backups/hs-study/0.1.9-20261125-232000/scripts/configure-upload-limit.sh --role backend --state /var/backups/hs-study/0.1.9-20261125-232000 --restore
```

定点回滚校验本次配置备份与上限值，发现后续上限漂移会拒绝。脚本语法和备份 hash 已验证；未执行生产回滚。本轮无公共正文写入或数据库迁移，无需数据回滚。
