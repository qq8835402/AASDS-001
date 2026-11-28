# 皮肤规范：intelligence_dossier_grid

高端商业情报与会展内参风。供前端 Agent 仿写**单文件离线 HTML 皮肤**。本稿是视觉与前端合同，不是成品 HTML。

---

## 1. 文档元信息

| 项 | 值 |
|---|---|
| 皮肤 ID | `intelligence_dossier_grid` |
| 文件名 | `intelligence_dossier_grid.md` |
| 任务 | GIIE-TASK-20261126-C |
| 输入协议 | AASDS-001 标准 JSON（`publication_meta` + `sources[]` + `events[]`） |
| 输出形态 | 单文件 HTML（全部 CSS / JS / SVG 内联） |
| 定位 | 高端商业情报 / 会展内参：把同一批盛事数据做成可扫描、可对比、可溯源的档案页 |
| 适用场景 | 商务代表团内参、会展日程对照、项目尽调摘录、编辑复核稿的「证据面」；手机竖屏先读筛选 + 列表，桌面展开瑞士网格与对比矩阵 |
| 非目标 | 不是 BI 仪表盘，不是彩图杂志，不是卡片瀑布流，不是 `editorial_lookbook` 换皮，不是度假村礼宾手册 |

### 与 `editorial_lookbook` 的差异

`editorial_lookbook` 是 AASDS-001 既有「文旅数字画册 / 杂志特刊」皮肤，强调篇章阅读与出版产出流程。本皮肤不复刻画册版式，也不依赖其 Python 渲染脚本。

本皮肤必须做到而旧画册未作为合同强制的四点：

1. **瑞士网格排版**：严格 8/12 栏、8px 基线、稳定页边，模块对齐成档案而不是海报。
2. **数据对比矩阵**：按 `season` / `category` / `district` / `admission` 等字段做可扫描对照表；空值明确显示为「未标注」。
3. **证据溯源角标高亮**：每条事件用 `source_ref` 绑定信源；角标展示 `source_id` / `name`，可展开 `quote` / `url` / `locator`；缺 `source_ref` 或反查失败必须显式标「信源缺失」，不得静默跳过。
4. **快速筛选导航**：按 `season`、`district`、`category`、`media_status` / `ai_visual` 即时筛选，纯前端、无需联网。

数据层保持兼容：不得要求扩充 JSON 必填字段；缺字段优雅降级。

---

## 2. 设计原则与交互趋势

原则必须可执行。视觉向「印刷情报档案 / 瑞士海报网格」靠拢，而不是向运营后台或炫光大屏靠拢。

1. **网格先于装饰。** 所有模块外边沿必须落在 8px 基线与栏网格上。禁止为了视觉居中而把模块移出栏线。标题、表格、筛选条、页边共用同一套栏。
2. **先扫描再阅读。** 桌面默认同时给出对比矩阵与档案列表（或矩阵优先）。列是可比较字段，行是事件。用户应能在不点开详情的情况下比较时段、场所、入场与媒体状态。
3. **空值必须可见，且不得编造。** 字段缺失、空字符串、字面量「原文未标注」一律视为空，矩阵与详情中显示「未标注」。禁止用破折号、灰色块或猜测值代替。
4. **每条事件必须带证据角标。** 有 `source_ref` 且能在 `sources` 中匹配则显示 `source_id` 与 `name`；不能匹配或字段缺失必须显示「信源缺失」。不得因「看起来不完整」而省略角标。
5. **高亮表达证据强度，不是装饰。** 有 `url` 的信源、实拍锁定、AI 待补、信源缺失使用不同但克制的标记。证据红与核准绿只用于这些状态，不得用于大面积品牌色块。
6. **筛选是即时裁剪，不是查询。** `season`、`district`、`category`、媒体状态为多条件交集（AND）。结果计数可见。一键清空。全过程无联网、无分页请求。
7. **数字与编号等宽。** `event_id`、`source_id`、日期原文中的数字、结果计数使用等宽或 `tabular-nums`，保证纵向可对齐比较。
8. **网格线可见但轻。** 用 1px 低对比度线划分模块与表细胞。禁止厚阴影、大圆角、渐变卡片、装饰图表与闪动数字。

---

## 3. 视觉规范

本皮肤使用**单套档案色板**（冷灰 / 炭黑纸面），不强制昼夜双主题。可另写 `@media print` 强化线与墨色。不要套用礼宾皮肤的金 / 海色作为主色。

### 3.1 色板

