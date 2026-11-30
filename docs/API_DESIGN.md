# API 设计 · /api/v1

> 前置：`docs/PLAN.md`（功能基线）、`docs/BACKEND.md`（架构与鉴权）、`docs/AI_GATEWAY.md`（AI 网关，本文不重复其细节）。
> 本文只做 API 规划与契约设计，不含实现。字段命名与前端 `src/mock/types.ts` 对齐，线上报文统一 camelCase。

## 1. 全局约定

- Base：`/api/v1`；所有响应 JSON；时间字段 ISO 8601 带时区；
- 鉴权：浏览器 SSO 会话 Cookie，或 `Authorization: Bearer shj_...`（仅 AI 网关端点接受 API key，学习数据端点只接受会话）；
- 错误包络统一（已实现，`app/core/errors.py` 全局 handler）：

```json
{"error": {"code": "AI_QUOTA_EXCEEDED", "message": "monthly quota exceeded", "request_id": "..."}}
```

- 分页：`?cursor=<id>&limit=<n>`（limit 默认 20、上限 100），响应 `{"items": [], "nextCursor": null}`；
- 幂等（`app/core/idempotency.py`）：计费/生成类 POST 接受 `Idempotency-Key` 头，原子占位并在完成后缓存 24h；完成态重放首个结果，处理中同载荷返回 409 `idempotency_in_progress`，不同载荷返回 422 `idempotency_key_conflict`。覆盖非流式 chat、诊断、OCR、作文及其他现有生成入口；流式不缓存。业务已提交而响应缓存失败时保留 pending，不自动重执；客户端不可假定 409 表示未执行。Redis 故障返回 503，不降级幂等；未配置 Redis 的内存实现只保证单进程。
- 任务准入：每用户 pending/running 合计默认最多 20，最近一分钟默认最多提交 30 项；检查与入队在同一数据库锁事务中，超限返回 429 `job_queue_full` / `job_submit_rate_limited`，不改变套餐优先级。
- 异步任务：生成/批改/诊断类端点统一 `202 + {"jobId": "..."}`，客户端轮询 `GET /jobs/{jobId}`；同一学生的同类进行中任务去重（复用进行中的 jobId）；
- 所有学习数据查询强制行级 `user_id` 隔离，owner 的跨用户访问走单独管理端点。

## 2. 通用错误码

| code | HTTP | 场景 |
|---|---|---|
| `missing_identity` / `missing_session` | 401 | 未认证 |
| `forbidden` / `owner_required` | 403 | 越权访问他人数据 / 非 owner |
| `not_found` | 404 | 资源不存在或不属于当前用户（不区分，防探测） |
| `invalid_cursor` / `validation_error` | 422 | 参数错误 |
| `rate_limited` | 429 | 学习接口限流（与 AI 网关 `AI_RATE_LIMITED` 区分） |
| `job_not_found` | 404 | 任务不存在或不属于当前用户 |
| `generation_unavailable` | 503 | 模型网关不可用；响应为中性占位，不回退假数据 |

AI 侧错误码（`AI_*`）见 `AI_GATEWAY.md` 第 3 节。

### 渠道模型评价（已实现）

详情和身份约束见 `AI_GATEWAY.md`「渠道模型评价」。`PUT /ai/rating-targets/{target_id}/rating` 接受严格 `{"value":"like"|"dislike"}`，设置或修改本人一票；同路径 DELETE 幂等撤回，204。`GET /ai/models` 为每个模型增加不可变 target、可路由性、聚合票数及本人资格，账户私有且禁止共享缓存。成功使用资格只来自执行时同 target 的成功实际输出，旧同名日志不兜底；停用后不再新投票，但历史票可撤回。本期不提供榜单与历史投票回放。

## 3. 状态机

```text
Job:        pending → running → done | failed        （failed 带中性 reason）
ReviewTask: pending → completed | skipped            （过期不删，保留 pending 直到被做或跳过）
Mastery:    unmastered → learning → mastered          （延时复习失败可回退 learning）
WritingVersion: version_no 单调递增，反馈挂在版本上，作品不可物理删除历史版本
VocabState: new → learning → review             （间隔状态由调度器维护；现为简单间隔策略，非 FSRS）
ContentItem.verification: pending（默认可用待复核）→ verified（人工保留）| failed（人工移除）
```

## 4. auth 与 profile

| 端点 | 说明 |
|---|---|
| `GET /auth/session` | 建/续会话；返回 `{user: {id, username, name, role}, profileComplete: bool}` |
| `POST /auth/logout` | 销毁会话，204 |
| `GET /profile` | 返回完整学习档案 |
| `PUT /profile` | 全量更新档案（字段见下） |

Profile 字段：`grade`、`province`、`textbookVersion`、`dailyMinutes`、`examDate`、`subjectScopes: {chinese: {dictationScopes: string[]}, math: {progress: string[]}, english: {wordBook: string, dailyNewWords: number}}`。

