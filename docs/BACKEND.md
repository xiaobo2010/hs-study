# 后端设计 · FastAPI + Redis + SQLAlchemy + Authentik

> 前置文档：`docs/PLAN.md`（产品与功能基线）。
> 本文是后端技术设计基线，FastAPI 骨架按本文落地。

- 文档版本：v0.1（2026-11-19）
- 现网环境（已核实）：Authentik 2026.8.5（`auth.xiaobocloud.fun`，outpost `127.0.0.1:9000`）、Caddy 统一 `forward_auth` 模式、已有 `pgvector/pgvector:pg17` Postgres 容器

---

## 1. 总体架构

```text
浏览器
  → Caddy (study.xiaobocloud.fun, forward_auth → Authentik outpost)
      → 未登录: 跳转 auth.xiaobocloud.fun 登录
      → 已登录: copy X-Authentik-* 头
          → 前端静态资源 (Caddy file_server 或 backend 托管)
          → /api/v1/* → FastAPI (127.0.0.1:8310)
              → Redis: 会话 / 任务队列 / 限流 / 缓存
              → Postgres (pg17, 库 hs_study): 学习数据
              → 模型网关: 生成 / 批改 / 校验 (走异步任务)
```

原则：

- 用户身份唯一真实来源是 Authentik，本应用不设密码、不存凭证，只存 `authentik_uid` 映射和学习档案；
- 长耗时操作（AI 生成、作文批改、题目校验）全部走异步任务，同步接口只做读操作和轻量提交；
- 模块化单体，不拆微服务；按 `routers/` 分域，后续再按需抽服务。

---

## 2. SSO 集成与鉴权

### 2.1 信任边界

- FastAPI 只监听 `127.0.0.1:8310`，所有外网流量必须经 Caddy；
- 请求合法性与身份由 Caddy `forward_auth` 保证，后端只信任 Caddy 转发的头：

```text
X-Authentik-Uid       用户唯一标识（主键来源）
X-Authentik-Username
X-Authentik-Email
X-Authentik-Name
X-Authentik-Groups    逗号分隔组列表
```

- 骨架阶段按头鉴权；上线时 Caddy 块加 `request_header -X-Authentik-*` 清客户端伪造头（现网 music 站已有先例）。

### 2.2 登录与会话

1. 浏览器访问 `study.xiaobocloud.fun`，未登录被 outpost 重定向到 Authentik 登录页；
2. 登录成功后 Caddy 带上 `X-Authentik-*` 头转发请求；
3. 前端启动时调 `GET /api/v1/auth/session`；
4. 后端按 `authentik_uid` JIT upsert 用户（首次登录建档），生成会话：
   - HttpOnly Cookie `sid`，值为随机 ID；
   - Redis 存 `session:{sid}` → `{user_id, role, authentik_groups}`，TTL 7 天滑动续期；
   - 每次请求校验 Redis 会话，不解析无状态令牌，便于吊销；
5. `POST /auth/logout` 删 Redis 会话并清 Cookie（Authentik 侧 SSO 会话另由其自身管理）。

### 2.3 角色与跨服务访问控制

用户的"能访问哪些服务"由 **Authentik 组 + Provider 策略** 决定，本应用后端只消费结果：

| Authentik 组 | 成员 | 可访问范围 |
|---|---|---|
| `admins` | 本人账号 | 全部私有服务 + 本应用 owner 角色 |
| `study-users` | 普通学生账号 | 仅本应用（student 角色），其他服务被各自 provider 策略拒绝 |

Authentik 侧配置（实施清单，不改动现网，待批准后执行）：

1. 建组 `study-users`、`admins`；本人账号同时入组；
2. 新建本应用 Proxy Provider（Caddy 模式），授权策略绑定 `admins OR study-users`；
3. 其余私有服务的 Provider 策略仅绑定 `admins`——普通账号即使登录 SSO，访问其他服务仍 403；
4. 普通账号的创建与入组在 Authentik 管理台完成，本应用不提供注册入口。

应用内角色：

