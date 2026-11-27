# 作文 AI 与英语、数学修复整合验收

日期：2026-11-27。整合树：`omos/ai-essay-reliability`，基线提交 `f0f770c`。本文记录提交前验收，不表示已经上线。

## 范围

- 片段修改、语言升格接入现有 Coach 会话、模型和思考强度设置。规则结果作为参考；AI 修改稿先暂存，由用户明确采纳。
- 22 组议论文升格题面与词语、示例、解释和反例同步调整。内容复核见 `LANGUP_ARGUMENTATIVE_20261127.md`。
- API 客户端识别 SSO 重定向、会话失效、权限拒绝和网络错误。登录恢复由用户点击触发；普通 403 不提示重新登录。
- 英语单词作答区分同步成功、失败和等待状态，失败不宣称已经记录，不自动重试 POST。
- 数学题库页面与四类题型支持；空数据库显示尚未导入。数学题库导入只在隔离数据库验证。

## 已取得的证据

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 统一生产构建，包含 vue-tsc | 退出 0 | `/tmp/opencode/hs-unified-build-final.log` |
| 会话错配修复后的生产构建 | 作者执行退出 0；主代理检查产物并复测 | `/tmp/opencode/hs-ai-defect1-build.log` |
| AI、API、英语前端定向测试 | 37 通过，退出 0 | `/tmp/opencode/hs-unified-fe-node-test.log` |
| MathBank 前端定向测试 | 28 通过，退出 0 | `/tmp/opencode/hs-unified-math-fe-node.log` |
| 统一后端定向测试 | 236 通过、1 失败，退出 1；失败见下文 | `/tmp/opencode/hs-unified-backend.log` |
| 最新版本的唯一失败项定向复测 | 1 通过，退出 0 | `/tmp/opencode/hs-unified-golden-final.log` |
| 图引用数与唯一路径统计 | 2 通过，退出 0 | `/tmp/opencode/hs-final-counts-verify.log` |
| 发行脚本测试 | 作者报告 61 通过；主代理已检查日志 | `/tmp/opencode/hs-release-tests-pkgfix.log` |
| 会话匹配与异步预填定向测试 | 24 通过，退出 0，包含原 AI 测试 | `/tmp/opencode/hs-ai-defect1-main-tests.log` |
| 会话错配原缺陷复现 | 新建会话 2001、不加载旧会话 900；默认问题正确，历史消息 0；断言通过 | `/tmp/opencode/hs-ai-defect1-main-repro.log`、`/tmp/opencode/hs-ai-final-browser/repro.log` |
| 作文 AI 模拟响应浏览器流程最终复验 | 43/43 通过，退出 0，无确认缺陷；API 全部拦截 | `/tmp/opencode/hs-ai-browser-after-defect1.log` |

统一后端运行开始后，测试文件同步到了较新版本，导致该次运行加载的旧断言仍要求五张受限 PNG 存在。整合版本的测试允许审计图片缺失，存在时校验哈希，并验证发行副本的对应引用为 pending；该用例在最终版本上复测通过。不能将这两次执行描述为一次全绿的统一套件。

前端严格测试编译发现 MathBank 测试中两处 nullable detail 未显式收窄；补入非空断言后通过。临时编译目录运行时通过 `NODE_PATH` 使用已有 KaTeX。整合树的 `node_modules` 为指向 API 工作树既有依赖的忽略符号链接，不进入发布包。

## 数据与资源边界

- 不执行生产数学题库导入，不把 pending 题目升级为已审核。
- 源 JSONL SHA-256：`400e1ddf46e7b661e81236e6e5e79c11dc9eb63d8ab790fd7d214783c23844c9`，仅供审计。
- 发行 JSONL SHA-256：`487544f598ce9ff3782883ae4566a35d2d62663b8cf8954e4a11e22a7ef7881e`，869 条；与源数据只有五处 figure.status 从 ready 改为 pending。
- 清单按图引用计数，包含选项图：源数据为 5 ready、224 pending、4 missing；发行为 0 ready、229 pending、4 missing。去重图片路径数为 205，不得混用这两个口径。
- 五张 PDF 派生 PNG 的公开许可与独立复核证据未闭合，不进入 public 或 dist。审计记录中的 pass 不作为本轮验收依据。
- package.sh 精确排除审计源 JSONL，并检查发行 JSONL 存在；原始数学工作树保留。

## 发布前剩余事项

- AI 浏览器检查的三处输入失败确认为临时 harness 参数错位。独立复现发现的旧会话错配已修：作文评审必须精确匹配 source，context 不明的同名历史会话不复用；异步预填等待 context 和 loaded 就绪，且不覆盖用户输入。主代理重跑原复现及完整浏览器流程，最终 43/43 通过。
- 统计口径说明已按冻结 hash 同步并通过两项定向测试；最终文件集合已核对，无临时产物、PNG 或凭证文件。
- 用户已确认提交说明；发布沿用 0.1.9，以时间戳和提交 hash 区分。本次包含数学题库应用代码及隔离后的发行数据包，不执行生产题库导入；此前作文单独发布的范围说明不代表本次整合范围。
- 发布前实时核查：前后端当前活动版本均为 `0.1.9-20261127-064000`；后端 health 正常，OpenAPI 0.1.9、135 条路径。以此作为两机备份和回滚基线，后续备份、staging、激活结果另行记录。
- 未执行真实模型调用，不声称模型输出质量已经通过真实调用验证。

本记录截至提交前；提交、push、正式打包与部署结果以本轮发布记录为准。
