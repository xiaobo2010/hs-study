# 拾级 0.2.0 发布记录

状态：实现及验证中。用户已授权完成验收后直接提交、推送与部署，并由代理确定 commit message。

## 本轮范围

- 作文快捷入口、六母题筛选、题面横幅、大纲模式说明、OCR 文案、分段导入、过渡段模板及内嵌 AI。
- Basic / Plus / Pro 三档与真实权益链路，`free` / `premium` / `ultra` 数据键；管理身份独立。账户每日、每月 AF 和空间计量。
- AF 默认额度来源跟踪，管理员覆盖与充值保持独立；组合兑换先同步档位默认额度再加 AF，事务原子提交。
- 数学题库网页扩充、Agent 直接抓取与下载、私有来源快照、AI 提取、私有候选、逐题校验差异及管理员明确写入。
- 数学正文排版、非官方估算难度来源、31 条经复核的数据补丁与 q16 原创矢量图。

## 关键边界

公开套餐以 `/account/plans` 返回值为来源。5× 表示请求频率，不是生成速度承诺。owner AF 不限但记录真实用量，存储仍有限；普通授权、组映射与兑换不能获得 owner。

新增默认配额标记 `budget_source=plan` / `budget_plan`。人工额度及 AF 充值为 override。旧 NULL 来源不凭数值猜测回填；只在明确档位 before→after 且旧值等于旧默认时接管。

网页和下载文件均视为待核对材料。直接抓取只允许公开 HTTP(S)，逐跳验证并固定公网 DNS 地址，保留 HTTPS 原主机验证；不携带登录凭证。原文件按账户私有保存，下载使用 attachment、nosniff 与 sandbox 响应头。网页脚本不执行，抓取题图不自动发布。

AI 只建立当前账户候选，不直接写公共题库，也不代填授权声明。学生可明确同意将候选及关联来源提交给站长；站长接收为自己账户的复核副本，接收不代表公开发布，仍需逐题校验并明确确认。默认未提交的草稿和来源保持私有。

网页入库需要真实来源/授权依据、严格题型契约、有效差异预览与 owner 明确确认；候选编辑或目标版本变化即使旧预览失效。上传文件绑定真实文件名/hash、明确来源类型与授权证据，不伪造网页 URL。写入保留 pending 与未知标记，整批冲突回滚并记录审计。

## 数据与迁移

- 生产原有 2022–2026 年 41 套、869 题，全部 pending。
- 31 条兼容旧应用的补丁已先行应用生产：补 1 条答案、30 条解析。apply updated=31，重放 skipped=31，仅目标行 version +1，其余 838 条不变。
- 补丁 SHA-256：`3eb779bd9665e8103b7c3d362ff91407be057410125ef412c49fcf47a36278c0`；生产缺答案 8，缺解析 1；图 ready/pending/missing 仍为 0/229/4。
- 869 条估算难度与 q16 两图整合候选必须等新契约、静态资源部署后另行演练和应用。题位启发式为低置信非官方估算，未做内容难度审校，不能满足 verified。
- 数据候选、hash、复核记录与图形证据位于 `data/seeds/math/gaokao/supplements/20261128/`，以清单为准；原审计与发行基线不变。
- Alembic 新 head `c9d1e5a7b3f2`，父级 `c4a7e1d9b260`；只新增 nullable `ai_quota.budget_source`、`budget_plan`，不回写旧数据。网页扩充复用 `LibraryResource`，没有新表。

## 验证记录

作文、账户、套餐和原数学显示的合并车道：前端旧范围 146 项通过；后端唯一初始失败是 ultra 插档后 owner 排序期望过时。原测试作者同步四档 `free/premium/ultra/owner = 0/1/2/3` 后，定向队列 `3 passed`，日志 `/tmp/opencode/hs-writing-plans-final-20261127/priority-recheck.log`。

最终前端新增/受影响纯逻辑 `62 passed` 与来源/候选 artifact `9 passed`；全量 vue-tsc 与生产 Vite 构建 exit 0，仅保留既有大分包警告。OCR 单快照错误归属收口后再次复跑：`frontend-last-tests.log` 62/62、`frontend-artifact-tests-final.log` 9/9、`vue-tsc-final4.log` 与 `vite-final4.log` 均 exit 0。