```css
:root {
  --bg: #ededef;
  --bg-elev: #f7f7f6;
  --bg-inset: #e4e4e6;
  --ink: #1a1c1e;
  --ink-muted: #5c6166;
  --ink-faint: #8a8f94;
  --line: rgba(26, 28, 30, 0.12);
  --line-strong: rgba(26, 28, 30, 0.28);
  --grid: rgba(26, 28, 30, 0.08);
  --charcoal: #2c2f33;
  --evidence-red: #9b2335;
  --evidence-red-soft: rgba(155, 35, 53, 0.12);
  --approved-green: #1f6b4a;
  --approved-green-soft: rgba(31, 107, 74, 0.12);
  --pending-amber: #8a5a14;
  --pending-amber-soft: rgba(138, 90, 20, 0.12);
  --focus: #1a1c1e;
  --badge-ai-bg: rgba(18, 18, 18, 0.66);
  --badge-ai-fg: #f4f2ef;
  --badge-ai-border: rgba(244, 242, 239, 0.36);
  --accent-fallback: #2c2f33;
  --row-hover: rgba(26, 28, 30, 0.04);
  --overlay: rgba(26, 28, 30, 0.48);
}

html, body {
  background: var(--bg);
  color: var(--ink);
}
```

高亮语义（克制使用，仅小角标 / 左 2px 条 / 表细胞点）：

| 状态 | 色 | 使用场合 |
|---|---|---|
| 信源缺失 | `--evidence-red` | 角标边框与文字，不得铺满整行 |
| 信源含 `url`（可外查） | `--approved-green` | 角标小点或「有链接」标记 |
| 信源无 `url` 但匹配成功 | `--charcoal` | 默认角标，不作绿 |
| `photo` / `REAL_PHOTO_LOCKED` | `--approved-green` | 媒体状态芯片 |
| `ai_visual` / `AI_VISUAL_PENDING` | `--pending-amber` | 媒体状态芯片；水印仍用 §5.2 深底浅字 |
| 中性 / 无图 | `--ink-muted` | 「无配图」芯片 |

事件 `accent` 若存在，只允许作为矩阵行号左侧 2px 指示，不得成为行背景。非法色值回退 `--accent-fallback`。

### 3.2 字体栈（仅系统字体，禁止外链）

```css
:root {
  --font-sans: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei",
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
    "WenQuanYi Micro Hei", sans-serif;
  --font-serif: "Songti SC", "STSong", "Noto Serif CJK SC", "Noto Serif SC",
    "SimSun", serif;
  --font-mono: ui-monospace, "SF Mono", "Cascadia Mono", "Sarasa Mono SC",
    "Noto Sans Mono", "Menlo", Consolas, monospace;
}

body {
  font-family: var(--font-sans);
  font-feature-settings: "tnum" 1;
  font-variant-numeric: tabular-nums;
}

.event-id,
.source-id,
.tabular,
.count,
.code {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}
```

本皮肤以无衬线 + 等宽编号为主，不用礼宾皮肤的大衬线封面字。`Songti SC` 列入系统栈备选，不作为本皮肤标题主字体。禁止 `@import` 与 Google Fonts / fonts.gstatic。本机已装 Noto 时可作为回退，不得远程拉取。

### 3.3 字号层级

| 角色 | class 建议 | 规格 |
|---|---|---|
| 档案标题 | `.dossier-title` | 22–28px，字重 600，行高 1.25，字距 0 |
| 出版物编号 | `.publication-id` | 12px 等宽，字重 500，字距 0.04em |
| 区段标题 | `.section-title` | 13px，字重 600，字距 0.08em |
| 矩阵表头 | `.matrix th` | 11px，字重 600，字距 0.06em，`--ink-muted` |
| 矩阵单元格 / 列表正文 | `.matrix td` / `.body` | 13–14px，行高 1.45（对齐 8px 基线：行高 16 或 24px 的整数倍更佳，推荐 24px） |
| 筛选芯片 | `.filter-chip` | 12px，行高 16px |
| 角标 / 水印 / 脚注 | `.source-badge` / `.ai-visual-badge` / `.footnote` | 11px，行高 1.2 |

标题不超过 28px。情报档案不使用 40px+ 展示字。

### 3.4 间距 / 瑞士网格

- **基线：8px。** 垂直间距只使用 8 的倍数（8 / 16 / 24 / 32 / 48 / 64）。
- **栏：桌面 12 栏，平板 8 栏，手机 4 栏。** 栏间距 16px（桌面）/ 8px（手机）。
- **页边：** 手机 16px，平板 24px，桌面 48px。版心最大宽度 1200px（12×80px 栏 + 11×16px 沟 + 页边另计时可在宽屏居中）。
- 推荐桌面分区：筛选条占满 12 栏；对比矩阵 12 栏；或矩阵 8 栏 + 详情/信源 4 栏（对齐同一栅格）。
- 用 CSS 显式网格，不要用弹性布局「看起来差不多」代替栏。