`profileComplete=false` 时前端引导先补档案，再生成今日任务。

## 5. today

| 端点 | 说明 |
|---|---|
| `GET /today/tasks` | 返回 `{tasks, streak, recentDays, generatedAt, activity}`。任务用于引导到期复习。`activity.today` 与 `activity.total` 各含 `attempts`（已记录的作答次数）、`words`（练过的不同词数）、`writingVersions`（已保存的非空习作版本数）。今日按 Asia/Shanghai 截日。 |
| `POST /today/tasks/{taskId}/complete` | 兼容旧客户端的幂等任务状态更新接口，不增加学习累计。 |

词汇累计以每个词的最近一次练习状态为准，同一天多次练习同一个词只算一词。月历的历史条数来自持久化作答与习作版本。仅用于自查的数学每日题、尚未保存的草稿和浏览行为没有对应的累计记录。

`TodayTask` 结构同前端：`{id, subject, title, detail, count, doneCount, route}`。任务的"完成"只记录展示层进度，真正的掌握度由各学科作答接口驱动。

## 6. 语文

### 6.1 作文

| 端点 | 类型 | 说明 |
|---|---|---|
| `GET /chinese/composition/topics?theme=&difficulty=` | 同步 | 返回 `CompositionTopic[]`（含 `generatedBy: "ai" \| "bank"` 标记） |
| `POST /chinese/composition/topics` | 异步 | 按条件生成新题，202 |
| `POST /chinese/composition/framework-review` | 异步 | 提交 `{topicId?, topicText?, thesis, points: string[], evidences: string[]}`，结果为 `FrameworkFeedback` |
| `POST /chinese/composition/outline` | 异步 | `{topicId?, topicText?, mode: "guided" \| "reference", thesis?}` → `CompositionOutline` |
| `POST /chinese/composition/submit` | 异步 | `{topicId?, topicText?, workId?, text, outlineId?}` 创建新版本并批改，结果为 `EssayReviewData + versionId` |
| `GET /chinese/works?cursor=&theme=` | 同步 | 习作库分页，每项含最新分数与版本数 |
| `GET /chinese/works/{workId}` | 同步 | 完整版本链：`{work, versions: EssayVersion[], changes: string[]}` |
| `GET /chinese/works/{workId}/export?format=docx\|md\|pdf` | 同步 | 导出文件流；pdf 走内嵌中文字体（系统 Noto/ARPL CJK，`PDF_CJK_FONT_PATH` 可配），字体缺失 400 `pdf_font_unavailable`；其他格式 400 `export_unsupported_format` |

约束：批改结果 `score` 为参考分，响应带 `rubricId` 与 `promptVersion`；同一版本重复提交批改返回首个结果（幂等）。

### 6.1.1 素材库

| 端点 | 类型 | 说明 |
|---|---|---|
| `GET /chinese/materials?theme=&kind=&cursor=` | 同步 | 素材分页检索（主题/类型/关键词） |
| `POST /chinese/materials` | 同步 | 学生自建素材笔记 |
| `PATCH/DELETE /chinese/materials/{id}` | 同步 | 编辑/删除自己的素材（AI 素材可编辑批注，不删原始出处） |
| `POST /chinese/materials/generate` | 异步 | 按主题/立意生成素材，202；名言与事实必须带出处 |
| `POST /chinese/materials/{id}/verify` | 异步 | 出处校验，结果写回 `verification` |

Material 结构：

```json
{
  "id": "...", "kind": "person | quote | event | data | expression | note",
  "title": "...", "content": "...", "themes": ["..."], "angles": ["..."],
  "origin": "ai | self", "source": "出处文本", "verification": "verified | unverified | failed",
  "note": "学生自己的批注", "linkedWorkIds": ["..."]
}
```

联动规则：`outline` 与 `framework-review` 请求可带 `materialIds`；AI 生成的大纲优先引用库内素材；`unverified` 素材在推荐中降权并显式标注。

### 6.2 古诗文默写与释义

三种学生题型共用同一组端点，以 `kind` 区分：`context`（情境默写）、`word_meaning`（重点字词释义）、`translation`（课内句子翻译）。学生端情境默写必须显式请求 `kind=context`；旧 `dictation` 仅用于兼容早期全文语料，不再作为理解性默写出题来源。

情境题统一采用高考理解性默写结构：`stem.hint` 包含篇目、具体情境/手法/情感说明与 `________` 空格，`answer.text` 只含对应名句而非全文。题库位于 `data/seeds/chinese/dictation-context.json`，导入时校验篇目存在、题干含篇目和空格、答案能在原篇中逐字匹配。

