# hs-study 发布脚本

面向现有双机发布流程的固定 runbook：同一版本只打包一次，上传目录、上一 release 和既有 venv 全部显式传入。0.2.0 的实际结果见 `docs/RELEASE_0.2.0.md`。

## 契约

```
package.sh  ->  upload dir  ->  backup-*.sh  ->  prepare-*.sh  ->  activate-*.sh
                                                      |
                                                      +-> staging-backend.sh
```

| 脚本 | 机器 | 作用 |
|---|---|---|
| `package.sh` | 构建机 | 生成后端/种子/前端包、`SOURCE.txt`、`SHA256SUMS`、`dist-files.SHA256SUMS` |
| `backup-backend.sh` | 后端机 | 备份 systemd、配置、上一 release、PostgreSQL dump |
| `prepare-backend.sh` | 后端机 | 校验包并解包到新 release，复用既有 venv，权限设为 `hs-study`，调用 staging 验证 |
| `staging-backend.sh` | 后端机 | 用独立临时 SQLite 启动 release，检查 health/OpenAPI 后停止进程并清理 |
| `backup-frontend.sh` | 前端机 | 备份 nginx、证书元数据、当前 dist |
| `prepare-frontend.sh` | 前端机 | 解包到 `staging`，按动态 manifest 校验后复制到 `prepared`，再校验一次 |
| `activate-backend.sh` | 后端机 | 改写 drop-in、重启服务，失败自动回滚 drop-in |
| `activate-frontend.sh` | 前端机 | 只改 server-level root，`nginx -t`、reload，失败自动恢复配置 |
| `rollback-*.sh` | 各机 | 从备份 state 目录恢复上一 release |

`prepare-backend.sh` 和 `prepare-frontend.sh` 默认 **dry-run**，只有 `--apply` 才会创建目录或解包。`backup-*.sh`、`activate-*.sh`、`rollback-*.sh` 的既有行为未改。

## 一次完整发布

以下命令在仓库根执行；`<...>` 都是占位符，不包含任何凭证。

前后端同机部署时（`DEPLOY_BACKEND_HOST` 与 `DEPLOY_FRONTEND_HOST` 相同），发布只上传一次包，备份 state 分别落在 `$DEPLOY_STATE_ROOT/backend` 与 `$DEPLOY_STATE_ROOT/frontend`；回滚命令里的 `HS_STATE_ROOT` 必须指向对应目录。

```bash
VERSION=0.2.0
TS="$(date +%Y%m%d-%H%M%S)"
PREV_BACKEND=/opt/hs-study/releases/0.1.9-20261127-165305
PREV_FE=/www/study/prepared/0.1.9-20261127-165305/dist
VENV="$PREV_BACKEND/.venv"
BACKEND_UPLOAD="/var/tmp/hs-release-$VERSION-$TS"
FRONTEND_UPLOAD="/var/tmp/hs-release-$VERSION-$TS"
```

### 1. 打包

```bash
bash scripts/release/package.sh \
  --version "$VERSION" \
  --ts "$TS" \
  --out "/tmp/opencode/hs-release-$VERSION-$TS"
```

产物必须包含：

```
SOURCE.txt
SHA256SUMS
PACKAGE.txt
dist-files.SHA256SUMS
backend-$VERSION-source.tar.gz
data-seeds-$VERSION.tar.gz
frontend-$VERSION-dist.tar.gz
```

### 2. 上传

后端机和前端机各自需要同一份上传目录；路径可以不同，分别作为参数传入。`SOURCE.txt` 的 `version`/`ts` 必须与命令行一致。

```bash
ssh <user>@<backend-host> "install -d -m 0700 '$BACKEND_UPLOAD'"
scp -r "/tmp/opencode/hs-release-$VERSION-$TS/." "<user>@<backend-host>:$BACKEND_UPLOAD/"

ssh <user>@<frontend-host> "install -d -m 0700 '$FRONTEND_UPLOAD'"
scp -r "/tmp/opencode/hs-release-$VERSION-$TS/." "<user>@<frontend-host>:$FRONTEND_UPLOAD/"
```

