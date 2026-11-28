# 课件阅读、默写与写作复盘

本轮版本号保持 0.2.0。用户已授权验收后提交、推送；生产部署仍需单独明确批准。本文只记录本轮范围，其他交接文档中的历史发布授权不适用于本轮。

## 功能与接口

- 课件全屏阅读，AI 默认收起；桌面打开后各占半屏，窄屏通过页签切换。课件与板书支持渐绘、跳过和重播，尊重减少动态效果偏好。
- 原格式模式保留已有转换结果，阅读排版使用提取正文重排，提供三档字号。PPT/PPTX 沿用 LibreOffice → PDF → 图片的原貌转换路径；字体效果受转换环境字体可用性影响，不安装或导出嵌入字体。
- 新增 `GET /api/v1/courseware/{id}/outline`，页响应增加 `readingHtml`、`fontFamilies`、`headings`，元数据增加 `formatPreserved`、`hasFonts`。问答支持 `scope.pages`，读取范围总计最多十页，引用只接受实际发送片段中的原文。
- Coach 附加课件时只注入目录，使用 `read_courseware_pages` 按需取正文。工具同时校验本轮附件白名单与账户归属，正文预算为单次 12000 字、本轮 24000 字。
- 模型支持 `logoUrl`，仅接受解码后小于 128KiB 的 PNG/JPEG/WebP data URL。管理员可上传、预览和移除，模型选择器显示图片，缺图或加载失败回退默认图标。审计只记录格式和字节数。
- 模型新增迁移 `a4d8e2c7f901`，前序 `c9d1e5a7b3f2`，为 `ai_models` 增加可空 `logo_url`。Pillow 已存在于锁文件，本轮补为直接依赖。
- 一级导航和作文工作台移除素材库入口，素材保存及历史链接保持可用。每日一句和每日素材统一预览预算、行高及操作区对齐，允许展开全文。语文与数学题库不再展示库存总数，保留练习进度及分页。
- 片段修改和结构分析合并为 `recap` 写作复盘，旧 `rewrite`、`parse` 链接兼容。复盘支持 OCR、AI 结构导图与语言诊断、修改稿和素材保存，机械诊断作为辅助参考。结构图复用作文提纲组件。全屏作文退出统一为右上角，并保留退出前保存流程。
- 默写改为教材册次、古文/古诗词及篇目筛选。五册统编目录与课标模块分开处理，教材未覆盖篇目归课标拓展；版本来源及差异见教材目录交接。
- 套餐页改为 Basic 小苗、Plus 小树、Pro 大树；描述依次为“快速开始”“良好进阶”“卷王必备”。浮动与粒子限制在各自框内，无限 AF 显示紫色满条，用量数字加大加粗并置于深色面板；每日实际用量缺失时明确显示未知。
- 背词体验优化已完成：可调整学习计划，补进度反馈及词组字典序/随机背诵切换；最终范围与证据见 `WORD_STUDY_HANDOFF_20261128.md`。

## 已复核的定向证据

