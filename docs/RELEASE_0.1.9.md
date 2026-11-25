# 拾级 0.1.9 发布记录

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
- 两机独立 nginx 实例完整读取 14,177,128、26,218,496、104,861,696 字节请求并返回 204，超过 101 MiB 头部拒绝 413；日志 `/tmp/opencode/hs019-nginx-stage-{backend-host,frontend-host}.log`。此项仅证明隔离代理收包，不声称生产登录后转换 100 MiB 文件。

## 发布与回滚

复用 `scripts/release/` 下备份、打包、准备、独立实例、激活与回滚脚本。生产变更前做两机备份与独立验证；上传上限配置有专用定点回滚，可保留其他后续配置变动。

两机备份完成且校验通过：`/var/backups/hs-study/0.1.9-20261125-232000`。数据库 dump 仅做目录可读和校验和验证，未整库恢复演练；venv 归档是符号链接，仍依赖原运行环境。

上传配置已完成预演和应用，nginx 配置检查、reload 通过。前端 `/api/`、内部 `/_study_auth` 与后端代理均为 101 MiB。只放开主上传路径时，SSO 子请求曾按继承上限拒绝并导致 500；补齐内部 location 后，前端携带真实 SNI 的 14,177,128 字节未认证请求返回 302，后端同样请求返回 403，门禁仍生效。立即 reload 后的首个探针曾命中旧 worker，待后续新请求验证成功。未写入生产课件、个人语段或记忆，未执行付费 AI 调用。

代码 release 尚待激活。