### 3. 后端：备份 -> 预演 -> 准备

```bash
sudo bash scripts/release/backup-backend.sh "$VERSION" "$TS" "$PREV_BACKEND"

sudo bash scripts/release/prepare-backend.sh \
  "$VERSION" "$TS" "$BACKEND_UPLOAD" "$VENV"

sudo bash scripts/release/prepare-backend.sh --apply \
  "$VERSION" "$TS" "$BACKEND_UPLOAD" "$VENV"
```

`prepare-backend.sh --apply` 会：

1. 在 upload 目录执行 `sha256sum -c SHA256SUMS`，校验 `SOURCE.txt` 的 `package=hs-study`、`version`、`ts`。
2. 检查归档内 `./app/main.py`、`pyproject.toml`、`alembic.ini`、Alembic revision、`seeds/`，并拒绝绝对路径、`..`、`.env`、数据库、证书等路径。
3. 从归档读取 app 版本，必须等于 `version`。
4. 拒绝覆盖已存在的 `/opt/hs-study/releases/<version>-<ts>`。
5. 解包到 `<release>/backend` 和 `<release>/data/seeds`，把 `<release>/.venv` 指向传入的既有 venv；不执行 `pip install`。
6. 设置 `root:hs-study`，目录 `0750`、文件 `0640`，并检查 `hs-study` 可读可执行。
7. 写入 `PREPARED.txt`。
8. 调用 `staging-backend.sh --apply`：临时 SQLite 启动、`/healthz`、`/openapi.json` 版本和路径数检查，然后停止进程、删除临时目录。

默认路径与环境：

```bash
HS_RELEASES_ROOT=/opt/hs-study/releases
HS_SERVICE_USER=hs-study
HS_SERVICE_GROUP=hs-study
HS_STAGE_PORT=8339          # 可设 auto 自动选空闲端口
HS_STAGE_TMP_ROOT=/tmp
```

0.2.0 沿用现场解析出的既有 venv `/opt/hs-study/releases/0.1.3-20261122-092253/.venv`；不升级、不安装依赖。实际发布时间戳应沿用本次两机 verified backup state 中的值。

预演不会创建目录；`--apply` 后任何一步失败，脚本只删除本次自己创建、且路径严格匹配 `<releases>/<version>-<ts>` 的不完整 release，方便原参数重跑。

### 4. 前端：备份 -> 预演 -> 准备

```bash
sudo bash scripts/release/backup-frontend.sh "$VERSION" "$TS" "$PREV_FE"

sudo bash scripts/release/prepare-frontend.sh \
  "$VERSION" "$TS" "$FRONTEND_UPLOAD" "$PREV_FE"

sudo bash scripts/release/prepare-frontend.sh --apply \
  "$VERSION" "$TS" "$FRONTEND_UPLOAD" "$PREV_FE"
```

`prepare-frontend.sh --apply` 会：

1. 校验 `SHA256SUMS`、`SOURCE.txt` 的版本和时间戳。
2. 校验 `frontend-$VERSION-dist.tar.gz` 的条目集合与 `dist-files.SHA256SUMS` 完全一致；数量、`index.html`、`sw.js` 的 hash 与 `PACKAGE.txt` 对齐。文件数按 manifest 动态比较，不写死历史构建文件数。
3. 拒绝覆盖已存在的 staging 或 prepared 目录。
4. 解包到 `/www/study/staging/<version>-<ts>/dist`，执行 `sha256sum -c dist-files.SHA256SUMS`。
5. 复制到 `/www/study/prepared/<version>-<ts>/dist`，再次执行同一份 manifest 校验。
6. 写入 `PREPARED.txt`。不改 nginx 配置、证书、`pki-validation` 或生产入口。

