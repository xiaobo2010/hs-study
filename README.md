# 拾级（The Stairs）

面向高中生的自托管学习平台（hs-study）：作文与写作复盘、数学题库、英语与语文学习、课件与图书馆、OCR 与个人资源库，内置 AI 教练（Coach）与统一 AI 网关。

> 粗略版本，功能细节与设计约定以 `docs/` 内文档为准。

## 功能概览

- **今日**：每日任务、今日学习入口。
- **语文**：作文工作台（议论文审题、提纲、逐段写作、AI 内嵌辅助）、写作复盘（Coach，含历史会话与工具执行状态）、素材与语段、默写、语言升格。
- **数学**：题库浏览与练习、AI 找题与扩充工作台（来源授权、题型、难度估算、图形复核、差异预览）。
- **英语 / 课件 / 图书馆**：词汇学习、课件浏览、资料抓取与私有快照（HTML/文本/JSON/LaTeX/PDF 文字提取，图片走 OCR）。
- **个人空间**：资源库、练习档案、记忆图谱、备份导入导出。
- **账户**：免费 / Basic / Plus / Pro 套餐，AF 配额、存储与模型权限分档。
- **管理后台**：内容、用户、兑换码、AI 服务、审计与用量。

## 技术栈

| 层 | 技术 |
|---|---|
| 前端 | Vue 3 + TypeScript + Vite + Tailwind CSS 4 + Pinia + vue-router，内部组件库 `xiaobo-ui`（workspace 包） |
| 后端 | FastAPI + SQLAlchemy（async）+ Alembic，PostgreSQL（asyncpg，测试可用 SQLite），Redis |
| AI | 统一网关与多 provider 配置，流式 SSE；见 `docs/AI_GATEWAY.md` |
| 构建 / CI | Node 22 + pnpm，Python 3.12（CI）；GitHub Actions |

## 仓库结构

```
backend/        FastAPI 应用（app/）、Alembic 迁移、pytest 测试
src/            前端源码（views/ stores/ api/ components/）
packages/       xiaobo-ui 组件库
public/         静态资源
data/seeds/     种子数据（含校验和清单）
scripts/        数据导入、维护与验证脚本（ci.sh 为全量检查入口）
tests/frontend  前端 Node 测试
docs/           设计、部署与交接文档（索引见 docs/README.md）
.github/        CI 与部署工作流
```

## 开发与验证

```bash
pnpm install          # 前端依赖
pnpm dev              # 前端开发服务器
pnpm build            # 类型检查 + 生产构建

cd backend
pip install -e .      # 或使用 requirements.lock.txt
uvicorn app.main:app --port 8310

bash scripts/ci.sh    # 全量检查：pytest + vue-tsc + 前端测试 + 生产构建
```

## 发布与部署

生产部署由 GitHub Actions 执行，绑定 `production` 环境：仅 main 分支、仅仓库所有者手动触发，要求精确 SHA 与同 SHA CI 全绿。详见 `docs/DEPLOY_CI.md`。

## 文档

见 [`docs/README.md`](docs/README.md) 索引：架构设计、部署发布、功能数据、交接计划各类文档。

## 开源协议

待定。