- 课件浏览器：`node /tmp/opencode/stairs-ui-check/courseware-acceptance.mjs`，13/13；报告 `/tmp/opencode/stairs-ui-check/courseware-acceptance-report.json`。覆盖真实 iframe 绘制、桌面半屏、390px 切换、动画、字号、排版切换和迟到响应。换文档选页清理追加 3/3，报告 `courseware-scope-fix-report.json`。
- Logo 浏览器：`node /tmp/opencode/hs-fixem-verify/model-logo.mjs`，9/9；API 桩 `model-logo-wire.mjs`，3/3。报告与截图在 `/tmp/opencode/hs-fixem-verify/shots/model-logo/`。
- Logo 后端：`HS_TEST_DB=/tmp/opencode/stairs-model-logo-lane.db .venv/bin/python -m pytest tests/test_ai_model_logo.py`，退出码 0，10 passed；日志 `/tmp/opencode/stairs-model-logo-final.log`。包含真实图片、持久化、移除、审计脱敏和迁移升降级。
- 写作复盘：`node /tmp/opencode/hs-recap-verify/verify.mjs`，退出码 0，14/14；报告 `verify-report.json`。覆盖草稿延迟迁移、OCR、素材保存、导图与语言诊断、旧链接、每日卡对齐及退出保存回调。
- 写作实 API 桩：`node /tmp/opencode/hs-recap-verify/verify-live.mjs`，退出码 0，2/2；报告 `verify-live-report.json`。已复核脚本与报告：真实发送链携带完整 2500 字正文和结构格式指令，请求不超过 4000 字，SSE 回复在本页呈现导图、诊断和修改稿。报告、日志及截图均位于 `/tmp/opencode/hs-recap-verify/`。
- 默写后端：`HS_TEST_DB=/tmp/opencode/stairs-dictation-lane.db .venv/bin/python -m pytest tests/test_dictation_catalog.py tests/test_dictation_queue.py tests/test_chinese_domain.py tests/test_seeds_import.py`，29 passed；日志 `/tmp/opencode/stairs-dictation-pytest.log`。覆盖 53/19 映射、体裁、目录顺序、真实路由组合筛选和分页、旧难度参数兼容。
- 默写浏览器：`node /tmp/opencode/stairs-dictation-browser/verify.mjs`，退出码 0，11/11；报告 `/tmp/opencode/stairs-dictation-browser/report.json`。已复核报告与 390px 截图：双筛选、目录选篇、切换后无旧题残留、无横向溢出，保留本轮成绩；筛选重载时设置面板驻留，开始按钮禁用。
- 套餐浏览器首轮：`node /tmp/opencode/hs-fixem-verify/plans-botanical.mjs`，退出码 0，16/16；报告 `/tmp/opencode/hs-fixem-verify/shots/plans-botanical/report.json`。已复核 owner 截图：每日/月均紫色满条，缺失每日实际用量显示未知，白色粗体大数字可读。覆盖亮暗主题、390px、动画极值裁剪、减少动态效果、兑换页共享组件。三卡目检发现 Pro 与 Plus 轮廓差异偏小，已交原设计车道强化大树树冠与分枝，最终视觉证据待补。

- 套餐大树复验：`node /tmp/opencode/hs-fixem-verify/plans-pro-tree-recheck.mjs`，退出码 0，5/5；报告 `/tmp/opencode/hs-fixem-verify/shots/plans-botanical/report-pro-tree.json`。已复核最终三卡截图：Pro 冠幅与分枝明显增大，标题及描述对齐，动画极值和减少动态效果检查通过。首轮大树视觉待补项已完成，AF 相关实现未变，沿用首轮证据。

- 背词：已复核 `docs/WORD_STUDY_HANDOFF_20261128.md`、API 保存路径、分类/排序 helper、桌面截图及浏览器日志。`mock-lane.mjs` 15/15、`real-lane.mjs` 12/12，均退出码 0；证据 `/tmp/opencode/hs-word-study-verify/`。计划仅经 `PUT /english/words/book` 保存，当前输入与本轮进度保留；词组可切字典序/随机，随机顺序本轮固定。纯函数与 API 定向测试 16 项、既有英语视图契约 3 项通过，复用该车道有效证据。

## 统一验收

- `VITE_USE_MOCK=false pnpm build`：退出码 0，包含 `vue-tsc --noEmit` 与 Vite 生产构建；日志 `/tmp/opencode/stairs-final-production-build.log`。存在 Mermaid/ELK 等大分包的 Vite 提示，构建成功。
- `bash /tmp/opencode/stairs-final-frontend-check.sh`：退出码 0，126 passed，0 failed；日志 `/tmp/opencode/stairs-final-frontend-check.log`。覆盖课件渐绘、写作复盘预算与草稿、每日卡、默写分类、套餐及既有作文流程。
- 自动检查统一入口 `bash scripts/test-frontend.sh`：退出码 0，42 个测试文件、382 passed、0 failed；最终复跑日志 `/tmp/opencode/stairs-final-ci-frontend-reviewed.log`。已复核编译异常拒绝逻辑及日志。push main / PR 自动运行后端 pytest、前端类型检查、完整前端测试、生产构建及部署审批模拟测试；工作流只读权限，不读取部署凭据。依赖及本地 Node 22 / CI Node 20、Python 3.14 / CI 3.12 的验证边界见 `CI_CHECKS.md`，远端实际运行仍待推送后确认。