路径可用 `HS_FE_ROOT`、`HS_STAGING_ROOT`、`HS_PREPARED_ROOT` 覆盖。默认：

```bash
HS_FE_ROOT=/www/study
HS_STAGING_ROOT=/www/study/staging
HS_PREPARED_ROOT=/www/study/prepared
```

### 5. 迁移与激活

先现场核对上一活动 release、venv 真实目标与数据库 head，不能只复制上述示例。后端 prepare 的 SQLite `create_all` 只验证应用启动，不证明 Alembic 迁移。需要迁移时，先在隔离数据库验证，再在新 release 的 backend 目录加载目标运行环境执行 Alembic；不输出连接凭证。0.2.0 的目标 head 为 `c9d1e5a7b3f2`。

后端激活前确认备份 state 已 verified，并传入迁移后的目标 Alembic head：

```bash
sudo bash scripts/release/activate-backend.sh \
  --alembic-head <head> \
  "$VERSION" "$TS" \
  "/opt/hs-study/releases/$VERSION-$TS" \
  "$PREV_BACKEND"
```

前端，先预演再正式改 root：

```bash
sudo bash scripts/release/activate-frontend.sh --dry-run \
  --manifest "$FRONTEND_UPLOAD/dist-files.SHA256SUMS" \
  "$VERSION" "$TS" \
  "/www/study/prepared/$VERSION-$TS/dist" \
  "$PREV_FE"

sudo bash scripts/release/activate-frontend.sh --apply \
  --manifest "$FRONTEND_UPLOAD/dist-files.SHA256SUMS" \
  "$VERSION" "$TS" \
  "/www/study/prepared/$VERSION-$TS/dist" \
  "$PREV_FE"
```

准备脚本本身不激活生产；激活仍由既有脚本完成，并继续要求备份 state 和既有 drop-in/nginx 契约。

### 6. 回滚

备份 state 目录里保存了脚本快照：

```bash
sudo bash /var/backups/hs-study/$VERSION-$TS/scripts/rollback-backend.sh "$VERSION" "$TS"
sudo bash /var/backups/hs-study/$VERSION-$TS/scripts/rollback-frontend.sh "$VERSION" "$TS"
```

## 上传代理上限

`configure-upload-limit.sh` 只修改指定 location 的 `client_max_body_size`，默认预演。`frontend` 作用于 `/api/`，`backend` 作用于 `/`；`frontend-auth` 为内部 `/_study_auth` 设置同一上限，避免 SSO 子请求按继承的小上限拒绝原始 Content-Length。该内部 location 仍禁止转发请求体、保留全部鉴权设置。要求本次对应角色的 release 备份 verified 且校验和一致。默认 101 MiB，为最大 100 MiB 文件和 multipart 预留余量，后端仍按实际套餐执行 10 / 25 / 100 MiB 限制。

```bash
STATE="/var/backups/hs-study/$VERSION-$TS"
sudo bash scripts/release/configure-upload-limit.sh --role frontend --state "$STATE"
sudo bash scripts/release/configure-upload-limit.sh --role frontend --state "$STATE" --apply
sudo bash scripts/release/configure-upload-limit.sh --role frontend-auth --state "$STATE" --apply
```

后端机使用 `--role backend`。配置与 reload 失败会自动还原本次写前快照。配置回滚只替换该值、保留后续 root 等其他设置，若上限已发生后续变动则拒绝覆盖：

```bash
sudo bash scripts/release/configure-upload-limit.sh --role frontend --state "$STATE" --restore
sudo bash scripts/release/configure-upload-limit.sh --role frontend-auth --state "$STATE" --restore
sudo bash scripts/release/configure-upload-limit.sh --role backend --state "$STATE" --restore
```