旧范围浏览器首轮 164/165，发现作文暂存中的空过渡句被过滤丢弃；修复为整批拒绝并保留全部暂存，最终构建定向复验导入18、首页18、内嵌AI21、账户62、数学30，共157/157。未受影响的六母题、题面阶段与迟到回复/跨账户证据沿用原轮。最终补拍的已加载首页、展开AI暂存面板、owner85%存储和超限告警均经独立视觉复核通过。

扩题工作台浏览器 final netmock 113/113：来源抓取/分页/固定私有下载、PDF/OCR失败保源、缺授权候选、人读答案解析与完整差异、owner确认回执、学生提交撤回与站长领取私有副本、跨账户404/迟到响应、409预览失效、Coach手动发送与artifact、个人空间深链、桌面/390px无溢出。页内fixture、服务器API命中0、外部请求0；不声称真实后端或付费模型验收。证据 `/tmp/opencode/hs-math-intake-browser-20261127/results.json` 与 `run-final6-20261128.log`。

独立视觉复核指出 OCR 错误跨卡、裸 LaTeX 选项和重复前缀，最终修复为错误按快照归属、选项安全KaTeX渲染、错误码统一映射。final 桌面/390px 10/10：仅失败图片卡一条错误，PDF/bin/ready为0；OCR成功清除自身错误。六张最新截图由独立observer逐张PASS，证据 `/tmp/opencode/hs-math-intake-browser-20261127/retake-settled-20261128.log` 与 `shots/RT-*`。扫描PDF无文字层需先截取页面再识别。

q16 生成与结构/几何检查通过；四张 390px / 高分辨率 PNG 独立视觉验收全部通过。SVG 最终 hash：题图 `0274dfcbc408065cf40202f77da78a21fde36be349b5534fb1f10eef5653bbf9`；解析图 `eae77efbd2c4616bc41166c273a03f55c92b7b85bcaf5faaa2112234c673f278`。

两机发布备份已完成：`/var/backups/hs-study/0.2.0-20261127-234553`。后端 dump 为 105,365,640 bytes，393 条 TOC；配置/基线归档、dump 可读与全部 SHA-256 校验通过。前端配置、dist 归档及逐文件校验通过。未执行整库恢复；venv 归档仍为符号链接，发布复用既有真实环境。

迁移预演在同一 PostgreSQL 18.7 的独立事务/schema 执行真实 `upgrade()`：复制现有 ai_quota 1 行，确认新增两列均 nullable、原行数和旧用量不变，公共 ai_quota 指纹未变；事务回滚后临时 schema 不存在，退出 0。证据 `/tmp/opencode/hs020-final/migration-pg-stage-root.log`。首次以 postgres 系统用户执行受限 venv 因目录不可搜索失败，改由 root 调用同一解释器完成预演，未变更权限或运行环境。

后端冻结覆盖 249 个互异用例全过：A web/coach/library 141/141；B math 非 support 100/100；support 最新代码 8/8。B 在 OCR 错误响应修复前采集，故采用随后针对该完整support文件的最终8项复验结果替代其旧版重合项，不双计。证据 `/tmp/opencode/hs020-final/backend-final-validation.json`、`backend-final-provenance.log`、`backend-support-final2.xml`。

测试中的 AI、OCR、搜索与下载使用受控响应；AI 提取经过 Gateway 计量路径但 provider 为 stub。不将隔离测试视为真实付费模型或生产 SSO 登录验证。未执行付费 AI 调用。

## 发布流程与回滚

沿用 `scripts/release/` 的 package、两机备份、prepare、staging 与 activate。提交前复核工作区和作者写域；提交推送后从干净工作树打包，`SOURCE.txt` 指向发布提交。备份验证后先验证迁移，再加载目标环境运行迁移并激活应用。前后端静态资源上线后才应用兼容该契约的数学整合候选。

代码回滚使用本次备份中的 `rollback-backend.sh` 与 `rollback-frontend.sh`。新增配额列可由旧代码忽略，默认保留前向 schema，不自动 downgrade 丢失来源数据。若已写入 estimated 数学记录，回退旧应用前需先按受控数据快照恢复相关数学字段；不能只回滚应用后假定旧契约仍兼容。

