# 背单词（WordsView）体验重做 · 交接 2026-11-28

写域：`src/views/english/WordsView.vue`、`src/components/words/*`、`src/lib/wordStudy.ts`、`src/api/english.ts`（仅 words 段）、`src/mock/english.ts`（仅 words 段）、`tests/frontend/word*.test.ts`。未触碰 account/chinese/coach 与其它英语练习/写作；`tests/frontend/english-view-contract.test.ts` 未改动且继续通过。无后端改动、无新增依赖、无提交。

## 一、设计取向（百词斩标准的提炼，不逐像素抄）

- **清晰每日目标**：顶部深色目标面板（借 account 配额的视觉原则：深色底、白粗大数字、粗条形进度），刻意分成两块并写明区别：
  - 「本轮词单」X / Y + 进度条 + 新词/复习计数（本轮 = 这次取到的词单）；
  - 「每日计划」每日新词目标 N 个/天 + 今天练过 W 个词（来自 `GET /api/v1/today/tasks` 的 `activity.today.words`，即今日任一 attempt 的去重词数，文案写明"含复习，去重"）。
  - 不伪造"今日新词完成度"（后端无该统计）；每日块只给目标与事实数字，不做假进度条。
- **认词 / 回忆 / 拼写 三步反馈**：认词步改为显式自评「认识，进入回忆」/「不认识，看词义」，映射到原 `recognize` 提交（认识 = 记住）；回忆步保留四选一并支持数字键 1-4 快选（`aria-keyshortcuts`）；拼写步保留答案模糊/显示、逐字反馈、错误可见。真实 attempt 提交、失败可见、TTS（SpeakButton + 浏览器朗读兜底）、AI 助记、空态、登录态全部保留。
- **可调学习计划**：右侧「学习计划」卡（折叠）：词书单选（`GET /english/words/books`）+ 每日新词目标 0/5/10/20/30/50/100（0 = 只复习）+ 词书进度（`GET /api/v1/profile/stats` 的 `wordsMastered/wordsTarget`）。

## 二、接口对齐事实（只读侦察 + explorer 核对）

- 计划读取：`GET /api/v1/profile` → `subjectScopes.english.{wordBook, dailyNewWords}`，默认 20（`src/lib/wordStudy.ts` 的 `parseWordPlan`）。
- 计划保存：`PUT /api/v1/english/words/book`，body `{bookId, dailyNewWords}`；**不** PUT /profile 整体覆盖（测试锁定）。
- 队列：`GET /english/words/queue?limit=N`（本次最小扩展：`fetchWordSession({ limit })`，limit 钳制 1..100）。映射：`limit = queueLimitForPlan(每日新词目标)`：0 → 20（只复习轮），>0 → 目标数本身（先到期复习、后补新词）。文案明确"一轮最多取目标数个词，学完可刷新再取下一批"，不声称一次拿全当日计划。保存计划不重拉队列（queue 无 cursor 时会占新词配额，避免统计性重复拉取）。
- attempt：`POST /english/words/attempt` 三阶段各一次；失败计入 `attemptStats.failed`、横幅可见、不自动重发（契约测试原文保留：失败/未同步不得写成"已记录"，登录失效只给"重新登录"）。

## 三、词组与顺序（对应"词组能随机打乱、字典序/随机可切"）

- **词组分类**（`entryKind`，规则显式且对 vocab-3500 全量核对，无后端 kind 字段）：
  1. 单 token → 单词；2. 含 `=` 或 `/`（别名行，如 `exam = examination`）→ 单词；3. 释义含变形标记【一般现在/过去式/过去分词/第三人称单数/单数 复数/比较级/最高级】→ 单词；4. 含 `modal` token 或双 token 且尾 token 为单字母（`could modal`、`turning n`）→ 单词；5. 双 token 共享 ≥6 字符前缀（`ambassador ambassadress`）→ 单词；6. ≥3 token 首字母全同（`wake woke woken`、`teach taught taught` 无标记变形列举）→ 单词；其余多词词目 → 词组（如 `hide and seek`、`chain store`（【空格符号】不误判）、`Lost & Found`）。
- **拼写**：词组必须拼完整短语（仅大小写/空白/NFKC 宽松）；变形列举与别名行接受原形（`wake` 判对 `wake woke woken`，`exam` 判对 `exam = examination`），测试覆盖。
- **顺序**：`词单（服务端序）/ 字典序 / 随机` 三段切换 + 随机模式下「打乱一次」。随机为 Fisher-Yates，置换存在状态里（`orderIds` ref），渲染不重排、本轮内稳定；切顺序/打乱保留当前词、已提交进度（按 wordId 的 drafts/attemptResults）和正在输入的拼写（逐词 draft）。筛选「全部/单词/词组」同理，隐藏当前词时才移动到下一个未完成词。
- 本轮词表（右栏）显示当前顺序，可点击跳词（已完成标记保留）；完成词可回看/重练。