```css
.dossier-shell {
  display: grid;
  grid-template-columns: repeat(12, 1fr);
  column-gap: 16px;
  row-gap: 24px;
  max-width: 1200px;
  margin: 0 auto;
  padding: 32px 48px 64px;
}

.dossier-shell > .span-12 { grid-column: 1 / -1; }
.dossier-shell > .span-8 { grid-column: span 8; }
.dossier-shell > .span-4 { grid-column: span 4; }

@media (max-width: 1023px) {
  .dossier-shell {
    grid-template-columns: repeat(8, 1fr);
    padding: 24px;
  }
  .dossier-shell > .span-8,
  .dossier-shell > .span-4 { grid-column: 1 / -1; }
}

@media (max-width: 767px) {
  .dossier-shell {
    grid-template-columns: repeat(4, 1fr);
    column-gap: 8px;
    padding: 16px 16px 72px;
  }
}
```

为使网格可见但轻，可在主表面铺 8px 基线或栏线（调试可关）：

```css
.matrix {
  width: 100%;
  border-collapse: collapse;
  background: var(--bg-elev);
}

.matrix th,
.matrix td {
  border: 1px solid var(--grid);
  padding: 8px 12px;
  vertical-align: top;
  text-align: left;
}

.matrix thead th {
  background: var(--bg-inset);
  position: sticky;
  top: 0;
  z-index: 2;
}
```

页面模块之间用 1px `--line`，不要卡片阴影把模块浮起来。

### 3.5 圆角、阴影、线

- 圆角 **0**。芯片、角标、对话框全部直角。
- 无投影。叠层遮罩只用 `--overlay` 色片。
- 1px 线是主要分隔手段。活跃筛选芯片用 1px `--ink` 边框，而不是填充大色块。

### 3.6 动效时长

```css
:root {
  --duration-fast: 150ms;
  --duration-panel: 200ms;
  --ease: cubic-bezier(0.25, 0.1, 0.25, 1);
}
```

筛选显隐、详情开合不超过 200ms。禁止计数滚动动画、骨架闪光、行展开弹跳。`prefers-reduced-motion: reduce` 时取消过渡。

---

## 4. 信息架构与页面 / 模块结构

```html
<html lang="zh-Hans">
<body class="skin-intelligence-dossier">
  <a class="skip-link" href="#filters">跳到筛选</a>
  <header class="dossier-masthead span-12"></header>
  <nav class="filter-bar span-12" id="filters" aria-label="快速筛选"></nav>
  <p class="result-count span-12" aria-live="polite"></p>
  <section class="matrix-wrap span-12" aria-label="数据对比矩阵"></section>
  <section class="record-list span-8" aria-label="事件档案"></section>
  <aside class="source-ledger span-4" aria-label="信源台账"></aside>
  <dialog class="record-detail" id="record-detail"></dialog>
  <footer class="colophon span-12"></footer>
  <script type="application/json" id="aasds-data">{/* AASDS-001 JSON */}</script>
</body>
</html>
```

手机上 `.record-list` 与 `.source-ledger` 改为通栏，先筛选、再矩阵（可横向滑）、再列表；信源台账置于页脚之上。

### 4.1 档案页眉 `.dossier-masthead`

左：`publication_id`（等宽）、`brand_code`（有则显示）。中/下：`title`、`subtitle`、`edition`。不要大图封面占首屏。若存在 `cover_image`，以不超过 4 栏宽的媒体框放在页眉右侧（按 §6.4：封面无 `media_status` 时按 `photo`），不得遮挡标题网格。

### 4.2 快速筛选 `.filter-bar`

四组过滤器，全部为多选芯片（同一组内为 OR，组与组之间为 AND）：

- `season`
- `district`
- `category`
- 媒体：由 `media_status` / `ai_visual` 归并为三项芯片——`实拍`、`AI 概念图`、`无配图`

芯片文案用数据里的原始值（已空值规范化后的显示值）。空值组的芯片文案为「未标注」，不要丢掉这批事件。提供「清空筛选」。当前结果数：`显示 n / 共 m 条`。

### 4.3 对比矩阵 `.matrix`

列（固定合同，缺数据仍保留列）：

| 列 | 字段 |
|---|---|
| 编号 | `event_id` |
| 盛事 | `title`（下行小字 `title_en`，空则无） |
| 季节 / 篇章 | `season` |
| 时段 | `date_range` |
| 空间 | `district` |
| 类型 | `category` |
| 入场 | `admission` |
| 媒体 | 按 §6.4 的状态标签 |
| 信源 | 角标（§5.3） |

行对应事件。被筛选隐藏的行用 `hidden` 或移出，不要留空行。点击行打开详情。空细胞显示「未标注」。

手机：矩阵允许横向滚动（`.matrix-wrap { overflow-x: auto }`），第一列 `event_id` 或 `title` 可 `sticky left`。不要把矩阵改成无法对比的纯卡片而丢失表格。