### 实际上线记录（2026-11-28）

应用发布提交 `555e21e81f8322be02b77b3511e805e264dbe655` 已通过 SSH 推送到 GitHub main；HTTPS remote 无可用交互凭证，随后用 SSH fetch 确认 origin/main 与本地一致。版本为 `0.2.0`，发布标识沿用两机 verified backup 的 `0.2.0-20261127-234553`。

提交前生成的 upload、prepared 和 staging 目录均先核对尚未激活，再改名保留为 `.precommit-555e21e`。从干净工作树重新打包，新 `SOURCE.txt` 为上述完整提交且 `dirty_files=0`；两机重新上传、校验并 prepare。后端隔离 staging health 正常、OpenAPI 0.2.0/159 路径，临时进程已停止；前端 staging/prepared 各 240 文件 manifest 全部通过。

生产 Alembic 已从 `c4a7e1d9b260` 升至 `c9d1e5a7b3f2`。首次应用账号执行因非表 owner 被 PostgreSQL 拒绝并回滚，确认旧 head 和新增列数量0后，改用现有数据库管理员连接执行相同迁移成功；两新增列 nullable，旧额度所有既有字段指纹不变，历史 provenance 保持 NULL。

后端 activate dry-run/apply 均 exit 0，服务 active/running，实际 cwd 为 `/opt/hs-study/releases/0.2.0-20261127-234553/backend`，返回版本 0.2.0。前端 activate dry-run/apply 均 exit 0，活动 root 为 `/www/study/prepared/0.2.0-20261127-234553/dist`；nginx 验证/reload 成功，SSO 与 PKI 配置保持一致，入口探针302。主 JS 和 q16 两张 SVG 经本机 HTTPS 实际请求均 HTTP 200 且 SHA256 与发布文件一致；未据此声称真实 SSO 业务登录或付费上游已验收。

证据目录 `/tmp/opencode/hs020-final/`：`package-committed.log`、`committed-package/SOURCE.txt`、`committed-prepare-*.log`、`migration-production.log`、`activate-backend-{dry,apply}.log`、`activate-frontend-{dry,apply}.log`、`production-static-js.json`、`deployed_static_verified.json`。两机回滚 state 保留于 `/var/backups/hs-study/0.2.0-20261127-234553`。

### 数学整合候选生产应用

候选 SHA256 `40d6921f404f052ca3e925897927d72d0ab489aa9d2a1a0f08fbb48f2ed2b716` 已在上述 release 上应用。隔离 SQLite 顺序复现 base869 → legacy31 → 同 revision editorial869，dry-run、不变检查、应用及重放全部 exit 0。同 revision 的来源 commit/content_hash 一致，未绕过 `target_drift`。

生产第一轮 dry-run 计划更新869、冲突0且已回滚；随后核验脚本发现 `prod-before.json` 被同名摘要覆盖，导致快照集合断言失败。该失败未触发生产数据写入。仅修复临时 check 脚本的摘要命名（`prod-before-summary.json`），更新 manifest SHA，保留失败脚本/基线证据后重新从 before 开始；所有逐行比较、版本增量和静态资源门禁保持原样。

最终 `prod-before`、`prod-dry`、`prod-apply`、`prod-replay` 均 exit 0。dry-run 后869行哈希/版本未变；实际 updated869、created0、skipped0，每行 version 恰好加1；重放 skipped869、changed0。只读事务内调用 ASGI 题库 API，41套及869个详情逐一通过（隔离可信身份覆写，不代表真实 SSO 登录）。869题全部保留 pending，难度全部为附来源的 estimated，分值仍未知；图状态 ready2 / pending227 / missing4。缺答案8题、缺解析1题继续保留未知。

最终证据 `/tmp/opencode/hs020-final/math-stage.log`、`math-prod-{before,dry,apply,replay}-final.log`、`math-control-manifest-verified.log`；远程控制脚本、哈希/版本快照及回执保留于 `/var/tmp/hs020-math-editorial-20261127-v1`。最终 check.py SHA256 `8d59b8feb2df6bbb38c9c108a75dd0942eab4db6755ec86d06221b9fc0768172`，importer 未改。应用发布包仍准确指向 `555e21e`；后续仅发布记录提交，无需重新部署应用。