- `owner`（来自 `admins`）：可管理内容库、看全局统计、触发内容校验流水线；
- `student`：只能读写自己的学习数据，所有查询强制 `user_id` 过滤（行级隔离在依赖项统一注入，不靠前端）。

### 2.4 后续扩展（本期不做）

- 非 SPA 客户端 / 移动端：改走 Authentik OIDC 授权码流程，后端验 ID Token；
- 家长账号：新增 `study-guardians` 组与关联表，只读指定学生的报告。

---

## 3. API 面（v1）

前缀 `/api/v1`，全部返回 JSON；生成/批改类接口统一为"提交任务 → 轮询结果"。

| 域 | 端点 | 说明 |
|---|---|---|
| auth | `GET /auth/session` | 建会话，返回当前用户与角色 |
| | `POST /auth/logout` | 销毁本应用会话 |
| profile | `GET/PUT /profile` | 年级/省份/教材版本/每日时长/考试日期 |
| today | `GET /today/tasks` | 按 profile 组合今日任务（词+默写+错题变式+写作小任务） |
| | `POST /today/tasks/{id}/complete` | 勾选完成 |
| chinese | `GET /composition/topics` | 作文题列表（含 AI 生成标记） |
| | `POST /composition/framework-review` | 异步：习作框架评判 |
| | `POST /composition/outline` | 异步：生成大纲 |
| | `POST /composition/submit` | 异步：习作提交批改 |
| | `GET /works`、`GET /works/{id}` | 习作库与版本链 |
| | `GET /dictation/queue`、`POST /dictation/attempt` | 默写出队与逐字判题 |
| math | `POST /diagnose` | 异步：拍题/文字题识别诊断 |
| | `GET /variants?source_item_id=` | 变式链 |
| | `GET /mistakes` | 错题本（知识点/错因/掌握状态筛选） |
| | `POST /mistakes/{attempt_id}/retrain` | 错题重练提交 |
| english | `GET /words/queue`、`POST /words/attempt` | 间隔重复队列出队与作答更新（简单间隔策略，非 FSRS） |
| | `GET /practice/sets`、`POST /practice/submit` | 出题训练组卷与提交判分 |
| | `POST /writing/framework-review`、`POST /writing/submit` | 异步：续写/应用文框架与习作批改 |
| jobs | `GET /jobs/{id}` | 异步任务统一轮询（pending/running/done/failed） |

约定：

- 写操作幂等键 `Idempotency-Key` 头，Redis 去重；
- 失败返回中性占位结构（`{"status":"failed","reason":"generation_unavailable"}`），不回退假数据；
- 分页统一 `?cursor=`，不返回无上限列表。

---

## 4. 异步任务