### 4.4 事件档案列表 `.record-list`

矩阵之下的简档：标题、时段、场所、亮点（空则省略亮点段）、媒体框、信源角标。用于阅读 `highlight`。与矩阵共享筛选结果。

### 4.5 信源台账 `.source-ledger`

列出全部 `sources[]`：`source_id`、`name`、可选 `kind` / `locator` / `url`。标注被多少条可见事件引用。未被任何事件引用的信源仍列出，并注明「未被引用」。不要删除无 `url` 的信源。

### 4.6 详情 `.record-detail`

`<dialog>`：完整字段表 + 媒体框 + 信源展开（`quote` 全文）。关闭按钮、`Escape`。不要做成沉浸式跨页；这是档案抽屉/对话框。

---

## 5. 组件清单与 class 合同

允许增加纯展示用 class / `data-*`，不得因此要求 JSON 新增必填字段。下列名称是合同。

### 5.1 根与筛选

| 名称 | 约定 |
|---|---|
| `.skin-intelligence-dossier` | body 皮肤根 class |
| `.dossier-shell` | 12/8/4 栏网格容器 |
| `.filter-bar` | 筛选导航 |
| `.filter-group` | 一组；`data-filter-key="season\|district\|category\|media"` |
| `.filter-chip` | 芯片；`aria-pressed`；选中时加 `is-active` |
| `.filter-clear` | 清空 |
| `.result-count` | 结果计数，`aria-live="polite"` |
| `[data-event-id]` | 行 / 卡 / 详情绑定 |

### 5.2 媒体框、`photo` / `ai_visual`、水印（强制）

**推荐 HTML 结构（可直接粘贴）：**

```html
<figure class="media-frame photo">
  <img src="01_路环荔枝碗船厂冬日市集.jpg" alt="路环荔枝碗船厂冬日市集">
</figure>

<figure class="media-frame ai_visual">
  <img src="optional-local-or-data-uri.jpg" alt="teamLab 超自然空间 澳门常设展">
  <span class="ai-visual-badge">AI 视觉概念图 · 仅供参考</span>
</figure>

<figure class="media-frame ai_visual is-pending">
  <div class="media-placeholder" role="img" aria-label="AI 视觉概念图待补"></div>
  <span class="ai-visual-badge">AI 视觉概念图 · 仅供参考</span>
</figure>

<figure class="media-frame media-none">
  <div class="media-placeholder" role="img" aria-label="暂无配图"></div>
</figure>
```

规则：实拍容器必须含 `photo`、无水印；凡 AI（含无图待补）必须含 `ai_visual` 并在右下角强制水印，文案一字不差：`AI 视觉概念图 · 仅供参考`；无图且非 AI 用 `media-none` 中性占位、不加该水印。水印是容器子元素，`img` 不得盖住它。

**可直接粘贴的 CSS：**

```css
.media-frame {
  position: relative;
  display: block;
  margin: 0;
  overflow: hidden;
  isolation: isolate;
  background: var(--bg-inset);
  border: 1px solid var(--line);
}

.media-frame > img {
  position: relative;
  z-index: 0;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.media-placeholder {
  min-height: 160px;
  width: 100%;
  height: 100%;
  background:
    repeating-linear-gradient(
      -45deg,
      transparent,
      transparent 7px,
      var(--grid) 7px,
      var(--grid) 8px
    ),
    var(--bg-inset);
}

.ai-visual-badge {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 5;
  pointer-events: none;
  user-select: none;
  white-space: nowrap;
  padding: 4px 8px;
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: 0.04em;
  color: var(--badge-ai-fg);
  background: var(--badge-ai-bg);
  border: 1px solid var(--badge-ai-border);
  border-radius: 0;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.28);
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}

@media print {
  .ai-visual-badge {
    background: #141414 !important;
    color: #f4f2ef !important;
    border-color: #f4f2ef !important;
    opacity: 0.92;
  }
}
```

对比度：浅字 + 深色半透明底（不透明度不低于约 0.66），日间档案纸面上仍清晰。打印、截图保留（`print-color-adjust: exact`）。窄框时可把字号降到 10px，文案不得改写或省略。水印不得被裁切。不要把网格斜纹画到徽标上层。

### 5.3 证据溯源角标 `.source-badge`（强制）

每条事件在矩阵「信源」列与列表卡上都要有角标，不得缺行。