| 端点 | 说明 |
|---|---|
| `GET /chinese/dictation/queue?kind=&scope=&phenomenon=&limit=` | 出队（不含答案）；`kind` 对应 `ContentItem.kind`（dictation/context/word_meaning/translation）；`scope` 匹配篇目模块；`phenomenon` 按通假/活用/古今异义/特殊句式筛选字词与翻译题 |
| `POST /chinese/dictation/attempt` | `{itemId, kind?, text}` → 按题型判分；显式传 `kind` 且与题目不符 400 `kind_mismatch` |

情境默写判题响应：

```json
{
  "itemId": "...",
  "correct": false,
  "answer": "故不积跬步，无以至千里；不积小流，无以成江海。",
  "source": "《劝学》荀子",
  "diff": [{"char": "至", "status": "wrong", "expected": "至"}, {"char": "", "status": "missing", "expected": "..."}],
  "errorType": "context_misread | source_confused | typo",
  "nextReviewAt": "..."
}
```

`diff` 为逐字 LCS 对比，`status: ok | wrong | missing | extra`；`errorType` 驱动后续出队权重。

字词释义判题响应：`{itemId, correct, expectedMeanings: string[], hitMeanings: string[], missedMeanings: string[], explanation, nextReviewAt}`；多义项需全部命中才算 correct。

句子翻译判题响应：

```json
{
  "itemId": "...", "score": 3, "maxScore": 4,
  "reference": "参考译文",
  "keyPoints": [{"point": "关键词「跬步」", "hit": true, "comment": "..."}, {"point": "句式：固定句式「无以」", "hit": false, "comment": "..."}],
  "fluency": "通顺 | 生硬 | 不通",
  "nextReviewAt": "..."
}
```

`errorType` 全集：`context_misread | source_confused | typo | meaning_incomplete | keypoint_missed`。

## 7. 数学

| 端点 | 类型 | 说明 |
|---|---|---|
| `POST /math/diagnose` | 异步 | `{text? 或 imageAssetId}`（assetId 来自 `POST /assets`，见第 10 节）→ `MathProblem`（stem/source/knowledge/levels/finalQuestion）+ `misconceptionCandidates`（候选错因只随结果返回，不落表，确证以作答为准）；`imageAssetId` 无存档识别时 worker 现场跑 OCR（按 OCR 通道计费）|
| `GET /math/daily` | 同步 | 返回上海日期及当日题目 `{date, problem: {id, title, stem} 或 null}`。从已验证的公开短答题抽取，题面不包含答案。 |
| `POST /math/daily/attempt` | 同步 | `{date, problemId, answer}` → `{correct, expectedAnswer, explanation}`。可重复自查。日期已过期返回 409，题目不再匹配返回 404。 |
| `POST /math/assets` → 由通用 `/assets` 承担 | 同步 | 图片上传与 OCR 见第 10 节；识别结果必须可编辑确认后再提交 diagnose |
| `GET /math/variants?sourceItemId=` | 同步 | 变式链 `VariantItem[]`（isomorphic/condition/reverse）；带 `sourceItemId` 只返回该源的变式（按 `stem.sourceItemId` 过滤，跨页自动补齐，cursor 语义不变）；响应含 `verificationStatus`/`sourceItemId` |
| `POST /math/variants` | 异步 | `{sourceItemId}` 对指定题生成新变式，202，job kind `math.variant_generate`；429/幂等键同 diagnose |
| `GET /math/mistakes?knowledge=&errorType=&status=&cursor=` | 同步 | 错题本分页（`MistakeItem`） |
| `POST /math/mistakes/{id}/attempt` | 同步 | `{answer, hintUsed?, durationS}` → `{attemptId, correct, mastery, nextReviewAt, analysis}`；答错 upsert `misconceptions` 并建次日 `ReviewTask` |
| `POST /math/mistakes/{id}/mastered` | 同步 | 手动销账仅作辅助信号（Mastery evidence 记 `manualMastered`，关闭对应 ReviewTask），响应注明仍需延时复习验证 |

`levels` 为苏格拉底三层（思路/提示/完整解法），按 `hintUsed` 逐级解锁记录；作答与提示使用都写入 `attempts`，供掌握度判定。

## 8. 英语

### 8.1 单词

| 端点 | 说明 |
|---|---|
| `GET /english/words/queue?limit=` | 新词 + 到期复习混编：`WordItem[]`（含 `isNew`） |
| `POST /english/words/attempt` | `{wordId, stage: "recognize"\|"recall"\|"spell", correct, durationS}` → 更新间隔重复调度（简单间隔策略，非 FSRS），返回 `{dueAt, state}` |
| `GET /english/words/books` | 可用词书与当前选择 |
| `PUT /english/words/book` | 切换词书与每日新词量（写回 profile） |

### 8.2 出题训练

