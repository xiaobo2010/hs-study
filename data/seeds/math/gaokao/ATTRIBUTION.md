# 来源与署名（高考数学公共题库）

基线题目数据派生自以下公开汇编，未复制或再分发原 PDF。0.2.0 的人工复核补充、非官方难度估算与原创重绘单独列于 `supplements/20261128/`，不冒称上游或命题方发布。

## 主来源

- 仓库：<https://github.com/DxAThing/Gaokao-Math-Problems-Compilation>
- 固定 commit：`eb6a0f156948155093f0cc2e5344e03bbb764856`
- Release：`20261123`
- Release 链接：<https://github.com/DxAThing/Gaokao-Math-Problems-Compilation/releases/tag/20261123>
- 仓库声明许可：**CC BY-SA 4.0**
- 上游：<https://github.com/deekur/gaokaomath>
- 上游声明许可：**CC BY 4.0**

## 本目录产物

- `questions_20261123.jsonl`：869 条规范化题目记录，`revision=20261123`。**仅用于审计、来源核对与适配器回归，不是发行或生产导入输入。**
- `release/questions_20261123_release.jsonl`：本轮唯一允许用于发行、以及未来经用户显式授权后 apply 的 869 条数据集；其中 5 条 PDF 派生图引用为 `pending`，对应图片不随包。
- `manifest.json`：源数据记录数、题型计数、文件 SHA-256、来源与许可，并声明源文件仅审计。
- `release/manifest.release.json`：发行副本清单；`figures.ready=0`，五张受限图片已移除。
- `schema.json`：题目记录的 JSON Schema（draft 2020-12）。
- `golden-figures.json`：5 张 2024 新高考 I 卷 golden 图的 crop/page/sourcehash 与 observer 记录；仅审计，不是发布素材。
- `README.md`：数据契约与导入器说明。

源数据与发行副本的差异固定为 5 条 `figure.status: ready → pending`，答案、分值、
审核状态和其他字段不变。不要用源 JSONL 做发行或 apply；发行/授权 apply 只接受
`release/questions_20261123_release.jsonl`。隔离与验收细节见
`docs/MATH_BANK_RELEASE_ISOLATION_20261127.md`。

每条记录的 `stem.source` 保留：

- `repo` / `upstream` / `upstream_license`
- `file` / `file_sha256` / `url`
- `paper_name` / `section_label` / `elective`
- `source_content_hash`（清洗中间层的原始 hash）
- `duplicate_of`（若有）

导入器会另外计算本项目的 `content_hash`（对规范化题面、选项、答案、解析的 SHA-256），
用于幂等和漂移检测。

## 修改说明

相对上游 LaTeX 源，本目录做了以下**数据适配**，不改变数学题意：

1. 用 JSON 字段表达题型、选项、空数、小问数、答案和参考解析。
2. 保留 `raw_stem_latex`、选项 `raw_text`、`raw_solution_latex` 等原始 LaTeX 证据。
3. 未提供逐题分值与难度证据：`scoring.max_score=null`、`rule_known=false`、
   `difficulty=null`、`difficulty_status="unmapped"`，不填入推测值。
4. 不从解析末尾自动补答案；解析中的 `final_answer_mention` 只作为证据保留，
   `answer=null` 表示答案未知。
5. 图片题：选项不写 `[图A]` 占位，改为 `options[].text=null` +
   `options[].figure` 保留原始图引用；尚未渲染的图统一标记为 `pending`/`missing`。
6. 重复题保留独立 `source_key`，并在 `source.duplicate_of` 标记重复关系，
   不合并、不删除。
7. 源文件缺陷（如 2023 全国乙理 q05 选项 A/D 文本重复）保留原样，
   标 `needs_review=true` 和 `duplicate_option_text` warning，禁止 verified。
8. 2024 新高考 I 卷 5 张 golden 图由源 PDF 600 dpi 渲染并精确裁切，源数据记录为
   `ready`；但独立复核证据与审计结论冲突，**不作为验收通过，也不作为发布素材**。
   发行副本将 5 条改为 `pending` 且不包含 PNG；crop/page/sourcehash 记录仅留作审计，
   未复制 PDF 进 git。

## 源数据与发行副本

- 源 `questions_20261123.jsonl`：审计基线，保留 5 条 `ready` 引用，图片不在本树内。
- 发行 `release/questions_20261123_release.jsonl`：869 条，5 条受限图 `pending`，唯一发行/未来授权 apply 输入。
- 两者除 5 条图状态外无字段差异；不得把源 JSONL 当作发行包或生产导入输入。

## 20261128 补充归因

- `legacy31_20261128.jsonl`：基于上述发行题干与现存答案证据，补 30 条解析和北京 2025 q15 答案 `BC`；逐题推导与来源复核见同目录 `audit/independent_review_legacy31.md`。全部保持 pending，分值未知不回填。
- `questions_20261128_editorial.jsonl`：基线覆盖冻结 31 条，附 869 条题位启发式估算；方法 `question-position-heuristic-v1`、非官方、低置信，未做内容难度审校。难度依据不是人工已审核证明。
- 2023 新高考 II 卷 q16 两张 SVG 使用 MathLab 风格算法原创重绘，依据上游 TikZ 的数学几何关系，不复制原 PDF 像素或声称官方图形。生成、几何/XML/渲染与独立视觉证据在 `audit/q16_*`；题干图与解析图分离，题干图不暴露公式或答案。
- 补充沿用 CC BY-SA 4.0 的兼容署名和共享要求；冻结清单记录具体文件及图形 hash。后续用户网页收录的题目按其自身来源和明确授权展示，不套用 DxAThing 汇编署名或默认 CC 许可。

## 版权边界

试题本身版权归命题方/出版方所有；上述仓库的 CC 许可不能替代原卷版权。
本目录用于自托管、个人学习与内部研究；公开发布或商业化前需另行确认版权，
且不要公开分发原 PDF。PDF 派生的 5 张 golden 图不随发行副本打包，也不得
从源数据自行提取后公开分发。若公开发布本数据集的其他改编内容，请按
CC BY-SA 4.0 兼容方式署名并相同方式共享。

## 建议展示署名

> 来源：{年份} {卷种} · DxAThing Gaokao-Math-Problems-Compilation
> （commit `eb6a0f1`，CC BY-SA 4.0；已做结构化与 LaTeX 适配）