```html
<!-- 匹配成功，含 url：高亮级别 evidence-url -->
<button type="button" class="source-badge evidence-url"
        data-source-id="mgto_calendar_2026" aria-expanded="false">
  <span class="source-id">mgto_calendar_2026</span>
  <span class="source-name">澳门特别行政区政府旅遊局 2026 盛事日历</span>
</button>

<!-- 匹配成功，无 url：evidence-local -->
<button type="button" class="source-badge evidence-local"
        data-source-id="SRC-杂乱稿件澳门冬季文旅-0004-02" aria-expanded="false">
  <span class="source-id">SRC-杂乱稿件澳门冬季文旅-0004-02</span>
  <span class="source-name">杂乱稿件_澳门冬季文旅.docx · 第4-10行</span>
</button>

<!-- 缺失或反查失败：必须使用该文案 -->
<span class="source-badge evidence-missing" role="status">信源缺失</span>
```

展开层（`aria-expanded="true"` 时出现）只渲染已有字段：

```html
<div class="source-popover" hidden>
  <p class="quote"></p>
  <p class="locator"></p>
  <p class="kind"></p>
  <p class="url"><a href="" rel="noopener noreferrer"></a></p>
</div>
```

高亮级别（class 合同）：

| class | 条件 | 视觉 |
|---|---|---|
| `evidence-missing` | 无 `source_ref`，或有值但 `sources` 中无匹配 `source_id` | 证据红字 + 红细边，文案固定「信源缺失」，不可展开假数据 |
| `evidence-url` | 匹配成功且 `url` 非空 | 核准绿小点或绿细边，可展开，链接可见 |
| `evidence-local` | 匹配成功但无 `url` | 炭黑细边，可展开 `quote` / `locator` / `kind` |
| 附加（可选） | 同时参考媒体：实拍加 `has-photo`，AI 加 `has-ai-visual` | 只加数据属性或小图标，不改变信源红/绿语义 |

`source_id` 用等宽并允许换行（长 id 不要撑破栏）。图标若使用，必须内联 SVG。

### 5.4 矩阵行与「未标注」

```html
<td class="is-empty">未标注</td>
```

```css
.matrix td.is-empty,
.meta.is-empty {
  color: var(--ink-faint);
  font-style: normal; /* 不要用斜体代替空值语义 */
}
```

显示词统一为 **「未标注」**，不要同时混用「原文未标注」「N/A」「—」。

### 5.5 媒体状态芯片 `.media-chip`

`media-chip photo` / `media-chip ai_visual` / `media-chip media-none`，文案分别为「实拍」「AI 概念图」「无配图」。这是文字芯片，不替代媒体框水印：只要旁边有 `ai_visual` 图框，水印仍必须出现。

---

## 6. AASDS-001 JSON 字段映射与缺省规则

### 6.1 数据装载（强制）

优先：

```html
<script type="application/json" id="aasds-data">
  {/* 完整 AASDS-001 JSON */}
</script>
```

备选：皮肤脚本读取**同目录相对路径**本地 JSON。禁止 `fetch` 海外 API。`file://` 可能拦截相对读取，交付件必须内嵌 `#aasds-data`。解析失败时在页眉下显示「数据无法读取」，不要白屏，不要用示例假数据顶替。

### 6.2 空值与「原文未标注」

下列一律视为空值，不得当作真实文案，不得虚构：

- 字段缺失、`null`、`undefined`
- 空字符串 `""` 或仅空白
- 字面量 `原文未标注`

本皮肤界面策略：在矩阵、详情、筛选芯片中，空值**显示为「未标注」**（筛选仍能选中这批行）。`title` 缺失时降级 `event_id`，再缺失显示「未命名盛事」。不要把「原文未标注」四个字原样输出到表格里。

### 6.3 字段 → 界面对照表

**`publication_meta`**

| 字段 | 必填 | 映射到 | 缺省 |
|---|---|---|---|
| `publication_id` | 是 | 页眉等宽编号、文档身份 | 不显示编号 |
| `title` | 是 | 档案标题、`<title>` | 「未命名出版物」 |
| `subtitle` | 否 | 标题下副行 | 不渲染 |
| `brand_code` | 否 | 页眉标识码 | 不渲染 |
| `edition` | 否 | 页眉版本行 | 不渲染 |
| `cover_image` | 否 | 页眉可选小图（相对路径） | 不放封面图，不留空栏破网格 |

**`sources[]`**

| 字段 | 必填 | 映射到 | 缺省 |
|---|---|---|---|
| `source_id` | 是 | 反查键、角标等宽 id、台账主键 | 该条不可用 |
| `name` | 是 | 角标 / 台账名称 | 回退 `source_id` |
| `url` | 否 | 展开层链接；决定 `evidence-url` vs `evidence-local` | 按无链接处理 |
| `kind` | 否 | 展开层与台账 | 不渲染该行 |
| `locator` | 否 | 展开层与台账 | 不渲染该行 |
| `quote` | 否 | 展开层摘录、详情信源全文 | 不渲染该块 |

**`events[]`**

