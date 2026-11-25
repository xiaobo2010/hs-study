# 拾级 0.1.8 发布记录

日期：2026-11-25。

## 范围

- 作文练习统一按议论文的观点、论据、分析及条件边界组织；语言升格使用 22 组平台原创议论练习，词语均来自思辨词库。记叙文修订层仅保留作历史归档，不再加载。
- 12 道平台自编作文题统一议论文要求，清除要求记叙文、散文或文体不限的练习方向；保留数据库 ID。提纲、框架点评、批改和素材生成指令同步限定议论文。
- 删除个人空间旧档案桥接、旧素材卡入口、旧版编辑组件和备份字段兼容；升格稿、摘句、仿写与主题段落显式保存至当前个人资源库。草稿、批注与阅读进度保留现行自动保存。
- 包含上一轮已验证的界面文案精简、跨模块与作文工作区克制动效，以及已先行更新生产的 112 条教学样例的代码与来源说明。
- 前后端版本同步为 0.1.8；无新增依赖、无数据库结构迁移、不删除个人数据、不运行通用种子导入。

## 数据边界

`scripts/import_langup_overlay.py` 仅更新固定 22 个 `wenshu:langup:u01…u22` 的公有受管 `stem`；`scripts/import_composition_topics_overlay.py` 仅按固定标题唯一匹配 12 个公有自编题，更新 `stem` 中的材料、要求与提示。缺失、重复、身份不符时整批拒绝，预演回滚且不建表，正式更新须显式 revision 确认。两者均保留 ID、其他业务字段和乐观锁递增。

先前 112 条覆盖层不再次导入。本次只读校验其不变，并保留数据更新前后的公共记录快照和可拒绝后续漂移的定点回滚入口。

## 验收与部署

- `VITE_USE_MOCK=false pnpm build`：退出 0（含 vue-tsc），日志 `/tmp/opencode/hs018-build.log`；保留既有大分包提示。
- `HS_TEST_DB=/tmp/opencode/hs018-api-tests.db PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_composition_topics_overlay_script.py tests/test_import_argumentative_overlay_script.py tests/test_wenshu_import.py tests/test_seeds_import.py tests/test_writing_practice_library.py tests/test_wenshu.py -q`：66 项通过、退出 0，日志 `/tmp/opencode/hs018-api-tests.log`。
- 升格专项：`tests/test_wenshu_langup_argumentative.py tests/test_import_langup_overlay_script.py tests/test_import_argumentative_overlay_script.py` 共 31 项通过、退出 0，日志 `/tmp/opencode/hs_langup_argumentative_pytest.log`；覆盖非公有目标、跨学科重复键、缺活动层拒绝及事务回滚。
- 作文 AI 指令相关 24 项通过、退出 0，日志 `/tmp/opencode/hs018-prompt-tests.log`。
- 当前源码新快照动效 10/10、作文侧栏 21/21 通过、退出 0，日志 `/tmp/opencode/hs018-motion.log`、`/tmp/opencode/hs018-rail.log`。临时测试同步了当前缓存键和已有的 13 个目录项，并等待离场侧栏消失后判断 DOM；未降低产品门控。
- 生产 dist + 隔离真实 FastAPI/SQLite 浏览器检查 11/11，两次运行均退出 0：覆盖升格与摘句保存、双击单飞、失败保稿、保存期间继续编辑、个人空间编辑删除、仿写与主体段保存、题库要求、账号读取隔离、移动端溢出。日志 `/tmp/opencode/hs018-writing-browser.log`、`/tmp/opencode/hs018-writing-browser-rerun.log`，截图 `/tmp/opencode/hs018-shots/`。首轮失败来自测试旧文案和选择器，按现有产品 DOM 校正后完整重跑；未修改产品代码。
- 22 组语言升格共 66 个词位，全部在 55 词词库且均为多字词，均命中示例；示例 160–218 字。最终文件 SHA256：`ed8861897080a3473c70d226ff8d5124de3d7f5b730d8add6ab485c936dbe104`。原始提取与历史记叙快照均与 HEAD 字节相同。
- 本地隔离库的数据快照、34 个目标正文读回、非目标字段不变、先前 112 条修订层一致及重复预演摘要校验通过。

