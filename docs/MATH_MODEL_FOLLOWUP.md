# 模型配置与数学探究细节调整

本轮授权：完成后提交并 push，不部署。版本保持 `0.1.4`，生产继续运行上一提交。

范围：模型保存成功返回模型库存；发现并配置上游思考强度；仅恢复标题宋体；函数图复用笔记组件进行涂鸦并随资源保存恢复；扩展三角函数与底数／幂次双输入；科学计算器支持复数。

验证路径：模型发现使用本地 HTTP 元数据桩覆盖明确等级和未知等级，禁止以模型名字猜等级；浏览器验证保存成功跳转、失败留在表单。数学纯逻辑测试覆盖三角定义域、极点与复数运算，绘图保持实数坐标。资源 API 验证批注往返与非法数据拒绝。桌面及 320px 浏览器验证涂鸦、幂输入、字体和复数历史；最终执行生产构建与相关定向回归。

真实上游付费调用、生产部署和实体平板硬件测试不在本轮验证范围。

数学引擎初轮证据：`/tmp/opencode/hs-math-complex-test.log` 已读取，28 项通过、0 失败；`/tmp/opencode/hs-math-complex-tsc.log` 为定向 TypeScript 编译，退出码 0。覆盖 `i*i=-1`、`sqrt(-1)=i`、`(1+i)^2=2i`、隐式复数乘法、除零拒绝、实数绘图隔离及复数历史。界面与持久化收口后再运行最终联合验证。

批注契约：`payload.state.annotation` 为 760×440、version 1 的共享 `InkDocument`。服务端严格校验笔迹、图形、样式与数量，并限制批注 JSON 为 512KiB；旧资源不需要该字段。资源保存幂等指纹包含批注；数学 AI 问答接受该字段但不将笔迹送入模型。定向证据在 `/tmp/opencode/hs-annotation-backend.log`、`hs-annotation-mathlab.log`、`hs-annotation-frontend.log`，分别为资源 API 21 项、数学问答 9 项、前端批注 6 项通过。

模型发现与运行时定向回归 `/tmp/opencode/hs-ai-effort-targeted.log` 已复核，退出码 0。仅明确的 reasoning/thinking 等级元数据可生成档位，普通日志等级不误判；仅声明支持 reasoning 参数时显示等级未知。界面允许按上游文档手填档位，或明确使用上游默认思考设置；保存成功返回模型库存。

浏览器 HTTP 桩证据 `/tmp/opencode/hs-study-workspace-smoke/math-lane-real-smoke.log` 为 22/22，覆盖批注提交和恢复、AI 提议保留批注、SVG 内嵌笔迹、双输入幂函数、复数历史及 320px 无溢出。该日志中的“real”指前端关闭 mock 并发起 HTTP，不代表真实生产 API 或真实付费模型。

前端联合验证：使用 TypeScript 编译 `tests/frontend/*.test.ts` 至 `/tmp/opencode/hs-followup-final-tests`，再执行 `node --test`，57 项通过、0 失败，命令退出码 0；日志 `/tmp/opencode/hs-followup-final-frontend.log`。纯逻辑与批注契约在联合执行中保持兼容。

后端 SVG 清洗器允许严格 base64 内嵌位图 `<image>`，使透明笔迹图层经真实 API 保存与下载后保留；外部 HTTP、JavaScript 和 SVG data URI 被清除。`/tmp/opencode/hs-annotation-svg.log` 对应资源 API 23 项通过。最终受影响后端联合回归使用独立库，日志 `/tmp/opencode/hs-followup-final-backend.log`。

后端联合回归已读取：`HS_TEST_DB=/tmp/opencode/hs-followup-final-backend.db .venv/bin/python -m pytest tests/test_library_api.py tests/test_math_lab.py tests/test_admin_ai_binding.py tests/test_ai_model_routing.py tests/test_courseware.py -o addopts='' -q`，73 passed、2 warnings、退出码 0，165.36 秒。警告为既有 Starlette 弃用提示。

最终界面验证：`/tmp/opencode/hs-study-workspace-smoke/math-lane-smoke.log` 为 54/54，HTTP 桩模式 `math-lane-real-smoke.log` 为 22/22，退出码均为 0。320px 函数表达式输入框 190px，操作按钮移到第二行；计算器 `i`／退格／清空同行，计算独占一行且无文字折行。底数、幂次与页底 AI 按钮实际滚动后 hit-test 均可达，无须修改全局底栏留白。涂鸦模式修改窗口或函数显隐后底图更新，笔迹保留。

最终 `VITE_USE_MOCK=false pnpm build`（包含 vue-tsc）退出码 0，日志 `/tmp/opencode/hs-study-math-lane-build.log`。仅 display 字体栈移除楷体，body 等字体值未改。验证完成，按本轮授权提交并推送；未执行生产部署，版本保持 `0.1.4`。
