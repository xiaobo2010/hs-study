# 生产部署 CI（已批准后手动触发）

`deploy.yml` 只做一件事：把一次明确的、由仓库 owner 发起的 `workflow_dispatch` 当成生产部署批准，并在同一 SHA 的 CI 已通过、构建产物溯源干净的前提下，复用既有 `scripts/release/` 发布链完成双机部署。普通 `push` / `pull_request` 不会触发部署。

## 审批模型

- 触发事件只能是 `workflow_dispatch`，且 `github.ref == refs/heads/main`。
- `github.actor` 与 `github.triggering_actor` 都必须等于 `github.repository_owner`。`triggering_actor` 覆盖 rerun 场景，避免别人 rerun 已有 run 绕过审批。
- 必须输入完整 40 位小写 `confirm_sha`，并且严格等于本次 `github.sha`；不接受短 SHA、大写或分支名。
- workflow job 的 `if` 与 `scripts/release/deploy-approved.sh` 内部各校验一遍，双保险。
- 部署 job 绑定 `production` environment：required reviewer 只有 owner，deployment branch policy 只允许 `main`；分支引用拿不到 environment，也进不了审批队列。
- 部署凭据只存放在 `production` environment secrets，仓库级 Actions secrets 保持为空；SSH key 为专用部署密钥，与日常运维密钥分离。
- `main` 由分支 ruleset 保护：只有 owner 能更新、删除或强推；其他协作者只能在分支上工作，进 `main` 与生产部署都由 owner 执行并审核。

## CI 成功门

部署 job 在 checkout 前调用 Actions API（`permissions: actions: read`）：

1. 按 `head_sha` 找到该 SHA 的 `CI` workflow run。
2. 只接受 `event=push`、`head_branch=main` 的 run。
3. 该 SHA 最近一次 `CI` run 必须 `status=completed`、`conclusion=success`。
4. 再读取该 run 的 jobs，要求 `Backend (Python 3.12)`、`Frontend (Node 22 + pnpm)` 和 `Deployment approval contract` 三个 job 的 `conclusion` 都是 `success`。

因此“后端正向通过、前端失败”或反之都不会放行；部署门禁测试本身失败也不会放行。若该 SHA 的 CI 还在运行、最近一次失败或被取消，部署直接失败。

## GitHub Secrets

只在下述已批准 deploy job 的最后一个 step 注入；前面的 CI 门、checkout、构建步骤不加载这些 secret。私钥只写入 runner 的私有临时目录（`0600`），不打印、不上传 artifact、不进入缓存，脚本退出时删除。

| Secret | 内容 |
|---|---|
| `DEPLOY_BACKEND_HOST` | 后端机主机名或 IP |
| `DEPLOY_BACKEND_USER` | 后端 SSH 用户 |
| `DEPLOY_BACKEND_SSH_KEY` | 后端部署私钥全文（多行 secret） |
| `DEPLOY_BACKEND_KNOWN_HOSTS` | 固定后端主机公钥的 known_hosts 行 |
| `DEPLOY_FRONTEND_HOST` | 前端机主机名或 IP |
| `DEPLOY_FRONTEND_USER` | 前端 SSH 用户 |
| `DEPLOY_FRONTEND_SSH_KEY` | 前端部署私钥全文（多行 secret） |
| `DEPLOY_FRONTEND_KNOWN_HOSTS` | 固定前端主机公钥的 known_hosts 行 |

SSH 使用 `BatchMode=yes`、`StrictHostKeyChecking=yes`、`UserKnownHostsFile=<secret>`，并禁用全局 known_hosts。仓库里不保存任何主机、用户、密钥或 known_hosts 值。当前已配置 8 项 GitHub Actions secrets（后端/前端各 4 项）。首轮 run `46150822071` 在 migrate 阶段失败；后续 run `46152777244` 已成功发布 `52f999b`，最终活动目录应在每次部署前实查。

## 输入与自动值

