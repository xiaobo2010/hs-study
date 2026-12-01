# CI 检查说明

本文件记录 `.github/workflows/ci.yml` 的检查范围、依赖契约与本地复跑方式。

推送到 `feat/chinese-workspace-backend-sync` 或 `main`，以及更新拉取请求时，GitHub Actions 会运行下表的全量检查。语文工作区分支的全量验收以对应提交的 CI 结果为准，本地可按需跑定向测试。

## 检查矩阵

| 环节 | 命令 | 说明 |
|---|---|---|
| 后端测试 | `python -m pytest`（cwd `backend/`） | Python 3.12、SQLite 隔离库、PostgreSQL 和 Redis 测试服务、根目录 Node 22 + pnpm 依赖及 `fonts-arphic-uming` |
| 前端类型检查 | `pnpm exec vue-tsc --noEmit` | 覆盖 `src/**` |
| 前端纯逻辑测试 | `bash scripts/test-frontend.sh` | 自动发现 `tests/frontend/*.test.ts`；支持按文件名定向运行 |
| 前端生产构建 | `VITE_USE_MOCK=false pnpm build` | 含 vue-tsc 与 Vite build，禁止 mock |
| 部署审批契约 | `bash scripts/release/tests/test-deploy-workflow.sh` | fake SSH/SCP 验证门禁、顺序和失败即停；无生产访问 |

## 前端测试入口 `scripts/test-frontend.sh`

流程：

1. 用仓库自带 `node_modules/.bin/tsc` 把 `tests/frontend/*.test.ts`（自动发现，无需维护清单）编译为 CommonJS 到 `mktemp` 临时目录，测试文件数在运行时打印。
2. 编译使用严格模式，`@/*` 走仓库 `tsconfig` 同款路径映射；`tests/frontend/vue-shim.d.ts` 提供最小 `.vue` 类型声明（`xiaobo-ui` 的 `index.ts` 会引用 `.vue`）。
3. 执行 `node --test`，`NODE_PATH` 指向仓库 `node_modules`，并为 `@/` 别名提供最小的临时 CJS 解析钩子（写在 `mktemp` 目录，不随仓库持久化）。
4. 退出时 `trap` 清理临时目录与全部编译产物。

已知且唯一容忍的编译诊断：`src/lib/mode.ts` 使用 `import.meta.env`，CommonJS 输出不允许该语法（TS1343）。该文件只服务浏览器构建，测试运行时把编译产物中的 `import.meta.env` 替换为 `process.env`。

容忍规则是 fail closed 的，必须同时满足才继续：

1. `tsc` 退出码非 0；
2. 日志中确实存在 `error TS` 行（无任何 `error TS` 行则直接失败，不因“没有错误行”而放行）；
3. 所有 `error TS` 行都精确匹配 `^src/lib/mode\.ts\([0-9]+,[0-9]+\): error TS1343: `；
4. 匹配到的 TS1343 至少 1 条。

任何其它诊断、或编译产物数量与测试文件数量不一致，脚本都以非 0 退出并打印完整 tsc 日志。别名钩子通过 `NODE_OPTIONS=--require=...` 传递，Node 的测试子进程会继承。

本地复跑（已 `pnpm install --frozen-lockfile`）：

```bash
bash scripts/test-frontend.sh
bash scripts/ci.sh   # 后端 + 类型 + 前端测试 + 构建
```

## 依赖契约

证据采集日期：2026-11-28（本机 pnpm 10.34.5、PyPI registry）。

- **pnpm / Node**：`pnpm-lock.yaml` 为 `lockfileVersion: '9.0'`；CI 通过 `pnpm/action-setup@v4` 固定 `pnpm@10.34.5`，Node 22。Vite 8 要求 Node `>=22.12`（Node 22 线）；本地升级验证使用 Node v22.22.1，冻结安装、类型检查、382 项前端用例和生产构建通过。新增缓存与生命周期测试及 Tailwind 迁移的最终验收另行记录；本轮升级尚未在远端 CI 运行。
- **Python**：CI 使用 3.12，本机 venv 为 3.14.4。对 `backend/requirements.lock.txt` 全部 51 个包逐一查询 PyPI JSON，`requires_python` 均包含 3.12（0 个不兼容、0 个查询失败）。其中：
  - `pillow==13.0.0`：`requires_python >= 3.11`，PyPI 提供 `pillow-13.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl`；
  - `sqlalchemy==2.1.9`、`starlette==1.10.0`、`fastapi==0.165.0`：`requires_python >= 3.11`。
