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
- 本地隔离库的数据快照、34 个目标正文读回、非目标字段不变、先前 112 条修订层一致及重复预演摘要校验通过。生产数据更新和代码激活待下列最终记录。

两机发布前备份已完成：`/var/backups/hs-study/0.1.8-20261125-224334`。归档与 SHA256 自检通过，后端 dump 目录可读，未执行整库恢复测试；复用既有 venv，无依赖安装。