| 端点 | 说明 |
|---|---|
| `GET /english/practice/sets` | 组卷（`PracticeSet` 结构同前端；含 `grammarCloze` 语篇型语法填空）。按 kind 独立组卷：vocab/grammar 各取 `limit` 条（默认 20），grammarCloze/cloze/reading 各取 id 最新一套，AI 新生成的整套题即时生效 |
| `POST /english/practice/generate` | 异步：AI 生成新卷，202 入队。`{type: "grammar_cloze"\|"reading_cloze", topic?, difficulty?}`；配额预检 429。Job kind：`english.grammar_cloze_generate` / `english.reading_cloze_generate`，产物落 `ContentItem`（`practice_grammar_cloze` / `practice_cloze`，`sourceType: ai_generated`、`verificationStatus: pending`），结果 `{itemId, promptVersion: english-exercise-v1, units}`。命题规格注入 `data/seeds/english/grammar-cloze.md` 与 `reading-cloze.md`；产物严格校验（空数 / 标记完整性 / 选项纪律），不合格按 `AI_BAD_JSON` 计费失败 |
| `POST /english/practice/submit` | `{answers: {<题目id>: 所选下标\|填入文本}}` → 逐题判分（整篇章型题目不支持该端点逐空判分，走前端随卷答案自评） |

判分响应：`{score, total, details: [{id, correct, expected, errorType}], recommendedNext: "repractice"\|"words"\|null}`。`errorType` 取内容数据自带错因分类，当前内容库无分类数据时为 `null`（不虚构）。`recommendedNext` 规则：错题数 ≥ 判分题数一半 → `repractice`；否则错题中词汇题过半 → `words`；全对或无明显偏向 → `null`。

### 8.3 续写与应用文

| 端点 | 类型 | 说明 |
|---|---|---|
| `GET /english/writing/tasks?type=continuation\|application` | 同步 | 写作任务列表 |
| `POST /english/writing/framework-review` | 异步 | 情节框架/要点框架评判 |
| `POST /english/writing/submit` | 异步 | 习作提交批改，结构与语文作文一致（`EssayReviewData`，英语量表） |
| `GET /english/writing/works`、`GET .../works/{id}` | 同步 | 作品库与版本链（与语文共用底层模型，分开路由） |

框架提交 wire：`{taskType: "continuation"|"application", taskMaterial?, framework: {…要素}}`；`framework` 为要素 dict（续写含 `characters/conflict/paragraphPlans`，应用文含 `audience/purpose/keyPoints`，可带 `taskId`），worker 亦兼容顶层同名键。

语文三项写作接口的 `topicText`、英语框架评判与正文提交接口的 `taskMaterial` 用于传入当前题面、原文及写作要求，支持手动输入或拍照 OCR 后核对。两个字段均可省略或为 `null`；提供时去除首尾空白后长度须为 1–20,000 个字符。题面以独立 JSON 字段传入模型，作文提交同时保存在版本的 `framework` 中；不拼入学生正文。自拟题面不应沿用另一道题的 `topicId` / `taskId`。无需数据库迁移。

## 9. jobs

| 端点 | 说明 |
|---|---|
| `GET /jobs/{jobId}` | `{jobId, kind, status, result?, reason?, createdAt, updatedAt}`；仅本人可查 |
| `GET /jobs?status=running` | 本人进行中任务（页面刷新后恢复轮询用） |

`kind` 封闭集合：`composition.topic_generate / composition.framework_review / composition.outline / composition.review / composition.material_generate / composition.material_verify / math.diagnose / math.variant_generate / english.writing_review`。

## 10. assets（图片资产与 OCR）

跨学科共用的图片资产域：拍题上传、字节读取、同步 OCR。会话鉴权 + 行级 `user_id` 隔离（跨用户一律 404 防探测）；API key 不适用本域。

| 端点 | 说明 |
|---|---|
| `POST /assets` | multipart 上传（jpeg/png/webp，≤10MB），返回 `AssetOut`；同用户同 sha256 内容命中去重（200 返回已有 id） |
| `GET /assets` | 本人资产分页（cursor） |
| `GET /assets/{id}` | 字节流（正确 content-type、private 缓存、nosniff） |
| `GET /assets/{id}/meta` | 元数据 |
| `DELETE /assets/{id}` | 删行 + 删文件，204 |
| `POST /assets/{id}/ocr` | **同步**识别：计费走 AI credits，返回 `{status:"done", text, engine, units, requestId}`；失败返回 AI 错误包络且**失败零产出不扣费** |
| `GET /assets/{id}/ocr` | 最近一次成功识别的存档 `{status, text, engine, ocrAt}` |

OCR 上游双通道（`AI_OCR_MODE=auto|vision|tencent`）：auto 下有 vision（上游已配且 `AI_OCR_VISION_MODEL` 在白名单）走 vision，否则有腾讯云凭证（`TENCENT_OCR_*` env）走腾讯 GeneralBasicOCR，两者皆无回中性 `AI_NO_PROVIDER`（503）。vision 按响应 usage tokens 折 AF；腾讯按 `AI_AF_OCR_FIXED` 固定值扣；频控 `AI_OCR_RATE_LIMIT_PER_MINUTE` 独立于 chat。

