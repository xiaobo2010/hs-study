# AI、共享资料与数学解答工作区

本轮已发布为 0.1.3（提交 `e6bbe51`，2026-11-22 部署到生产）。工作区包含上一轮累计学习统计和工作区改动，不能整包当作本轮新增。未调用真实付费模型。

## 功能边界

- 生成题目和素材默认可用、待人工复核。管理员保留或移除，AI 质量信号不能覆盖人工决定。移除后学生读取、作答和后续生成入口排除该内容，来源记忆同步退出检索。
- `/admin/references` 管理共享 RAG 正文和 PDF 原件，支持复核、版本冲突、预览、下载、索引重建。公共题库 JSON 管理仍在 `/admin/resources`，学生私有附件仍按原资产权限隔离。
- PDF 上传不会自动提取正文。AI 检索使用管理员输入或已有导入的正文，重建成功后才有可用向量索引。
- 头像旁主题按钮按亮色、暗色、自动循环；自动沿用设备本地 07:00–18:00 亮色规则。淡甲骨文背景只作用于装饰层。
- 音色偏好按中英文保存在当前设备，支持晓晓、云希、Aria、Guy。演示模式使用浏览器声音，无法保证等同云端音色。
- Coach 内部工具只允许资料检索、本人记忆检索／读取／保存、函数图和 Mermaid。公开 AI API 仍拒绝任意工具。个人记忆开关同时控制工具读写，自动保存的个人记忆可通过原记忆 API 删除。
- 上下文缓存是应用层缓存，按用户、会话、模型和数据修订隔离；不宣称提供供应商 token 前缀缓存。每次实际模型调用仍独立计费。
- 函数图来自受限表达式的本地数值绘制，可编辑、显隐、平移、缩放和导出 SVG。Mermaid 只开放 flowchart／mindmap，懒加载并隔离渲染，不执行任意模型代码。
- `/math/solve` 支持拍照、相册、空白手写和照片涂鸦，合成 PNG 经用户确认才上传。原图进入多模态评分请求；图片或题意不足返回空分数，不伪造评分。

## 数据与配置

- 新迁移链：`a8c2e6f4b1d9 → d9f3a7b2c6e1 → e4b7c2d8a901`，含共享文档／向量分片、人工复核字段和 PDF 文件表。
- SQLite 迁移可本地验证；PostgreSQL／pgvector 实例尚需发布前验证。当前生产没有应用本轮迁移。
- 视觉评分使用 `AI_OCR_VISION_MODEL`，未配置时沿用默认模型；必须选真实支持图片的模型及供应商。代码模型名称或供应商连通测试不证明视觉能力。
- 向量化和精排沿用现有 MEM 配置及独立服务，不因配置 Chat provider 自动可用。索引失败显示真实错误，可重试。
- Redis 有效时可共享上下文缓存；未配置时有界进程内存降级。跨副本生产配置仍需按现有部署规范核验。

## 验证证据

- 审核、记忆索引竞态、中英文入口及数学相关定向回归：141 passed。原始日志 `local-user-home/.local/share/opencode/shell/35017f718e6bc483c5bc880adef77e75d63b190d/sh_200c9bd6e001zjHGAQsg2gxATF.out`。
- 数学视觉评分：`/tmp/opencode/hs-study-math-solution-final.log`，31 passed；fake upstream 验证收到原始图片字节、用户隔离、三态结果、幂等和计费。
- TTS：`/tmp/opencode/hs-study-voice-final.log`，29 passed，包含云希白名单及透传。
- 共享资料、迁移、索引和公共资源联合回归：`/tmp/opencode/hs-study-reference-final.log`，42 passed。
- 前端整合构建：`/tmp/opencode/hs-study-platform-final-build.log`。Mermaid 懒加载分包存在体积提示，普通页面不会预载完整绘图库。
- 管理界面：`/tmp/opencode/hs-admin-references-smoke.mjs` 与 `hs-admin-references-smoke-result.json`；覆盖分页、复核、PDF、索引、冲突、失败恢复和窄屏导航。
- 图形：`/tmp/opencode/hs-study-artifact-smoke.mjs`、`hs-study-artifact-check/`；覆盖 SSE 图形、刷新恢复、安全拒绝、本地操作、函数断点和 320px。
- 手写页：`/tmp/opencode/hs-study-math-solve-smoke.mjs`；覆盖原图与笔迹合成、严格字符串资产 ID、预览确认、三态结果、重试、取消和离开。
- 外观与音色：`/tmp/opencode/hs-study-theme-voice-smoke.mjs`；档案浮钮修复：`/tmp/opencode/hs-study-profile-fab-smoke.mjs`。
- 最终前端快照：`node /tmp/opencode/hs-study-unified-smoke.mjs --url http://127.0.0.1:5593`，桌面和移动端共 10 项通过，覆盖首页、默写、英语、数学及教练 OCR。

真实手机相机、云端音质、生产模型的工具与视觉能力、真实向量服务以及生产迁移仍需受控验收；本地 HTTP stub 和 fake provider 结果不能代替这些服务的可用性结论。

## 生产发布记录（0.1.3，2026-11-22）

- 提交 `e6bbe51` 已推送到 `origin/main`。
- 数据库：迁移前备份 `/var/backups/hs-study/study-20261122T012253Z.dump`（含 sha256）；迁移由库属主 `postgres` 执行，应用角色 `hs_study` 不具备表属主权限，直接用应用账号会报 `must be owner of table`。库结构已到 `e4b7c2d8a901`（head），`reference_files` 已授予 `hs_study` 读写权限。
- 后端：`backend-host` 新 release `/opt/hs-study/releases/0.1.3-20261122-092253`，`hs-study.service` 的 `release.conf` 覆盖指向该目录，`/healthz` 返回 200，OpenAPI 版本为 0.1.3 并包含 `/admin/references*`、`/math/solutions/grade`、`/references/search`。回滚：恢复 `/etc/systemd/system/hs-study.service.d/release.conf.bak-20261122` 并重启。
- 前端：`frontend-host` 静态产物 `/www/study/prepared/0.1.3-20261122-092253/dist`，nginx `study.conf` root 已切换并 reload，回滚用 `study.conf.bak-20261122` 指回 0.1.2 目录。
- 生产数据现状：共享资料 2279 条，其中 2273 条 `quarantined + pending`、6 条 `active + pending`，向量分片 19554 条；共享资料检索只命中 active 且已建索引的条目，其余需管理员在 `/admin/references` 复核保留。
- 生产 AI 上游仍未配置（`ai_providers` 为空，启动日志提示「AI 上游未配置」），这是本次发布前就存在的状态：生成、批改、教练工具与手写评分等依赖模型的端点在生产不可用，需在运营台配置可用供应商后才会生效。
