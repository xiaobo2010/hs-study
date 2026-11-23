# 学习资源、数学探究与模型接入

本轮目标：课件上传与 HTML 阅读、课件内 AI 问答、函数画板与科学计算器、个人空间统一管理，以及上游驱动的模型接入和计费配置。用户授权自主开发，禁止提交和部署。

最新授权覆盖上述初始限制：用户已明确要求完成后提交、push 并部署，由用户验收。拟发布 `0.1.4`；提交说明为 `feat: add learning resources, math workspace and reusable ink tools`。发布前完成验证、备份与独立实例核查，授权仅限本次拾级 APP 发布。

## 开发边界

- 保留开始前已有的缓存、字体、工作区标题及作文页面改动。
- 沿用项目绑定的 Open Design Claude 规范和现有组件体系。
- PPT 是上传解析来源；AI 不生成 PPT 文件。HTML 课件在隔离环境阅读。
- 所有个人资源按当前用户隔离，保存后可再次读取；AI 修改数学状态需展示并由用户应用。
- 不调用真实付费上游验证，不修改生产配置或数据库。

## 验证计划

| 主张 | 证据路径 | 验证责任 |
|---|---|---|
| 课件能够上传、转换、保存和读取 | 隔离测试库下的上传、权限、恶意 HTML、转换失败与读取测试 | 资源后端车道 |
| 课件问答使用当前课件与位置 | fake provider 捕获上下文，验证越权和失败计费 | 资源后端车道 |
| 数学表达式安全计算并可保存恢复 | 受限表达式单元测试、图像与状态往返、无效值处理 | 数学逻辑车道 |
| 模型明确绑定上游和价格 | fake upstream 的模型发现、绑定、能力与计费回归 | 模型后端车道 |
| 界面可用且契约一致 | Vue 类型检查、生产构建、桌面与窄屏浏览器 smoke | 设计车道与最终验收 |
| 既有功能不回归 | 最终统一运行项目 CI | 编排者 |

## 实施与验收记录

开发中；最终结果、命令和剩余边界在验收后补齐。

车道采用文件级互斥：设计师拥有 Vue 页面、路由和导航；资源车道拥有课件、个人资源、空间统计和对应新 API 文件；数学车道拥有安全数学逻辑与独立数学 AI 路由；模型车道拥有上游发现、模型绑定、能力与计费链路。`app/main.py` 与模型导出由编排者统一接线。

迁移顺序冻结为 `e4b7c2d8a901 → f1a2b3c4d501 → f1a2b3c4d502`，分别由资源和模型车道创建。车道测试各用独立 `HS_TEST_DB`，防止默认 SQLite 测试文件被并行重建。

课件转换使用已安装的 LibreOffice、pdftoppm、pdftotext，不引入转换包。图片型 HTML 保留视觉内容，逐页文本用于问答；引用需与源页文本匹配。数学建议由 AI 返回完整状态并经校验，用户点击应用后才替换画板或算式。

数学接口已接入 `POST /api/v1/math/lab/ask`。计算器支持 `deg`/`rad`，表达式采用递归下降解析，阶乘限制为 0–170，禁用用户代码执行；图形状态支持多函数、范围和颜色的序列化恢复。AI 可只返回解释，无需提出修改；有提议时返回完整状态。定向测试覆盖错误响应不扣费、模型与套餐门、请求状态透传、用户隔离及余额耗尽后的幂等重放。正切在极点处返回无定义，采样断开曲线；容差为 `|cos(radian)| ≤ 1e-12`。

已复核数学车道日志：

- `HS_TEST_DB=/tmp/opencode/hs-mathlab-lane-final.db .venv/bin/python -m pytest tests/test_math_lab.py -p no:cacheprovider`：9 passed，退出码 0。日志 `/tmp/opencode/hs-mathlab-final.log`。
- `./node_modules/.bin/tsc tests/frontend/math-lab.test.ts src/lib/math-lab.ts src/lib/math-expression.ts --outDir /tmp/opencode/hs-mathlab-fe-final-build --module commonjs --target es2022 --moduleResolution node --esModuleInterop --skipLibCheck`，随后 `node --test /tmp/opencode/hs-mathlab-fe-final-build/tests/frontend/math-lab.test.js`：12 passed，两步退出码均为 0。日志 `/tmp/opencode/hs-mathlab-frontend-final.log`。

