# 拾级 0.1.7 发布记录

日期：2026-11-25。

## 范围

- AI 学习教练采用全屏工作区；桌面历史栏可折叠，移动端历史为可访问 dialog。
- 合并流式 Markdown 渲染和滚动跟随更新，并在回复结束后挂载导图／图像组件。
- 作文页面收起主侧栏时显示作文目录；删除目录项小字说明和首页每日语段卡片。
- 前后端版本同步为 0.1.7；无数据库迁移和新增依赖。

## 验收

- `pnpm build`：待完成。
- `node --test /tmp/opencode/hs-coach-perf-017/tests/frontend/coach-perf.test.js`：11 项通过。
- 作文侧栏与首屏浏览器 smoke：21/21 通过，日志 `/tmp/opencode/composition-rail-smoke-final.log`。
- AI 全屏页面此前桌面、手机、短屏交互和流式性能 smoke 通过；详情见会话保留的 `/tmp/opencode/coach-workspace-final.log`、`/tmp/opencode/coach-artifact-final.log`。

## 部署状态

待发布。

## 回滚

以后端和前端备份脚本输出的 release state 为准，分别使用其中 `scripts/rollback-backend.sh`、`scripts/rollback-frontend.sh`。此次部署完成后补录精确命令。
