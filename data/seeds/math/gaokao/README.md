# 高考数学公共题库数据契约

状态：**审计数据契约 + 受控导入器 + 869 条规范化数据**。本目录数据**没有写入生产库**。
`questions_20261123.jsonl` 只用于审计与来源对照，**不是发行或生产导入输入**；
`release/questions_20261123_release.jsonl` 是本轮唯一允许用于发行、以及将来经用户
显式授权后 apply 的 869 数据集。两份文件的差异见第 6、9 节与
`docs/MATH_BANK_RELEASE_ISOLATION_20261127.md`。自动化测试使用自建合成
fixture（`paper=fixture`），不把 fixture 冒充真题。

## 1. 文件与职责

| 文件 | 作用 |
|---|---|
| `backend/app/schemas/math_bank.py` | 严格 Pydantic 数据契约、LaTeX 归一化、`content_hash` 计算 |
| `data/seeds/math/gaokao/schema.json` | 由上述模型生成的 JSON Schema（draft 2020-12） |
| `data/seeds/math/gaokao/questions_20261123.jsonl` | **仅审计**：869 条源规范化题目（revision `20261123`），不是发行/导入输入 |
| `data/seeds/math/gaokao/release/questions_20261123_release.jsonl` | **唯一发行/授权 apply 输入**：869 条，5 条受限图引用为 `pending`，图片不随包 |
| `data/seeds/math/gaokao/manifest.json` | 源数据记录数、题型计数、文件 SHA-256、来源与许可；含发行边界说明 |
| `data/seeds/math/gaokao/release/manifest.release.json` | 发行副本清单；`figures.ready=0`，受限图片已移除 |
| `data/seeds/math/gaokao/golden-figures.json` | 5 张 2024 新高考 I 卷 golden 图的 crop/page/sourcehash/observer 记录；仅审计，不是发布素材 |
| `data/seeds/math/gaokao/ATTRIBUTION.md` | 来源、源/发行差异、修改说明与署名要求 |
| `scripts/import_math_gaokao.py` | JSONL/JSON 受控导入器（含中间层适配器） |
| `backend/tests/test_math_gaokao_import.py` | 四类题、图像选项、重复题、869 dry-run/apply、幂等与漂移测试 |

本契约只描述“导入前的公共题库记录”，不改 `ContentItem` 表结构，不改
`math_answers.py`、`app/seeds.py`、现有 API 或前端。

## 2. 输入格式与适配器

导入器接受三种输入：

- **发行默认输入**：`release/questions_20261123_release.jsonl`（已符合契约，每行一个题目对象）。
- `.jsonl` / `.ndjson`：每行一个题目对象；空行忽略。
- `.json`：题目对象数组，或 `{"revision": "...", "questions": [...]}`。

`questions_20261123.jsonl` 与中间层清洗文件只用于审计、差异核对和适配器测试，
不得作为发行或生产 apply 输入。中间层路径（含 `question_type` 和 `stem_latex`）
仅用于历史审计回归，导入器仍会先转换为本契约再校验。适配器负责：

- `question_type` → `stem.question_format`；
- `single_choice` / `multiple_choice` / `fill_blank` / `solution` 答案 → `single` / `multiple` / `fill` / `solution`；
- 中文 section → 规范化 `section`，并保留 `section_label`；
- 原始 LaTeX、来源文件、file hash、URL、许可、`duplicate_of` 等证据字段；
- 中间层没有分值/难度证据时，写入 `max_score=null, rule_known=false` 与
  `difficulty=null, difficulty_status="unmapped"`，不填占位值。

中间层没有 revision 时，可用 `--revision 20261123` 指定。

## 3. 记录骨架

