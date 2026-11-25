# 拾级 0.1.7 发布记录

日期：2026-11-25。

## 范围

- AI 学习教练采用全屏工作区；桌面历史栏可折叠，移动端历史为可访问 dialog。
- 合并流式 Markdown 渲染和滚动跟随更新，并在回复结束后挂载导图／图像组件。
- 作文页面收起主侧栏时显示作文目录；删除目录项小字说明和首页每日语段卡片。
- 前后端版本同步为 0.1.7；无数据库迁移和新增依赖。

## 验收

- `pnpm build`：退出 0，日志 `/tmp/opencode/hs-study-017-build.log`；保留既有 Mermaid 大分包提示。
- `node --test /tmp/opencode/hs-coach-perf-017/tests/frontend/coach-perf.test.js`：11 项通过。
- 作文侧栏与首屏浏览器 smoke：21/21 通过，日志 `/tmp/opencode/composition-rail-smoke-final.log`。
- AI 全屏页面此前桌面、手机、短屏交互和流式性能 smoke 通过；详情见会话保留的 `/tmp/opencode/coach-workspace-final.log`、`/tmp/opencode/coach-artifact-final.log`。

## 部署状态

功能提交 `7ab38f3a8dea8fe2741ce72fe22ccdb452101cdf` 已推送 main，前后端已上线。

- 后端：`/opt/hs-study/releases/0.1.7-20261125-163341`，active/running，healthz 正常，OpenAPI 版本 0.1.7。复用原有 venv，不安装依赖，数据库迁移头保持 `c4a7e1d9b260`。
- 前端：`/www/study/prepared/0.1.7-20261125-163341-final/dist`，166 个文件 SHA256 校验通过，nginx 配置检查通过，保留 SSO 302 和原证书验证路径。
- 前端源站返回的入口 JS 与磁盘 SHA256 一致：`667af74b1a91af5d534c9bc4a1eca73851ceee93e60db79363c869ccedc47522`。
- 两机备份状态均在 `/var/backups/hs-study/0.1.7-20261125-163341`，归档和 SHA256 校验通过；后端数据库备份 98,259,988 字节，可读取目录，未执行恢复测试。venv 备份仅保存符号链接，不是独立运行环境备份。
- 生产未执行登录后账户写入或付费 AI 调用；交互证据来自本地隔离验收，线上核验覆盖服务健康、版本、静态文件与 SSO 门禁。

部署日志：`/tmp/opencode/hs-study-017-{backup-backend,backup-frontend,activate-backend,activate-frontend}.log`。

## 回滚

后端机执行 `/var/backups/hs-study/0.1.7-20261125-163341/scripts/rollback-backend.sh 0.1.7 20261125-163341`；前端机执行同目录 `scripts/rollback-frontend.sh 0.1.7 20261125-163341`。两个脚本均已确认存在且可执行；回滚目标为上一轮 0.1.6。没有数据库迁移或种子更新。
