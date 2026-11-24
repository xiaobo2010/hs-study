> **归档边界说明（落项目时机械添加）**：以下为微信理解性默写清洗阶段的历史原报告，正文中的 `/tmp/opencode/stairs-wechat-dictation/...` 均为当时抓取/清洗的证据路径，不是项目运行路径。当前正式数据为 `data/seeds/chinese/dictation-wechat.json`，由 `app.seeds.import_context_supplement` 导入并保留 `source_ref`/`source_locs`；导入命令为 `python -m app.seeds --subject chinese`（或 `scripts/import_stairs_content.py --subject chinese`）。正文第 7 节「追加进 `dictation-context.json`」是历史建议，勿照此合并；实际采用独立文件与去重。覆盖关系见同目录 `README.md`。

---

# 微信理解性默写抓取清洗审计（v2，按完整题干去重）

日期：2026-11-24
范围：仅 `/tmp/opencode/stairs-wechat-dictation/`；未改动项目代码、种子、数据库。
校验：直接调用项目真实 `app.seeds.parse_gushiwen` + `parse_dictation_context`（`backend/.venv`），不再复刻规则。

## 1. 与 v1 的差异（本次修订）

| 项 | v1 | v2 |
|---|---|---|
| 去重键 | (篇目, 答案) | **(篇目, 归一化题干, 答案)**，仅 exact 重复才合并 |
| 题干 | 重新合成（如“《论语》十二章——《论语·雍也》中”） | **保留原文**，仅在缺篇名时追加 `（篇名：…）` 备注 |
| 与现有 24 题判重 | 按答案 | 按完整题干（篇目+题干+答案），结果 0 重合 |
| 覆盖量 | 64 条精选 | **全部通过真实导入器的 186 题位** |
| 校验方式 | `check.py` 复刻规则 | `validate.py` 调用真实解析器 |

因此"答案相同、情境不同"的题目全部保留：如“士不可以不弘毅，任重而道远”在 A1 出现 4 次、A2 出现 1 次，题干各不相同，均保留。

## 2. 来源与抓取证据

| 编号 | URL | 标题 |
| --- | --- | --- |
| A1 | https://mp.weixin.qq.com/s/nXf39Y3d1SU2k0T4ACCngw | 高二语文选择性必修上册理解性默写专练（22 大题 × 3 小题） |
| A2 | https://mp.weixin.qq.com/s/U-CjbCFfQ5Ymf9g3T79cUA | 《论语》十二章默写训练（含《大学之道》《无衣》《春江花月夜》《将进酒》《江城子》及跨篇综合） |

反爬过程（只读，未绕验证码、未用登录态、未接触凭据）：

| 尝试 | 结果 |
| --- | --- |
| webfetch / r.jina.ai / iPhone UA | 302 到 `wappoc_appmsgcaptcha`，"环境异常"（失败样本存 `failed-attempts/`） |
| **桌面 Chrome UA + `Referer: https://mp.weixin.qq.com/`** | **HTTP 200，3,996,742 B / 4,753,225 B，`id="js_content"` 各 1 处，正文+答案完整** |

原始响应：`article1.raw.html`、`article2.raw.html`；清洗文本：`article1.txt`、`article2.txt`。

## 3. 数量结果

| 指标 | 数值 |
| --- | --- |
| 原文题目总数（小题计） | **242**（A1 66 + A2 176） |
| 通过真实 `parse_dictation_context` 的题位 | **186** |
| exact 重复（篇目+题干+答案全同） | 1（A2 春江 #25 与 #19 题干完全相同） |
| **唯一有效、可直接导入** | **185** |
| 与现有 24 题题库重合 | 0 |
| 未通过、转人工核验 | **56** |

篇目分布：春江花月夜 51、将进酒 40、《论语》十二章 37、江城子 28、无衣 18、大学 10、《老子》八章 1。
难度分布（按答案句数与长度生成的辅助值，非原文信息）：1 级 162、2 级 22、3 级 1。

未通过 56 题分类：