| 输入 | 说明 |
|---|---|
| `confirm_sha` | 完整 40 位小写 SHA，必须等于 `github.sha` |
| `prev_backend` | 当前活动后端 release 绝对路径 |
| `prev_frontend` | 当前活动前端 dist 绝对路径 |
| `venv` | 既有生产 venv 绝对路径，只读复用 |

版本从 `package.json` 的 `version` 自动读取；时间戳由 workflow 用 `date -u +%Y%m%d-%H%M%S` 生成。两者都会进入 `SOURCE.txt`，与包内归档名、prepare/activate 参数严格比对。

所有输入先进入环境变量，再由 Python 校验为安全绝对路径（仅 `[A-Za-z0-9._/-]`，拒绝 `/`、`..`），然后才交给 shell。脚本不会把输入直接拼进 `ssh` 命令字符串，远程命令参数逐个 `printf %q` 转义。

## 构建与包溯源

部署 job 在 `main` 上 checkout `github.sha`，不使用 PR merge ref：

1. `pnpm/action-setup@v4` 固定 pnpm `10.34.5`，随后 `actions/setup-node@v4` 开启 `cache: pnpm` 并指向 `pnpm-lock.yaml`，再执行 `pnpm install --frozen-lockfile`，沿用已由 CI 验证的 v9 lockfile。
2. `VITE_USE_MOCK=false pnpm build`，生产构建。
3. 构建后再次要求工作树干净。
4. `scripts/release/package.sh` 生成后端、种子、前端包、`SOURCE.txt`、`SHA256SUMS`、`dist-files.SHA256SUMS`。
5. 校验 `SOURCE.txt`：`git_head == confirm_sha`、`dirty_files=0`、`status_hash` 与 `worktree_diff_hash` 都等于空树 SHA-256，并执行 `sha256sum -c SHA256SUMS`。

`deploy-approved.sh` 在上传前会再检查一次同样的溯源字段与包校验和。

## 双机自动链

两台机器上传同一份包，路径都是 `/var/tmp/hs-deploy-<version>-<ts>-<sha12>/{package,scripts}`。上传后立即对目录 `chown root:root`，再执行远程 helper，避免部署用户在上传目录里篡改脚本。

远程 helper `deploy-remote.sh` 只接受固定 action 与安全参数，所有动作都要求 root：

1. `verify-upload`：两机各自校验 `SHA256SUMS`、`SOURCE.txt` 版本/时间戳/`git_head`/`dirty_files`。
2. `backup-backend` / `backup-frontend`：复用既有备份脚本，并在调用前再次核对现场：后端 `systemctl show WorkingDirectory` 必须等于 `prev_backend/backend`，前端 nginx server-level root 必须等于 `prev_frontend`；备份完成后再核对 `backup-verified.txt` 中的 `baseline_cwd` / `active_root`。不匹配就停止，不猜线上状态。备份 state 写入 `/var/backups/hs-study/<version>-<ts>` 并生成 `backup-verified.txt`。

   当前 `main` 已经部署 0.2.0，而本轮用户尚未提升版本号，因此本次批准发布仍是 0.2.0。既有 `backup-backend.sh` 默认拒绝“线上 cwd 已经是同版本”的 baseline；remote helper 只在这次已批准调用中显式传 `HS_ALLOW_SAME_VERSION=1`，不改旧脚本，也不擅自升版本。唯一发布身份由 `<version>-<timestamp>` 与 `confirm_sha` 共同确定，同版本不同 timestamp/SHA 是不同 release 目录，不会覆盖旧 release。
3. `prepare-backend`：复用 `prepare-backend.sh --apply`，新 release 解包、复用传入 venv、自动跑独立 SQLite staging（`HS_STAGE_PORT=auto`）。不安装依赖、不迁移、不导入 seed、不激活。
4. `prepare-frontend`：复用 `prepare-frontend.sh --apply`，独立 staging → 逐文件 manifest 校验 → prepared → 再校验。不改 nginx。
5. `check-deps`：在激活前审计新 release 的 venv。
6. `alembic-head`：从新 release 的 Alembic 脚本解析唯一目标 head。
7. `migrate`：需要时迁移（见下节）。
8. `activate-backend`：把目标 head 传给 `activate-backend.sh --alembic-head`，由既有脚本写 drop-in、重启、校验 health / OpenAPI 版本 / 工作目录。
9. `activate-frontend`：先 dry-run 再 `--apply`，只改 server-level root，`nginx -t`、reload、探针校验。