本地校验错误码：`ASSET_UNSUPPORTED_MEDIA` / `ASSET_TOO_LARGE` / `ASSET_EMPTY_FILE` / `asset_not_found`（HTTPException detail 形态）；OCR 计费侧错误复用 AI 包络：`AI_NO_PROVIDER` / `AI_QUOTA_EXCEEDED`（带 used/limit）/ `AI_RATE_LIMITED` / `AI_OCR_IMAGE_TOO_LARGE` / `AI_UPSTREAM_*`。

## 11. AI 网关与 AI Fuel（详见 AI_GATEWAY.md 与 ACCOUNT_FUEL.md）

`POST /ai/chat/completions`（流式/非流式，唯一接受 API key 的域；模型档位不足 403 `plan_required`）、`GET /ai/models`（含 `modelGate`）、`GET /ai/pricing`（价目只读）、`/ai/keys` CRUD、`GET /ai/quota`（返回 `{"fuel": {period, used, limit, plan, source, daily}}`，plan 为生效档位：free/premium/owner）、`GET /ai/usage/summary`。旧 `/ai/quota/{user_id}` 三端点（owner 管理他人额度）已于 2026-11-29 移除，收口至 `/admin/users/{id}/quota/*`。

计价：LLM 按 `AF = ceil(total_tokens/1000 × model_rate)`，OCR 固定 AF；档位预算 free 500/月 50/日、premium 3000/月 200/日；超额 429 `AI_QUOTA_EXCEEDED`。

## 12. 权限矩阵

| 能力 | student | owner |
|---|---|---|
| 本人学习数据读写 | 是 | 是 |
| 他人学习数据 | 否（404 语义） | 仅管理端点只读 |
| 作文/题目 AI 生成 | 是（计本人配额） | 是 |
| 内容库管理、校验流水线 | 否 | 是 |
| 他人配额调整、用量总览 | 否 | 是 |
| API key 管理 | 本人 key | 本人 + 可吊销任意 key |
| 兑换码铸造/停用、用户档位手工覆盖 | 否 | 是 |

## 12.1 赞助与管理域（已实现，owner 管理端详见 PLAN §7.4）

### 赞助（登录用户）

| 端点 | 方法 | 契约 |
|---|---|---|
| `/sponsor/redeem` | POST | `{code}` → 原子兑换（占位+流水+授予同事务）→ `{granted: {af?, plan?, planExpiresAt?}}`；幂等键 scope 重放首次结果；失败码 404 `redeem_invalid_code`、422 `redeem_code_disabled`/`redeem_code_expired`/`redeem_code_exhausted`/`redeem_already_used` |
| `/sponsor/status` | GET | `{effectivePlan, groupPlan, grant: {plan, expiresAt, source}|null, fuel: <同 GET /ai/quota>, redeemHistory: [{codeHint, granted, createdAt}]}` |

机制：生效档位 = 组推导档位与未过期 `user_plan_grants` 取高（owner 只来自 admins 组）；AF 充值为当月加成（月切回落）；码明文仅铸码响应出现一次。

### 管理（owner-only）

| 端点 | 方法 | 契约 |
|---|---|---|
| `/admin/users?q=&cursor=&limit=` | GET | `{items: [{id, authentikUid, username, email, groupPlan, effectivePlan, role, lastLoginAt, createdAt, quota: {period, used, limit}}], nextCursor}` |
| `/admin/users/{id}` | GET | 详情 + fuel snapshot + 当月 usage + apiKeyCount + 活跃 grants + 最近 redemptions；404 `user_not_found` |
| `/admin/users/{id}/quota/limit` | PUT | `{limit}` 调整当月额度（旧 `/ai/quota/{userId}/limit` 已移除） |
| `/admin/users/{id}/quota/reset` | POST | 清当月 used（旧 `/ai/quota/{userId}/reset` 已移除） |
| `/admin/users/{id}/plan` | PUT | `{plan: "free"|"premium", expiresAt?: iso|null}` 手工档位覆盖；`"owner"` 422 `invalid_plan` |
| `/admin/redeem-codes` | POST | `{grants: {af?, plan?, planDays?}, maxUses?, expiresInDays?, note?}` → 201 含完整明文码（仅此一次）；grants 校验码 `invalid_grants`/`invalid_af`/`invalid_plan`/`invalid_plan_days` |
| `/admin/redeem-codes?cursor=` | GET | `{items: [{id, codeHint, grants, maxUses, usedCount, enabled, expiresAt, note, createdAt}], nextCursor}`（无明文） |
| `/admin/redeem-codes/{id}` | PATCH | `{enabled?, note?}`；404 `redeem_code_not_found` |
| `/admin/usage/summary?period=&topN=` | GET | `{period, totals: {calls, units}, byEndpoint: [{endpoint, calls, units}], topUsers: [{userId, username, calls, units}]}` |
| `/admin/content/pending?itemType=variant\|material&subject=&kind=&cursor=&limit=` | GET | 审核队列（variant=AI 产出 pending 题，material=AI 素材 unverified），`{items, nextCursor}`；itemType 非法 422 `invalid_item_type` |
| `/admin/content/variants/{id}/verification` | PATCH | `{status: "verified"\|"failed"}` → `{id, verificationStatus}`；404 `content_not_found`、422 `invalid_status`；failed 后该题从学生 `/math/variants` 隐藏 |
| `/admin/content/materials/{id}/verification` | PATCH | `{status, note?}` → `{id, verification, note}`（note 覆盖语义） |
| `/admin/status` | GET | `{version, ai: {upstreamConfigured, defaultModel, ocrMode, ocrEngine}, idempotencyStore, rateLimitStore, jobs: {pending, running, done, failed, lastDoneAt}}` |