上述证据为 SQLite、fake provider 和纯函数级别，尚不能证明真实上游或完整浏览器闭环可用。统一验收待其他车道收口。

资源模型、课件路由与个人空间路由已在应用入口注册，Alembic 元数据导入已接入。`/me/storage` 已改用包含 library 的统一统计，并返回 library 明细。通过 `app.openapi()['paths']` 确认 `/api/v1/me/library`、`/api/v1/courseware`、`/api/v1/math/lab/ask` 均存在，命令退出码 0。

资源代码复核追加修复：完整 HTML 的 meta/link 等 void 元素不能抑制后续正文；PPTX relationships 必须按 XML 属性解析以覆盖单引号和字符实体；既有资产和文本写入的空间检查必须包含 library 已用空间。修复与新增回归由原资源车道承担，完成前不把此前测试作为最终资源验收。

上述三项修复已完成并读取日志：`/tmp/opencode/hs-resource-final.log` 记录资源 30 项及既有空间/资产 29 项通过（退出码 0），另显式记录真实 PPTX/PPT 转换 2 项及六项针对回归通过。迁移日志 `/tmp/opencode/hs-resource-migration-final.log` 记录隔离 SQLite 升级到 `f1a2b3c4d501` 成功，确认 `library_resources`、`coursewares` 建表。

安全边界补充：legacy PPT 宏/外链扫描属于启发式，不能代替运行隔离。转换进程仍在补齐无网络、受限文件访问的沙箱路径；未通过隔离验证前，不把现有代理变量与 LibreOffice safe mode 描述为安全隔离。

转换沙箱现已落地：所有转换子进程使用 bwrap 网络/用户/PID 等命名空间、只读运行依赖与私有任务根，并通过 prlimit 限制资源；无法建立沙箱时返回 `courseware_sandbox_unavailable`，不回退至无隔离转换。已读取 `/tmp/opencode/hs-resource-sandbox-probe.log`，记录 `NETWORK_BLOCKED`、`SANDBOX_ISOLATION_OK`、退出码 0。实际 PPT/PPTX 转换在沙箱路径通过。

部署前提为 `bwrap`、`prlimit`、LibreOffice 和 Poppler（`pdfinfo/pdftotext/pdftoppm`），并允许用户与网络命名空间；本轮不安装生产依赖或更改生产权限。legacy PPT 检查仍是启发式，隔离不等于完整 OLE 宏分析。

个人资源下载已补齐 `GET /api/v1/me/library/{opaque}/download`，item/detail 返回同源 `downloadUrl`，支持本人资产和函数 SVG；跨用户返回 404，SVG 下载时再次净化，使用 attachment、nosniff 与隔离响应头。资源最终定向日志更新为 34 项及既有 29 项通过，另 6 项下载/真实转换/fail-closed、7 项针对回归通过（均退出码 0），日志 `/tmp/opencode/hs-resource-final.log`。这些子集含重复覆盖，不相加作为唯一测试总数。

模型车道最终日志已读取：`/tmp/opencode/hs-model-final.log`，覆盖模型管理、绑定/发现/路由、迁移、网关、套餐/配额/用量/密钥、OCR 及数学相关调用，共 144 passed，退出码 0（此前估算 97 项作废）。解绑模型保留上游名作为待绑定标记，实际调用拒绝环境或单上游回退，新增回归断言没有发出 HTTP 请求。

完整迁移证据 `/tmp/opencode/hs-model-migration-final.log`：隔离 SQLite 执行 `alembic upgrade head` 退出码 0，当前单 head 为 `f1a2b3c4d502`，确认模型绑定、上下文、能力与思考字段均已创建。尚未验证真实 PostgreSQL 和真实上游。