- 注意：CI 安装命令是 `python -m pip install -e ".[test]"`，实际按 `pyproject.toml` 的范围约束解析，并非直接安装 lock。因此 CI 上实际解析到的版本组合**未知**（只在本地 3.14 venv 与 lock 核对过）；lock 仅作为兼容性证据与缓存键。若需要完全复现，应改为先装 lock 再 `--no-deps` 安装本地包（本次未改，避免超出本 lane）。
- 前端测试不新增任何运行时依赖，`vue`/`vue-router` 等均来自现有 `node_modules`。

## 运行约束

- `permissions: contents: read`，workflow 不写仓库内容、不使用 secrets。
- `concurrency: ci-<workflow>-<ref>`，`cancel-in-progress` 避免同分支堆积。
- 后端和前端 job 均 `timeout-minutes: 20`；部署审批契约 job 为 5 分钟。
- 后端 pytest step 通过 `HS_TEST_DB: ${{ runner.temp }}/hs_study_test.db` 把测试库放到 runner 临时目录，避免污染工作区和跨 job 残留；`backend/tests/conftest.py` 会据此设置 `DATABASE_URL`。`runner` 上下文只在 step 级可用，放在 job 级 `env` 会导致 workflow 无法解析（job 级 `env` 只允许 `github`/`needs`/`strategy`/`matrix`/`vars`/`secrets`/`inputs`）。
- 前端测试脚本不输出环境变量，不读取 `.env*` 或凭据文件。

## 后端 job 运行环境（远端 run 46148753315 实证）

远端首跑（2026-11-28，run 46148753315）结果 `8 failed, 1353 passed, 16 skipped`，日志 `/tmp/opencode/stairs-github-backend-failure.log`。逐项归因与处理：

| 失败 | 日志证据 | 处理 |
|---|---|---|
| `test_coach_tools.py::test_plot_allowed_expressions_compile_with_frontend_parser` | 子进程 `node -e ... require('typescript')`，`MODULE_NOT_FOUND`，`requireStack: ['/home/runner/work/hs-study/hs-study/[eval]']` | backend job 增加 `pnpm/action-setup@v4`（`10.34.5`）+ `actions/setup-node@v4`（Node 20）+ 根目录 `pnpm install --frozen-lockfile`（step 级 `working-directory: ${{ github.workspace }}`，覆盖 job 默认的 `backend`，避免装到 `backend/`） |
| `test_pdf_export.py` 5 个用例 + `test_chinese_domain.py::test_works_batch_versions_and_export`（PDF 导出 400） | `PdfFontUnavailable: pdf_font_unavailable: /usr/share/fonts/truetype/arphic/uming.ttc` | `sudo apt-get install -y --no-install-recommends fonts-arphic-uming`，随后 `test -r /usr/share/fonts/truetype/arphic/uming.ttc` 明确校验文件可读；未改应用默认字体路径 |
| `test_courseware.py::test_conversion_fails_closed_without_sandbox` | 远端期望 `courseware_sandbox_unavailable`，实际 `courseware_converter_unavailable` | 最终事实：本机 mock converter 可用、缺的是 LibreOffice sandbox；断言保留（仍要求 `courseware_sandbox_unavailable`），CI 不引入 LibreOffice。courseware 原 lane 修复后该文件安全测试 2 passed（`/tmp/opencode/stairs-courseware-ci-fix.log`，`-q` 输出 `.. [100%]`） |

其他说明：

- `test_coach_tools` 的 `require('typescript')` 从 `cwd=仓库根` 解析，因此必须安装根目录 `node_modules`；当前依赖使用 TypeScript 5.9.3。
- 本地证据（2026-11-28）：`dpkg -S /usr/share/fonts/truetype/arphic/uming.ttc` → `fonts-arphic-uming`；`test -r` 通过。
- 该 job 的 `pnpm install` 与前端 job 使用同一 lock（`pnpm-lock.yaml`，`lockfileVersion 9.0`）与同一 pnpm 版本。
- `fonts-arphic-uming` 在 Ubuntu noble(24.04)/jammy 的 packages.ubuntu.com 索引中存在（2026-11-28 查询 HTTP 200），本地 dpkg 证明该包安装后路径正是 `/usr/share/fonts/truetype/arphic/uming.ttc`。
- 本轮修复尚未在远端复跑；本 lane 未执行全套 pytest，远端结果待验收复验。
- 修复后定向复跑（主代理执行，2026-11-28）：PDF 导出 5 项 + chinese export、parser 等共 8 项通过，命令 exit 0，日志 `/tmp/opencode/stairs-ci-export-recheck.log`（`-q` 输出 `........ [100%]`）。

## 边界

- 实际部署见 `DEPLOY_CI.md`；自动检查只运行部署审批的本地模拟测试，不调用生产 SSH 或加载部署 secrets。
- 前端测试只覆盖纯逻辑与源码契约（含 `read()` 读取 `.vue` 文本的断言），不替代浏览器 E2E。