任一步失败立即停止，后续步骤不会执行。

## 迁移策略

- 迁移只在新 release 的 `backend/` 目录、用新 release 的 `.venv/bin/alembic` 生成 SQL，不使用主机上其他 release 或全局 Python。
- 迁移前要求后端备份 state 的 `backup-verified.txt` 存在、版本/时间戳匹配，`kind=backend`，且完整 `SHA256SUMS` 校验通过。脚本还会按 stamp 里的 `dump=` 安全文件名确认 `$state/$dump` 存在且非空；不能只依赖一个假 stamp。备份未验证或 dump 缺失/为空就不会迁移。
- 应用角色 `hs_study` 不是表 owner，直接 `alembic upgrade` 会报 `must be owner of table ai_models`。因此当前路径为：先在新 release cwd/venv 下用离线模式生成目标区间 SQL，过滤掉 Alembic 自带的事务包裹，再由本机 PostgreSQL owner `postgres` 通过本地 peer 认证、以 `psql -1 -v ON_ERROR_STOP=1` 在单个事务中应用；同一 SQL 更新 `alembic_version`，随后用 owner 连接复核目标 head。
- 迁移不读取生产 env，也不需要数据库管理员密码：owner 连接走 `sudo -n -u postgres psql -d study` 的本地 peer。生成 SQL 只使用 dialect-only URL，不连接数据库。Alembic/psql 输出写入 state 下 `0600` 日志，屏幕只输出 `migration=applied|not-needed` 与 head。
- 如果读不到当前 head，脚本拒绝猜测并失败，不会在未知 schema 上继续激活。生成的 SQL 必须包含目标 `alembic_version` 更新；owner apply 失败时单事务回滚。
- 该 owner-apply 路径面向当前项目的 DDL/静态 SQL 迁移。若以后出现需要在线 Python 数据回填或复杂 `get_bind()` 逻辑的迁移，应单独评审 admin 连接方案，不能默认认为离线 SQL 仍等价。
- 2026-11-28 首次部署在 migrate 阶段失败：应用角色执行 `ALTER TABLE ai_models ADD COLUMN logo_url` 报 `must be owner of table ai_models`，事务回滚，数据库 head 仍为 `c9d1e5a7b3f2`，`logo_url` 列数为 0。当前 owner-apply 路径即为该故障的修复。
- 迁移是前向操作。部署失败不会假装存在跨机事务或数据库事务回滚；已验证的 PostgreSQL dump 是恢复点，但是否恢复必须单独决策，且恢复本身具有破坏性。

## 生产 venv 依赖审计

`backend/pyproject.toml` 新增直接依赖 `pillow>=13,<14`，代码在 `app/schemas/admin_ai.py` 直接 `from PIL import Image`。部署不会偷偷执行 `pip install`。

激活前 `check-deps` 在既有 venv 中检查：

- `fastapi`、`uvicorn`、`sqlalchemy`、`asyncpg`、`redis`、`pydantic_settings`、`alembic`、`httpx`、`multipart`、`reportlab`、`sympy`、`cryptography`、`edge_tts`、`PIL.Image` 均可导入。
- 各 distribution 版本满足 `pyproject.toml` 的下界；`pillow` 必须落在 `[13,14)`。
- 任何缺失或不满足都 fail before activate，并明确提示“未执行 pip install，需要人工按审计过的 requirements 修 venv”。

依赖由获授权的操作者按已审阅的锁定清单另行 provision，然后运行批准 SHA 的部署；不要把 `pip install` 加进 workflow 或远程激活脚本。本轮依赖升级要求 `cryptography>=50,<51`，旧生产 venv 尚未按新 lock 更新；发布前须准备独立 venv，验证依赖审计与 staging 后再传给部署流程。旧 venv 保留为回滚依赖，不原地升级。