## 新增范围：笔记式手写与主题按钮

用户追加数学手写和后续黑板的多色笔、线宽、线型、几何图形、二维与极坐标系，以及平板笔压感支持；主题按钮改为圆形阴影并去除常驻边框。延续此前禁止提交、部署和后续打扰的边界。

绘图采用可复用矢量笔记文档：笔迹点保留压力与时间，图形和坐标系保留自身样式；渲染与 Vue 工具栏分离，支持撤销重做和序列化。压力仅对 pen 输入生效，鼠标和普通触摸有稳定回退；照片叠写和原有 AI 上传合成需保持。设计师负责工具栏、交互与主题按钮，数学逻辑车道负责笔记文档与 Canvas 渲染逻辑。

新增验收覆盖不同压力产生不同宽度、鼠标回退、图形/两种坐标系渲染、样式和文档往返、撤销重做、照片合成及桌面/平板/窄屏交互；真实平板硬件压感仍需与模拟 PointerEvent 证据区分。

用户明确要求共享组件必须实际用于数学手写。验收要求 `SolutionCanvas.vue` 与 `TeachingBlackboard.vue` 使用同一通用工具栏与画布组件，数学页保留 `exportPng`、`change`、`error` 契约，不以独立演示页代替集成。

绘图逻辑最终证据已读取：`/tmp/opencode/hs-ink-final.log`，使用项目 tsc 将 `tests/frontend/ink.test.ts` 与 `src/lib/ink.ts` 编译为 CommonJS 后运行 `node --test`，18 passed，编译与测试退出码均为 0。覆盖压力宽度、鼠标回退、文档坐标映射、两类坐标系、照片合成调用、历史、橡皮与序列化；另修正密采样虚线相位归零，按累计弧长推进 dash offset。该证据使用记录型 CanvasContext，真实像素及两个实际页面交互仍由设计车道验证。

用户通知 Designer 额度耗尽后，已取消原设计车道。编排者接管已有界面产物复核，机械修复与浏览器验证交由 fixer 沿用原视觉实现，不再调用 Designer。已确认 `SolutionCanvas.vue` 和 `TeachingBlackboard.vue` 均直接引用 `components/ink/InkCanvas.vue`；主题按钮已有圆形阴影样式。正在修复剩余类型/API 对接并完成浏览器验证。

后端写车道收口后，已启动一次隔离数据库全量 pytest：`HS_TEST_DB=/tmp/opencode/hs-unified-final.db .venv/bin/python -m pytest -o addopts='' -q`，日志 `/tmp/opencode/hs-unified-backend-final.log`；结果待完成通知。

发布准备已启动独立车道：两机配置与数据库备份、生产转换依赖安装、真实 systemd 加固条件下的沙箱验证及切换/回滚脚本准备。此阶段不切生产服务、不运行生产迁移，待最终代码与构建冻结后执行本次已授权发布。前端 Service Worker 缓存命名空间递增至 `hs-study-static-v2`，避免沿用旧静态缓存集合。

前端首轮验收日志已读取：`/tmp/opencode/hs-ws-ui-smoke.log` 记录数学页压感 2px→5px、PNG 导出 1600×1760、换照片/清空合成正确，黑板共用 InkCanvas 压感 3px→5px，以及 320px 无横向溢出；`/tmp/opencode/hs-ws-api-smoke.log` 记录个人空间列表/详情/下载、数学保存恢复、课件页问答和上游模型流程的 HTTP 桩闭环。该浏览器证据不代表真实上游调用或真实平板硬件。

`pnpm exec vue-tsc --noEmit` 与 `VITE_USE_MOCK=false pnpm build` 首轮退出码均为 0（日志 `/tmp/opencode/hs-ws-tsc2.log`、`/tmp/opencode/hs-ws-build-014.log`）。最后追加函数图完整 state 持久化，防止隐藏状态和自定义颜色丢失；该变更完成后重新验证受影响 API 和构建。