```json
{
  "source_key": "gaokao-math:2024:new-1:q07",
  "subject": "math",
  "kind": "exercise",
  "source_type": "bank",
  "created_by": null,
  "difficulty": null,
  "verification_status": "pending",
  "verification_approved": false,
  "stem": {
    "question_format": "single_choice",
    "title": "2024 新高考 I 卷 第 7 题",
    "text": "当 \\(x\\in[0,2\\pi]\\) 时，曲线 ...（\\quad）",
    "raw_text": "原始 LaTeX（如有）",
    "answer_mention": "解析末尾提到的答案（仅证据，非标准答案）",
    "options": [
      {"key": "A", "text": "\\(3\\)"},
      {"key": "B", "text": "\\(4\\)"},
      {"key": "C", "text": "\\(6\\)"},
      {"key": "D", "text": "\\(8\\)"}
    ],
    "blank_count": 0,
    "subquestion_count": 0,
    "figures": [
      {
        "path": "/math/figures/pending/gaokao-math/2024/new-1/q07/stem_1.svg",
        "alt": "题图：img_repaint/2024/new_gaokao_paper_1/q7_fig1.tex",
        "status": "pending",
        "source_ref": "img_repaint/2024/new_gaokao_paper_1/q7_fig1.tex",
        "kind": "tikz",
        "sha256": "..."
      }
    ],
    "source": {
      "year": 2024,
      "paper": "new-1",
      "number": 7,
      "section": "single_choice",
      "section_label": "单选题",
      "paper_name": "2024年新高考I卷",
      "elective": false,
      "revision": "20261123",
      "repo_commit": "eb6a0f156948155093f0cc2e5344e03bbb764856",
      "license": "CC BY-SA 4.0",
      "content_hash": "sha256:...",
      "source_content_hash": "sha256:...",
      "repo": "https://github.com/DxAThing/Gaokao-Math-Problems-Compilation",
      "upstream": "https://github.com/deekur/gaokaomath",
      "upstream_license": "CC BY 4.0",
      "file": "content/2024/new_gaokao_paper_1.tex",
      "file_sha256": "...",
      "url": "https://raw.githubusercontent.com/...",
      "scope_note": "",
      "duplicate_of": null
    },
    "scoring": {"max_score": null, "rule_known": false, "strategy": "all_or_nothing"},
    "difficulty_status": "unmapped",
    "needs_review": true,
    "warnings": []
  },
  "answer": {"kind": "single", "value": "C", "raw_latex": "C", "final_answer_mention": "C"},
  "explanation": {
    "text": null,
    "solution_latex": "设 \\(h(x)=...\\)",
    "raw_solution_latex": "原始解析 LaTeX",
    "final_answer_mention": null,
    "figures": []
  },
  "knowledge_point_ids": []
}
```

`created_by` 只能是 `null`：公共题不绑定任何用户。`subject` 固定
`math`，`kind` 复用现有数学题 kind `exercise`，`source_type` 固定 `bank`。

## 4. 稳定 source_key

```
gaokao-math:{year}:{paper}:q{number:02d}
```

- `year` 与 `stem.source.year` 一致；
- `paper` 使用小写、连字符形式，如 `new-1`、`national-2`、`beijing`、`shanghai-spring`；
- `number` 为两位题号，必须与 `stem.source.number` 一致；
- 选考题允许后缀 `a` / `b`，如 `gaokao-math:2022:national-a-sci:q22a`。

同一批次内 `source_key` 必须唯一。重复运行同一数据集必须幂等，行 ID 保持不变。
重复题（同题多卷）保留独立 `source_key`，用 `stem.source.duplicate_of`
记录重复关系，并标 `needs_review=true`；不合并、不删除。

## 5. 四类题型

| `question_format` | 选项/空位 | `answer` 形状 | 评分策略 |
|---|---|---|---|
| `single_choice` | 必须 A/B/C/D 四项，`blank_count=0` | `{"kind":"single","value":"C"}` | `all_or_nothing` |
| `multiple_choice` | 必须 A/B/C/D 四项，`blank_count=0` | `{"kind":"multiple","values":["B","C"]}`（导入时排序去重） | `partial_credit` |
| `fill_blank` | 无选项，`blank_count>=1` | `{"kind":"fill","blanks":[["1"],["15","15.0"]]}`，外层长度等于 `blank_count` | `per_blank` 或 `all_or_nothing` |
| `solution` | 无选项，`blank_count=0` | `{"kind":"solution","final":null,"subanswers":[...]}` | `rubric` 或 `manual` |

规则：

- 答案未知时写 `"answer": null`（或对应 `value`/`values`/`blanks` 为 `null`），
  同时必须 `stem.needs_review = true`。
- 解析未知时 `explanation` 可以为 `null`，同样必须 `needs_review = true`。
- **不从解析末尾自动补答案**。解析中的 `final_answer_mention` 只作为证据保留：
  有 `answer` 对象时放在 `answer.final_answer_mention`；没有标准答案时放在
  `stem.answer_mention`（例如 2025 北京 q15 的 `BC`），不会自动写入
  `answer.value` 或 `solution.final`。
- 大题 `final` 允许为 `null`：有参考解析即可，不强迫编造标准最终值。
- 填空题每个空是一个“可接受答案数组”，按空顺序排列；不同空之间不能错位。
- 选择题选项文本重复时，pending 记录允许导入，但必须
  `needs_review=true` 且 `warnings` 含 `duplicate_option_text`；
  这种题禁止 `verified`。源缺陷不会被静默修改或丢弃。

### 图像选项

图片选项不使用 `[图A]` 占位。`options[].text` 可以为 `null`，
但 `options[].figure` 必须存在，并保留：