脚本支持 `HS_NGINX_CONF`、`HS_NGINX`、`HS_NGINX_UNIT`，用于指定本机 nginx 的实际配置与 reload 服务。生产应先在隔离 nginx 实例验证合法大小完整读取、超限拒绝，再应用到现有代理；不放开身份门禁。

## staging 单独运行

`prepare-backend.sh --apply` 已自动调用；排障时可单独预演或执行：

```bash
sudo bash scripts/release/staging-backend.sh "$VERSION" "/opt/hs-study/releases/$VERSION-$TS"

sudo bash scripts/release/staging-backend.sh --apply --port auto \
  "$VERSION" "/opt/hs-study/releases/$VERSION-$TS"
```

隔离边界：

- 用 `env -i` 只传显式 allowlist：`DATABASE_URL` 指向私有临时目录下的 SQLite，`SCHEMA_AUTO_CREATE=true`，`REDIS_URL` 为空，`COOKIE_SECURE=false`，`APP_PORT` 为临时端口。
- 不读取 `.env`、`/etc/hs-study/production.env` 或任何继承的生产密钥；临时库为空，不导入 `data/seeds`，不迁移。
- 没有 AI key，不发起外部 AI 调用。
- 退出时向进程组发 TERM，必要时 KILL，并等待回收；临时目录默认删除。设 `HS_STAGE_KEEP_TMP=1` 可保留日志，进程仍会停止。

## 可调环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `HS_RELEASES_ROOT` | `/opt/hs-study/releases` | 后端 release 根 |
| `HS_SERVICE_USER` / `HS_SERVICE_GROUP` | `hs-study` | release 所有权与读取检查 |
| `HS_STAGE_PORT` | `8339` | 临时端口；`auto` 自动选择 |
| `HS_STAGE_TMP_ROOT` | `/tmp` | 临时 SQLite/log 根；需对 `hs-study` 可进入 |
| `HS_STAGE_RETRIES` / `HS_STAGE_RETRY_SLEEP` | `30` / `1` | health 重试 |
| `HS_STAGE_MIN_PATHS` | `1` | OpenAPI 最少路径数 |
| `HS_STAGE_KEEP_TMP` | `0` | 保留临时目录用于排障 |
| `HS_SKIP_STAGING` | `0` | 跳过 staging（仅排障，正常发布不要用） |
| `HS_FE_ROOT` | `/www/study` | 前端根 |
| `HS_STAGING_ROOT` / `HS_PREPARED_ROOT` | `$HS_FE_ROOT/staging` / `$HS_FE_ROOT/prepared` | 前端两阶段目录 |
| `HS_ALLOW_NONROOT` | `0` | 仅本地 fixture 测试用，生产不要设 |

## 安全边界

- 准备脚本不安装依赖、不执行 Alembic、不导入 seed、不重启服务、不改 nginx、不激活 release。
- 不读取 `.env`、凭证、证书私钥；归档若包含 `.env`、`.venv`、`node_modules`、数据库、`*.pem`、`*.key` 等直接拒绝。
- upload 目录先做整包 SHA256 校验，再检查 `SOURCE.txt` 的版本/时间戳；前端 manifest 在 staging 和 prepared 各校验一次。
- 已存在的 release/staging/prepared 一律拒绝覆盖；失败只清理本次创建的不完整目录。
- 激活与回滚继续使用既有脚本，准备脚本不绕过备份验证。

## 本地检查

```bash
bash -n scripts/release/prepare-backend.sh
bash -n scripts/release/prepare-frontend.sh
bash -n scripts/release/staging-backend.sh
bash scripts/release/tests/run-tests.sh
```

fixture 测试覆盖：dry-run 不落盘、hash 与 SOURCE 版本拒绝、重复 release 拒绝、venv 只链接不安装、`0750/0640` 权限、临时 SQLite health/OpenAPI、进程与临时目录清理、前端 manifest 动态数量与篡改拒绝、PACKAGE 数量不一致拒绝。测试全部在临时目录内运行，不访问生产、不读取凭证。
