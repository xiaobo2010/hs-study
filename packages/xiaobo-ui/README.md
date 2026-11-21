# xiaobo-ui

「拾级」的设计库：token 层 + Tailwind preset + 通用组件壳。设计原则见仓库 `docs/DESIGN.md`。

## 安装（workspace 本地包）

```json
{
  "dependencies": {
    "xiaobo-ui": "workspace:*"
  }
}
```

## 用法

入口 CSS 引入 token 与基础层，再接 Tailwind 三行指令（@import 会由 Vite 内联，@apply 在消费方的 Tailwind 中编译）：

```css
@import 'xiaobo-ui/tokens.css';
@import 'xiaobo-ui/base.css';
@tailwind base;
@tailwind components;
@tailwind utilities;
```

Tailwind 配置改用 preset，content 需包含本包源码（组件模板里的类名才能被扫描）：

```js
import preset from 'xiaobo-ui/tailwind.preset.js'

export default {
  presets: [preset],
  content: ['./index.html', './src/**/*.{vue,ts}', './packages/xiaobo-ui/src/**/*.{vue,ts}'],
}
```

组件与映射从包入口导入：

```ts
import { AppSidebar, MobileNav, PageHeader, ProgressRing, subjectText } from 'xiaobo-ui'
import type { NavGroup } from 'xiaobo-ui'
```

## 结构

- `src/tokens.css`：全部 CSS 变量（双表面、三级墨色、身份色槽位、状态色、线、动效时长）
- `src/base.css`：body 基线 + `.card / .btn 系列 / .chip / .input / .label / .fade-slide`，以及骨架屏 / 打字光标 / 思考点等动效工具类；含全站 `:focus-visible` 描边与 `prefers-reduced-motion` 降级
- `src/tailwind.preset.js`：颜色映射、字号档位（含 `2xs` 13px）、字体栈、两级阴影
- `src/components/`：见下表
- `src/lib/subject.ts`：SubjectKey 身份色槽位与类名映射
- `src/lib/ui.ts`：TabItem / FeedbackKind / StatusTone / ChatRole / ChatStatus 等共享类型

领域组件（习作批改、默写对比、单词卡等）不属于本库，它们是设计库之上的应用组合层。

## 组件速查

### 导航与页面壳

| 组件 | 用途 |
|---|---|
| `AppSidebar` / `MobileNav` | 桌面侧栏 / 移动底 tab，同一份 NavGroup 数据驱动 |
| `PageHeader` | 页头（eyebrow / 标题 / 描述 / accent 身份色） |
| `ProgressRing` | 环形进度，吃 `currentColor` |

### 通用状态与语义

| 组件 | 用法 |
|---|---|
| `SegmentedTabs` | `<SegmentedTabs v-model="tab" :tabs="tabs" accent="chinese" />`，chip 风格页内 tab，自带 `role=tablist`、方向键漫游 |
| `FeedbackNote` | `<FeedbackNote kind="issue" anchor="原句" note="批注" />`，三色批注语义（issue / highlight / suggestion）全局唯一 |
| `StatusChip` | `<StatusChip tone="success" label="已掌握" dot />`，语义徽章（neutral / brand / success / warn / danger） |
| `Skeleton` | `<Skeleton variant="text" :lines="3" />` 或 `block` / `circle`，加载占位 |
| `EmptyState` | `title` / `desc` / `icon` prop + `icon`、`action` 插槽 |
| `ErrorState` | `role=alert`，`code` 呈现中性错误码，`@retry` 事件 |

### AI 聊天原子件

| 组件 | 用法 |
|---|---|
| `ChatMessage` | `role="user|assistant"`，`text` 纯文本安全渲染（自动转义、保留换行）；`status="streaming"` 尾随打字光标，`error` 内联错误块（`errorCode` / `errorText`），`aborted` 标注中断；`anchors=[{quote,label}]` 渲染引文锚点；`actions` 插槽放复制/重试等按钮；assistant 缺省带「AI 生成」角标 |
| `ChatInput` | `v-model` + `status="idle|pending|streaming|disabled"`；Enter 发送、Shift+Enter 换行、输入法组词安全；自动增高（`maxHeight` 上限）；`maxLength` 启用计数器；`attachable` 显示附件按钮（`@attach`），附件预览走 `attachment` 插槽；`send-icon` / `stop-icon` / `attach-icon` 插槽可传 lucide 图标 |
| `TypingIndicator` | 首帧前「正在思考」三点，`label` 可配 |
| `MessageAnchor` | 锚点引文块，`quote` + 可选 `label` 出处 |

聊天建议在消息列表容器上使用 `role="log"` 与 `aria-live="polite"`；会话状态机（SSE 解析、store、mock）属于应用层，不在本库。

## 本包自检

```bash
cd <repo 根>
./node_modules/.bin/vue-tsc --noEmit -p packages/xiaobo-ui/tsconfig.json
```