```json
{
  "key": "A",
  "text": null,
  "raw_text": null,
  "figure": {
    "path": "/math/figures/pending/gaokao-math/2022/national-a-li/q07/choice_A_1.svg",
    "alt": "choice_A：img_repaint/2022/national_paper_a_liberal/q7_optA.tex",
    "status": "pending",
    "source_ref": "img_repaint/2022/national_paper_a_liberal/q7_optA.tex",
    "kind": "unknown",
    "sha256": null
  }
}
```

## 6. 分值、评分策略与图形

`stem.scoring` 逐题必填：

```json
{"max_score": 5, "rule_known": true, "strategy": "all_or_nothing"}
```

没有逐题分值证据时：

```json
{"max_score": null, "rule_known": false, "strategy": "all_or_nothing"}
```

`rule_known` 必须与 `max_score` 一致：`max_score=null` ⇔ `rule_known=false`。
`partial_credit` 在 `rule_known=true` 时必须给出完整且互斥的一组键：

- `full` / `partial` / `zero`，或
- `all_correct` / `partial_no_wrong` / `any_wrong`。

约束：满分键 == `max_score`，错选键 == `0`，部分键在 `0..max_score`；
混合键、缺键或非有限数值（NaN/Inf）不允许冒称 `rule_known=true`。
未知规则仍用 `max_score=null, rule_known=false, partial_rule=null`。

```json
{"max_score": 5, "rule_known": true, "strategy": "partial_credit", "partial_rule": {"full": 5, "partial": 2, "zero": 0}}
```

难度：

- `difficulty` 为 `int|null`；
- `stem.difficulty_status` 为 `provided` / `unmapped`；
- 未知难度用 `difficulty=null, difficulty_status="unmapped"`。
- `ContentItem.difficulty` 是非空列，导入器对未知难度只写技术默认 `1`；
  **API/UI 必须检查 `stem.difficulty_status`，不得把技术默认值展示为事实难度**。

图形分别放在 `stem.figures`（题图）、`explanation.figures`（解析图）和
`options[].figure`（图像选项）。路径必须是 `/math/figures/` 下的静态资源，
禁止 `..`。`status` 为 `ready` / `pending` / `missing`；未就绪的图不阻塞
文本题导入，但应标 `needs_review` 并在审核时补齐。

图数统计口径：递归遍历每条 JSONL，计入 `stem.figures`、`stem.options[].figure`、
`explanation.figures` 以及子题中任意层级的图引用。按此口径，20261123 批次共
233 条引用 = 128 题图 + 28 图像选项 + 77 解析图；源数据 `ready/pending/missing`
为 5/224/4，发行副本为 0/229/4（5 张 golden 图在发行副本中降级为 pending）。
选项图包含在统计内，不能只算 `stem.figures` 与 `explanation.figures`。

按唯一 `path` 去重后为 205 条：源 `ready/pending/missing` 为 5/196/4，发行副本
为 0/201/4。28 个选项图均复用题图 path（选项别名），所以引用数比唯一 path 数
多 28；本批保留该重复展示，不做合并。

2024 新高考 I 卷的 5 张 golden 图（q07 解析图、q11 题图、q12 题图、
q17 题图、q17 解析图）在源数据中记录为 `ready`，但独立复核证据与审计结论
冲突，**不能作为验收通过**，也不作为发布素材。发行副本把这 5 条改为
`pending`，且 `public/` 与构建产物均不包含对应 PNG；crop/page/sourcehash
记录仅保留在 `golden-figures.json` 供审计。这 5 条只影响对应题目，不表示
869 题全部图形就绪；其他题图状态保持原样（pending/missing）。

## 7. 来源、revision 与 content_hash

`stem.source` 必须写清：

- `year` / `paper` / `number` / `section` / `section_label` / `paper_name` / `elective`；
- `revision`：数据批次 revision，例如 `20261123`；
- `repo_commit`：40 位小写 git commit；
- `license`：`CC BY-SA 4.0` 或 `CC BY 4.0`；
- `content_hash`：可省略；省略时由导入器计算并写入；
- `source_content_hash`：清洗中间层的原始 hash（如有）；
- `repo` / `upstream` / `upstream_license` / `file` / `file_sha256` / `url` / `scope_note`；
- `duplicate_of`：重复题的 canonical source_key（如有）。

`content_hash` 对规范化后的题干、选项（含图像选项路径）、空数、图形路径、
答案、解析做 SHA-256。规范化只去掉 `\left`/`\right`、`\dfrac→\frac`、
间距命令和多余空白，不改变数学含义。手工提供的 hash 必须与重算结果一致，
否则拒绝导入。

导入器把 revision 视为不可变批次：