码格式 `STAIRS-XXXXXXXX-XXXXXXXX`（DB 只存 sha256 + hint）；列表分页统一 `{items, nextCursor}` 包络。

#### 管理审计与公共资源库

以下路径均在 `/api/v1` 下，要求 owner。列表按 `id` 倒序，`limit` 默认 20，范围 1–100。下一页传上次的 `nextCursor`，返回 `null` 表示结束。

| 资源路径 | GET 列表及导出筛选 | GET `/{id}` 详情 | PATCH `/{id}` 可编辑字段 |
|---|---|---|---|
| `/admin/library` | `subject`、`kind`、`verification`（`pending`、`verified`、`failed`）、`q`（sourceKey 或题干、答案、解析中的文字） | 全学科 `ContentItem`，含 `id`、`subject`、`kind`、`sourceType`、`sourceKey`、`stem`、`answer`、`explanation`、`difficulty`、`knowledgePointIds`、`verificationStatus`、`createdBy`、`createdAt`、`updatedAt`、`version`。列表省略 `answer`、`explanation` | `stem`、`answer`、`explanation`、`difficulty`（整数 1–3）、`knowledgePointIds`、`verificationStatus`，必传 `expectedVersion`。成功版本加一，版本冲突 409 `library_version_conflict` |
| `/admin/words` | `level`、`q`（词头、音标） | `id`、`headword`、`phonetic`、`definitions`（对象数组）、`example`（对象）、`collocations`（字符串数组）、`confusions`（字符串或对象数组）、`level` | 除 `id` 外的详情字段 |
| `/admin/knowledge-points` | `subject`、`q`（编码、名称、描述） | `id`、`code`、`subject`、`name`、`description`、`parentId`、`parentCode` | `name`、`description`、`parentCode`。`parentCode: null` 解除父级。父级不存在或成环返回 409 |

PATCH 成功返回详情，字段未提供时保留当前值，无变更返回 422 `library_empty_diff`。学生私有 `WritingMaterial` 由既有 `/admin/content` 审核端点处理。

三类资源均提供 `GET /export` 和 `POST /import`，路径接在表中资源路径后面。

- `GET /export` 支持表中同样的筛选，省略筛选即导出全部。响应为 JSON 附件 `{items: [...]}`，按 `id` 升序返回完整结果，最大 32 MiB，超限返回 413 `resource_export_too_large`。导出审计仅记录行数与是否筛选。
- `POST /import` 接收 `{items: [...], dryRun?: boolean}`，预演默认开启。每批最多 500 行，返回 `{created, updated, skipped, errors}`。单行字段错误返回 422，批内冲突与关联失配返回 409。错误按 `index` 指向输入数组的零基位置，发生错误时整批无写入。未知字段、类型、长度与 JSON 大小会校验。单个 JSON 字段最多 64 KiB、深度最多 20。
- `library` 必填 `sourceKey`、`subject`、`kind`、`stem` 和 `answer`，后两项值可为 `null`。按 `(subject, kind, sourceKey)` 更新，兼容源键为空的旧记录，情境题使用 `stem.question_id`，其他类型使用 `stem.title`。导出为旧记录生成可回配的 `sourceKey`。`id`、`version`、`sourceType`、`createdBy` 与时间戳仅为导出信息，导入时由目标数据库管理。跨库导入时 `knowledgePointIds` 使用目标库 ID。
- `words` 按 `headword` 精确匹配，`knowledge-points` 按 `code` 匹配，知识点导入必填 `code`、`subject`、`name`，已有项的 `subject` 保持不变。父级用 `parentCode` 表达，支持父级先在数据库存在或与子级同批提交，跨批恢复时先导入父级。导出所带 `id`、`parentId` 为只读元数据。
- 情境题 `stem.title` 指向同学科默写篇目，`stem.hint` 须含篇目和 `________`，`answer.text` 归一化后须出现在对应 `dictation.answer.text`。编辑默写原文或标题会复查受影响的情境题。导入对整批最终状态执行校验。