| 字段 | 必填 | 映射到 | 缺省 |
|---|---|---|---|
| `event_id` | 是 | 矩阵第一列、`data-event-id` | 跳过该条并在页脚记缺项，不崩 |
| `title` | 是 | 矩阵「盛事」列、列表标题、详情 | 见 §6.2 |
| `title_en` | 否 | 标题下第二行 | 空则不渲染第二行 |
| `date_range` | 否 | 矩阵时段列、列表元信息 | 「未标注」 |
| `district` | 否 | 矩阵空间列、筛选组 `district` | 「未标注」 |
| `category` | 否 | 矩阵类型列、筛选组 `category` | 「未标注」 |
| `admission` | 否 | 矩阵入场列 | 「未标注」 |
| `highlight` | 否 | 列表摘要、详情正文 | 该段不渲染（详情可显示「未标注」于亮点栏） |
| `season` | 否 | 矩阵季节列、筛选组 `season` | 「未标注」 |
| `accent` | 否 | 行左 2px 指示（合法色值，如 `#f59e0b`） | `--accent-fallback` |
| `source_ref` | 否 | 匹配 `sources[].source_id`，驱动角标 | 「信源缺失」 |
| `image` | 否 | 媒体框 | 见 §6.4 |
| `media_status` | 否 | `real_photo` \| `ai_visual_pending` \| `none` | 见 §6.4 |
| `ai_visual` | 否 | 布尔，驱动媒体 class 与筛选 | 见 §6.4 |
| `ai_visual_label` | 否 | 不替代水印文案；可映射内部状态或辅助芯片 | 忽略亦可 |

不得另立必填字段。可用可选 `data-season`、`data-district`、`data-category`、`data-media` 便于筛选，但这些属性由脚本从标准字段推导。

### 6.4 媒体 class 映射规则（强制）

每个事件只落一种状态，判定顺序：

1. 若 `ai_visual === true` **或** `media_status === "ai_visual_pending"` → class `ai_visual`，**必须**加水印。有 `image` 渲染 `img`；无 `image` 也要占位 + 同样水印（`is-pending`）。筛选归入「AI 概念图」。
2. 否则，若存在非空 `image`，且（`ai_visual === false` **或** `media_status === "real_photo"` **或** 二者皆未提供）→ class `photo`，不加水印。筛选归入「实拍」。
3. 否则（无图且非 AI，或 `media_status === "none"`）→ class `media-none`，中性占位，不加水印。筛选归入「无配图」。

冲突时规则 1 优先。`image` 只允许相对路径、data URI，或运行时由皮肤脚本注入的本地 / 内联资源。

### 6.5 用 `source_ref` 反查信源

```js
function lookupSource(data, event) {
  const ref = event && event.source_ref;
  if (!ref || !String(ref).trim()) return null;
  const list = Array.isArray(data.sources) ? data.sources : [];
  return list.find((s) => s.source_id === ref) || null;
}

function sourceBadgeLevel(source) {
  if (!source) return "evidence-missing";
  const url = source.url && String(source.url).trim();
  return url ? "evidence-url" : "evidence-local";
}
```

匹配失败或无 `source_ref`：**必须**渲染「信源缺失」，不得跳过单元格、不得留空。不要因为缺少 `url` 而降级为缺失——无 url 的本地稿件信源仍是有效 `evidence-local`。

---

## 7. 强制技术约束

本章为硬性验收，违反即不合格。

### 7.1 单文件内联，严禁海外 CDN

- 全部 CSS、JS、SVG 图标必须写在这一份 HTML 内。
- **严禁**引用任何海外 CDN，包括但不限于：Google Fonts、fonts.gstatic、cdnjs、jsDelivr、unpkg、esm.sh、Google Maps JS，以及 `fonts.googleapis.com` / `cdn.jsdelivr.net` / `unpkg.com` / `maps.googleapis.com`。
- 字体只用 §3.2 系统字体栈。禁止外链 icon font。图标只用内联 SVG 或纯 CSS。
- 图片只允许相对路径、data URI、或运行时由皮肤脚本注入的本地 / 内联资源。
- 筛选与统计不得请求任何接口。交付件以 `#aasds-data` 内嵌为准。

### 7.2 图片双样式与水印

必须实现 `photo` 与 `ai_visual` 两个样式类，映射见 §6.4。凡 `ai_visual`，右下角强制半透明水印，文案一字不差：

`AI 视觉概念图 · 仅供参考`

结构与 CSS 以 §5.2 为准（右下角定位、半透明、高于图片、不可被覆盖、对比足够、打印与截图可见）。必须保留 DOM 徽标，不得仅靠把文字烤进位图来应付验收。

### 7.3 输入接口兼容 AASDS-001