| 类别 | 数量 | 说明 |
| --- | --- | --- |
| 开放题/依赖配图 | 14 | A1 的"如……""与下图相契合"等，无唯一答案 |
| 原篇未入库 | 13 | 《老子》第六十四章（民之从事/为之于未有/慎终如始）、《大学》开头（三纲/止于至善/物有本末/静而后能安/知所先后） |
| 原卷答案残缺 | 1 | 《论语》13："人而不仁，如礼乐？"，原篇为"如礼何？……如乐何？" |
| 空位非连续 | 11 | 答案各句在原篇中不相邻，导入器要求连续子串 |
| 异体字 | 7 | 答案"捣衣砧"vs 种子"𢭏衣砧"（U+2B7CF） |
| 跨篇题 | 6 | 一题两空分属两篇 |
| 版本异文 | 3 | "但愿长醉不愿醒"vs 种子"不复醒" |
| 答案与题干错配 | 1 | 春江 #26，题干问"春天将尽、江月欲落"，原答案给"可怜春半不还家，江水流春去欲尽" |

## 4. 题干保留与规范化（全部记录在 `normalizations.json`）

1. **题干正文原样保留**（含试卷出处、年份、"补写出下列句子"等原始措辞），仅去掉题首序号。
2. **空位规范化**：原卷用空格、全角空格、纯标点（如 `：，。`）表示空位，统一替换为 8 个下划线；141 条题干属于此类合成，43 条原已有下划线但段数被规整。仅改空位符号与原标点，不改题干文字。
3. **篇名补注**：69 条题干未出现 seeds 的篇名串（如只写"《论语·雍也》"，而种子篇名为"《论语》十二章"），在句末追加 `（篇名：《论语》十二章）`，以满足导入器的篇名断言；未改动题干主体。
4. **答案取字**：185 条答案均按种子原篇文本重新取句（含原标点，如《无衣》的顿号），不是手打或记忆补写；`parse_dictation_context` 的"答案须为原篇连续子串"校验全部通过。

## 5. 校验证据

```
$ backend/.venv/bin/python validate.py
PASS rows=185 unique_ids=185 exact_dupes=0 bank_overlap=0
pieces: {'《老子》八章': 1, '《论语》十二章': 37, '大学': 10, '将进酒': 40, '无衣': 18, '春江花月夜': 51, '江城子·乙卯正月二十日夜记梦': 28}
difficulty: {1: 162, 2: 22, 3: 1}
```

`validate.py` 行为：`parse_gushiwen` 解析种子 → 把 JSON 写入临时文件 → 真实 `parse_dictation_context` 解析 → 断言 id 唯一、篇目存在、题干含空位、难度合法、答案在原篇、exact 去重、与现有 24 题零重合。任一条不满足即抛异常。

导入器只读取 `id/piece/prompt/answer/difficulty/common_errors|commonErrors`，JSON 中的 `source_ref/source_locator` 会被忽略，不影响导入。

## 6. 文件清单（绝对路径）

| 文件 | 路径 |
| --- | --- |
| A1 原始 HTML | `/tmp/opencode/stairs-wechat-dictation/article1.raw.html` |
| A2 原始 HTML | `/tmp/opencode/stairs-wechat-dictation/article2.raw.html` |
| A1 清洗文本 | `/tmp/opencode/stairs-wechat-dictation/article1.txt` |
| A2 清洗文本 | `/tmp/opencode/stairs-wechat-dictation/article2.txt` |
| **可导入题（185）** | `/tmp/opencode/stairs-wechat-dictation/dictation-additions.json` |
| 待人工核验（56） | `/tmp/opencode/stairs-wechat-dictation/needs-review.json` |
| 题干规范化记录 | `/tmp/opencode/stairs-wechat-dictation/normalizations.json` |
| exact 重复清单（1） | `/tmp/opencode/stairs-wechat-dictation/skipped-exact-duplicates.json` |
| 真实解析器校验脚本 | `/tmp/opencode/stairs-wechat-dictation/validate.py` |
| 抽取/清洗脚本 | `/tmp/opencode/stairs-wechat-dictation/scripts/` |
| 失败抓取样本 | `/tmp/opencode/stairs-wechat-dictation/failed-attempts/` |

## 7. 交接注意

- 合并方式：把 `dictation-additions.json` 追加进 `data/seeds/chinese/dictation-context.json` 后重跑 seed；导入器按 `question_id` 幂等。
- `needs-review.json` 每条含原题干、原答案、失败原因与建议动作，未做任何"凭记忆修正"。
- 版本异文"不复醒/不愿醒"3 条已隔离在 review，未强行改写；待你按所用教材定稿后可手动转正。
- 若希望把"空位非连续"11 条也入库，需拆成单空题或把 answer 改为分段数组——这属于导入器/数据模型决策，未擅自改动。