- 当前实现：FastAPI lifespan 内起单条 asyncio worker 循环，轮询 `jobs` 表（默认 0.25s）；原子认领（`UPDATE ... WHERE status='pending'` 抢占，多副本部署不双跑），认领即写租约 `lease_expires_at = now + JOB_LEASE_SECONDS`（默认 300s）；状态机 `pending → running → done|failed`；
- 崩溃恢复：worker 启动时与空闲期（每 5s 节流）扫描 `status='running' AND lease_expires_at < now` 的残留任务 → 计入 `attempts` 后重置 pending（清租约）；`attempts` 已达 `JOB_MAX_ATTEMPTS` 的残留直接判 failed（`WORKER_LEASE_EXPIRED`）。单进程顺序处理、无逐条心跳，长任务（AI 外呼）请调大 `JOB_LEASE_SECONDS`（须大于最长单任务耗时）；
- 多副本并发约束：副本 B 可能在副本 A 仍在执行（但租约已过期）时重置并重复执行同一任务——handler 必须幂等（先例：`memory.index` 按 `already_indexed`/contentHash 去重）；租约取宽默认值可显著缩小该窗口；
- 可配置重试：框架层按错误码分类（模块常量 `RETRYABLE_CODES`，`app/workers/__init__.py`），可重试码（AI/MEM 上游瞬时故障同族，含 `AI_UPSTREAM_UNAVAILABLE`）`attempts+1` 后回 pending 并按 5s×2^n 抖动退避（`lease_expires_at` 复用为「最早可认领时间」not_before）；耗尽 `JOB_MAX_ATTEMPTS`（默认 3）或错误码不可重试（如 `AI_NO_PROVIDER`、`unknown_job_kind`）→ 直接 failed 落 `result.error`。失败尝试不扣 AF，usage log 按每次调用记录；
- 配置项：`JOB_LEASE_SECONDS`（默认 300）、`JOB_MAX_ATTEMPTS`（默认 3），均在 `app/core/config.py` Settings；
- handler 注册表按 `kind` 分发，处理器内完成上游调用、结构化落库与计费；处理器抛 `WorkerError` 落 `result.error`，未预期异常统一 `WORKER_INTERNAL`，日志只记类型不泄内容；旧占位实现 `app/worker/runner.py` 已删除退役（零引用，唯一实现在 `app/workers/`）；
- 任务类型（均已有 handler）：`math.diagnose`、`math.variant_generate`（`app/workers/math.py`）；`composition.framework_review`、`composition.outline`、`composition.review`、`composition.material_generate`、`composition.material_verify`（`app/workers/chinese.py`）；`english.writing_review`（英语读后续写/应用文，stage 分流，`app/workers/english.py`）；
- `math.diagnose` 计费口径与 chat/OCR 共用 AF 池（`endpoint="math.diagnose"`），失败零产出不扣费；`imageAssetId` 入参且资产无 OCR 结果时 worker 现场识别（按 OCR 通道计费）后继续诊断；
- 诊断产出的 `misconceptionCandidates` 只随 job result 返回，不写 `misconceptions` 表——错因确证以作答（`attempts`）为准，避免候选污染计数；
- 每类任务带 prompt 模板版本号，结果 JSON 结构化入库，可追溯；
- 生成内容落库前过校验器（默写比对篇目库、数学答案复核、客观题唯一性检查），校验不过标记 `verification_status=fail` 不出队给学生；
- 规模化演进：任务量大时把同一 handler 注册表挂到 Redis 队列 + 独立 worker 进程，`jobs` 表语义不变。

### 4.1 种子数据导入

- 数据源：`data/seeds/`（语文 72 篇课标古诗文全文 + 12 道自编 bank 作文题、数学人教 A 版 5 模块/18 章/109 知识点大纲、英语 3874 高考词表 + 6 个自编 bank 写作任务（读后续写 3 + 应用文 3），来源与清洗记录见 `data/seeds/SOURCES.md`）；
- 导入器：`app/seeds.py`，CLI `python -m app.seeds [--data-dir PATH] [--subject chinese|math|english]`，幂等（按 `stem.title` / `kp.code` / `headword` 去重，重跑零新增）；
- 语文：每篇一条全文语料（`kind=dictation`，仅作旧数据兼容）+ 每道情境题一条 `kind=context`（题干含篇目、情境与空格，答案为对应名句）+ 每道 bank 作文题一条 `kind=writing_prompt`；情境题库导入时校验答案与原篇匹配，默写判分基准已按教材口径统一（赤壁赋「共适」）；
- 数学：三级 `knowledge_points` 树（模块 `math-bk{n}` → 章 `math-bk{n}-{c}` → 知识点 `…-{节号}-{序号}`），知识点一句话说明入 `description` 列（迁移 `c3f8d1a72b94`）；
- 英语：3874 词条入 `words`（`definitions=[{pos, meaning}]`，`level=gaokao-3500`）+ 每个写作任务一条 `kind=writing_prompt`（stem 含 title/introZh/material/type/framework 槽位）；
- 单词出队 bootstrap：用户首次请求 `GET /english/words/queue` 且无任何 `vocab_states` 时，自动为最前一批词（`max(limit, 20)`）建初始 state，保证新用户开箱有词可背。

---

### 4.2 管理审计与公共资源库

管理员可通过 `/api/v1/admin/library`、`/api/v1/admin/words` 和 `/api/v1/admin/knowledge-points` 查阅、编辑、预演导入、批量导入及导出 JSON。筛选、字段和错误契约见 [API_DESIGN.md](API_DESIGN.md)。全量导出最大 32 MiB，每次导入最多 500 行。恢复大型导出文件时分批提交，知识点按父级优先或将依赖放在同一批。