皮肤必须直接消费 §6 所列标准 JSON，不得另立必填字段。缺字段、空字符串、「原文未标注」按 §6.2 显示为「未标注」，脚本不得未捕获抛错导致白屏。

自测必须覆盖：

- `macao_2026_events.json`：6 条事件，无 `image` / `media_status` / `ai_visual`，有 `accent`、`title_en`、信源 `url`
- `publication_data.json`：4 条事件，2 实拍 2 件 AI 待补无图，空 `title_en`，多处「原文未标注」，信源含 `kind` / `locator` / `quote`、无 `url`

---

## 8. 交互说明

### 8.1 快速筛选

- 芯片切换即过滤矩阵与列表，无需确认按钮。
- 同一组多选为 OR（例如选两个 `district` 显示这两区）；组间为 AND。
- 媒体组三项互不自动排除，可同时选「实拍」与「AI 概念图」。
- 清空筛选恢复 `m / m`。当前无匹配时矩阵显示一行提示「无符合条件的记录」，不要留下空白表造成损坏错觉。
- 筛选状态可用 URL hash 或 `location.search` 作可选增强，但刷新不丢不是强制；禁止用此请求网络。
- 不要在输入框做防抖联网搜索。若提供关键词滤 `title`，仅在已装载的 JSON 上过滤。

### 8.2 矩阵与详情

- 点击行或按 Enter（焦点在行上，`tabindex="0"`）打开详情对话框。
- 关闭：关闭按钮、`Escape`、点对话框Backdrop（若使用 `dialog` 原生 backdrop）。
- 详情内上一条 / 下一条在**当前筛选结果**中移动。
- 打开时锁背景滚动，关闭后焦点回到该行。

### 8.3 信源角标展开

- 点击 `evidence-url` / `evidence-local` 展开或收起 popover / `<details>`。
- 键盘：按钮可聚焦，Enter / Space 切换，`Escape` 关闭展开层。
- `evidence-missing` 不是按钮，不可展开。
- 同时只建议打开一个展开层，避免重叠遮挡网格。

### 8.4 主题

本皮肤不要求 `data-theme=day|night`。若实现深色阅读，不得破坏红 / 绿证据色的可辨识度，且不得引入海外字体。非必须项，验收不以双主题为准。

### 8.5 键盘与触控

- `:focus-visible` 为 2px `--focus` 环，禁止无替代地去掉 outline。
- Tab 顺序：跳过链接 → 页眉 → 筛选芯片 → 清空 → 矩阵行 → 列表 → 台账 → 页脚。对话框打开时焦点陷阱在内。
- 芯片与角标触控目标高度不小于 32px（芯片可略低于 44px，但上下间距补足，避免误触）。
- 矩阵在手机横向滑动时，避免与浏览器返回手势冲突：左缘保留 sticky 列，不把滑动热区做到屏幕最左 16px 以外的系统手势区如有冲突则优先系统（不自定义全屏横滑关闭）。

### 8.6 离线

无 Service Worker 要求。不发起外网请求即合格。信源 `url` 是给用户点击的原文链接，皮肤本身不得预取、不得嵌入第三方预览 iframe。缺本地图走占位。

---

## 9. 响应式断点

手机竖屏档案优先：先筛选与计数，再可横滑的矩阵，再列表。桌面展开完整 12 栏网格与并排台账。

| 断点 | 范围 | 布局 |
|---|---|---|
| 手机竖屏 | `< 768px` | 4 栏；筛选芯片换行；矩阵横滑 + 首列 sticky；列表通栏；信源台账在列表下通栏；详情为全屏对话框（不是图文跨页） |
| 平板 | `768px–1023px` | 8 栏；矩阵可满宽；列表与台账仍建议上下排列以免挤栏 |
| 桌面 | `≥ 1024px` | 12 栏；矩阵满宽或 12 栏；列表 8 + 台账 4，顶对齐同一条栏线 |
| 宽屏 | `≥ 1440px` | 版心仍 ≤ 1200px，居中，两侧留白；不要把表格列撑得过宽导致一行难以扫描 |

打印：白底深字，显示网格线、角标、水印与「未标注」；隐藏筛选条的交互说明与纯装饰。打印应包含当前筛选结果，并在页眉注明筛选状态（若有筛选）。

---

## 10. 前端 Agent 实施步骤

1. 建单文件 HTML，`lang="zh-Hans"`；内联 `<style>` 写入 §3 网格 / 色板与 §5.2 媒体 CSS。用 12 栏 `.dossier-shell` 搭页眉、筛选、矩阵、列表、台账。
2. 将 AASDS-001 JSON 写入 `#aasds-data`，`JSON.parse` 后做 §6.2 空值规范化（含把「原文未标注」变成内部空值、界面「未标注」）。
3. 渲染矩阵全部合同列、列表、信源台账。每条事件按 §6.4 生成媒体 class；按 §6.5 生成三类角标，缺信源不得漏行。
4. 实现四组筛选（组内 OR、组间 AND）、结果计数、清空、无匹配提示。纯前端。
5. 实现行打开详情、`Escape` 关闭、结果内上下条、角标展开。图标全部内联 SVG。
6. 检查源码无 CDN、无外链字体。用两份示例 JSON 跑 §11。不产出多文件站点或完整 HTML 范本仓库以外的依赖。