两机发布前备份已完成：`/var/backups/hs-study/0.1.8-20261125-224334`。归档与 SHA256 自检通过，后端 dump 目录可读，未执行整库恢复测试；复用既有 venv，无依赖安装。

## 生产结果

功能提交 `5cdb142b303ca70044d1a93e1a2d623eacce662d` 已推送 main；发布包 `SOURCE.txt` 指向该提交，打包时工作区干净。前后端已于 2026-11-25 上线 0.1.8。

- 后端：`/opt/hs-study/releases/0.1.8-20261125-224334/backend`，active/running，健康接口正常，OpenAPI 版本 0.1.8。Alembic head 仍为 `c4a7e1d9b260`，未迁移。独立端口 8339 的 SQLite 实例启动与 134 条 OpenAPI 路径检查通过；首次检查因空库缺表失败，仅在临时 SQLite 启用建表后通过，生产设置未改。临时实例已停止。
- 前端：`/www/study/prepared/0.1.8-20261125-224334/dist`。staging 与 prepared 各 166 个文件 SHA256 校验通过，nginx 配置检查通过；SSO 仍返回 302，证书验证路径保持不变。源站入口 `/assets/index-Cf-wrHmE.js` 返回 200，响应与磁盘 SHA256 均为 `3ad8c192b0f003829a0e66923a5ca183f36ff925b425741fb3ac930ae1f76316`。
- 生产数据预演：公共语文记录基线 717 条，34 个目标中计划更新 32、跳过 2、新增 0。两个预演完成后全量公共快照相等。
- 正式更新：22 条升格、10 道自编题更新，另 2 道题已符合要求而跳过。34 个目标正文全部读回一致；ID、答案、来源、创建者和其他受保护字段不变，更新行 version 加 1，跳过行完整不变。
- 非目标 683 条公共记录完整字段相等；包含先前 112 条覆盖层，已额外校验其正文与修订文件一致。无个人数据删除，无通用种子导入。
- 更新后再次预演：升格更新 0、跳过 22；题目更新 0、跳过 12。代码激活后再次检查公共记录摘要不变，书库 revision 为 `a502bbec2c2ebd44bb53a968c919aac6072840ba1f71d1ad06900d75352f2a41`。
- 后端备份 dump 为 98,262,651 字节，目录可读；备份里的 venv 仅为符号链接，不能作为独立运行环境恢复。生产未执行登录后个人资源写入或付费 AI 调用；交互验收来自隔离真实 API，线上核验覆盖服务、版本、静态文件、数据库读回和 SSO 门禁。

本地部署日志：`/tmp/opencode/hs018-{package,production-preview,production-apply,stage-backend-rerun,stage-frontend,activate-backend-dry,activate-backend,activate-frontend,production-static}.log`。后端生产备份目录包含原始公共记录快照、目标快照、预演/应用/读回/noop 日志及 `content-evidence.SHA256SUMS`，校验通过。

## 回滚

- 后端代码：在后端机运行 `sudo bash /var/backups/hs-study/0.1.8-20261125-224334/scripts/rollback-backend.sh 0.1.8 20261125-224334`。
- 前端：在前端机运行同一备份目录下 `scripts/rollback-frontend.sh 0.1.8 20261125-224334`。代码回滚目标均为原活动 0.1.7。
- 本次 34 个目标正文：后端机 `sudo bash /var/backups/hs-study/0.1.8-20261125-224334/rollback-content.sh --confirm-restore`。脚本及快照有 SHA256 证据，执行前校验当前正文与版本，若存在后续编辑则拒绝；恢复时通过既有乐观锁递增版本。只做语法检查，未执行回滚。先前 112 条样例不在本次回滚范围内。