Alembic `a8c2e6f4b1d9` 新增 `admin_audit_logs`，并为 `content_items` 增加 `created_at`、`updated_at`、`version` 和 `source_key`。存量时间戳以迁移时间初始化，版本初始化为 1，通过 `(subject, kind, source_key)` 唯一索引保证有来源键的记录幂等。管理端编辑使用版本检查，语文原文与情境题在同事务中验证。知识点按 `code` 更新并校验最终父级图。SQLite 与 PostgreSQL 分别使用数据库写锁和事务级 advisory lock 序列化同类管理写入。

审计索引覆盖操作者、动作、目标和时间。数据库变更及其审计在同一事务提交，导入只为实际变化记录日志。同一请求使用服务端生成的 `requestId`。审计快照过滤凭证字段与常见凭证格式，兑换码和审核备注省略原文，导出只写摘要。文件 GC 在删除前提交 `started` 日志，结束后更新同一行至 `completed` 并写入删除计数。`started` 表示需检查该次清理的执行结果。`admin_ai` 的配置及密钥管理写入审计留待后续批次。

## 5. 数据库结构（PostgreSQL `hs_study`）

SQLAlchemy 2.0 声明式模型，Alembic 迁移。核心表：

```text
users                id, authentik_uid unique, username, email, name, role, plan(free|premium|owner), created_at, last_login_at
user_profiles        user_id fk, grade, province, textbook_version, daily_minutes, exam_date, subject_scopes jsonb

knowledge_points     id, subject, code, name, description, parent_id
content_items        id, subject, kind(exercise/dictation/word_meaning/translation/word/reading/writing_prompt/material),
                     stem jsonb, answer jsonb, explanation jsonb,
                     knowledge_point_ids jsonb, difficulty,
                     source_type(bank/ai_generated), verification_status, created_by
rubrics              id, subject, exam_type, province, dimensions jsonb

attempts             id, user_id, content_item_id, raw_answer jsonb, correct,
                     hint_used, duration_s, error_tags jsonb, created_at
misconceptions       user_id, knowledge_point_id, error_type, count, last_seen_at
mastery              user_id, knowledge_point_id, level, evidence jsonb, updated_at
review_tasks         id, user_id, subject, content_item_id, due_at, status, origin

writing_works        id, user_id, subject, work_type, title, created_at
writing_versions     id, work_id, version_no, framework jsonb, text, created_at
writing_feedbacks    id, version_id, rubric_id, score jsonb, dimensions jsonb,
                     paragraph_notes jsonb, overall, created_at
writing_materials    id, user_id, kind, title, content, themes jsonb, angles jsonb,
                     origin(ai/self), source, verification, note, created_at

vocab_states         user_id, word_id, fsrs_state jsonb, due_at, lapses
words                id, headword, phonetic, definitions jsonb, example jsonb,
                     collocations jsonb, confusions jsonb, level

jobs                 id, user_id, kind, params jsonb, status, result jsonb,
                     priority(free 0/premium 1/owner 2，入队快照), prompt_version, created_at, updated_at

ai_api_keys          id, user_id, name, token_hash unique, key_hint, enabled,
                     expires_at, last_used_at, created_at
ai_quota             id, user_id, period, kind(af|af_daily), used, limit_count, unique(user_id, period, kind)
ai_usage_logs        id, user_id, api_key_id nullable, request_id, model, endpoint,
                     status, error_code, latency_ms, first_token_ms,
                     prompt/completion/total/cache_read/cache_write_tokens（NULL=未上报或估算）,
                     units, created_at

assets               id, user_id, mime, size_bytes, sha256, filename, original_name,
                     ocr_status(none/done), ocr_text, ocr_engine, ocr_at,
                     unique(user_id, sha256), created_at
```

要点：