## 四、计划生效语义（"保护当前练习、明确何时生效"）

保存成功文案固定为："计划已保存：每日新词目标 N 个。本轮词单不变，下一轮生效。"，并提供显式按钮「刷新词单，按新计划开始下一轮」（唯一会重建本轮的入口，按钮文案即警告）；保存路径不调用 load/resetAll（测试锁定）。mock 模式计划存 `localStorage['hs-word-plan']`（仅演示）；真实模式纯接口。

## 五、验证证据（命令、退出码、日志、截图）

日志目录：`/tmp/opencode/hs-word-study-verify/`；截图：`shots/mock/`、`shots/real/`。复用 `/tmp/opencode/hs-fixem-verify/browser.mjs`；5198（mock dev）与 5199（real + fixture 8310）为既有进程，未重复起服务。无付费调用（TTS/AI 按钮仅断言存在，未点击）。

1. 类型检查：`./node_modules/.bin/vue-tsc --noEmit` → exit 0。
2. focused 测试编译：`./node_modules/.bin/tsc tests/frontend/word-study.test.ts tests/frontend/word-api-contract.test.ts tests/frontend/english-view-contract.test.ts src/lib/wordStudy.ts /tmp/opencode/hs-word-study-verify/vue-shim.d.ts --outDir /tmp/opencode/hs-word-study-verify/tests-build --module commonjs --target es2022 --moduleResolution node --esModuleInterop --skipLibCheck` → exit 0（日志 `tsc-tests.log`；vue-shim 仅为 mock/types 对 xiaobo-ui 的 `.vue` 类型引用，放在 /tmp，未进仓库）。
3. `node --test .../word-study.test.js .../word-api-contract.test.js` → exit 0，16 passed / 0 failed（`node-test-words.log`）。
4. 契约回归 `node --test .../english-view-contract.test.js` → exit 0，3 passed / 0 failed（`node-test-contract.log`，原文件未改）。
5. mock 车道 `node /tmp/opencode/hs-word-study-verify/mock-lane.mjs`（5198）→ exit 0，15/15 PASS（`mock-lane.log`）：加载/分类计数（全部 20、单词 17、词组 3，变形列举不误判）、三步反馈与数字键、切顺序不丢输入与当前词、随机稳定 + 打乱一次才变、词组筛选与完整短语拼写、进度条推进、计划保存（含 localStorage 断言）、词组筛选下完成本轮出现完成页、深浅主题选中控件对比度（WCAG 比值 ≥2.5 实测）、控制台无报错、390 无横向溢出、reduced-motion 正常。
6. real 桩车道 `node /tmp/opencode/hs-word-study-verify/real-lane.mjs`（5199 + CDP Fetch 路由桩）→ exit 0，12/12 PASS（`real-lane.log`）：队列带 `?limit=30`（计划 30）→ 刷新后 `?limit=50`、计划保存走 `PUT /english/words/book` body `{bookId:'gaokao-3500', dailyNewWords:50}` 且 0 次 PUT /profile、保存不重拉队列且拼写输入/当前词保留、attempt 三阶段 body（`wordId` 数字、`stage` recognize/recall/spell、`durationS`）、词组完整短语 + 变形认原形、同步失败横幅（1 次）且 700ms 内无自动重发、随机稳定/字典序切换不丢输入、队列 500 后「重新加载」恢复、401 出「重新登录」、空态保留、390 可用、控制台无报错。

关键截图：`shots/mock/desktop-overview.png`、`desktop-plan-saved.png`、`desktop-summary.png`、`mobile-390-overview.png`、`light-plan-open.png`、`reduced-motion-overview.png`；`shots/real/desktop-attempt-error.png`、`desktop-plan-saved.png`、`desktop-empty.png`、`mobile-390-overview.png`。

## 六、已知取舍与后续

- attempt 失败横幅插入在工具条与内容之间，出现瞬间会下推布局一次（aria-live 可见性优先；极端手速下可能让紧随的点击偏移，浏览器车道已用稳定时序覆盖）。如要消除可把横幅挪到卡片内或预留高度。
- 同词多阶段提交时，同步失败后词卡下方仍显示该词最近一次**成功**同步的复习提示（attemptHint），与红色横幅并存；语义是"部分同步"，未改契约文案。
- 词表数据存在 `come came come`、`exam = examination` 等列举/别名词目：分类按上述规则显式处理，拼写接受原形；若后续数据清洗出独立词组 kind 字段，可直接替换 `entryKind`。
- 「每日练词 W」用的是 today 包的去重词数，round 完成时刷新一次（`force`），不做逐 attempt 拉取。
- 主代理最终 build 复核：`pnpm build`（vue-tsc + vite build）我已跑过 vue-tsc；`VITE_USE_MOCK=false npx vite build --mode production` 留给主代理按既有发布流程执行。
