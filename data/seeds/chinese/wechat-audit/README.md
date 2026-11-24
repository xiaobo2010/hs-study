# 微信理解性默写审计归档

本目录归档 2026-11-24 微信理解性默写抓取的审计材料，源工作区为 `/tmp/opencode/stairs-wechat-dictation/`。

## 文件

| 文件 | 说明 |
| --- | --- |
| `AUDIT.md` | 抓取、清洗、去重、校验与人工核验分类说明（原报告复制，顶部加归档边界说明） |
| `needs-review.json` | 56 条未通过真实解析器、转人工核验的题目及失败原因 |
| `normalizations.json` | 185 条可导入题的题干规范化记录 |
| `skipped-exact-duplicates.json` | 1 条 exact 重复题位记录 |

## 绝对路径说明

`AUDIT.md` 第 1 节与第 6 节出现的 `/tmp/opencode/stairs-wechat-dictation/...` 路径，是抓取当时的临时工作区与证据文件位置，不是项目内路径，也不是运行依赖。归档到本项目后，可导入题已复制为 `data/seeds/chinese/dictation-wechat.json`；审计材料位于本目录。原始 HTML 体积较大，未复制。

## 导入口径

- 仅导入通过真实 `app.seeds.parse_gushiwen` + `parse_dictation_context` 校验的 185 条；`needs-review.json` 中的 56 条不进入正式题库。
- 导入保留 `source_ref`（原文链接）与 `source_locs`/`source_locator`（题位定位）。
- 所有导入记录 `source_type="bank"`、`verification_status="pending"`；导入通过不代表事实审定。
- `AUDIT.md` 第 5 节「`source_ref/source_locator` 会被忽略」是抓取 lane 当时对旧导入器的判断；本项目导入器已保留这两个字段。`AUDIT.md` 第 7 节建议追加进 `dictation-context.json`；项目实际采用独立文件 `dictation-wechat.json`，按 `source_key` 与「篇目+归一化题干+答案」去重。