`GET /admin/audit-logs` 支持 `actorId`、`action`、`targetType`、`targetId`、`from`、`to`、`cursor`、`limit`，时间范围为含边界的 ISO 8601。响应 `{items, nextCursor}`，每项含 `id`、`actorUserId`、`actorUsername`、`actorRole`、`action`、`targetType`、`targetId`（字符串）、`before`、`after`、`requestId`、`createdAt`。同一导入批的日志共享 `requestId`。

审计动作包括 `library.patch/import/export`、`word.patch/import/export`、`knowledge_point.patch/import/export`、`quota.limit`、`quota.reset`、`plan.set`、`redeem_code.create`、`redeem_code.patch`、`content.verify`、`storage.gc`。导入预演、无变更行和审计读取不写日志。`/admin/ai` 的配置写入审计留待后续批次。

## 12.2 Premium 特权（个人空间与套餐矩阵，详见 ACCOUNT_FUEL.md §3.8）

| 端点 | 方法/权限 | 契约 |
|---|---|---|
| `/me/storage` | GET · 本人 | `{plan, usedBytes, limitBytes, assets: {count, bytes}, texts: {bytes}}`；计量口径=assets 字节 + 笔记/习作文本字节，按需聚合零漂移 |
| `/account/plans` | GET · 公开 | `{plans: [{key, monthlyAf, dailyAf, storageMb, maxUploadMb, rateMultiplier, models: [...]}]}`，定价页唯一数值源 |
| `POST /assets`（既有） | 档位化 | 超配额 413 `storage_quota_exceeded`（usedBytes/limitBytes）；单文件超档 413 `ASSET_TOO_LARGE`（free 10MB / premium 25MB / owner 100MB） |

机制：AI 异步任务按 `jobs.priority`（free 0 / premium 1 / owner 2，入队快照）优先认领，同档 FIFO；chat 限流按档倍率（free 1x / premium 3x / owner 不限）；套餐展示定名「拾级 Premium」，前端配色 Claude 色系（terracotta `#D97757` / `#F4F3EE` / `#3D3929`）。

## 12.3 补做批次（详见 ACCOUNT_FUEL.md §3.9/§3.6）

| 端点/机制 | 方法/权限 | 契约 |
|---|---|---|
| `POST /chinese/materials`、`PATCH /chinese/materials/{id}` | 超配额 | 413 `storage_quota_exceeded`（`detail: {usedBytes, limitBytes}`，与 assets 同形）；PATCH 按增量判断；AI 产出的 `WritingVersion` 不拦（入队已扣费） |
| `POST /admin/storage/gc` | POST · owner | `{dryRun: true}` 预览 / `false` 执行 → `{dryRun, scannedFiles, orphanCount, orphanBytes, removedCount, removedBytes, missingBlobCount}`（missingBlobCount=assets 行缺 blob 行的完整性校验，两模式都报）；非法命名文件不动 |
| chat 并发槽 | 内部机制 | 满槽按档位排序等待（priority DESC 同档 FIFO），总量仍 `AI_MAX_CONCURRENCY`，取消不泄漏 |
| 限流存储 | 内部机制 | Redis `INCR+EXPIRE` 滑窗，缺省降级内存；`/admin/status` 新增 `rateLimitStore` |
| PDF 导出 | 依赖 | 新增依赖 reportlab（纯 Python，BSD）；中文字体内嵌系统 AR PL UMing CN（`PDF_CJK_FONT_PATH` 可覆写），字体缺失导出 400 `pdf_font_unavailable` |

## 13. 多学科扩展规范

后续接入物理、化学等学科时，只扩展、不重构：

1. **数据层零新表优先**：知识点进 `knowledge_points`（新 subject）、题目进 `content_items`（新 kind）、作答/错因/掌握度/复习全部复用既有表；学科特有的结构化内容放 `stem/answer/explanation` jsonb，由该学科的 Pydantic schema 把关；
2. **路由按学科挂载**：`/{subject}/...` 新路由模块，复用 `get_current_user`、行级隔离、jobs、配额，不复制鉴权逻辑；
3. **训练闭环复用**：新学科默认获得「queue 出队 → attempt 判分 → 掌握度 → 复习调度」主干；差异点只允许落在三处——题目 schema、判分器、错因集合；
4. **写作类学科扩展**：复用 writing_works/versions/feedbacks 与 `EssayReviewData` 结构，只新增 rubric 与 prompt 模板；
5. **前端同步**：`xiaobo-ui` 按 DESIGN.md 第 8 节加身份色槽位，导航数据加一组，页面复用既有组件语言；
6. **注册清单**：每学科一个 `subject.yaml`（学科 key、题型与错因集合、默认配额倍率、启用的引擎），后端启动时加载，作为该学科能力的唯一真实来源。

## 14. 演进规则

- v1 内只做加法：新增可选字段、新增端点均可；改语义/删字段必须升 v2；
- 前端 `src/api/` 按域一一对应本文路由，mock 与真实响应共用同一份 TS 类型；
- 每个端点落地时的验收：schema 对齐本文、错误码在总表内、行级隔离有单测、异步端点有幂等键测试。