---

## 11. 验收清单

在无外网或断网条件下打开该单文件后勾选。

**强制约束**

- [ ] 单一 HTML 文件；CSS / JS / SVG 全部内联
- [ ] 源码中不出现 Google Fonts、fonts.gstatic、cdnjs、jsDelivr、unpkg、esm.sh、Google Maps JS 或其他海外 CDN
- [ ] 字体仅为系统栈（含 PingFang SC / Hiragino Sans GB / Microsoft YaHei / Songti SC / 本地 Noto 回退）；编号与计数等宽或 `tabular-nums`
- [ ] 图标为内联 SVG 或 CSS，无外链 icon font
- [ ] 图片仅为相对路径、data URI 或脚本注入的本地 / 内联资源
- [ ] 实现 class `photo` 与 `ai_visual`
- [ ] 凡 `ai_visual`（含无图待补）在容器右下角显示水印，文案一字不差为 `AI 视觉概念图 · 仅供参考`
- [ ] 水印半透明、未被图片覆盖、对比可读，打印 / 截图仍可见
- [ ] `photo` 与 `media-none` 不出现该水印
- [ ] 直接消费 AASDS-001：`publication_meta`、`sources[]`、`events[]`，无额外必填字段
- [ ] 数据来自 `#aasds-data` 或同目录相对路径，筛选过程无网络请求

**字段映射与证据（两份示例都要过）**

- [ ] `publication_data.json`：EVT-01 / EVT-03 为 `photo` 无水印；EVT-02 / EVT-04 为 `ai_visual` 占位 + 水印
- [ ] `publication_data.json`：空 `title_en` 不留空行；`category` / `admission` / `highlight` / `district` 为「原文未标注」的单元格显示「未标注」，不原样输出「原文未标注」，不编造地点或票务
- [ ] `publication_data.json`：四条信源均可反查，角标为 `evidence-local`（无 url 不是缺失）；展开可见 `quote` / `locator` / `kind`
- [ ] `macao_2026_events.json`：六条均为 `media-none`，无 AI 水印；矩阵仍满列可扫
- [ ] `macao_2026_events.json`：三条信源带 `url`，对应角标为 `evidence-url`；`accent` 仅作行左细指示
- [ ] 手工去掉某条 `source_ref` 或改为不存在的 id：该行必须出现「信源缺失」，矩阵不塌陷、页面不白屏

**本皮肤交互与视觉**

- [ ] 12/8/4 栏网格对齐，页边与模块贴栏线；网格线可见但轻，无厚阴影大圆角
- [ ] 对比矩阵含季节、类型、空间、入场等列；空值为「未标注」
- [ ] 可按 `season`、`district`、`category`、媒体状态即时筛选，计数正确，清空恢复
- [ ] 同时筛选两个组（例如一个季节 + 一个区）为交集
- [ ] 证据角标可展开已有 quote/url/locator；缺失类不可展开
- [ ] 手机先筛选后横滑矩阵；桌面展开网格与台账；详情为对话框而非跨页
- [ ] `Escape` 关闭详情与展开层；`prefers-reduced-motion` 时无过渡动画
- [ ] 断网打开仍可完整阅读与筛选

---

## 附录 A. 筛选交集参考（片段，非整页）

```js
function isEmptyValue(v) {
  if (v == null) return true;
  const s = String(v).trim();
  return !s || s === "原文未标注";
}

function displayValue(v) {
  return isEmptyValue(v) ? "未标注" : String(v).trim();
}

function mediaBucket(event) {
  if (event.ai_visual === true || event.media_status === "ai_visual_pending") {
    return "AI 概念图";
  }
  const img = event.image && String(event.image).trim();
  if (img && (event.ai_visual === false || event.media_status === "real_photo" ||
      (event.ai_visual == null && event.media_status == null))) {
    return "实拍";
  }
  return "无配图";
}

function matchGroup(selected, value) {
  if (!selected.length) return true;
  return selected.indexOf(value) !== -1;
}

function visibleEvents(events, filters) {
  return events.filter((ev) => {
    return matchGroup(filters.season, displayValue(ev.season)) &&
           matchGroup(filters.district, displayValue(ev.district)) &&
           matchGroup(filters.category, displayValue(ev.category)) &&
           matchGroup(filters.media, mediaBucket(ev));
  });
}
```

