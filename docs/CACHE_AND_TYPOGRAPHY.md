# 客户端缓存、字体与背景柔化

日期：2026-11-22。本轮只改代码，未提交、未部署、未改版本号与依赖。

## 客户端缓存分层

| 层 | 位置 | 内容 | 失效策略 |
|---|---|---|---|
| Service Worker | `public/sw.js` | 构建产物（JS/CSS/图片/图标）、`offline.html` | 缓存名带版本号，改版时把 `VERSION` 加一即清空旧缓存 |
| IndexedDB | `src/lib/idb.ts`、`src/lib/local-cache.ts` | 只读接口的 JSON 响应 | 按账号命名空间隔离，退出登录时整库清空 |
| 内存 | `src/lib/request-cache.ts` | 当日任务包 | 已有逻辑，完成任务时失效 |

### Service Worker 策略

- 导航请求：network-first，失败时回落到 `offline.html`（不缓存 HTML 文档，避免把登录后的页面留在公共设备上）。
- 静态资源（`/assets/`、`/workspace-art/`、图片、字体、CSS、JS）：cache-first，带内容哈希的产物天然不会过期。
- `/api/**`：完全不进 SW 缓存，交给下面的 IndexedDB 层，避免鉴权数据被缓存。
- 只在生产构建注册（`import.meta.env.PROD`），开发模式不受影响。

### IndexedDB 兜底

- 库 `hs-study-local`，仓库 `responses`，键为 `账号::接口路径`，账号来自登录会话的 `user:<id>`，未登录时为 `anonymous`。
- `requestJsonCached` 语义：命中且未过 TTL 直接返回；否则走网络并写回；网络失败或 5xx 时回落到过期副本；`AbortError` 不回落。
- 已接入的只读接口：`/api/v1/today/tasks`（60 秒）、`/api/v1/chinese/composition/topics`（10 分钟）、`/api/v1/math/daily`（5 分钟，键带当天日期）、`/api/v1/english/writing/tasks`（5 分钟）。
- 退出登录时调用 `clearLocalCache()` 并把作用域重置为 `anonymous`。

## 字体与背景

- 标题走楷体气质（`Kaiti SC`/`KaiTi`/`AR PL UKai CN`），西文仍用 Georgia；正文中文落到宋体（`Songti SC`/`SimSun`/`Noto Serif SC`），西文保持系统无衬线。全部是系统字体，不新增字体文件下载。
- 宋体笔画偏细，正文统一加 `font-weight: 500`、`letter-spacing: 0.012em` 与 `-webkit-text-stroke: 0.01em currentColor`，只加粗不换字体。
- 工作区插画改为「图片 + 遮罩淡出」：径向遮罩加上下边缘渐变，浅色模式下米色插画融进米白卡片，暗色模式下压暗降饱和后融进黑色卡片，不再是硬边矩形。
- 语文作文入口卡片的插画改成左右加上下双向渐变遮罩（`mask-composite: intersect`），暗色下同步压暗。

## 服务端长缓存（已上线）

已在 `tencent-43` 生效配置 `/etc/nginx/sites-enabled/study.conf` 的 `location /` 加上 `add_header Cache-Control $hs_study_cache_control always;`，策略写在 `http` 级文件 `/etc/nginx/conf.d/hs-study-cache.conf`：

| 路径 | Cache-Control |
|---|---|
| `/assets/`（带哈希的构建产物） | `public, max-age=31536000, immutable` |
| `/workspace-art/`、图标 | `public, max-age=86400` |
| `index.html`、`sw.js`、其余 | `no-cache` |

- 备份：`/var/backups/hs-study/cache-20261122/study.conf`（改动前原样保存）。回滚：还原该文件、删除 `/etc/nginx/conf.d/hs-study-cache.conf`、`nginx -t` 后 reload。
- 登录校验未放松：`/`、`/assets/*`、`/api/*` 对匿名请求仍返回 302 跳 authentik，验证过。
- 验证：临时在 `127.0.0.1:4181` 起同策略测试 server（已删除），实测 `/assets/index-Dh1hcSKK.js` 返回 `public, max-age=31536000, immutable`、`/workspace-art/essay.webp` 返回 `max-age=86400`、`/index.html` 与 `/sw.js` 返回 `no-cache`；正式配置 `nginx -t` 退出码 0 并已 reload。
- 想让 CDN 缓存静态资源，还需要一份不带登录跳转的独立静态域名（当前 `study` 子域整站受 SSO 保护，公共 CDN 无法命中）。