生产准备记录 `/tmp/opencode/hs-release-014/STATUS.json` 已复核：两机备份位于各自 `/var/backups/hs-study/0.1.4-20261123-215432/`，数据库备份完成临时库恢复演练。生产安装 LibreOffice/Poppler/CJK 字体后，复刻真实服务加固条件的独立 unit 成功转换 3 页 PPTX，验证无网络且运行目录只读；生产活动服务与 nginx 尚未切换。过程中发现标准 `ppt/printerSettings/printerSettings1.bin` 被通用 `.bin` 拒绝规则误杀，需严格放行标准打印设置路径并补真实原始文件转换回归，完成前不发布。

视觉复核追加最小修复：320px 工具栏改为换行确保笔工具始终可见；暗色笔色块增加可见外圈；个人空间统计明确数量语义与“存储详情”动作。无须为这些问题重做整体版式。

前端最终冻结：`/tmp/opencode/hs-ws-ui-smoke-fixes.log` 三组 UI 检查通过；`/tmp/opencode/hs-ws-api-smoke-state.log` 确认隐藏函数、自定义颜色与范围提交后恢复一致，资源/课件/模型桩闭环通过；`/tmp/opencode/hs-ws-build-014-ui-fixes.log` 显示 0.1.4 生产构建成功（含 vue-tsc）。工作区 `git diff --check` 退出码 0。本轮发布包含开始时保留的缓存与字体改动，详见已有独立文档，不覆盖其内容。

最后后端补丁已冻结：函数 payload 增加可选严格 state，要求表达式顺序和范围与兼容字段一致；PPTX 打印设置只放行精确标准路径，其他二进制、宏与嵌入对象仍拒绝。`/tmp/opencode/hs-plot-state-final.log` 记录 library 16 项、含原始标准打印设置真实转换等 5 项、state 定向 2 项和安全拒绝 3 项通过（子集存在重复）。已启动冻结后资源三套件联合复验，日志 `/tmp/opencode/hs-postfreeze-final.log`。

冻结后联合复验已完成并读取日志：`HS_TEST_DB=/tmp/opencode/hs-postfreeze-final.db .venv/bin/python -m pytest tests/test_library_api.py tests/test_courseware.py tests/test_library_storage_migration.py -o addopts='' -q`，38 passed，退出码 0，耗时 174.46 秒。全量后端结果与生产独立实例演练尚待收口。

生产独立演练已完成，已复核 `/tmp/opencode/hs-release-014/STATUS.json`：恢复快照从 36 表迁移到 38 表及 head `f1a2b3c4d502`，应用角色 CRUD/序列权限验证通过；8314 独立实例无真实模型 key、出站受限，健康与 OpenAPI 返回 200；原始含打印设置的 PPTX 在加固环境转换 3 页成功。准备 release 为 `0.1.4-20261123-215432`，尚未激活。

冻结发布产物：后端归档 SHA256 `ec6a62b5891d1850644b4b759b633d5689a217ba81710e4a0012be9923eabed3`，前端归档 `cf00c7c568b3cf421b3e24b2732096f5e63a26012d707b66263b2acd5ecace89`，前端 index `079bdda44062e9cbce3545e5b6e249435ba474ff91f22dcb3106a881e8f10f95`。源码与 dist 均在项目外归档，不纳入 git。

全量后端日志 `/tmp/opencode/hs-unified-backend-final.log` 已读取：758 passed、7 skipped、15 warnings，退出码 0，耗时 1910.35 秒。运行期间最后资源补丁另由冻结后 38 项联合复验覆盖；前端最终构建与浏览器证据保持有效。跳过项不视为通过，真实模型调用与真实平板硬件手感仍需受控验收。

## 发布记录

验证门满足，按用户授权开始提交、推送和生产迁移/切换；最终提交号与部署核查结果待发布后补记。