- `users` 只做身份映射，绝不存密码/凭证；
- 所有学生数据查询强制带 `user_id`，owner 的跨用户统计走独立只读接口；
- 软内容（题干、反馈）用 jsonb，结构由 Pydantic schema 把关；
- 内容库唯一真实来源是 `content_items` + 校验状态，前端展示层不做兜底硬编码；
- 图片字节落数据库（`asset_blobs`，PG BYTEA / SQLite BLOB / MySQL LONGBLOB with_variant；asset + blob 同事务提交，去重与配额检查先于写入），DB 亦存元数据与 sha256；`assets` 与 `ai_usage_logs` 同为 OCR 链路的落点。磁盘层已退役（STORAGE_DIR 仅遗留清理对象，归 GC 端点）。

Redis 用途：

```text
session:{sid}        会话（TTL 滑动 7 天）
queue:jobs           任务队列
job:{id}             任务状态缓存（DB 为主，Redis 加速轮询）
rl:{user}:{route}    生成类接口限流
cache:today:{uid}    今日任务缓存（写操作失效）
```

---

## 6. 目录结构（骨架范围）

```text
hs-study/backend/
  app/
    main.py            FastAPI 入口，挂路由与中间件
    core/config.py     环境变量配置（pydantic-settings）
    core/deps.py       get_db / get_current_user / require_owner
    core/session.py    Redis 会话管理
    db/engine.py       async engine 与 session factory
    db/base.py         DeclarativeBase
    models/            上表全部模型（users, profile, study, writing, jobs）
    schemas/           Pydantic 请求/响应模型（对齐前端 src/api/*.ts 返回结构）
    routers/           auth, profile, today, chinese, math, english, jobs
    worker/            任务消费占位（先实现框架与状态机，模型网关后接）
  alembic/             迁移
  tests/               鉴权依赖、行级隔离、判题核心的单测
  pyproject.toml       依赖：fastapi, uvicorn, sqlalchemy[asyncio], asyncpg,
                       redis, pydantic-settings, alembic, aiosqlite(测试), pytest, httpx
  .env.example         DATABASE_URL / REDIS_URL / APP_PORT / TRUSTED_HEADER 开关
```

骨架验收：

1. `uvicorn app.main:app` 可启动，`/api/v1/auth/session` 带模拟 `X-Authentik-*` 头返回用户并建会话（SQLite 测试库即可跑通主链路）；
2. 不带头 401、无 `user_id` 过滤的数据访问在依赖层被拦截（单测覆盖）；
3. 全部路由注册且 OpenAPI 可导出；pytest 通过。

---

## 7. 部署形态

- 本地 dev：`uvicorn --port 8310`，`DATABASE_URL` 指向现有 Postgres 新建库 `hs_study`（实施时执行 `CREATE DATABASE`，不动已有库）；
- 生产 Caddy 块草案（**本文档只记录，改动需本人批准后执行**）：

```caddyfile
study.xiaobocloud.fun {
  tls /etc/caddy/certs/xiaobocloud/wildcard/fullchain.pem /etc/caddy/certs/xiaobocloud/wildcard/privkey.pem
  forward_auth 127.0.0.1:9000 {
    uri /outpost.goauthentik.io/auth/caddy
    copy_headers X-Authentik-Username X-Authentik-Groups X-Authentik-Email X-Authentik-Name X-Authentik-Uid
  }
  reverse_proxy /outpost.goauthentik.io/* 127.0.0.1:9000
  handle /api/* {
    reverse_proxy 127.0.0.1:8310
  }
  handle {
    root * /srv/services/hs-study/dist
    try_files {path} /index.html
    file_server
  }
}
```

- 凭证与密钥只走 `.env`（git 忽略），不进代码与日志。

---

## 8. 实施顺序

1. **本次**：本文档定稿 + FastAPI 骨架（模型、鉴权依赖、会话、路由占位、单测）；
2. **下一步**：接真实 Postgres/Redis，Alembic 首版迁移，前端 `src/api/` 从 mock 切换到真实后端（保留 mock 开关）；
3. **再下一步**：模型网关 + 任务 worker，先跑通「数学拍题诊断」和「作文批改」两条端到端链路；
4. Authentik 建组/Provider 与 Caddy 上线块：按第 2.3 节清单，获批准后单独一次执行。