## 15. 共享资料、教练工具与手写评分

### 15.1 人工复核

生成成功的题目为 `pending`、素材为 `unverified`，均默认可用。AI 质量核查结果只作为信号，不能代替人工复核。`PATCH /admin/content/{itemType}/{id}/review` 接受 `{decision: "retain" | "remove", note?, expectedVersion?}`，其中 `itemType` 为 `variant` 或 `material`；题目支持版本冲突检查，素材不接受 `expectedVersion`。保留对应 `verified`，移除对应 `failed`。旧 verification 接口保留兼容并执行相同人工流程。被移除内容不再供学生获取、判分或作为后续生成来源，素材来源记忆一并退出检索。

### 15.2 共享文档管理

以下管理接口均要求 owner，和学生私有 `/assets` 分开：

| 端点 | 说明 |
|---|---|
| `GET /admin/references?q=&subject=&cursor=&limit=` | 游标分页 `{items, nextCursor}`，不提供虚构总页数 |
| `POST /admin/references` | `{title, subject, sourceUrl?, content, sourceKey?}` 新建默认 `active + pending` |
| `GET /admin/references/{id}` | 正文、复核、文件和索引状态详情 |
| `PATCH /admin/references/{id}` | 更新正文或元数据，可带 `expectedVersion`；冲突 409，内容或索引相关字段改变后需重建 |
| `POST /admin/references/{id}/review` | `{decision: "retain" | "remove", note?, expectedVersion?}`；移除后 `quarantined`，保留后 `active` |
| `POST /admin/references/{id}/file` | FormData `file`、`expectedVersion?`，PDF 最大 20 MiB |
| `GET /admin/references/{id}/file?download=false` | `inline` 预览；`download=true` 为附件下载，中文文件名经编码 |
| `POST /admin/references/{id}/reindex` | `{expectedVersion?}` 创建索引任务，202 `{jobId, status}` |

PDF 是预览和下载原件，AI 检索使用 `content` 正文，不自动宣称已从 PDF 提取文字。索引状态为 `unindexed | pending | ready | failed`。只检索 active 且模型匹配的完整向量索引；低相关结果会过滤，外部资料作为低信任上下文。

### 15.3 Coach 工具与上下文缓存

`POST /coach/sessions/{id}/chat` 保留文字 SSE 契约。服务端可调用 `search_references`、`search_memories`、`read_memory`、`save_memory`、`plot_function`、`render_mermaid`；所有用户范围由服务器注入，参数不能指定任意用户、SQL 或网址。个人记忆关闭时禁止记忆读写。模型可自动保存用户明确表达的稳定事实或偏好，记忆保留个人来源和删除能力，不写入共享资料库。

工具最多三轮，每次实际模型调用独立按 usage 结算。普通公开 `/ai/chat/completions` 仍不接受任意工具。图形通过 `{"type":"coach_artifact","artifact":...}` SSE 帧和消息 `meta.artifacts` 返回并持久化：

```json
{"type":"plot","spec":{"functions":[{"expression":"sin(x)","label":"正弦函数"}],"xRange":[-6.3,6.3],"yRange":[-2,2]}}
```

Mermaid 图形为 `{type: "mermaid", title?, source}`，只支持受限 flowchart 和 mindmap，客户端隔离渲染。函数表达式不执行任意代码，平移、缩放和修改函数在本地完成。应用层上下文缓存按用户、会话、模型和消息／记忆／共享资料修订隔离，Redis 可用时共享，否则有界内存降级；这不等同于供应商显式 token 缓存。

### 15.4 手写解答评分

`POST /math/solutions/grade` 接受 `{problemText?, answerAssetId: string, idempotencyKey?}`，题面最大 6000 字符，资产 ID 必须为正整数字符串并属于当前用户。答图最大 8 MiB，经现有上传后以原图多模态内容送入 `AI_OCR_VISION_MODEL`（未指定则使用默认模型）。返回 202 job，成功结果包括：

```json
{"status":"graded","score":8,"maxScore":10,"transcription":"学生实际作答","steps":[{"title":"解题步骤","feedback":"具体反馈","status":"partial"}],"feedback":"整体建议","model":"configured-model","requestId":"..."}
```

`status` 为 `graded | needs_clearer_image | insufficient_context`；后两种强制 `score=null`。步骤状态为 `correct | partial | incorrect | unknown`。图片和题意不足时不得猜分；真实调用仍须配置支持视觉的模型和供应商。

### 15.5 外观与朗读偏好

外观按钮在头像旁按亮色、暗色、自动循环。外观及中英文朗读音色保存在当前设备。TTS 支持晓晓、云希、Aria、Guy；显式请求音色优先，语音缓存按音色和语速区分。演示模式使用浏览器语音，不能保证与云端音色一致。