- 同一 revision 下内容 hash 不一致 → `target_drift`，整批拒绝；
- 目标行自身内容与其保存的 hash 不一致 → `target_integrity_mismatch`，整批拒绝；
- 已有 revision 比输入 revision 新 → `revision_regression`，整批拒绝；
- 不允许把已 `verified` 的行静默降级为 `pending`。

## 8. 审核状态

默认 `verification_status = "pending"`。

只有同时满足以下条件，才允许 `verified`：

1. `verification_approved = true`（显式批准，导入器不会自动推导）；
2. `stem.needs_review = false`；
3. `stem.warnings` 为空；
4. 答案已知（大题允许 `final = null`，但必须有 `answer` 对象）；
5. 有 `explanation`；
6. `difficulty` 已知且 `difficulty_status="provided"`；
7. `scoring.rule_known=true` 且 `max_score != null`；
8. 选择题选项文本/图像身份唯一（重复选项禁止 verified）。

缺少答案、缺少解析、带 warning、分值与难度未知的题一律保持 `pending`，
不得批量伪装成已审核。

## 9. 导入器行为

以下命令均从**项目根目录**执行；脚本实际位于 `scripts/import_math_gaokao.py`，
解释器为 `backend/.venv/bin/python`。全部示例只允许 `--dry-run`。

发行副本 dry-run（唯一允许的发行输入）：

```bash
cd <项目根目录>
backend/.venv/bin/python scripts/import_math_gaokao.py \
  --input data/seeds/math/gaokao/release/questions_20261123_release.jsonl \
  --dry-run \
  --report /tmp/opencode/hs-fixem-verify/logs/import-release-dryrun.json
```

审计源 dry-run（只核对源数据与适配器，不作为发行输入）：

```bash
cd <项目根目录>
backend/.venv/bin/python scripts/import_math_gaokao.py \
  --input data/seeds/math/gaokao/questions_20261123.jsonl \
  --dry-run \
  --report /tmp/opencode/hs-fixem-verify/logs/import-source-audit-dryrun.json
```

中间层审计 dry-run（历史格式回归，不是发行输入）：

```bash
cd <项目根目录>
backend/.venv/bin/python scripts/import_math_gaokao.py \
  --input /tmp/opencode/hs-math-audit/questions.jsonl \
  --revision 20261123 \
  --dry-run \
  --report /tmp/opencode/hs-fixem-verify/logs/import-intermediate-audit-dryrun.json
```

**apply 当前未获授权，不可执行。** 导入器仍保留 `--apply` 与 revision 确认
参数供未来显式授权使用，但本文不提供可复制的 apply 命令，也不以任何 dry-run
结果冒充写入授权。正式 apply 只能由主代理在用户明确授权后，按
`docs/MATH_BANK_RELEASE_ISOLATION_20261127.md` 的隔离流程单独准备和验收。

安全边界：

- 只查询/写入 `subject=math` 且 `source_key` 在本批次内的行；
- 已有目标行 `created_by` 非空 → `target_is_private`，整批拒绝；
- 非目标行、用户私有题、其他 subject/kind 一律不碰；
- 任一条冲突则整批回滚，不做部分写入；
- 重复 apply 第二次 `created=0, updated=0, skipped=N`，ID 不变；
- dry-run 不调用 `create_all`，缺表时返回受控错误；
- 单条记录契约校验失败会报告为 `blocked_records`；`--apply` 默认拒绝，
  复核后可加 `--allow-blocked` 仅导入有效记录。

## 10. 许可与署名

主数据源：`https://github.com/DxAThing/Gaokao-Math-Problems-Compilation`，
commit `eb6a0f156948155093f0cc2e5344e03bbb764856`，release `20261123`，
仓库声明 CC BY-SA 4.0；上游 `https://github.com/deekur/gaokaomath` 为 CC BY 4.0。

逐条来源、修改说明与署名格式见 `ATTRIBUTION.md`。使用时必须署名、保留仓库
链接、注明修改；公开发布改编内容需按 CC BY-SA 4.0 兼容方式共享。试题本身
版权仍归命题方/出版方，仓库许可不能替代原卷版权；自托管个人学习风险较低，
公开发布或商业化需另行确认，且不要公开分发原 PDF。

## 11. 当前非目标

- 未把 869 条写入生产库；本轮没有 apply 授权，所有示例均为 `--dry-run`。
- `questions_20261123.jsonl` 仅审计；发行与未来显式授权 apply 只使用 `release/questions_20261123_release.jsonl`。
- 不实现题库 API/UI、公式渲染、图形编译；这些由其他 lane 负责。
- 不改判分逻辑、每日题轮转、管理端导入。
- 不做 Alembic 迁移，不写生产库。