## EdgeOne 接入（已上线）

`study.xiaobocloud.fun` 已挂到腾讯云 EdgeOne，走免费版套餐，不花钱。

| 项 | 值 |
|---|---|
| 站点 ZoneId | `zone-3xqhip4p4z9m`（`xiaobocloud.fun`，CNAME 接入，加速区域 global，含中国大陆节点） |
| 套餐 PlanId | `edgeone-3xqi1c8x291z`（`plan-free`，不限流量） |
| 加速域名 | `study.xiaobocloud.fun`，CNAME `study.xiaobocloud.fun.eo.dnse2.com` |
| 回源 | IP `43.128.154.199`，HTTPS 443，Host 头 `study.xiaobocloud.fun` |
| 边缘证书 | EdgeOne 免费证书（TrustAsia DV，CN=study.xiaobocloud.fun，有效期至 2027-02-19） |
| 归属权验证 | TXT `edgeonereclaim.xiaobocloud.fun`（Cloudflare） |
| 证书委派验证 | CNAME `_dnsauth.study.xiaobocloud.fun` → `study.xiaobocloud.fun.eoacme0.com` |

### 缓存策略

不写规则引擎，靠源站 `Cache-Control` 决定（EdgeOne 默认遵循源站）：

| 路径 | 源站 Cache-Control | 边缘行为 |
|---|---|---|
| `/assets/` | `public, immutable, max-age=31536000` | 缓存一年，实测 `eo-cache-status: HIT` |
| `/workspace-art/`、图标 | `public, max-age=86400` | 缓存一天 |
| `/api/` | `no-store` | 不缓存 |
| 登录跳转、`/outpost.goauthentik.io/` | `no-store` | 不缓存 |
| `index.html`、`sw.js` | `no-cache` | 不缓存 |

免费版没有 Cookie 维度的缓存键，所以鉴权相关响应一律 `no-store`，避免把登录后的页面串给其他用户。

### 源站改动（tencent-43）

- `/assets/`、`/workspace-art/`、图标、`sw.js`、`offline.html`、证书校验目录改为免登录直取（构建产物不含密钥）。
- `/api/` 与登录跳转加 `Cache-Control: no-store`。
- 配置备份：`/var/backups/hs-study/edgeone-20261122/`（含改动前原文件与各阶段副本）。

### 回滚

1. DNS：`python3 /tmp/opencode/edgeone/dns-switch.py rollback` 把 `study` 恢复成 A `43.128.154.199` + AAAA `240d:c000:f05f:8a00:7a42:83c4:9290:0`。
2. nginx：还原 `/var/backups/hs-study/edgeone-20261122/study.conf` 后 `nginx -t` 并 reload。
3. EdgeOne：把加速域名状态停用（`ModifyAccelerationDomainStatuses`）或直接解绑套餐。

### 实测证据

- `https://study.xiaobocloud.fun/assets/index-Dh1hcSKK.js`：首次 `eo-cache-status: MISS`，第二次 `HIT` 且带 `age`，响应头 `cache-control: public, immutable, max-age=31536000`。
- `https://study.xiaobocloud.fun/`：302 跳 authentik，`cache-control: no-store`，边缘 `MISS`。
- `/api/v1/auth/session`：匿名 302 跳登录，未被缓存。
- 浏览器实测：`study.xiaobocloud.fun` → EdgeOne → 源站 → authentik 登录页「欢迎回来 - 统一身份认证」正常渲染，证书链为 `CN=study.xiaobocloud.fun`，`isSecureContext` 为真。
- 未做登录后的页面实测（需要有效 SSO 会话），未做多地区节点命中率抽样。

## 验证记录

- `VITE_USE_MOCK=false pnpm build`：退出码 0。
- 前端 focused 单测：`ocr-text` 与 `local-cache` 共 5 项通过（`node --test`）。
- 布局与 OCR 行为检查：`/tmp/opencode/hs-study-ocr-check.py` 退出码 0，48 组路由／屏宽／主题检查与 11 项 OCR 行为检查通过，换成宋体后没有出现横向溢出。
- Service Worker 与 IndexedDB 端到端：本地桩服务（`/tmp/opencode/hs-stub-server.py`，静态产物加假接口）上确认 SW 注册并激活、38 个静态产物进入缓存、IndexedDB 写入 `user:1::/api/v1/today/tasks`；断网重载后页面由 SW 提供、当日任务由 IndexedDB 兜底仍然显示。
- 未做真实手机与真实账号的跨设备验证，未做弱网（3G/丢包）实测。