- 课件及 Coach 后端联合回归：13 文件、208 passed、3 skipped，退出码 0；日志 `/tmp/opencode/stairs-courseware-lane-final.log`。最后页标题限长后重跑完整 `test_courseware.py`，25 passed、3 skipped，退出码 0；日志 `/tmp/opencode/stairs-courseware-lane-courseware-final.log`。另 3 项预算/实际发送引用定向复验通过。已复核标题 120 字限制、按 fragment 实长扣预算及无最终盲截断。
- Logo / 管理 AI / 默写联合回归：`HS_TEST_DB=/tmp/opencode/stairs-final-logo-dictation-admin.db .venv/bin/python -m pytest tests/test_ai_model_logo.py tests/test_admin_ai.py tests/test_admin_ai_binding.py tests/test_dictation_catalog.py tests/test_dictation_queue.py tests/test_chinese_domain.py tests/test_seeds_import.py -q`（cwd `backend`），59 项通过，退出码 0；日志 `/tmp/opencode/stairs-final-logo-dictation-admin.log`。与课件车道使用不同数据库。

课件 3 项跳过均因本机缺少 bubblewrap sandbox，真实 PPT/PPTX 转换尚待具备该环境时验证。上述浏览器 AI 结果使用本地演示或 HTTP 桩，不代表真实模型、真实手机相机或生产转换环境已经验收。

## 作文素材调研

调研未改动种子库。最终为 7 条可用素材候选、9 条待核、1 条删除，另有 9 道新增真题候选及 3 道现有占位题补全候选。报告 `/tmp/opencode/stairs-writing-research/report.md`，逐项来源与原文证据位于同目录 `evidence/`。争议伤亡数字未进入学生文本，真题来源区分实际全文与检索线索；候选状态不等同于人工审核通过。

## 自动部署与审批

`.github/workflows/deploy.yml` 仅接受 owner 在 main 上手动触发，并输入与事件一致的完整 SHA；重跑发起人也必须为 owner。部署前要求同 SHA 的 CI 及后端、前端、部署审批契约三个 job 均成功。普通 push / PR 只执行自动检查。

批准后流程自动上传同包、校验溯源、双机备份、独立准备与 staging、审计既有 venv 依赖、核验数据库备份并迁移、依次激活后端和前端。失败立即停止，不声称跨机或数据库事务回滚。详细配置、8 项 GitHub Secrets、输入及恢复边界见 `DEPLOY_CI.md`。

所有写车道冻结后，主代理执行 `bash scripts/release/tests/test-deploy-workflow.sh`，退出码 0，109 passed、0 failed；日志 `/tmp/opencode/stairs-deploy-reviewed.log`。已复核 manual-only、owner/SHA 门、SSH 参数、同版本发布、活动目录核对、迁移前 dump 非空校验。未配置远端 secrets，未真实 SSH 生产、未执行生产部署。

## 推送及远端 CI 收口

业务与工作流已提交 `84345a1` 并推送 main；CI 上下文修复提交为 `1b9a08f`。远端 run `46148753315` 的前端和部署审批契约 job 均成功；后端为 1353 passed、8 failed、16 skipped，失败归因为中文字体、后端 job 的 TypeScript 依赖缺失，以及沙箱测试受转换器安装状态影响。

对应修复为后端 CI 安装 `fonts-arphic-uming`、在仓库根按锁文件安装 Node 依赖，沙箱测试独立模拟转换器可用。PDF / 作文导出 / 前端表达式解析定向复跑 8 项通过，日志 `/tmp/opencode/stairs-ci-export-recheck.log`；沙箱及转换失败安全测试 2 项通过，日志 `/tmp/opencode/stairs-courseware-ci-fix.log`。均退出码 0，修复后远端终态待再次推送验证。
