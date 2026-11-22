# 题干拍照识别发布记录

日期：2026-11-22。应用版本保持 0.1.3，发布范围为题干 OCR、自拟写作题面与页面细化；无新增依赖、数据库迁移。

## 功能与契约

- 拍照、上传图片与识别操作放在输入区下方，工具栏不单独成卡片。识别文字按图片顺序追加，取消、切换目标与提交期间不回填到其他输入。
- 语文写作三项接口使用 `topicText`，英语两项写作接口使用 `taskMaterial`。题面独立传入模型并随作文版本保存，不混入学生正文；字段约束见 `API_DESIGN.md`。
- 管理端题干识别只追加 `stem.text`，保留 JSON 其他字段；数学含图题保留原图诊断入口。
- 沿用 Open Design 已绑定的 Claude 暖纸设计与现有 token，增加克制纸纹并细化输入状态。

## 后端验证

命令（工作目录 `backend`）：

```bash
env HS_TEST_DB=/tmp/opencode/hs-ocr-release-20261122.db SILICONFLOW_API_KEY= AI_UPSTREAM_API_KEY= .venv/bin/python -m pytest -q tests/test_ocr.py tests/test_assets_api.py tests/test_composition_workers.py
```

退出码 0，40 passed。包含五条写作接口到 worker、模型 prompt 与题面持久化测试，及字段空白／超长校验。上游使用测试替身，未调用付费模型。

生产主机候选代码在 `/opt/hs-study/staging/ocr-20261122` 使用独立 SQLite、上传目录和无 Redis 配置，监听 `127.0.0.1:8311`。健康检查、五项 OpenAPI 字段检查、两条非法请求 422 和合法题面入队 202 均通过；该实例未加载生产配置、未连接生产数据库或队列。

## 前端验证

- `pnpm build`：退出码 0，vue-tsc 与 Vite 通过；保留既有 Mermaid／ELK 分包体积提示。
- 使用项目现有 tsc 编译 `tests/frontend/ocr-text.test.ts` 后执行 `node --test`：3/3 通过。
- `/tmp/opencode/hs-study-ocr-check.py`：48 组路由／390、1440 像素／浅深色 DOM 检查，无横向溢出；11 项 OCR 追加、取消、重试、超长保留、切换目标及 JSON 安全检查通过。
- `/tmp/opencode/hs-study-ocr-integration.py`：13 组集成检查通过，包含五接口题面请求、自拟题清除旧 ID、旧批改失效、慢载题、数学两次诊断保留原图资产及失败重试复用资产。
- 完整报告、JSON 和 20 张视口截图位于 `/tmp/opencode/hs-study-ocr-check/`，浏览器使用缓存 Chromium 和 Python CDP，未增加项目依赖。
- 浏览器验证使用演示数据或拦截的 API 响应；没有实测物理手机相机或真实模型识别质量。
- 主助手使用 `VITE_USE_MOCK=false pnpm build` 复建生产产物，退出码 0；独立复跑前端三项单测通过。远端 loopback 静态 staging 对入口及 JS／CSS 返回 200，146 个产物文件与本地逐一 SHA256 一致。
- 视觉复核的四处疑似遮挡经滚动、DOM 边界和实际点击确认均为正常视口裁切：教练第三项可滚动完整显示并点击，管理抽屉正文独立滚动，中文和英语提交按钮在滚动末尾均高于底部导航。`/tmp/opencode/hs-study-ocr-visual-followup.py` 退出码 0，无需源码修正。

## 本次回滚基线

- 后端当前配置备份：`/var/backups/hs-study/ocr-20261122/release.conf`。
- 前端当前生效配置备份：`/var/backups/hs-study/ocr-20261122/study.conf`；生效文件为 `/etc/nginx/sites-enabled/study.conf`。
- 切换前数据库备份：`/var/backups/hs-study/ocr-20261122/study.dump`；SHA256 校验及 `pg_restore --list` 通过，未做恢复演练。
- 保留两端 `0.1.3-20261122-092253` 目录。后端继续使用该目录的既有 venv，不移动或复制其入口脚本。
- 失败时恢复本次两份配置备份，后端 daemon-reload／restart，前端 nginx 配置检查通过后 reload；本次没有迁移，无需数据库结构回退。

旧 `AI_WORKSPACE_HANDOFF.md` 中记录的 `.bak-20261122` 配置副本经核查已不存在，不能作为本次回滚依据。

## 线上验收限制

前端 `/`、`index.html` 与 `/assets/*` 都由现有 SSO 保护，匿名请求返回登录 302；这只能证明认证跳转保留，不能代替登录后的页面与资源加载验收。发布后应核对实际生效 root、index 与构建产物校验和，后端健康和 OpenAPI 使用源站本机地址验证。公网 API `/healthz` 与 `/openapi.json` 发布前返回 403，不用它们替代源站健康证据。

生产 `ai_providers` 当前为空；真实 OCR、批改及教练能力需要配置可用模型供应商。测试替身验证不代表生产模型已可用。
