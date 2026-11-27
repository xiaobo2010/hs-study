# 高考数学题库发行隔离计划（fix-english-math lane）

日期：2026-11-27。仅记录发行/测试边界，不表示生产已导入，也不改动 `math-gaokao` 源工作树。

## 数据基线

- 源数据：`math-gaokao` lane 的 `data/seeds/math/gaokao/questions_20261123.jsonl`，869 条，SHA-256 `400e1ddf46e7b661e81236e6e5e79c11dc9eb63d8ab790fd7d214783c23844c9`，保持原样。**仅用于审计/来源对照，不是发行或生产导入输入。**
- 发行副本：`data/seeds/math/gaokao/release/questions_20261123_release.jsonl`，869 条，SHA-256 `487544f598ce9ff3782883ae4566a35d2d62663b8cf8954e4a11e22a7ef7881e`。**本轮唯一允许用于发行、以及未来经用户显式授权后 apply 的输入。** 与源数据深度比较仅 5 处差异，均为 `status: ready → pending`，未改答案、分值、审核状态或其他字段。
- 当前仓库不存在 879 条版本。若后续出现 879 条变体，不得直接覆盖 869 条发行副本：以独立 `dataset_revision`、独立 `source_key` 命名空间和独立临时库先做差异审计，确认多出的 10 条来源与版权后再决定是否进入发行集。

## 版权过滤

- 五张 PDF 派生 golden PNG 不进入公开构建：
  - `/math/figures/2024/new-1/q07_solution.png` `65e7264518045f5852a41fa92388abba59fc92eb2033272e61cd27cf7b8b488f`
  - `/math/figures/2024/new-1/q11_stem.png` `d8ea42e963e96756e435a974023b03f634c0ff77b15320c0cfc20c6f0eaede72`
  - `/math/figures/2024/new-1/q12_stem.png` `92053ebb63436e2f21ab5b742f1a3029068eb717ab167e61b89a75081fb1a7eb`
  - `/math/figures/2024/new-1/q17_solution.png` `9802a499b0a89733ec20372c954c841fc4157a12dab172519b64d5630c517d7d`
  - `/math/figures/2024/new-1/q17_stem.png` `e0e51d7d0af036f400c5439fec1eaba8062dbbd30cd77d5b848388a2dcc4b475`
- 发行副本把对应 5 个 figure 引用改为 `pending`，`public/math/figures/2024/new-1/` 不再包含这五张资源；`vite build` 产物按 SHA-256 与路径双重检查均无命中。
- `math-gaokao` 源工作树保留原图与 ready 证据，本 lane 不修改、不移动、不覆盖。

## 环境隔离

- 测试库：`/tmp/opencode/hs-fixem-verify/db/math-fixem-*.db`，每次新建。
- 建表：先在 `backend/` 执行 `alembic upgrade head`，后端以 `SCHEMA_AUTO_CREATE=false` 启动，禁止 `create_all` 冒充迁移。
- 导入：只使用发行副本，`--apply --confirm-revision 20261123`；第一次 created 869，第二次 skipped 869，证明幂等。
- 端口：API `8388`、Web `4238`，与既有 math harness 的 `8378/4228` 隔离。
- 不连接生产数据库、不读取生产环境变量、不调用 AI 上游。

## 发布边界

- 本轮未获生产数据导入授权，因此没有向任何生产库写入。
- 正式发布前需主代理确认：发行副本 hash、五张资源过滤证明、Alembic head、869 条导入报告和浏览器验收日志。
- 任何“879 条完整题库”说法都不成立；当前发行/测试基线是 869 条，其中 190 条带复核标记、9 条答案未知、31 条缺解析，全部 `verification_status=pending`。