## 失败语义与回滚

- 备份、prepare、依赖审计、迁移阶段失败：生产服务与 nginx root 未被激活脚本触碰，仍在旧发布。
- 后端 activate 失败：`activate-backend.sh` 自己恢复 drop-in、重启并验证旧版本；脚本报告 `backend_activate_attempted=1 backend_activated=0`。
- 前端 activate 失败：`activate-frontend.sh` 自己恢复 nginx 配置、`nginx -t`、reload 并验证探针；脚本报告 `frontend_activate_attempted=1 frontend_activated=0`。
- 后端已激活、前端失败：后端保持新版本、前端保持旧版本。这是有意的分阶段状态，不会声称跨机回滚。失败摘要会给出两机既有 rollback 命令：

```bash
sudo bash /var/backups/hs-study/<version>-<ts>/scripts/rollback-backend.sh <version> <ts>
sudo bash /var/backups/hs-study/<version>-<ts>/scripts/rollback-frontend.sh <version> <ts>
```

- 迁移已应用而部署失败：数据库仍是新 schema，不自动 downgrade，也不自动恢复 dump。先评估兼容性，再决定回滚应用还是从已验证 dump 恢复。

## 手动触发示例

```bash
gh workflow run deploy.yml --ref main \
  -f confirm_sha=<40-hex-sha> \
  -f prev_backend=/opt/hs-study/releases/<current-version>-<ts> \
  -f prev_frontend=/www/study/prepared/<current-version>-<ts>/dist \
  -f venv=/opt/hs-study/releases/<venv-release>/.venv
```

触发前确认：

- 目标提交已在 `main`，且该 SHA 的 `CI` workflow 最近一次 push run 成功，backend/frontend 两个 job 都成功。
- `prev_backend` 就是当前 systemd 服务工作目录，`prev_frontend` 就是当前 nginx server-level root。备份脚本会现场核对，不匹配直接失败。
- `venv` 是现有生产 venv，且已包含 `pillow>=13` 等依赖。
- dispatch 后 job 停在 `production` environment 审批（required reviewer 为 owner）；批准后才执行部署步骤。

## 本轮边界

- 8 项部署凭据（后端/前端各 4 项：host、user、SSH key、known_hosts）存放在 `production` environment secrets，仓库级 Actions secrets 为空。
- 首轮部署 run `46150822071` 在 migrate 阶段因表 owner 失败；后续 run `46152777244` 已完成备份、迁移与双机激活，生产基线为 `52f999b`、DB head `a4d8e2c7f901`。此前失败记录仅说明历史故障，不代表当前状态。
- owner-apply 路径只应用 Alembic 离线生成 SQL，不手写 schema；生产迁移仍需主代理审阅后重新 dispatch。
- 本轮依赖升级同步修改 CI 与部署门中的 Node 22 job 名称，并对齐依赖审计下界；相关改动必须一起提交。
- 本轮推送只自动跑 CI；部署只能由 owner 在 `main` 手动 dispatch。

## 本地验证

```bash
bash -n scripts/release/deploy-approved.sh
bash -n scripts/release/deploy-remote.sh
bash scripts/release/tests/test-deploy-workflow.sh
```

测试使用 fake `ssh` / `scp`，不访问网络或生产。覆盖：bash 语法、workflow 审批与 CI 门静态约束、owner/`triggering_actor`/ref/SHA 拒绝、恶意路径拒绝、上传/备份/prepare/依赖审计/迁移/激活命令顺序、prepare 或 migrate 失败后绝不 activate、私钥内容不进入命令日志。迁移专属测试还覆盖：离线 SQL 由新 release venv 生成、dialect-only URL、owner `psql -1` 应用、外层 BEGIN/COMMIT 剥离、`alembic_version` 更新断言，以及 owner apply 失败时不写成功结果、head 不变。
